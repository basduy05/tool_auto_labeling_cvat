"""services.frame_reports: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    def _frame_geometry_flags(item) -> _autocvat.Dict[str, int]:
        return dict(_autocvat.Counter(
            reason.rsplit(":", 1)[-1] for reason in item.audit.get("reasons", [])
            if reason.startswith("autoqc:")
        ))

    def _frame_box_decisions(item) -> _autocvat.Dict[str, int]:
        return dict(_autocvat.Counter(row["action"] for row in item.audit.get("box_decisions", [])))

    def _box_iou_xyxy(a: _autocvat.Sequence[float], b: _autocvat.Sequence[float]) -> float:
        x1 = max(float(a[0]), float(b[0]))
        y1 = max(float(a[1]), float(b[1]))
        x2 = min(float(a[2]), float(b[2]))
        y2 = min(float(a[3]), float(b[3]))
        iw = max(0.0, x2 - x1)
        ih = max(0.0, y2 - y1)
        inter = iw * ih
        if inter <= 0.0:
            return 0.0
        area_a = max(1e-6, (float(a[2]) - float(a[0])) * (float(a[3]) - float(a[1])))
        area_b = max(1e-6, (float(b[2]) - float(b[0])) * (float(b[3]) - float(b[1])))
        return inter / max(1e-6, area_a + area_b - inter)

    def _frame_box_details(
        item,
        *,
        visual_verdicts: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Dict[str, _autocvat.Any]]] = None,
    ) -> _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]:
        """Build precision per-box inspection details separating frame warnings from actual box errors (CRC/ObjectLab)."""
        boxes = item.prediction.get("boxes", []) or []
        decs = item.audit.get("box_decisions", []) or []
        dec_by_id = {str(d.get("box_id")): d for d in decs if d.get("box_id") is not None}
        risk_reasons = item.risk_reasons or []
        conf_missing = any("missing_confidence" in str(r) for r in risk_reasons)
        img_w = max(1.0, float(getattr(item, "width", 1280) or 1280))
        img_h = max(1.0, float(getattr(item, "height", 720) or 720))
        img_area = max(1.0, img_w * img_h)

        # Parse AutoQC flags recorded on item.audit["reasons"] ("autoqc:<box_id>:<flag>")
        autoqc_by_id: _autocvat.Dict[str, _autocvat.List[str]] = {}
        for reason in item.audit.get("reasons", []) or []:
            rstr = str(reason)
            if rstr.startswith("autoqc:"):
                parts = rstr.split(":", 2)
                if len(parts) == 3:
                    autoqc_by_id.setdefault(parts[1], []).append(parts[2])

        # Pairwise same-class duplicate detection (IoU >= 0.85)
        norm_xyxy: _autocvat.List[_autocvat.List[float]] = []
        norm_labels: _autocvat.List[str] = []
        for b in boxes:
            xy = [float(v) for v in (b.get("xyxy") or [0.0, 0.0, 0.0, 0.0])[:4]]
            while len(xy) < 4:
                xy.append(0.0)
            norm_xyxy.append(xy)
            norm_labels.append(str(b.get("class_canonical") or b.get("class_original") or b.get("label") or "unknown").lower())

        dup_peers: _autocvat.Dict[int, int] = {}
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if norm_labels[i] == norm_labels[j] and _autocvat._box_iou_xyxy(norm_xyxy[i], norm_xyxy[j]) >= 0.85:
                    area_i = max(0.0, norm_xyxy[i][2] - norm_xyxy[i][0]) * max(0.0, norm_xyxy[i][3] - norm_xyxy[i][1])
                    area_j = max(0.0, norm_xyxy[j][2] - norm_xyxy[j][0]) * max(0.0, norm_xyxy[j][3] - norm_xyxy[j][1])
                    if area_j <= area_i:
                        dup_peers.setdefault(j, i)
                    else:
                        dup_peers.setdefault(i, j)

        vmap = visual_verdicts or {}
        details: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]] = []
        for idx, b in enumerate(boxes):
            bid = str(b.get("box_id") or f"box_{idx}")
            obj_id = bid[5:] if bid.startswith("cvat_") else bid
            dec = dec_by_id.get(bid)
            if dec is None and idx < len(decs):
                dec = decs[idx]
            dec = dec or {}
            label = str(b.get("class_canonical") or b.get("class_original") or b.get("canonical_label") or b.get("label") or "unknown")
            orig_label = str(b.get("class_original") or label)
            conf = round(float(b.get("confidence", 0.0)), 3)
            p_tp_raw = dec.get("p_tp") if dec.get("p_tp") is not None else dec.get("p_tp_or_score")
            p_tp = round(float(p_tp_raw), 3) if p_tp_raw is not None else None
            action = str(dec.get("action") or "review")
            in_scope = bool(b.get("in_supported_scope", True))
            is_safety = label.lower() in _autocvat._SAFETY_CRITICAL_LABELS
            xyxy = [round(v, 1) for v in norm_xyxy[idx]]
            w_px = round(max(0.0, xyxy[2] - xyxy[0]), 1)
            h_px = round(max(0.0, xyxy[3] - xyxy[1]), 1)
            area_pct = round((w_px * h_px) / img_area * 100.0, 2)
            aspect = w_px / max(1e-6, h_px)
            is_small = bool(w_px < 12.0 or h_px < 12.0 or area_pct < 0.02)
            is_extreme_aspect = bool((w_px > 0 and h_px > 0) and (aspect > 8.0 or aspect < 0.125))
            is_dup = idx in dup_peers
            qc_flags = list(autoqc_by_id.get(bid, []))

            vis = vmap.get(bid) or {}
            vis_type = vis.get("error_type")  # None | 'verified_ok' | 'suspected_spurious' | 'class_conflict' | 'localization_mismatch'

            # Separate real box errors (CRC / AutoQC / Visual Critic) from job-level missing confidence
            real_errors: _autocvat.List[str] = []
            notes: _autocvat.List[str] = []
            if vis_type == "suspected_spurious":
                real_errors.append(str(vis.get("reason") or "Visual Critic + Flip-TTA nghi ngờ box dư / nhiễu nền."))
            elif vis_type == "class_conflict":
                real_errors.append(str(vis.get("reason") or f"Visual Critic nghi sai lớp -> '{vis.get('critic_label')}'."))
            elif vis_type == "localization_mismatch":
                real_errors.append(str(vis.get("reason") or f"Biên box lệch so với ảnh thật (IoU={vis.get('iou')})."))
            if is_dup:
                peer_id = str(boxes[dup_peers[idx]].get("box_id") or dup_peers[idx])
                real_errors.append(f"Box trùng lặp cùng nhãn (IoU >= 0.85 với {peer_id}): cần xóa 1 box thừa.")
            if is_extreme_aspect:
                real_errors.append(f"Tỷ lệ khung hình méo bất thường ({w_px:.0f}x{h_px:.0f}px): kiểm tra lại biên object.")
            if is_small:
                real_errors.append(f"Kích thước quá nhỏ ({w_px:.0f}x{h_px:.0f}px, {area_pct:.2f}% ảnh): dễ là box nhấp nhầm hoặc quá mờ.")
            severe_qc = [f for f in qc_flags if f == "degenerate_shape"]
            info_qc = [f for f in qc_flags if f != "degenerate_shape"]
            if severe_qc:
                real_errors.append("Hình dạng box suy biến (AutoQC degenerate_shape): kích thước không hợp lệ.")
            if info_qc:
                notes.append("Thông tin hình học phụ: " + ", ".join(info_qc) + ".")
            if action == "drop_candidate":
                real_errors.append(f"Xác suất đúng thấp (p_tp={p_tp if p_tp is not None else 'N/A'}): đề xuất kiểm tra kỹ hoặc xóa.")
            if (not conf_missing) and ((conf < 0.40) or (is_safety and conf < 0.55)):
                real_errors.append(f"Độ tin cậy detector thấp (conf={conf:.2f}).")

            if conf_missing:
                notes.append("Nhãn CVAT do người gán (chưa có confidence gốc).")
            if not in_scope:
                notes.append(f"Nhãn '{orig_label}' nằm ngoài BDD10 chuẩn — cần người gán nhãn xác nhận.")
            if is_safety and real_errors:
                notes.append("Thuộc nhóm nhãn an toàn (safety-critical): ưu tiên xử lý sớm.")

            has_actual_error = len(real_errors) > 0
            if has_actual_error:
                box_status = "problem"
                rec = "ĐỀ XUẤT SỬA HOẶC XÓA" if (vis_type == "suspected_spurious" or is_dup or action == "drop_candidate") else "CẦN KIỂM TRA / CHỈNH BIÊN"
            elif vis_type == "verified_ok" or action == "keep":
                box_status = "ok"
                rec = "ĐÃ XÁC MINH · GIỮ NGUYÊN"
                if not notes:
                    notes.append("Box hợp lệ hình học" + (" và đã khớp Critic Flip-TTA." if vis_type == "verified_ok" else "."))
            else:
                box_status = "unverified"
                rec = "HỢP LỆ HÌNH HỌC"
                notes.append("Không có lỗi hình học/trùng lặp; chưa đối chiếu detector ảnh thật.")

            details.append({
                "box_id": bid,
                "object_id": obj_id,
                "label": orig_label if orig_label != label else label,
                "canonical_label": label,
                "confidence": conf,
                "confidence_missing": conf_missing,
                "p_tp": p_tp,
                "action": action,
                "box_status": box_status,
                "has_actual_error": has_actual_error,
                "visual_verdict": vis_type,
                "flip_tta_consistent": vis.get("flip_consistent"),
                "suggested_xyxy": vis.get("suggested_xyxy"),
                "recommendation": rec,
                "in_supported_scope": in_scope,
                "is_safety_critical": is_safety,
                "xyxy": xyxy,
                "width_px": w_px,
                "height_px": h_px,
                "area_pct": area_pct,
                "is_small": is_small,
                "issue_reasons": real_errors if real_errors else notes,
            })
        return details

    def _frame_triage_priority(item, box_details: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]) -> _autocvat.Tuple[str, int]:
        n_err = sum(1 for d in box_details if d.get("has_actual_error"))
        n_boxes = len(box_details)
        if n_err > 0 or n_boxes == 0:
            return "HIGH", n_err
        if any(not d.get("in_supported_scope", True) for d in box_details) or n_boxes >= 12:
            return "MEDIUM", 0
        return "LOW", 0

    def _job_frame_report(batch: _autocvat.Dict[str, _autocvat.Any], frame: int) -> _autocvat.Dict[str, _autocvat.Any]:
        item = batch.get("frame_items", {}).get(frame)
        if item is None:
            raise _autocvat.HTTPException(404, "Frame này chưa có trong kết quả audit. Hãy quét lại Job.")
        vmap = batch.get("visual_verdicts", {}).get(frame)
        missed = batch.get("visual_missed", {}).get(frame, [])
        details = _autocvat._frame_box_details(item, visual_verdicts=vmap)
        triage_pri, actual_err_count = _autocvat._frame_triage_priority(item, details)
        return {
            "job_id": batch.get("job_id"),
            "frame": frame,
            "file_name": item.file_name,
            "route": item.audit.get("route"),
            "quality_score": item.audit.get("quality_score"),
            "expected_edit_burden": item.audit.get("expected_edit_burden"),
            "interval": item.audit.get("interval"),
            "n_boxes": len(item.prediction.get("boxes", [])),
            "actual_problem_boxes": actual_err_count,
            "triage_priority": triage_pri,
            "image_size": [item.width, item.height],
            "risk_score": item.risk_score,
            "risk_reasons": item.risk_reasons,
            "geometry_flags": _autocvat._frame_geometry_flags(item),
            "box_decisions": _autocvat._frame_box_decisions(item),
            "box_details": details,
            "suspected_missed": missed,
            "visual_verified": bool(vmap is not None),
        }

    return {
        "_frame_geometry_flags": _frame_geometry_flags,
        "_frame_box_decisions": _frame_box_decisions,
        "_box_iou_xyxy": _box_iou_xyxy,
        "_frame_box_details": _frame_box_details,
        "_frame_triage_priority": _frame_triage_priority,
        "_job_frame_report": _job_frame_report,
    }
