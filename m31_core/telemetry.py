"""Convert widget event telemetry (autocvat.m31.telemetry.v1) to m31.pilot_telemetry.v1."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional


CONDITION_MAP = {
    "manual": "Manual",
    "Manual": "Manual",
    "base": "AutoCVAT-base",
    "AutoCVAT-base": "AutoCVAT-base",
    "m31": "AutoCVAT+M31",
    "AutoCVAT+M31": "AutoCVAT+M31",
}


def build_pilot_telemetry_records(
    widget_events: Iterable[Dict[str, Any]],
    *,
    autocvat_version: str = "2.16.0",
    default_detector_id: str = "bdd10_best.pt",
    default_policy_id: str = "policy_r2_v1_tune_locked",
    default_widget_sha256: Optional[str] = None,
    qc_ms_by_session_image: Optional[Dict[str, float]] = None,
    rework_ms_by_session_image: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """Aggregate raw widget events per (session_id, image_id) into m31.pilot_telemetry.v1 records."""
    grouped: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    session_meta: Dict[str, Dict[str, Any]] = {}

    for ev in widget_events:
        sid = ev.get("session_id")
        if not sid:
            continue
        if ev.get("event") in ("session_start", "session_end"):
            meta = session_meta.setdefault(sid, {})
            if ev.get("person"):
                meta["person_id"] = str(ev["person"])
            if ev.get("block_id"):
                meta["block_id"] = str(ev["block_id"])
            if ev.get("condition"):
                meta["condition"] = CONDITION_MAP.get(str(ev["condition"]), "Manual")
            if isinstance(ev.get("versions"), dict):
                meta["versions"] = ev["versions"]
        img = ev.get("image") or (f"frame_{ev['frame']}" if ev.get("frame") is not None else None)
        if img is not None:
            grouped[(sid, str(img))].append(ev)

    qc_map = qc_ms_by_session_image or {}
    rework_map = rework_ms_by_session_image or {}
    records: List[Dict[str, Any]] = []

    for (sid, img_id), evs in sorted(grouped.items()):
        evs_sorted = sorted(evs, key=lambda e: str(e.get("ts", "")))
        smeta = session_meta.get(sid, {})
        first_ts = str(evs_sorted[0].get("ts") or evs_sorted[0].get("started_at") or "")
        last_ts = str(evs_sorted[-1].get("ended_at") or evs_sorted[-1].get("ts") or first_ts)

        person_id = str(evs_sorted[0].get("person") or smeta.get("person_id") or "unknown")
        block_raw = evs_sorted[0].get("block_id") or smeta.get("block_id") or "A"
        block_id = str(block_raw) if str(block_raw) in ("A", "B", "C") else "A"
        cond_raw = str(evs_sorted[0].get("condition") or smeta.get("condition") or "manual")
        condition = CONDITION_MAP.get(cond_raw, "Manual")

        import_ms = 0.0
        export_ms = 0.0
        annotate_ms = 0.0
        pauses: List[Dict[str, str]] = []
        open_pause_ts: Optional[str] = None
        actions: List[Dict[str, Any]] = []

        detector_id = default_detector_id
        policy_id = default_policy_id
        widget_sha = default_widget_sha256

        for ev in evs_sorted:
            name = str(ev.get("event", ""))
            if name == "estimate_loaded" and ev.get("latency_ms") is not None:
                import_ms += max(0.0, float(ev["latency_ms"]))
            elif name == "image_end" and ev.get("active_ms") is not None:
                annotate_ms += max(0.0, float(ev["active_ms"]))
            elif name == "pause":
                open_pause_ts = str(ev.get("ts") or "")
            elif name == "resume" and open_pause_ts is not None:
                pauses.append({
                    "pause_start_ts": open_pause_ts,
                    "pause_end_ts": str(ev.get("ts") or open_pause_ts),
                    "reason": str(ev.get("reason") or "user_pause"),
                })
                open_pause_ts = None
            elif name in ("preview", "apply", "undo", "box_toggle"):
                actions.append({"event": name, "ts": str(ev.get("ts") or ""), "route": ev.get("route")})
            if ev.get("export_ms") is not None:
                export_ms += max(0.0, float(ev["export_ms"]))
            if ev.get("model"):
                detector_id = str(ev["model"])
            if ev.get("policy_id"):
                policy_id = str(ev["policy_id"])
            if ev.get("widget_bundle_sha256"):
                widget_sha = str(ev["widget_bundle_sha256"])

        key = f"{sid}:{img_id}"
        rec = {
            "schema_version": "m31.pilot_telemetry.v1",
            "session_id": sid,
            "person_id": person_id,
            "image_id": img_id,
            "block_id": block_id,
            "condition": condition,
            "start_ts": first_ts,
            "end_ts": last_ts,
            "pauses": pauses,
            "import_ms": round(import_ms, 3),
            "annotate_ms": round(max(0.0, annotate_ms - import_ms), 3) if annotate_ms >= import_ms else round(annotate_ms, 3),
            "export_ms": round(export_ms, 3),
            "qc_ms": round(float(qc_map.get(key, 0.0)), 3),
            "rework_ms": round(float(rework_map.get(key, 0.0)), 3),
            "actions": actions,
            "versions": {
                "autocvat_version": autocvat_version,
                "detector_id": detector_id,
                "policy_id": policy_id,
                "widget_bundle_sha256": widget_sha,
            },
        }
        records.append(rec)
    return records
