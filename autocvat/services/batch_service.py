"""services.batch_service: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    def _serialize_batch_preview(batch_id: str, audit_bundle: _autocvat.Dict[str, _autocvat.Any], extra: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Any]] = None) -> _autocvat.Dict[str, _autocvat.Any]:
        items = audit_bundle["items"]
        frame_lookup = (extra or {}).get("frame_lookup", {})
        preview_items = []
        for it in items:
            loc = frame_lookup.get(it.image_id, {})
            preview_items.append(
                {
                    "image_id": it.image_id,
                    "file_name": it.file_name,
                    "route": it.audit.get("route"),
                    "quality_score": it.audit.get("quality_score"),
                    "expected_edit_burden": it.audit.get("expected_edit_burden"),
                    "interval": it.audit.get("interval"),
                    "interval_status": it.audit.get("interval_status"),
                    "n_boxes": len(it.prediction.get("boxes", [])),
                    "qc_flag": it.audit.get("qc_flag"),
                    "risk_score": it.risk_score,
                    "risk_reasons": it.risk_reasons,
                    "tags": it.tags,
                    **({"job_id": loc["job_id"], "frame": loc["frame"], "job_url": loc["job_url"]} if loc else {}),
                }
            )
        out = {
            "status": "success",
            "batch_id": batch_id,
            "summary": audit_bundle["summary"],
            "qa_queue": audit_bundle["qa_queue"],
            "items": preview_items,
        }
        if extra:
            for k, v in extra.items():
                if k != "frame_lookup":
                    out[k] = v
        return out

    def _get_hub_batch_or_404(batch_id: str) -> _autocvat.Dict[str, _autocvat.Any]:
        if not _autocvat.re.fullmatch(r"[A-Za-z0-9_-]{4,64}", str(batch_id or "")):
            raise _autocvat.HTTPException(status_code=400, detail="Invalid batch_id.")
        entry = _autocvat._M31_HUB_BATCHES.get(batch_id)
        if entry is None:
            raise _autocvat.HTTPException(status_code=404, detail=f"Batch '{batch_id}' not found or server restarted. Re-upload or re-audit.")
        return entry

    return {
        "_serialize_batch_preview": _serialize_batch_preview,
        "_get_hub_batch_or_404": _get_hub_batch_or_404,
    }
