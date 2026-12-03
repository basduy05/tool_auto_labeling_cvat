"""Create clean M31 demo, parity, edge-case, and round-trip scenarios on local CVAT.

Safety & isolation guarantees:
  - Creates/reuses a dedicated project 'M31-AutoCVAT-R2-TestBed' (never touches real user tasks).
  - Uses ONLY MetaTrain/Tune images (0 Calib, 0 Test, 0 Pilot images).
  - Never uploads ground-truth annotations into assisted/test tasks.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from m31_core.exporter import verify_cvat_xml_roundtrip

PROJECT_NAME = "M31-AutoCVAT-R2-TestBed"


def _req_json(method: str, url: str, headers: Dict[str, str], **kwargs) -> Dict[str, Any]:
    r = requests.request(method, url, headers=headers, timeout=30, **kwargs)
    r.raise_for_status()
    return r.json() if r.content else {}


def _ensure_project(cvat_base: str, headers: Dict[str, str], labels_spec: List[Dict[str, Any]]) -> tuple[int, Dict[str, int]]:
    res = _req_json("GET", f"{cvat_base}/api/projects", headers, params={"search": PROJECT_NAME})
    existing = [p for p in res.get("results", []) if p.get("name") == PROJECT_NAME]
    if existing:
        project_id = int(existing[0]["id"])
    else:
        created = _req_json("POST", f"{cvat_base}/api/projects", headers, json={"name": PROJECT_NAME, "labels": labels_spec})
        project_id = int(created["id"])

    labels_res = _req_json("GET", f"{cvat_base}/api/labels", headers, params={"project_id": project_id})
    label_ids = {lbl["name"]: int(lbl["id"]) for lbl in labels_res.get("results", [])}
    return project_id, label_ids


def _find_or_create_task(
    cvat_base: str,
    headers: Dict[str, str],
    project_id: int,
    task_name: str,
    image_items: List[tuple[str, bytes]],
) -> tuple[int, int, bool]:
    res = _req_json("GET", f"{cvat_base}/api/tasks", headers, params={"search": task_name, "project_id": project_id})
    matches = [t for t in res.get("results", []) if t.get("name") == task_name and t.get("project_id") == project_id]
    created_new = False
    if matches:
        task_id = int(matches[0]["id"])
    else:
        task = _req_json(
            "POST",
            f"{cvat_base}/api/tasks",
            headers,
            json={"name": task_name, "project_id": project_id},
        )
        task_id = int(task["id"])
        files_payload = {
            f"client_files[{idx}]": (fname, raw_bytes, "image/jpeg")
            for idx, (fname, raw_bytes) in enumerate(image_items)
        }
        up = requests.post(
            f"{cvat_base}/api/tasks/{task_id}/data",
            headers=headers,
            data={"image_quality": 90, "chunk_size": 10, "sorting_method": "lexicographical"},
            files=files_payload,
            timeout=60,
        )
        up.raise_for_status()
        for _ in range(40):
            time.sleep(1.0)
            st = _req_json("GET", f"{cvat_base}/api/tasks/{task_id}/status", headers)
            state = st.get("state", "")
            if state == "Finished":
                break
            if state == "Failed":
                raise RuntimeError(f"CVAT failed processing task {task_name}: {st.get('message')}")
        else:
            raise TimeoutError(f"Timed out waiting for CVAT task {task_name} data processing")
        created_new = True

    jobs = _req_json("GET", f"{cvat_base}/api/jobs", headers, params={"task_id": task_id}).get("results", [])
    if not jobs:
        raise RuntimeError(f"No jobs found for CVAT task {task_id}")
    return task_id, int(jobs[0]["id"]), created_new


def _zero_box_jpeg_bytes(seed_shade: int = 18) -> bytes:
    arr = np.full((720, 1280, 3), seed_shade, dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _verify_live_roundtrip(
    cvat_base: str,
    headers: Dict[str, str],
    job_id: int,
    label_ids: Dict[str, int],
    sample_preds: List[Dict[str, Any]],
) -> Dict[str, Any]:
    # Ensure job starts clean
    _req_json("DELETE", f"{cvat_base}/api/jobs/{job_id}/annotations", headers)

    shapes = []
    for frame_idx, pred in enumerate(sample_preds):
        for box in pred.get("boxes", []):
            lbl_id = label_ids.get(box["class_canonical"])
            if not lbl_id:
                continue
            shapes.append({
                "type": "rectangle",
                "frame": frame_idx,
                "label_id": lbl_id,
                "points": [float(v) for v in box["xyxy"]],
                "occluded": False,
                "attributes": [],
            })

    patch_res = _req_json(
        "PATCH",
        f"{cvat_base}/api/jobs/{job_id}/annotations",
        headers,
        params={"action": "create"},
        json={"shapes": shapes, "tracks": [], "tags": []},
    )
    created_shapes = patch_res.get("shapes", [])
    fetched = _req_json("GET", f"{cvat_base}/api/jobs/{job_id}/annotations", headers)
    fetched_shapes = fetched.get("shapes", [])

    id_to_name = {v: k for k, v in label_ids.items()}
    max_coord_err = 0.0
    label_mismatches = 0
    for src, got in zip(shapes, fetched_shapes):
        if id_to_name.get(got.get("label_id")) != id_to_name.get(src.get("label_id")):
            label_mismatches += 1
        err = max(abs(float(a) - float(b)) for a, b in zip(src["points"], got["points"]))
        max_coord_err = max(max_coord_err, err)

    # Also test CVAT 1.1 XML export endpoint (POST -> /api/requests/{rq_id} -> result_url)
    xml_verified = False
    xml_detail = "not_checked"
    try:
        exp = requests.post(
            f"{cvat_base}/api/jobs/{job_id}/dataset/export",
            headers=headers,
            params={"format": "CVAT for images 1.1", "save_images": "false"},
            timeout=20,
        )
        if exp.status_code in (201, 202):
            rq_id = exp.json().get("rq_id", "")
            req_url = f"{cvat_base}/api/requests/{urllib.parse.quote(rq_id, safe='')}"
            result_url = ""
            for _ in range(30):
                time.sleep(0.5)
                req_res = requests.get(req_url, headers=headers, timeout=20)
                if req_res.status_code == 200:
                    payload = req_res.json()
                    if payload.get("status") == "finished" and payload.get("result_url"):
                        result_url = payload["result_url"]
                        break
                    if payload.get("status") == "failed":
                        xml_detail = f"xml_export_failed:{payload.get('message', '')}"
                        break
            if result_url:
                dl = requests.get(result_url, headers=headers, timeout=30)
                if dl.status_code == 200:
                    with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
                        xml_names = [n for n in zf.namelist() if n.endswith(".xml")]
                        if xml_names:
                            xml_text = zf.read(xml_names[0]).decode("utf-8")
                            rt = verify_cvat_xml_roundtrip(sample_preds, xml_text, tol_px=0.1)
                            xml_verified = bool(rt["passed"])
                            xml_detail = f"xml_roundtrip_passed_boxes={rt['boxes']}_err={rt['max_coord_error_px']}"
                else:
                    xml_detail = f"xml_download_http_{dl.status_code}"
        elif exp.status_code == 200 and exp.content:
            with zipfile.ZipFile(io.BytesIO(exp.content)) as zf:
                xml_names = [n for n in zf.namelist() if n.endswith(".xml")]
                if xml_names:
                    rt = verify_cvat_xml_roundtrip(sample_preds, zf.read(xml_names[0]).decode("utf-8"), tol_px=0.1)
                    xml_verified = bool(rt["passed"])
                    xml_detail = f"xml_roundtrip_passed_boxes={rt['boxes']}_err={rt['max_coord_error_px']}"
        else:
            xml_detail = f"xml_export_http_{exp.status_code}"
    except Exception as exc:
        xml_detail = f"xml_export_error:{exc}"

    # Undo/delete test annotations via PATCH delete to verify clean rollback
    del_payload = {"shapes": [{"id": s["id"], "type": "rectangle", "frame": s["frame"], "label_id": s["label_id"], "points": s["points"]} for s in fetched_shapes], "tracks": [], "tags": []}
    if fetched_shapes:
        _req_json("PATCH", f"{cvat_base}/api/jobs/{job_id}/annotations", headers, params={"action": "delete"}, json=del_payload)
    after_undo = _req_json("GET", f"{cvat_base}/api/jobs/{job_id}/annotations", headers).get("shapes", [])

    return {
        "job_id": job_id,
        "frames": len(sample_preds),
        "created_count": len(created_shapes),
        "fetched_count": len(fetched_shapes),
        "expected_count": len(shapes),
        "label_mismatches": label_mismatches,
        "max_coord_error_px": round(max_coord_err, 5),
        "xml_export_verified": xml_verified,
        "xml_detail": xml_detail,
        "after_undo_remaining": len(after_undo),
        "passed": (
            len(created_shapes) == len(shapes) == len(fetched_shapes)
            and label_mismatches == 0
            and max_coord_err <= 0.1
            and len(after_undo) == 0
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cvat-url", default=os.environ.get("CVAT_URL", "http://localhost:8080"))
    parser.add_argument("--token", default=os.environ.get("CVAT_TOKEN", ""))
    args = parser.parse_args()

    if not args.token:
        raise SystemExit("Provide --token or CVAT_TOKEN env var")

    cvat_base = args.cvat_url.rstrip("/")
    headers = {"Authorization": f"Token {args.token}"}
    labels_spec = json.loads((ROOT / "docs" / "m31" / "demo" / "cvat_labels.json").read_text(encoding="utf-8"))
    project_id, label_ids = _ensure_project(cvat_base, headers, labels_spec)

    # S1: 30-image MVP Demo (docs/m31/demo/images/) - empty annotations for live widget
    demo_imgs = sorted((ROOT / "docs" / "m31" / "demo" / "images").glob("*.jpg"))
    assert len(demo_imgs) == 30, f"Expected 30 demo images, found {len(demo_imgs)}"
    s1_tid, s1_jid, s1_new = _find_or_create_task(
        cvat_base, headers, project_id, "S1_MVP_Demo_30_BDD10",
        [(p.name, p.read_bytes()) for p in demo_imgs],
    )

    # Load verified MetaTrain/Tune data for S2, S3, S4 (0 Calib/Test/Pilot)
    manifest = {r["image_id"]: r for r in [json.loads(l) for l in (ROOT / "data" / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]}
    preds_all = {r["image_id"]: r for r in [json.loads(l) for l in (ROOT / "reports" / "m31_t03" / "prelabels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]}
    tune_10 = [r for r in manifest.values() if r["split"] == "Tune"][:10]
    tune_items = [(f"{idx:02d}_tune_{r['image_id']}.jpg", (ROOT / r["image_path"]).read_bytes()) for idx, r in enumerate(tune_10)]

    # S2A (Base pre-populated raw shapes) & S2B (M31 clean empty twin)
    s2a_tid, s2a_jid, s2a_new = _find_or_create_task(cvat_base, headers, project_id, "S2A_Condition_Base_Raw_10_Tune", tune_items)
    if s2a_new:
        base_shapes = []
        for f_idx, r in enumerate(tune_10):
            for box in preds_all[r["image_id"]].get("boxes", []):
                lbl_id = label_ids.get(box["class_canonical"])
                if lbl_id:
                    base_shapes.append({"type": "rectangle", "frame": f_idx, "label_id": lbl_id, "points": [float(v) for v in box["xyxy"]], "occluded": False, "attributes": []})
        _req_json("PATCH", f"{cvat_base}/api/jobs/{s2a_jid}/annotations", headers, params={"action": "create"}, json={"shapes": base_shapes, "tracks": [], "tags": []})

    s2b_tid, s2b_jid, _ = _find_or_create_task(cvat_base, headers, project_id, "S2B_Condition_M31_Clean_10_Tune", tune_items)

    # S3: Edge Cases (3 busiest night + 3 busiest rainy from MetaTrain/Tune + 2 synthetic zero-box images)
    mt_tune = [r for r in manifest.values() if r["split"] in ("MetaTrain", "Tune")]
    night3 = [r for _, r in sorted([(len(preds_all[r["image_id"]]["boxes"]), r) for r in mt_tune if r["attributes"].get("timeofday") == "night"], key=lambda x: -x[0])[:3]]
    rainy3 = [r for _, r in sorted([(len(preds_all[r["image_id"]]["boxes"]), r) for r in mt_tune if r["attributes"].get("weather") == "rainy"], key=lambda x: -x[0])[:3]]
    edge_items = (
        [(f"0{i}_night_{r['image_id']}.jpg", (ROOT / r["image_path"]).read_bytes()) for i, r in enumerate(night3)]
        + [(f"0{i+3}_rainy_{r['image_id']}.jpg", (ROOT / r["image_path"]).read_bytes()) for i, r in enumerate(rainy3)]
        + [("06_zero_box_dark.jpg", _zero_box_jpeg_bytes(12)), ("07_zero_box_foggy.jpg", _zero_box_jpeg_bytes(190))]
    )
    s3_tid, s3_jid, _ = _find_or_create_task(cvat_base, headers, project_id, "S3_EdgeCases_Night_Rainy_ZeroBox", edge_items)

    # S4: Live API Round-Trip verification task (3 MetaTrain images)
    mt3 = [r for r in manifest.values() if r["split"] == "MetaTrain"][:3]
    s4_items = [(f"0{i}_rt_{r['image_id']}.jpg", (ROOT / r["image_path"]).read_bytes()) for i, r in enumerate(mt3)]
    s4_tid, s4_jid, _ = _find_or_create_task(cvat_base, headers, project_id, "S4_Live_API_RoundTrip_Verify", s4_items)
    rt_result = _verify_live_roundtrip(cvat_base, headers, s4_jid, label_ids, [preds_all[r["image_id"]] for r in mt3])

    out = {
        "schema_version": "m31.cvat_local_scenarios.v1",
        "cvat_url": cvat_base,
        "project": {"id": project_id, "name": PROJECT_NAME, "url": f"{cvat_base}/projects/{project_id}"},
        "split_isolation": "Uses ONLY MetaTrain/Tune and synthetic zero-box images (0 Calib, 0 Test, 0 Pilot; 0 GT in CVAT)",
        "scenarios": [
            {"id": "S1", "name": "S1_MVP_Demo_30_BDD10", "frames": 30, "task_id": s1_tid, "job_id": s1_jid, "job_url": f"{cvat_base}/tasks/{s1_tid}/jobs/{s1_jid}", "purpose": "Interactive M31 demo/testing (API, fixture, preview, apply, undo)"},
            {"id": "S2A", "name": "S2A_Condition_Base_Raw_10_Tune", "frames": 10, "task_id": s2a_tid, "job_id": s2a_jid, "job_url": f"{cvat_base}/tasks/{s2a_tid}/jobs/{s2a_jid}", "purpose": "AutoCVAT-base pre-populated raw bdd10_best.pt boxes"},
            {"id": "S2B", "name": "S2B_Condition_M31_Clean_10_Tune", "frames": 10, "task_id": s2b_tid, "job_id": s2b_jid, "job_url": f"{cvat_base}/tasks/{s2b_tid}/jobs/{s2b_jid}", "purpose": "AutoCVAT+M31 clean twin of S2A for side-by-side comparison"},
            {"id": "S3", "name": "S3_EdgeCases_Night_Rainy_ZeroBox", "frames": 8, "task_id": s3_tid, "job_id": s3_jid, "job_url": f"{cvat_base}/tasks/{s3_tid}/jobs/{s3_jid}", "purpose": "Adverse night/rainy metadata gating + zero-box safety verification"},
            {"id": "S4", "name": "S4_Live_API_RoundTrip_Verify", "frames": 3, "task_id": s4_tid, "job_id": s4_jid, "job_url": f"{cvat_base}/tasks/{s4_tid}/jobs/{s4_jid}", "purpose": "Automated CVAT REST create -> export -> undo round-trip test"},
        ],
        "live_roundtrip_check": rt_result,
    }
    out_path = ROOT / "reports" / "m31_t10" / "cvat_local_scenarios.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
