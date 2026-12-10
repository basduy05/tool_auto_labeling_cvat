"""CVAT 2.x REST bridge, Smart Job/Task Splitter, and Whole-Task Audit engine."""

from __future__ import annotations

import io
import json
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import requests

from detector_adapter import BDD10_CLASSES, supported_classes_for_scope
from m31_core.batch_audit import BatchAuditItem, render_qa_queue_csv, run_batch_m31_audit
from m31_core.exporter import build_cvat_xml
from m31_core.zip_ingest import DEFAULT_MISSING_CONFIDENCE, build_prediction_record

M31_TAG_LABELS: List[Dict[str, str]] = [
    {"name": "m31:full", "color": "#16a34a", "type": "tag"},
    {"name": "m31:hybrid", "color": "#f59e0b", "type": "tag"},
    {"name": "m31:manual", "color": "#dc2626", "type": "tag"},
    {"name": "m31:qc-required", "color": "#9333ea", "type": "tag"},
    {"name": "m31:zero-box", "color": "#0284c7", "type": "tag"},
    {"name": "m31:unsupported-class", "color": "#db2777", "type": "tag"},
]

BDD10_LABEL_COLORS: Dict[str, str] = {
    "pedestrian": "#ef4444",
    "rider": "#f97316",
    "car": "#3b82f6",
    "truck": "#8b5cf6",
    "bus": "#ec4899",
    "train": "#6366f1",
    "motorcycle": "#f59e0b",
    "bicycle": "#10b981",
    "traffic light": "#eab308",
    "traffic sign": "#06b6d4",
}


def _filtered_boxes_for_item(item: BatchAuditItem, *, hybrid_filter: bool) -> List[Dict[str, Any]]:
    """Select boxes to push into CVAT while leaving raw prediction immutable."""
    boxes = item.prediction.get("boxes", [])
    if not hybrid_filter:
        return list(boxes)
    route = item.audit.get("route", "Manual")
    if route == "Manual":
        return []
    if route == "Full":
        return list(boxes)
    # Hybrid: only boxes explicitly kept; "review" boxes are NOT sent by default (and boxes without a decision either)
    decs = {d["box_id"]: d.get("action") for d in item.audit.get("box_decisions", [])}
    return [b for b in boxes if decs.get(b["box_id"]) == "keep"]


def plan_cvat_split(
    items: Sequence[BatchAuditItem],
    *,
    strategy: str = "by_route",
    segment_size: int = 50,
    num_jobs: int = 3,
    hybrid_filter: bool = True,
    dataset_name: str = "M31_Batch",
) -> Dict[str, Any]:
    """Partition audited dataset into logical CVAT tasks/jobs by route, effort balance, or count."""
    strategy_norm = str(strategy or "by_route").strip().lower()
    if strategy_norm not in ("by_route", "load_balanced_effort", "fixed_size"):
        raise ValueError(f"Unsupported split strategy: {strategy}")

    buckets_raw: List[Tuple[str, str, List[BatchAuditItem]]] = []

    if strategy_norm == "by_route":
        route_groups = {
            "Full-assisted": ("01_Full_FastReview", []),
            "Hybrid-assisted": ("02_Hybrid_Filtered", []),
            "Manual": ("03_Manual_CleanSlate", []),
        }
        for it in items:
            r = it.audit.get("route", "Manual")
            route_groups.get(r, route_groups["Manual"])[1].append(it)
        for route_key, (suffix, group_items) in route_groups.items():
            if group_items:
                buckets_raw.append((f"{dataset_name}_{suffix}", route_key, group_items))

    elif strategy_norm == "load_balanced_effort":
        k = max(1, min(int(num_jobs), max(1, len(items))))
        bins: List[List[BatchAuditItem]] = [[] for _ in range(k)]
        loads: List[float] = [0.0 for _ in range(k)]
        order_idx = {it.image_id: idx for idx, it in enumerate(items)}
        sorted_items = sorted(
            items,
            key=lambda x: (-float(x.audit.get("expected_edit_burden") or len(x.prediction.get("boxes", []))), x.image_id),
        )
        for it in sorted_items:
            est = float(it.audit.get("expected_edit_burden") or 1.0)
            target_bin = min(range(k), key=lambda idx: (loads[idx], len(bins[idx])))
            bins[target_bin].append(it)
            loads[target_bin] += max(0.25, est)
        for idx, b_items in enumerate(bins):
            if b_items:
                ordered = sorted(b_items, key=lambda x: order_idx[x.image_id])
                buckets_raw.append((f"{dataset_name}_EffortJob_{idx+1:02d}", "load_balanced_effort", ordered))

    else:  # fixed_size
        size = max(1, int(segment_size))
        for idx in range(0, len(items), size):
            chunk = list(items[idx : idx + size])
            if chunk:
                buckets_raw.append((f"{dataset_name}_Part_{idx//size + 1:02d}", "fixed_size", chunk))

    planned_buckets: List[Dict[str, Any]] = []
    for task_name, kind, group_items in buckets_raw:
        raw_boxes_count = sum(len(it.prediction.get("boxes", [])) for it in group_items)
        pushed_boxes_count = sum(len(_filtered_boxes_for_item(it, hybrid_filter=hybrid_filter)) for it in group_items)
        b_hat_sum = round(sum(float(it.audit.get("expected_edit_burden") or 0.0) for it in group_items), 2)
        route_dist = {"Full-assisted": 0, "Hybrid-assisted": 0, "Manual": 0}
        for it in group_items:
            rt = it.audit.get("route", "Manual")
            route_dist[rt] = route_dist.get(rt, 0) + 1
        planned_buckets.append(
            {
                "name": task_name,
                "bucket_type": kind,
                "n_images": len(group_items),
                "raw_boxes": raw_boxes_count,
                "pushed_boxes": pushed_boxes_count,
                "expected_edit_burden_sum": b_hat_sum,
                "route_counts": route_dist,
                "image_ids": [it.image_id for it in group_items],
                "hybrid_filter": bool(hybrid_filter),
            }
        )

    return {
        "strategy": strategy_norm,
        "dataset_name": dataset_name,
        "hybrid_filter": bool(hybrid_filter),
        "n_buckets": len(planned_buckets),
        "total_images": sum(b["n_images"] for b in planned_buckets),
        "buckets": planned_buckets,
    }


def build_split_xml_zip(
    items: Sequence[BatchAuditItem],
    split_plan: Dict[str, Any],
    qa_queue: Sequence[Dict[str, Any]],
) -> bytes:
    """Export split CVAT 1.1 XML files + manifest + QA queue as a downloadable ZIP."""
    by_id = {it.image_id: it for it in items}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for bucket in split_plan.get("buckets", []):
            preds = []
            core_map = {}
            for img_id in bucket["image_ids"]:
                it = by_id[img_id]
                pred_copy = dict(it.prediction)
                pred_copy["boxes"] = _filtered_boxes_for_item(it, hybrid_filter=bool(bucket.get("hybrid_filter", True)))
                preds.append(pred_copy)
                core_map[img_id] = it.audit
            xml_text = build_cvat_xml(preds, core_outputs=core_map, include_drop_candidates=True, respect_routes=False)
            zf.writestr(f"{bucket['name']}_cvat_1_1.xml", xml_text.encode("utf-8"))
        zf.writestr("split_manifest.json", json.dumps(split_plan, indent=2, ensure_ascii=False).encode("utf-8"))
        zf.writestr("qa_queue.csv", render_qa_queue_csv(qa_queue).encode("utf-8"))
    return buf.getvalue()


def _cvat_headers(token: str) -> Dict[str, str]:
    tok = str(token or "").strip()
    if tok.lower().startswith("token "):
        return {"Authorization": tok}
    return {"Authorization": f"Token {tok}"}


def _req_json(method: str, url: str, headers: Dict[str, str], **kwargs) -> Dict[str, Any]:
    resp = requests.request(method, url, headers=headers, timeout=kwargs.pop("timeout", 45), **kwargs)
    if not resp.ok:
        raise RuntimeError(f"CVAT {method} {url} failed HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json() if resp.text.strip() else {}


def _project_label_spec(scope_id: str, include_tags: bool = True) -> List[Dict[str, Any]]:
    classes = list(supported_classes_for_scope(scope_id or "bdd10") or BDD10_CLASSES)
    spec: List[Dict[str, Any]] = [
        {"name": cls_name, "color": BDD10_LABEL_COLORS.get(cls_name, "#64748b"), "type": "rectangle"}
        for cls_name in classes
    ]
    if include_tags:
        spec.extend(M31_TAG_LABELS)
    return spec


def _ensure_project(
    cvat_base: str,
    headers: Dict[str, str],
    project_name: str,
    scope_id: str,
) -> Tuple[int, Dict[str, int]]:
    projects = _req_json("GET", f"{cvat_base}/api/projects", headers, params={"search": project_name, "page_size": 50})
    project_id: Optional[int] = None
    for prj in projects.get("results", []):
        if prj.get("name") == project_name:
            project_id = int(prj["id"])
            break

    desired = _project_label_spec(scope_id, include_tags=True)
    if project_id is None:
        created = _req_json(
            "POST",
            f"{cvat_base}/api/projects",
            headers,
            json={"name": project_name, "labels": desired},
        )
        project_id = int(created["id"])

    labels_resp = _req_json("GET", f"{cvat_base}/api/labels", headers, params={"project_id": project_id, "page_size": 200})
    results = labels_resp.get("results", [])
    existing = {row["name"]: int(row["id"]) for row in results}
    missing = [lbl for lbl in desired if lbl["name"] not in existing]
    if missing:
        patch_labels = [{"id": int(r["id"]), "name": r["name"]} for r in results] + missing
        _req_json("PATCH", f"{cvat_base}/api/projects/{project_id}", headers, json={"labels": patch_labels})
        labels_resp = _req_json("GET", f"{cvat_base}/api/labels", headers, params={"project_id": project_id, "page_size": 200})
        existing = {row["name"]: int(row["id"]) for row in labels_resp.get("results", [])}
    return project_id, existing


def _wait_task_ready(cvat_base: str, headers: Dict[str, str], task_id: int) -> List[int]:
    for _ in range(90):
        st = _req_json("GET", f"{cvat_base}/api/tasks/{task_id}/status", headers)
        state = str(st.get("state") or "")
        if state == "Failed":
            raise RuntimeError(f"CVAT task {task_id} data import failed: {st.get('message')}")
        if state == "Finished":
            break
        time.sleep(0.5)

    for _ in range(20):
        jobs_resp = _req_json("GET", f"{cvat_base}/api/jobs", headers, params={"task_id": task_id, "page_size": 100})
        jids = [int(j["id"]) for j in jobs_resp.get("results", [])]
        if jids:
            return sorted(jids)
        time.sleep(0.4)
    raise RuntimeError(f"CVAT task {task_id} finished without jobs.")


def push_split_plan_to_cvat(
    *,
    cvat_url: str,
    token: str,
    project_name: str,
    split_plan: Dict[str, Any],
    items: Sequence[BatchAuditItem],
    image_bytes_by_id: Dict[str, bytes],
    scope_id: str = "bdd10",
    segment_size_per_task: int = 0,
    attach_tags: bool = True,
) -> Dict[str, Any]:
    """Create CVAT tasks/jobs for every split bucket and populate filtered boxes + M31 tags."""
    cvat_base = cvat_url.rstrip("/")
    headers = _cvat_headers(token)
    project_id, label_ids = _ensure_project(cvat_base, headers, project_name, scope_id)
    by_id = {it.image_id: it for it in items}

    pushed_tasks: List[Dict[str, Any]] = []
    for bucket in split_plan.get("buckets", []):
        task_payload: Dict[str, Any] = {
            "name": bucket["name"],
            "project_id": project_id,
            "overlap": 0,
        }
        if segment_size_per_task > 0:
            task_payload["segment_size"] = int(segment_size_per_task)

        task = _req_json("POST", f"{cvat_base}/api/tasks", headers, json=task_payload)
        task_id = int(task["id"])

        ordered_items = [by_id[img_id] for img_id in bucket["image_ids"]]
        files = [
            ("client_files[" + str(idx) + "]", (it.file_name, image_bytes_by_id[it.image_id], "image/jpeg"))
            for idx, it in enumerate(ordered_items)
        ]
        data_resp = requests.post(
            f"{cvat_base}/api/tasks/{task_id}/data",
            headers=headers,
            data={"image_quality": 95, "sorting_method": "predefined"},
            files=files,
            timeout=120,
        )
        if not data_resp.ok:
            raise RuntimeError(f"Upload data to CVAT task {task_id} failed HTTP {data_resp.status_code}: {data_resp.text[:300]}")

        job_ids = _wait_task_ready(cvat_base, headers, task_id)

        # Map task-level frame index per filename using job meta
        created_jobs: List[Dict[str, Any]] = []
        item_by_fname = {it.file_name: it for it in ordered_items}
        total_shapes_pushed = 0
        total_tags_pushed = 0

        for jid in job_ids:
            meta = _req_json("GET", f"{cvat_base}/api/jobs/{jid}/data/meta", headers)
            job_meta = _req_json("GET", f"{cvat_base}/api/jobs/{jid}", headers)
            start_frame = int(job_meta.get("start_frame", 0))
            frames = meta.get("frames", [])

            shapes_payload: List[Dict[str, Any]] = []
            tags_payload: List[Dict[str, Any]] = []

            for local_idx, fmeta in enumerate(frames):
                frame_num = start_frame + local_idx
                fname = str(fmeta.get("name") or "")
                it = item_by_fname.get(fname) or (ordered_items[frame_num] if frame_num < len(ordered_items) else None)
                if it is None:
                    continue

                for box in _filtered_boxes_for_item(it, hybrid_filter=bool(bucket.get("hybrid_filter", True))):
                    lbl_id = label_ids.get(box["class_canonical"])
                    if lbl_id:
                        shapes_payload.append(
                            {
                                "type": "rectangle",
                                "frame": frame_num,
                                "label_id": lbl_id,
                                "points": [float(v) for v in box["xyxy"]],
                                "occluded": False,
                                "attributes": [],
                            }
                        )

                if attach_tags:
                    for tag_name in it.tags:
                        tlbl_id = label_ids.get(tag_name)
                        if tlbl_id:
                            tags_payload.append({"frame": frame_num, "label_id": tlbl_id, "attributes": []})

            if shapes_payload or tags_payload:
                _req_json(
                    "PATCH",
                    f"{cvat_base}/api/jobs/{jid}/annotations",
                    headers,
                    params={"action": "create"},
                    json={"shapes": shapes_payload, "tracks": [], "tags": tags_payload},
                )
            total_shapes_pushed += len(shapes_payload)
            total_tags_pushed += len(tags_payload)
            created_jobs.append(
                {
                    "job_id": jid,
                    "frames": len(frames),
                    "shapes": len(shapes_payload),
                    "tags": len(tags_payload),
                    "job_url": f"{cvat_base}/tasks/{task_id}/jobs/{jid}",
                }
            )

        pushed_tasks.append(
            {
                "name": bucket["name"],
                "bucket_type": bucket["bucket_type"],
                "task_id": task_id,
                "task_url": f"{cvat_base}/tasks/{task_id}",
                "n_images": len(ordered_items),
                "shapes_pushed": total_shapes_pushed,
                "tags_pushed": total_tags_pushed,
                "jobs": created_jobs,
            }
        )

    return {
        "cvat_url": cvat_base,
        "project": {"id": project_id, "name": project_name, "url": f"{cvat_base}/projects/{project_id}"},
        "tasks": pushed_tasks,
    }


def fetch_and_audit_cvat_target(
    *,
    cvat_url: str,
    token: str,
    task_id: Optional[int] = None,
    job_id: Optional[int] = None,
    scope_id: str = "bdd10",
    baseline: str = "r2",
    qa_budget_pct: float = 20.0,
    default_metadata: Optional[Dict[str, Any]] = None,
    detector_fn_bytes: Optional[Callable[[str, bytes, int, int], Dict[str, Any]]] = None,
    cross_check_detector: bool = False,
) -> Dict[str, Any]:
    """Fetch an existing CVAT Task or Job without mutating boxes and run batch M31 audit."""
    if task_id is None and job_id is None:
        raise ValueError("Provide either task_id or job_id.")

    cvat_base = cvat_url.rstrip("/")
    headers = _cvat_headers(token)

    if job_id is not None and task_id is None:
        jinfo = _req_json("GET", f"{cvat_base}/api/jobs/{int(job_id)}", headers)
        task_id = int(jinfo["task_id"])
        jobs = [jinfo]
    else:
        jobs_resp = _req_json("GET", f"{cvat_base}/api/jobs", headers, params={"task_id": int(task_id), "page_size": 100})
        jobs = sorted(jobs_resp.get("results", []), key=lambda j: int(j["id"]))

    task_info = _req_json("GET", f"{cvat_base}/api/tasks/{int(task_id)}", headers)
    labels_resp = _req_json("GET", f"{cvat_base}/api/labels", headers, params={"task_id": int(task_id), "page_size": 200})
    id_to_label = {int(l["id"]): str(l["name"]) for l in labels_resp.get("results", [])}

    audit_inputs: List[Dict[str, Any]] = []
    frame_lookup: Dict[str, Dict[str, Any]] = {}
    missing_conf_frames = 0

    for jinfo in jobs:
        jid = int(jinfo["id"])
        start_frame = int(jinfo.get("start_frame", 0))
        meta = _req_json("GET", f"{cvat_base}/api/jobs/{jid}/data/meta", headers)
        anns = _req_json("GET", f"{cvat_base}/api/jobs/{jid}/annotations", headers)

        shapes_by_frame: Dict[int, List[Dict[str, Any]]] = {}
        for sh in anns.get("shapes", []):
            if sh.get("type") != "rectangle":
                continue
            fidx = int(sh.get("frame", 0))
            pts = sh.get("points") or []
            if len(pts) != 4:
                continue
            conf_val = None
            for attr in sh.get("attributes", []):
                if str(attr.get("name", "")).lower() in ("confidence", "conf", "score"):
                    try:
                        conf_val = float(attr.get("value"))
                    except (TypeError, ValueError):
                        conf_val = None
            shapes_by_frame.setdefault(fidx, []).append(
                {
                    "label": id_to_label.get(int(sh.get("label_id", -1)), "unknown"),
                    "xyxy": [float(v) for v in pts],
                    "confidence": conf_val,
                }
            )

        for local_idx, fmeta in enumerate(meta.get("frames", [])):
            frame_num = start_frame + local_idx
            fname = str(fmeta.get("name") or f"frame_{frame_num}.jpg")
            w = int(fmeta.get("width") or 1280)
            h = int(fmeta.get("height") or 720)
            image_id = f"job{jid}_f{frame_num}_{Path(fname).stem}"
            raw_boxes = shapes_by_frame.get(frame_num, [])

            pred, had_missing_conf, _ = build_prediction_record(
                image_id=image_id,
                image_hash="0" * 64,
                width=w,
                height=h,
                raw_boxes=raw_boxes,
                scope_id=scope_id,
                model_requested="cvat_existing_annotations",
                model_resolved=f"cvat_task_{task_id}",
                weights_sha256="0" * 64,
            )
            if had_missing_conf:
                missing_conf_frames += 1

            if cross_check_detector and detector_fn_bytes is not None:
                img_resp = requests.get(
                    f"{cvat_base}/api/jobs/{jid}/data",
                    headers=headers,
                    params={"type": "frame", "number": frame_num, "quality": "compressed"},
                    timeout=30,
                )
                if img_resp.ok and img_resp.content:
                    det_pred = detector_fn_bytes(image_id, img_resp.content, w, h)
                    if not pred["boxes"]:
                        pred = det_pred
                    else:
                        from m31_core.zip_ingest import _attach_detector_crosscheck_conf

                        _attach_detector_crosscheck_conf(pred, det_pred)

            frame_lookup[image_id] = {
                "job_id": jid,
                "frame": frame_num,
                "file_name": fname,
                "job_url": f"{cvat_base}/tasks/{task_id}/jobs/{jid}",
            }
            audit_inputs.append(
                {
                    "image_id": image_id,
                    "file_name": fname,
                    "rel_path": fname,
                    "prediction": pred,
                    "metadata": default_metadata,
                }
            )

    extra_warn = []
    if missing_conf_frames and not cross_check_detector:
        extra_warn.append(
            f"{missing_conf_frames} CVAT frame(s) have existing rectangles without confidence attribute (used neutral {DEFAULT_MISSING_CONFIDENCE}; enable detector cross-check for real probabilities)."
        )

    bundle = run_batch_m31_audit(
        audit_inputs,
        baseline=baseline,
        qa_budget_pct=qa_budget_pct,
        extra_warnings=extra_warn,
    )
    return {
        "cvat_url": cvat_base,
        "task_id": int(task_id),
        "task_name": task_info.get("name"),
        "task_url": f"{cvat_base}/tasks/{task_id}",
        "jobs_audited": [int(j["id"]) for j in jobs],
        "frame_lookup": frame_lookup,
        **bundle,
    }


def apply_cvat_tags(
    *,
    cvat_url: str,
    token: str,
    task_id: int,
    items_with_location: Sequence[Tuple[int, int, List[str]]],
) -> Dict[str, Any]:
    """Attach M31 workflow frame tags onto an existing CVAT task without altering any boxes."""
    cvat_base = cvat_url.rstrip("/")
    headers = _cvat_headers(token)
    task_info = _req_json("GET", f"{cvat_base}/api/tasks/{int(task_id)}", headers)
    project_id = task_info.get("project_id")
    labels_resp = _req_json("GET", f"{cvat_base}/api/labels", headers, params={"task_id": int(task_id), "page_size": 200})
    results = labels_resp.get("results", [])
    existing = {row["name"]: int(row["id"]) for row in results}
    missing = [lbl for lbl in M31_TAG_LABELS if lbl["name"] not in existing]
    if missing:
        patch_labels = [{"id": int(r["id"]), "name": r["name"]} for r in results] + missing
        if project_id:
            _req_json("PATCH", f"{cvat_base}/api/projects/{int(project_id)}", headers, json={"labels": patch_labels})
        else:
            _req_json("PATCH", f"{cvat_base}/api/tasks/{int(task_id)}", headers, json={"labels": patch_labels})
        labels_resp = _req_json("GET", f"{cvat_base}/api/labels", headers, params={"task_id": int(task_id), "page_size": 200})
        existing = {row["name"]: int(row["id"]) for row in labels_resp.get("results", [])}

    by_job: Dict[int, List[Dict[str, Any]]] = {}
    for jid, frame_num, tags in items_with_location:
        for t in tags:
            lid = existing.get(t)
            if lid:
                by_job.setdefault(int(jid), []).append({"frame": int(frame_num), "label_id": lid, "attributes": []})

    created_total = 0
    for jid, tags_payload in by_job.items():
        if not tags_payload:
            continue
        _req_json(
            "PATCH",
            f"{cvat_base}/api/jobs/{jid}/annotations",
            headers,
            params={"action": "create"},
            json={"shapes": [], "tracks": [], "tags": tags_payload},
        )
        created_total += len(tags_payload)
    return {"task_id": int(task_id), "tags_created": created_total, "jobs_updated": sorted(by_job.keys())}
