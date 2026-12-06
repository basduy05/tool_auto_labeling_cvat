"""Batch M31 pre-label audit analytics, Targeted QA Queue, ROI & Executive Reports."""

from __future__ import annotations

import csv
import html
import io
import json
import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence

import cv2

from m31_core.estimator import estimate_and_route, load_r2_release_bundle
from m31_core.features import extract_image_quality_proxies

SAFETY_CRITICAL_CLASSES = {"pedestrian", "rider", "motorcycle", "bicycle", "traffic sign", "traffic light"}


@dataclass
class BatchAuditItem:
    """Audited image prediction paired with M31 output and computed QA risk."""

    image_id: str
    file_name: str
    rel_path: str
    width: int
    height: int
    prediction: Dict[str, Any]
    audit: Dict[str, Any]
    risk_score: float
    risk_reasons: List[str]
    tags: List[str]
    metadata: Optional[Dict[str, Any]] = None


def _derive_frame_tags(pred: Dict[str, Any], audit: Dict[str, Any]) -> List[str]:
    route = audit.get("route", "Manual")
    tags = []
    if route == "Full-assisted":
        tags.append("m31:full")
    elif route == "Hybrid-assisted":
        tags.append("m31:hybrid")
    else:
        tags.append("m31:manual")

    if not pred.get("boxes"):
        tags.append("m31:zero-box")
    if audit.get("qc_flag"):
        tags.append("m31:qc-required")
    if any(not b.get("in_supported_scope", True) for b in pred.get("boxes", [])):
        tags.append("m31:unsupported-class")
    return tags


def _compute_qa_risk(pred: Dict[str, Any], audit: Dict[str, Any]) -> tuple[float, List[str]]:
    """Compute a monotone QA review priority score using strictly No-GT signals."""
    boxes = pred.get("boxes", [])
    decs = audit.get("box_decisions", [])
    route = audit.get("route", "Manual")
    interval = audit.get("interval")
    b_hat = float(audit.get("expected_edit_burden") or 0.0)
    b_upper = float(interval[1]) if isinstance(interval, list) and len(interval) == 2 else b_hat

    score = 0.0
    reasons: List[str] = []

    if not boxes:
        score += 25.0
        reasons.append("zero_box")
    elif route == "Manual":
        score += 18.0
        reasons.append("manual_route")
    elif route == "Hybrid-assisted":
        score += 5.0

    score += b_upper * 1.5
    if b_upper > 0:
        reasons.append(f"b_upper={b_upper:.1f}")

    review_boxes = sum(1 for d in decs if d.get("action") == "review")
    drop_boxes = sum(1 for d in decs if d.get("action") == "drop_candidate")
    score += review_boxes * 1.2 + drop_boxes * 0.5
    if review_boxes >= 3:
        reasons.append(f"uncertain_boxes={review_boxes}")

    low_safety = sum(
        1
        for b in boxes
        if b.get("class_canonical") in SAFETY_CRITICAL_CLASSES and float(b.get("confidence", 1.0)) < 0.65
    )
    if low_safety:
        score += low_safety * 4.0
        reasons.append(f"safety_low_conf={low_safety}")

    unsupported = sum(1 for b in boxes if not b.get("in_supported_scope", True))
    if unsupported:
        score += unsupported * 5.0
        reasons.append(f"unsupported_scope={unsupported}")

    audit_reasons = audit.get("reasons", [])
    if "missing_metadata" in audit_reasons:
        reasons.append("missing_metadata")
    for reason in audit_reasons:
        if reason.startswith("missing_or_unknown_metadata:"):
            reasons.append("invalid_metadata=" + reason.split(":", 1)[1])
    if any(reason.startswith("prelabel_confidence_missing") for reason in audit_reasons):
        reasons.append("missing_confidence")
    if any(str(r).startswith("metadata_timeofday:night") or str(r).startswith("metadata_weather:") for r in audit_reasons):
        score += 4.0
        reasons.append("adverse_env")

    return round(score, 3), reasons


def run_batch_m31_audit(
    image_items: Sequence[Dict[str, Any]],
    *,
    baseline: str = "r2",
    qa_budget_pct: float = 20.0,
    sec_per_manual_box: float = 4.5,
    sec_per_edit_unit: float = 3.2,
    extra_warnings: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Audit a batch of normalized predictions through M31 Core and compute Enterprise KPIs."""
    bundle = load_r2_release_bundle() if str(baseline).lower() in ("r2", "ml") else None

    audited: List[BatchAuditItem] = []
    route_counts = {"Full-assisted": 0, "Hybrid-assisted": 0, "Manual": 0}
    class_counts: Dict[str, int] = {}
    decision_counts = {"keep": 0, "review": 0, "drop_candidate": 0}
    cat_acc: Dict[str, Dict[str, Any]] = {}

    total_boxes = 0
    zero_box_images = 0
    unsupported_boxes = 0
    total_b_hat = 0.0
    total_b_low = 0.0
    total_b_high = 0.0
    estimated_n_gt = 0.0
    calibrated_count = 0

    for item in image_items:
        pred = item["prediction"]
        img_bgr = None
        if item.get("abs_path"):
            img_bgr = cv2.imread(str(item["abs_path"]))
        px_stats = extract_image_quality_proxies(img_bgr) if bundle is not None else None
        input_reasons = list(item.get("input_reasons") or [])

        audit = estimate_and_route(
            pred,
            image_metadata=item.get("metadata"),
            baseline=baseline,
            image_stats=px_stats,
            release_bundle=bundle,
            input_reasons=input_reasons or None,
        )

        route = audit.get("route", "Manual")
        route_counts[route] = route_counts.get(route, 0) + 1

        boxes = pred.get("boxes", [])
        box_decisions = audit.get("box_decisions", []) or []
        dec_by_id = {
            str(d.get("box_id")): d
            for d in box_decisions
            if d.get("box_id") is not None
        }
        img_w = max(1.0, float(pred.get("image_width") or 1.0))
        img_h = max(1.0, float(pred.get("image_height") or 1.0))
        img_area = img_w * img_h
        seen_cats_in_img: set = set()

        total_boxes += len(boxes)
        if not boxes:
            zero_box_images += 1
        for idx_b, b in enumerate(boxes):
            cls_name = str(b.get("class_canonical") or b.get("class_original") or "unknown")
            class_counts[cls_name] = class_counts.get(cls_name, 0) + 1
            in_scope = bool(b.get("in_supported_scope", True))
            if not in_scope:
                unsupported_boxes += 1

            st = cat_acc.get(cls_name)
            if st is None:
                st = {
                    "category": cls_name,
                    "in_supported_scope": in_scope,
                    "is_safety_critical": cls_name.lower() in SAFETY_CRITICAL_CLASSES,
                    "n_boxes": 0,
                    "n_images_present": 0,
                    "keep": 0,
                    "review": 0,
                    "drop_candidate": 0,
                    "p_tp_sum": 0.0,
                    "p_tp_count": 0,
                    "conf_sum": 0.0,
                    "conf_count": 0,
                    "small_box_count": 0,
                    "low_conf_count": 0,
                    "route_manual_boxes": 0,
                    "severe_geom_count": 0,
                    "drop_action_count": 0,
                }
                cat_acc[cls_name] = st
            elif not in_scope:
                st["in_supported_scope"] = False

            st["n_boxes"] += 1
            if cls_name not in seen_cats_in_img:
                seen_cats_in_img.add(cls_name)
                st["n_images_present"] += 1
            if route == "Manual":
                st["route_manual_boxes"] += 1

            dec = dec_by_id.get(str(b.get("box_id"))) if b.get("box_id") is not None else None
            if dec is None and idx_b < len(box_decisions):
                dec = box_decisions[idx_b]
            act = str((dec or {}).get("action", "review"))
            if act in ("keep", "review", "drop_candidate"):
                st[act] += 1
            else:
                st["review"] += 1

            p_tp = (dec or {}).get("p_tp")
            if p_tp is None:
                p_tp = (dec or {}).get("p_tp_or_score")
            if p_tp is not None:
                try:
                    st["p_tp_sum"] += float(p_tp)
                    st["p_tp_count"] += 1
                except (TypeError, ValueError):
                    pass
            if act == "drop_candidate":
                st["drop_action_count"] += 1

            conf = b.get("confidence")
            if conf is not None:
                try:
                    c_val = float(conf)
                    st["conf_sum"] += c_val
                    st["conf_count"] += 1
                    if c_val < 0.35:
                        st["low_conf_count"] += 1
                except (TypeError, ValueError):
                    pass

            xyxy = b.get("xyxy") or b.get("bbox")
            if isinstance(xyxy, (list, tuple)) and len(xyxy) == 4:
                try:
                    bw = max(0.0, float(xyxy[2]) - float(xyxy[0]))
                    bh = max(0.0, float(xyxy[3]) - float(xyxy[1]))
                    if (bw * bh) / img_area < 0.002:
                        st["small_box_count"] += 1
                    aspect = bw / max(1e-6, bh)
                    if bw < 12.0 or bh < 12.0 or (bw * bh) / img_area < 0.0002 or aspect > 8.0 or aspect < 0.125:
                        st["severe_geom_count"] += 1
                except (TypeError, ValueError):
                    pass

        for d in box_decisions:
            act = str(d.get("action", "review"))
            decision_counts[act] = decision_counts.get(act, 0) + 1

        b_hat = float(audit.get("expected_edit_burden") or 0.0)
        total_b_hat += b_hat
        if audit.get("interval_status") == "calibrated" and isinstance(audit.get("interval"), list):
            calibrated_count += 1
            total_b_low += float(audit["interval"][0])
            total_b_high += float(audit["interval"][1])
        else:
            total_b_low += b_hat
            total_b_high += b_hat

        n_hat = float(audit.get("estimated_n_gt_supported") or len(boxes))
        estimated_n_gt += n_hat

        risk_score, risk_reasons = _compute_qa_risk(pred, audit)
        tags = _derive_frame_tags(pred, audit)
        audited.append(
            BatchAuditItem(
                image_id=str(pred["image_id"]),
                file_name=str(item.get("file_name") or pred["image_id"]),
                rel_path=str(item.get("rel_path") or item.get("file_name") or pred["image_id"]),
                width=int(pred["image_width"]),
                height=int(pred["image_height"]),
                prediction=pred,
                audit=audit,
                risk_score=risk_score,
                risk_reasons=risk_reasons,
                tags=tags,
                metadata=item.get("metadata"),
            )
        )

    n_images = len(audited)
    manual_ratio = route_counts["Manual"] / n_images if n_images else 0.0
    zero_ratio = zero_box_images / n_images if n_images else 0.0

    warnings = list(extra_warnings or [])
    if manual_ratio > 0.65:
        gate_verdict = "HOLD_LOW_QUALITY"
        warnings.append(
            f"Quality Gate HOLD: {route_counts['Manual']}/{n_images} images ({manual_ratio*100:.1f}%) routed to Manual. Verify environment metadata or pre-label domain shift before pushing to annotators."
        )
    elif manual_ratio > 0.35 or zero_ratio > 0.25 or unsupported_boxes > 0:
        gate_verdict = "REVIEW_WARNING"
        if zero_ratio > 0.25:
            warnings.append(f"High zero-box rate ({zero_box_images}/{n_images}): inspect for silent FN before releasing.")
    else:
        gate_verdict = "PASS_TO_CVAT"

    qa_k = max(1, math.ceil(n_images * max(1.0, min(100.0, float(qa_budget_pct))) / 100.0)) if n_images else 0
    ranked_qa = sorted(audited, key=lambda x: (-x.risk_score, x.image_id))
    qa_queue = [
        {
            "rank": idx + 1,
            "image_id": it.image_id,
            "file_name": it.file_name,
            "rel_path": it.rel_path,
            "route": it.audit.get("route"),
            "quality_score": it.audit.get("quality_score"),
            "expected_edit_burden": it.audit.get("expected_edit_burden"),
            "interval": it.audit.get("interval"),
            "n_boxes": len(it.prediction.get("boxes", [])),
            "risk_score": it.risk_score,
            "risk_reasons": it.risk_reasons,
            "tags": it.tags,
        }
        for idx, it in enumerate(ranked_qa[:qa_k])
    ]

    est_manual_hours = round((max(estimated_n_gt, float(total_boxes)) * sec_per_manual_box) / 3600.0, 2)
    est_assisted_hours = round((total_b_hat * sec_per_edit_unit + n_images * 1.2) / 3600.0, 2)
    est_saved_pct = round(
        max(-100.0, min(95.0, ((est_manual_hours - est_assisted_hours) / est_manual_hours) * 100.0)), 1
    ) if est_manual_hours > 0 else 0.0

    per_category_metrics: List[Dict[str, Any]] = []
    for cls_name, st in cat_acc.items():
        n_b = st["n_boxes"]
        keep_pct = round(100.0 * st["keep"] / n_b, 1) if n_b else 0.0
        rev_pct = round(100.0 * st["review"] / n_b, 1) if n_b else 0.0
        drop_pct = round(100.0 * st["drop_candidate"] / n_b, 1) if n_b else 0.0
        mean_p_tp = round(st["p_tp_sum"] / st["p_tp_count"], 4) if st["p_tp_count"] else None
        mean_conf = round(st["conf_sum"] / st["conf_count"], 3) if st["conf_count"] else None
        small_ratio = (st["small_box_count"] / n_b) if n_b else 0.0
        actual_err_ratio = (min(n_b, st["severe_geom_count"] + st["drop_action_count"]) / n_b) if n_b else 0.0
        base_quality = (
            100.0 * mean_p_tp
            if mean_p_tp is not None
            else (100.0 * mean_conf if mean_conf is not None else (keep_pct + 0.72 * rev_pct))
        )
        deduction = (
            (28.0 if not st["in_supported_scope"] else 0.0)
            + 45.0 * actual_err_ratio
            + 12.0 * small_ratio
        )
        cat_quality = round(max(5.0, min(99.5, base_quality - deduction)), 1)
        risk_notes: List[str] = []
        if not st["in_supported_scope"]:
            risk_notes.append("out_of_scope")
        if drop_pct >= 25.0:
            risk_notes.append("high_drop_rate")
        elif drop_pct >= 10.0:
            risk_notes.append("elevated_drop_rate")
        if st["severe_geom_count"] > 0:
            risk_notes.append("geometry_defects")
        if st["is_safety_critical"] and (st["low_conf_count"] > 0 or drop_pct >= 10.0):
            risk_notes.append("safety_critical_risk")
        if n_b >= 3 and small_ratio >= 0.40:
            risk_notes.append("high_small_box_ratio")

        if (
            (not st["in_supported_scope"])
            or drop_pct >= 25.0
            or cat_quality < 55.0
            or (
                st["is_safety_critical"]
                and (drop_pct >= 10.0 or st["low_conf_count"] > 0)
            )
        ):
            risk_level = "HIGH_RISK"
        elif (
            cat_quality < 78.0
            or drop_pct >= 10.0
            or st["severe_geom_count"] > 0
            or (n_b >= 3 and small_ratio >= 0.40)
        ):
            risk_level = "WARNING"
        else:
            risk_level = "OK"

        per_category_metrics.append(
            {
                "category": cls_name,
                "in_supported_scope": st["in_supported_scope"],
                "is_safety_critical": st["is_safety_critical"],
                "n_boxes": n_b,
                "box_share_pct": round(100.0 * n_b / total_boxes, 1) if total_boxes else 0.0,
                "n_images_present": st["n_images_present"],
                "image_presence_pct": round(100.0 * st["n_images_present"] / n_images, 1) if n_images else 0.0,
                "keep": st["keep"],
                "review": st["review"],
                "drop_candidate": st["drop_candidate"],
                "keep_rate_pct": keep_pct,
                "review_rate_pct": rev_pct,
                "drop_rate_pct": drop_pct,
                "mean_p_tp": mean_p_tp,
                "category_quality_score": cat_quality,
                "mean_confidence": mean_conf,
                "small_box_count": st["small_box_count"],
                "low_conf_count": st["low_conf_count"],
                "route_manual_boxes": st["route_manual_boxes"],
                "risk_level": risk_level,
                "risk_notes": risk_notes,
            }
        )

    risk_order = {"HIGH_RISK": 0, "WARNING": 1, "OK": 2}
    per_category_metrics.sort(key=lambda r: (risk_order.get(r["risk_level"], 3), -r["n_boxes"], r["category"]))
    high_risk_cats = [r["category"] for r in per_category_metrics if r["risk_level"] == "HIGH_RISK"]
    warning_cats = [r["category"] for r in per_category_metrics if r["risk_level"] == "WARNING"]
    if high_risk_cats:
        warnings.append(
            f"Per-category HIGH_RISK detected ({len(high_risk_cats)}): {', '.join(high_risk_cats[:5])}. Prioritize QA on these classes."
        )

    summary = {
        "n_images": n_images,
        "total_boxes": total_boxes,
        "zero_box_images": zero_box_images,
        "unsupported_boxes": unsupported_boxes,
        "route_counts": route_counts,
        "decision_counts": decision_counts,
        "class_counts": dict(sorted(class_counts.items(), key=lambda kv: -kv[1])),
        "per_category_metrics": per_category_metrics,
        "per_category_summary": {
            "n_categories": len(per_category_metrics),
            "high_risk_categories": high_risk_cats,
            "warning_categories": warning_cats,
            "ok_categories": [r["category"] for r in per_category_metrics if r["risk_level"] == "OK"],
        },
        "total_expected_edit_burden": round(total_b_hat, 2),
        "aggregate_conformal_sum_bounds": [round(total_b_low, 2), round(total_b_high, 2)],
        "aggregate_bounds_note": "Sum of per-image marginal C90 bounds for capacity planning; not a joint batch coverage guarantee.",
        "calibrated_images": calibrated_count,
        "quality_gate": gate_verdict,
        "roi_estimate_illustrative": {
            "assumption_sec_per_manual_box": sec_per_manual_box,
            "assumption_sec_per_edit_unit": sec_per_edit_unit,
            "estimated_manual_hours": est_manual_hours,
            "estimated_assisted_hours": est_assisted_hours,
            "estimated_saved_pct": est_saved_pct,
        },
        "qa_budget_pct": float(qa_budget_pct),
        "qa_queue_size": len(qa_queue),
        "warnings": warnings,
    }
    return {
        "summary": summary,
        "qa_queue": qa_queue,
        "items": audited,
    }


def render_qa_queue_csv(qa_queue: Sequence[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["rank", "image_id", "file_name", "route", "quality_score", "expected_edit_burden", "interval", "n_boxes", "risk_score", "risk_reasons", "tags"]
    )
    for row in qa_queue:
        writer.writerow(
            [
                row.get("rank"),
                row.get("image_id"),
                row.get("file_name"),
                row.get("route"),
                row.get("quality_score"),
                row.get("expected_edit_burden"),
                json.dumps(row.get("interval")),
                row.get("n_boxes"),
                row.get("risk_score"),
                "; ".join(row.get("risk_reasons") or []),
                "; ".join(row.get("tags") or []),
            ]
        )
    return buf.getvalue()


def render_executive_html_report(title: str, audit_bundle: Dict[str, Any]) -> str:
    summary = audit_bundle["summary"]
    routes = summary["route_counts"]
    decs = summary["decision_counts"]
    roi = summary["roi_estimate_illustrative"]
    qa_rows_html = "\n".join(
        f"<tr><td>{r['rank']}</td><td>{html.escape(str(r['file_name']))}</td><td><b>{html.escape(str(r['route']))}</b></td>"
        f"<td>{r['quality_score'] if r['quality_score'] is not None else 'N/A'}</td>"
        f"<td>{r['expected_edit_burden'] if r['expected_edit_burden'] is not None else 'N/A'}</td>"
        f"<td>{r['risk_score']}</td><td>{html.escape(', '.join(r['risk_reasons']))}</td></tr>"
        for r in audit_bundle["qa_queue"]
    )
    warn_html = "".join(f"<li>{html.escape(w)}</li>" for w in summary.get("warnings", []))
    per_cat = summary.get("per_category_metrics") or []
    risk_badge_style = {
        "HIGH_RISK": "background:#fee2e2;color:#991b1b;border:1px solid #ef4444;",
        "WARNING": "background:#fef3c7;color:#92400e;border:1px solid #f59e0b;",
        "OK": "background:#dcfce7;color:#166534;border:1px solid #22c55e;",
    }
    if per_cat:
        cls_row_parts: List[str] = []
        for c in per_cat:
            safety_badge = (
                ' <span style="font-size:10px;padding:1px 4px;border-radius:3px;background:#e0e7ff;color:#3730a3;">SAFETY</span>'
                if c.get("is_safety_critical")
                else ""
            )
            oos_badge = (
                ' <span style="font-size:10px;padding:1px 4px;border-radius:3px;background:#fee2e2;color:#991b1b;">OOS</span>'
                if not c.get("in_supported_scope", True)
                else ""
            )
            ptp_html = (
                f' <small>(p_tp={c["mean_p_tp"]:.2f})</small>'
                if c.get("mean_p_tp") is not None
                else ""
            )
            conf_html = (
                f'{c["mean_confidence"]:.2f}'
                if c.get("mean_confidence") is not None
                else "N/A"
            )
            r_style = risk_badge_style.get(c["risk_level"], "")
            cls_row_parts.append(
                f"<tr>"
                f"<td><b>{html.escape(str(c['category']))}</b>{safety_badge}{oos_badge}</td>"
                f"<td>{c['n_boxes']} <small>({c['box_share_pct']}%)</small></td>"
                f"<td>{c['n_images_present']} <small>({c['image_presence_pct']}%)</small></td>"
                f"<td><span style=\"color:#15803d;font-weight:700\">{c['keep']}</span> / "
                f"<span style=\"color:#b45309;font-weight:700\">{c['review']}</span> / "
                f"<span style=\"color:#b91c1c;font-weight:700\">{c['drop_candidate']}</span></td>"
                f"<td><b>{c['category_quality_score']}</b>{ptp_html}</td>"
                f"<td>{conf_html}</td>"
                f"<td>{c['small_box_count']} / {c['low_conf_count']}</td>"
                f"<td><span style=\"padding:2px 6px;border-radius:4px;font-size:11px;font-weight:800;{r_style}\">{html.escape(str(c['risk_level']))}</span></td>"
                f"</tr>"
            )
        cls_rows = "".join(cls_row_parts)
        cls_table_html = (
            "<table><thead><tr>"
            "<th>Category</th><th>Boxes (%)</th><th>Ảnh có nhãn</th>"
            "<th>Keep / Review / Drop</th><th>Quality Score</th><th>Mean Conf</th>"
            "<th>Small / Low-Conf</th><th>Risk</th>"
            f"</tr></thead><tbody>{cls_rows}</tbody></table>"
        )
    else:
        cls_rows = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in summary.get("class_counts", {}).items()
        )
        cls_table_html = f"<table><thead><tr><th>Class</th><th>Boxes</th></tr></thead><tbody>{cls_rows}</tbody></table>"
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;max-width:1080px;margin:24px auto;padding:0 16px;color:#0f172a;background:#f8fafc}}
.card{{background:#fff;border:2px solid #0f172a;border-radius:8px;padding:16px;margin-bottom:16px;box-shadow:3px 3px 0 #0f172a}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
.kpi{{background:#fefce8;border:1.5px solid #0f172a;border-radius:6px;padding:10px}}
.kpi small{{color:#475569;display:block;font-weight:600}}
.kpi strong{{font-size:20px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{border-bottom:1px solid #e2e8f0;padding:7px 8px;text-align:left}}
th{{background:#f1f5f9}}
.gate{{display:inline-block;padding:4px 10px;border-radius:6px;font-weight:800;border:1.5px solid #000;background:#fbbf24}}
</style>
</head>
<body>
<div class="card">
  <h1>M31 Executive Pre-label Audit Report · {html.escape(title)}</h1>
  <p>Quality Gate: <span class="gate">{html.escape(summary['quality_gate'])}</span></p>
  <div class="grid">
    <div class="kpi"><small>Tổng ảnh / Box thô</small><strong>{summary['n_images']} / {summary['total_boxes']}</strong></div>
    <div class="kpi"><small>Route (Full / Hybrid / Manual)</small><strong>{routes.get('Full-assisted',0)} / {routes.get('Hybrid-assisted',0)} / {routes.get('Manual',0)}</strong></div>
    <div class="kpi"><small>Dự báo Edit-Units (B_hat)</small><strong>{summary['total_expected_edit_burden']}</strong></div>
    <div class="kpi"><small>Tiết kiệm ước tính (Minh họa ROI)</small><strong>{roi['estimated_saved_pct']}% ({roi['estimated_manual_hours']}h → {roi['estimated_assisted_hours']}h)</strong></div>
  </div>
  <p style="font-size:12px;color:#475569">Box decisions: Keep={decs.get('keep',0)}, Review(Orange)={decs.get('review',0)}, Drop(Red)={decs.get('drop_candidate',0)} · Zero-box={summary['zero_box_images']} · Unsupported={summary['unsupported_boxes']}</p>
  {"<ul>" + warn_html + "</ul>" if warn_html else ""}
</div>
<div class="card">
  <h2>Targeted QA Priority Queue (Top {summary['qa_budget_pct']}%)</h2>
  <table><thead><tr><th>#</th><th>File</th><th>Route</th><th>Quality</th><th>B_hat</th><th>Risk</th><th>Lý do ưu tiên QA</th></tr></thead>
  <tbody>{qa_rows_html}</tbody></table>
</div>
<div class="card">
  <h2>Đánh giá Chi tiết theo từng Category Nhãn (Per-Category Quality Audit)</h2>
  {cls_table_html}
</div>
</body></html>"""
