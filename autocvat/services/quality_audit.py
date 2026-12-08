"""services.quality_audit: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    def audit_annotations(shapes: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]], img_w: int = 1920, img_h: int = 1080) -> _autocvat.Dict[str, _autocvat.Any]:
        """
        Kiểm thử chất lượng dữ liệu nhãn (Data QA Audit):
        1. Phát hiện điểm trùng lặp (< 1.0px) - ngăn chặn lỗi CVAT API 400 invalid length
        2. Phát hiện mốc/box tràn viền (< 0 hoặc > W, H)
        3. Phát hiện đối tượng trùng lặp (IoU > 0.85)
        4. Phát hiện hình dị tật / diện tích siêu nhỏ (< 16px²)
        5. Đánh giá điểm chất lượng Data Health Score (0 - 100%)
        6. Tạo danh sách fixed_shapes đã tự động sửa lỗi
        """
        issues = []
        coincident_count = 0
        oob_count = 0
        dup_count = 0
        degen_count = 0
        low_conf_count = 0

        processed_shapes = []
        for s_idx, shape in enumerate(shapes):
            s_id = shape.get("id", s_idx + 1)
            stype = shape.get("type", "rectangle")
            pts = list(shape.get("points") or [])
            lbl = shape.get("label_name", f"label_{shape.get('label_id', 0)}")
            conf = shape.get("confidence")

            shape_has_error = False
            new_pts = []

            if conf is not None and conf < 30:
                low_conf_count += 1
                issues.append({
                    "shape_id": s_id,
                    "label": lbl,
                    "type": "low_confidence",
                    "severity": "warning",
                    "message": f"Đối tượng '{lbl}' (ID: {s_id}) có độ tin cậy thấp ({conf}% < 30%)."
                })

            if stype == "rectangle" and len(pts) == 4:
                x1, y1, x2, y2 = pts
                w_box = abs(x2 - x1)
                h_box = abs(y2 - y1)
                area = w_box * h_box

                if area < 16.0 or w_box < 3.0 or h_box < 3.0:
                    degen_count += 1
                    shape_has_error = True
                    issues.append({
                        "shape_id": s_id,
                        "label": lbl,
                        "type": "degenerate_shape",
                        "severity": "error",
                        "message": f"Hộp bao '{lbl}' (ID: {s_id}) có kích thước dị tật ({w_box:.1f}x{h_box:.1f}px, diện tích < 16px²)."
                    })

                clipped_x1 = max(0.0, min(float(img_w), x1))
                clipped_y1 = max(0.0, min(float(img_h), y1))
                clipped_x2 = max(0.0, min(float(img_w), x2))
                clipped_y2 = max(0.0, min(float(img_h), y2))

                if clipped_x1 != x1 or clipped_y1 != y1 or clipped_x2 != x2 or clipped_y2 != y2:
                    oob_count += 1
                    issues.append({
                        "shape_id": s_id,
                        "label": lbl,
                        "type": "out_of_bounds",
                        "severity": "warning",
                        "message": f"Hộp bao '{lbl}' (ID: {s_id}) bị tràn ra ngoài khung ảnh [{img_w}x{img_h}]."
                    })
                new_pts = [round(clipped_x1, 1), round(clipped_y1, 1), round(clipped_x2, 1), round(clipped_y2, 1)]

            elif stype in ("polygon", "polyline", "skeleton", "points") and len(pts) >= 2:
                if stype == "polygon" and len(pts) < 6:
                    degen_count += 1
                    shape_has_error = True
                    issues.append({
                        "shape_id": s_id,
                        "label": lbl,
                        "type": "degenerate_shape",
                        "severity": "error",
                        "message": f"Đa giác '{lbl}' (ID: {s_id}) có dưới 3 đỉnh ({len(pts)//2} điểm)."
                    })

                clean_pts = []
                has_coincident = False
                has_oob = False

                for i in range(0, len(pts), 2):
                    px = float(pts[i])
                    py = float(pts[i+1]) if i+1 < len(pts) else 0.0

                    cx = max(0.0, min(float(img_w), px))
                    cy = max(0.0, min(float(img_h), py))
                    if cx != px or cy != py:
                        has_oob = True
                        px, py = cx, cy

                    if clean_pts:
                        lx, ly = clean_pts[-2], clean_pts[-1]
                        dist = ((px - lx)**2 + (py - ly)**2)**0.5
                        if dist < 1.0:
                            has_coincident = True
                            px = round(px + 0.5, 1)
                            py = round(py + 0.5, 1)

                    clean_pts.extend([round(px, 1), round(py, 1)])

                if has_coincident:
                    coincident_count += 1
                    issues.append({
                        "shape_id": s_id,
                        "label": lbl,
                        "type": "coincident_points",
                        "severity": "error",
                        "message": f"Hình {stype} '{lbl}' (ID: {s_id}) có các điểm trùng lặp (< 1.0px) gây lỗi CVAT API 400."
                    })

                if has_oob:
                    oob_count += 1
                    issues.append({
                        "shape_id": s_id,
                        "label": lbl,
                        "type": "out_of_bounds",
                        "severity": "warning",
                        "message": f"Hình {stype} '{lbl}' (ID: {s_id}) có điểm nằm ngoài biên ảnh [{img_w}x{img_h}]."
                    })

                new_pts = clean_pts
            else:
                new_pts = pts

            s_fixed = dict(shape)
            s_fixed["points"] = new_pts
            processed_shapes.append((s_fixed, shape_has_error))

        surviving_shapes = []
        for i, (s1, err1) in enumerate(processed_shapes):
            if err1 and s1.get("type") == "rectangle" and len(s1.get("points") or []) == 4:
                continue
            is_dup = False
            pts1 = s1.get("points") or []
            stype1 = s1.get("type", "rectangle")
            if stype1 == "rectangle" and len(pts1) == 4:
                for s2 in surviving_shapes:
                    stype2 = s2.get("type", "rectangle")
                    pts2 = s2.get("points") or []
                    if stype2 == "rectangle" and len(pts2) == 4:
                        iou_val = _autocvat.box_iou(pts1, pts2)
                        if iou_val > 0.85:
                            is_dup = True
                            dup_count += 1
                            issues.append({
                                "shape_id": s1.get("id", i + 1),
                                "label": s1.get("label_name", ""),
                                "type": "duplicate_shape",
                                "severity": "warning",
                                "message": f"Hình '{s1.get('label_name')}' trùng lặp cao (IoU: {iou_val*100:.1f}%) với hình ID: {s2.get('id')}."
                            })
                            break
            if not is_dup:
                surviving_shapes.append(s1)

        fixed_shapes = surviving_shapes
        penalty = coincident_count * 15 + oob_count * 15 + dup_count * 10 + degen_count * 10 + low_conf_count * 5
        health_score = max(0, min(100, 100 - penalty))

        if health_score >= 90:
            grade = "EXCELLENT"
            grade_desc = "Dữ liệu xuất sắc, hoàn toàn sẵn sàng huấn luyện & nghiệm thu!"
        elif health_score >= 75:
            grade = "GOOD"
            grade_desc = "Dữ liệu tốt, có một số cảnh báo nhỏ có thể tự động sửa."
        elif health_score >= 50:
            grade = "NEEDS_FIX"
            grade_desc = "Dữ liệu có nhiều lỗi vi phạm (trùng điểm/tràn viền), cần chạy Auto-Fix."
        else:
            grade = "POOR"
            grade_desc = "Dữ liệu chất lượng thấp, cần kiểm tra và gán lại."

        error_count = coincident_count + degen_count
        warning_count = oob_count + dup_count + low_conf_count

        return {
            "status": "success",
            "health_score": health_score,
            "grade": grade,
            "grade_desc": grade_desc,
            "total_shapes": len(shapes),
            "valid_shapes": max(0, len(shapes) - error_count),
            "error_count": error_count,
            "warning_count": warning_count,
            "metrics": {
                "coincident_points": coincident_count,
                "out_of_bounds": oob_count,
                "duplicate_shapes": dup_count,
                "degenerate_shapes": degen_count,
                "low_confidence": low_conf_count
            },
            "issues": issues,
            "fixed_shapes": fixed_shapes,
            "summary": f"Điểm chất lượng: {health_score}/100 ({grade}). Phát hiện {error_count} lỗi và {warning_count} cảnh báo."
        }

    def evaluate_quality_gate(errors_count: int, warnings_count: int, total_samples: int, reviewed_budget: int = 50, hold_threshold: float = 0.10) -> _autocvat.Dict[str, _autocvat.Any]:
        """
        Quyết định Cửa chặn Chất lượng Dữ liệu (Quality Gate Decision):
        - REWORK (Exit 20): Nếu còn bất kỳ lỗi nghiêm trọng ERROR > 0.
        - HOLD (Exit 10): Nếu không có ERROR nhưng tỉ lệ cảnh báo WARN chưa duyệt >= hold_threshold.
        - RELEASE (Exit 0): Dữ liệu sạch, an toàn tuyệt đối để huấn luyện mô hình.
        """
        safe_samples = max(1, total_samples)
        residual_warn_count = max(0, warnings_count - reviewed_budget)
        residual_warn_ratio = round(residual_warn_count / safe_samples, 4)

        if errors_count > 0:
            gate_status = "REWORK"
            exit_code = 20
            badge_color = "#ef4444"
            explanation = f"Chặn xuất bản! Còn {errors_count} lỗi vi phạm hình thức nghiêm trọng (ERROR). Yêu cầu sửa lỗi hoặc kích hoạt Tự chữa lành (Self-Healing)."
        elif residual_warn_ratio >= hold_threshold:
            gate_status = "HOLD"
            exit_code = 10
            badge_color = "#f59e0b"
            explanation = f"Tạm giữ (HOLD)! Tỉ lệ cảnh báo chưa duyệt ({residual_warn_ratio*100:.1f}%) vượt ngưỡng an toàn ({hold_threshold*100:.1f}%). Cần chuyên viên duyệt thêm {residual_warn_count} mẫu rủi ro hoặc tăng ngân sách duyệt."
        else:
            gate_status = "RELEASE"
            exit_code = 0
            badge_color = "#16a34a"
            explanation = f"Đạt chuẩn xuất xưởng (RELEASE)! 0 lỗi nghiêm trọng và tỉ lệ cảnh báo tồn đọng ({residual_warn_ratio*100:.1f}%) nằm trong phạm vi an toàn (< {hold_threshold*100:.1f}%)."

        return {
            "gate_status": gate_status,
            "exit_code": exit_code,
            "badge_color": badge_color,
            "explanation": explanation,
            "total_samples": total_samples,
            "errors_count": errors_count,
            "warnings_count": warnings_count,
            "reviewed_budget": reviewed_budget,
            "residual_warn_count": residual_warn_count,
            "residual_warn_ratio_pct": round(residual_warn_ratio * 100, 1),
            "hold_threshold_pct": round(hold_threshold * 100, 1)
        }

    def calculate_class_distribution_and_entropy(all_shapes: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]) -> _autocvat.Dict[str, _autocvat.Any]:
        """
        Tier 2: Thống kê Phân phối Lớp và Tính chỉ số Mất cân bằng Lớp (Class Imbalance Index):
        Sử dụng Độ hỗn loạn Entropy chuẩn hóa: H_norm = -1/ln(C) * sum(p_c * ln(p_c)).
        """
        import math
        counts = {}
        for s in all_shapes:
            lbl = s.get("label_name") or f"label_{s.get('label_id', 'unknown')}"
            counts[lbl] = counts.get(lbl, 0) + 1

        total = sum(counts.values())
        if total == 0:
            return {
                "total_objects": 0,
                "unique_classes": 0,
                "distribution": {},
                "normalized_entropy": 1.0,
                "imbalance_status": "EMPTY",
                "imbalance_desc": "Chưa có nhãn đối tượng nào trong tập dữ liệu.",
                "rare_classes": []
            }

        c_count = len(counts)
        dist = {}
        rare_classes = []
        h_val = 0.0

        for lbl, cnt in counts.items():
            p_c = cnt / total
            dist[lbl] = {
                "count": cnt,
                "percentage": round(p_c * 100, 2)
            }
            if p_c > 0:
                h_val -= p_c * math.log(p_c)
            if p_c < 0.01 and total >= 50:  # Dưới 1% trong tập dữ liệu đủ lớn
                rare_classes.append(lbl)

        if c_count > 1:
            h_norm = round(h_val / math.log(c_count), 3)
        else:
            h_norm = 1.0

        if h_norm >= 0.85:
            imbalance_status = "BALANCED"
            imbalance_desc = "Phân bổ các lớp rất đồng đều và lành mạnh."
        elif h_norm >= 0.60:
            imbalance_status = "MODERATE"
            imbalance_desc = "Mất cân bằng nhẹ giữa các lớp phổ biến và lớp phụ."
        else:
            imbalance_status = "SEVERE_IMBALANCE"
            imbalance_desc = "Mất cân bằng nghiêm trọng! Có lớp chiếm đa số áp đảo."

        return {
            "total_objects": total,
            "unique_classes": c_count,
            "distribution": dist,
            "normalized_entropy": h_norm,
            "imbalance_status": imbalance_status,
            "imbalance_desc": imbalance_desc,
            "rare_classes": rare_classes
        }

    def calculate_sample_risk_score(issues: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]], has_rare_class: bool = False) -> float:
        """
        Tính điểm Rủi ro Tổng hợp (Risk Scoring) cho 1 Frame / Sample:
        RiskScore = sum(W(code) * (1 + Conf)) * beta(ClassRarity)
        """
        weights = {
            "needs_label": 10.0,
            "possible_wrong_class": 3.0,
            "possible_missing": 2.0,
            "possible_false_pos": 2.0,
            "coincident_points": 2.5,
            "out_of_bounds": 1.5,
            "duplicate_shape": 1.5,
            "degenerate_shape": 2.0,
            "possible_loose_box": 1.5,
            "low_confidence": 0.5
        }

        score = 0.0
        for iss in issues:
            itype = iss.get("type", "unknown").lower()
            w = weights.get(itype, 1.0)
            conf = iss.get("confidence", 80.0) / 100.0
            score += w * (1.0 + conf)

        beta = 1.5 if has_rare_class else 1.0
        return round(score * beta, 2)

    def audit_full_job_annotations(
        frames_dict: _autocvat.Dict[str, _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]],
        hold_threshold: float = 0.10,
        reviewed_budget: int = 50,
        img_w: int = 1920,
        img_h: int = 1080,
        contract_preset: str = "day10_standard",
        contract_yaml: _autocvat.Optional[str] = None,
        frame_dimensions: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Dict[str, int]]] = None
    ) -> _autocvat.Dict[str, _autocvat.Any]:
        """
        Thực hiện Universal AutoQC toàn diện cho toàn bộ Job CVAT:
        1. Chạy Tier 1 trên từng frame theo kích thước chuẩn xác từng frame (frame_dimensions).
        2. Chạy Tier 2 tổng hợp toàn Job (thống kê lớp, entropy, lớp hiếm).
        3. Thẩm định theo chuẩn ODCS v3.2 Data Contract & Pandera Schema Engine.
        4. Tính Risk Score cho từng Frame và lập Hàng đợi Duyệt (Review Queue) ưu tiên Top-K.
        5. Đánh giá Cửa chặn Gate (RELEASE / HOLD / REWORK) kèm lý giải định lượng SLA.
        6. Xuất cấu trúc dữ liệu biểu đồ trực quan (visual_charts) cho giao diện người dùng.
        """
        all_shapes = []
        frame_results = {}
        total_errors = 0
        total_warnings = 0
        clean_frames_count = 0

        # Khởi tạo Động cơ Hợp đồng Dữ liệu ODCS v3.2
        contract_engine = _autocvat.DataContractEngine(contract_yaml_or_dict=contract_yaml, preset_id=contract_preset)

        for f_key, s_list in frames_dict.items():
            all_shapes.extend(s_list)
            f_w = img_w
            f_h = img_h
            if frame_dimensions and str(f_key) in frame_dimensions:
                f_w = int(frame_dimensions[str(f_key)].get("width", img_w))
                f_h = int(frame_dimensions[str(f_key)].get("height", img_h))

            f_audit = _autocvat.audit_annotations(s_list, f_w, f_h)
            f_err = f_audit.get("error_count", 0)
            f_warn = f_audit.get("warning_count", 0)

            total_errors += f_err
            total_warnings += f_warn
            if f_err == 0 and f_warn == 0:
                clean_frames_count += 1

            frame_results[f_key] = {
                "frame": f_key,
                "shapes_count": len(s_list),
                "health_score": f_audit.get("health_score", 100),
                "error_count": f_err,
                "warning_count": f_warn,
                "issues": f_audit.get("issues", []),
                "fixed_shapes": f_audit.get("fixed_shapes", [])
            }

        # Thẩm định nâng cao bằng Pandera Schema Engine & ODCS SLA
        is_compliant, contract_violations, contract_summary = contract_engine.validate_shapes_with_pandera(
            all_shapes, img_w, img_h, frame_dimensions=frame_dimensions
        )

        # Đưa các vi phạm contract vào frame_results tương ứng nếu chưa có
        for cv in contract_violations:
            f_str = str(cv.get("frame", 0))
            if f_str in frame_results:
                existing_msgs = [it.get("message") for it in frame_results[f_str]["issues"]]
                msg = cv.get("message", cv.get("description", "Vi phạm Data Contract"))
                if msg not in existing_msgs:
                    frame_results[f_str]["issues"].append({
                        "severity": cv.get("severity", "WARNING"),
                        "rule": cv.get("rule", "ODCS_CONTRACT"),
                        "message": msg,
                        "shape_id": cv.get("shape_id")
                    })
                    if cv.get("severity") == "ERROR":
                        frame_results[f_str]["error_count"] += 1
                        total_errors += 1
                    else:
                        frame_results[f_str]["warning_count"] += 1
                        total_warnings += 1

        # Tier 2: Thống kê lớp
        tier2_stats = _autocvat.calculate_class_distribution_and_entropy(all_shapes)
        rare_set = set(tier2_stats.get("rare_classes", []))

        # Tính Risk Score & Review Queue
        review_queue = []
        for f_key, f_data in frame_results.items():
            f_shapes = frames_dict.get(f_key, [])
            has_rare = any(s.get("label_name") in rare_set for s in f_shapes)
            r_score = _autocvat.calculate_sample_risk_score(f_data["issues"], has_rare_class=has_rare)
            f_data["risk_score"] = r_score

            if f_data["error_count"] > 0 or f_data["warning_count"] > 0:
                primary_issue = f_data["issues"][0]["message"] if f_data["issues"] else "Nghi ngờ sai lệch"
                review_queue.append({
                    "frame": f_key,
                    "risk_score": r_score,
                    "error_count": f_data["error_count"],
                    "warning_count": f_data["warning_count"],
                    "health_score": f_data["health_score"],
                    "primary_issue": primary_issue,
                    "issues": f_data["issues"]
                })

        review_queue.sort(key=lambda x: x["risk_score"], reverse=True)

        # Đánh giá Cửa chặn Quality Gate dựa trên ODCS v3.2 Contract Engine
        total_frames = max(1, len(frames_dict))
        pass_rate = round(clean_frames_count / total_frames * 100, 1)

        gate_decision = contract_engine.evaluate_quality_gate({
            "error_rate_pct": contract_summary.get("error_rate_pct", round(total_errors / max(1, len(all_shapes)) * 100, 2)),
            "warning_rate_pct": contract_summary.get("warning_rate_pct", round(total_warnings / max(1, len(all_shapes)) * 100, 2)),
            "total_frames": total_frames,
            "clean_frames": clean_frames_count,
            "reviewed_budget": reviewed_budget
        })

        return {
            "status": "success",
            "quality_gate": gate_decision,
            "data_contract": {
                "title": contract_engine.info.get("title", "ODCS v3.2 Data Contract"),
                "version": contract_engine.info.get("version", "1.0.0"),
                "owner": contract_engine.info.get("owner", "Team A-005"),
                "engine": contract_summary.get("engine", "Pandera + ODCS v3.2"),
                "is_compliant": is_compliant,
                "sla_checks": gate_decision.get("sla_checks", []),
                "contract_violations_count": len(contract_violations)
            },
            "summary": {
                "total_frames": total_frames,
                "clean_frames": clean_frames_count,
                "pass_rate_pct": pass_rate,
                "total_errors": total_errors,
                "total_warnings": total_warnings,
                "total_shapes": len(all_shapes),
                "flagged_frames_count": len(review_queue)
            },
            "tier2_distribution": tier2_stats,
            "visual_charts": {
                "class_distribution": contract_summary.get("class_distribution", []),
                "frame_trends": [
                    {
                        "frame": int(f_k),
                        "error_count": frame_results[str(f_k)]["error_count"],
                        "warning_count": frame_results[str(f_k)]["warning_count"],
                        "health_score": frame_results[str(f_k)]["health_score"],
                        "shapes_count": frame_results[str(f_k)]["shapes_count"]
                    }
                    for f_k in sorted([int(k) for k in frame_results.keys()])
                ],
                "entropy": tier2_stats.get("normalized_entropy", 1.0),
                "imbalance_status": tier2_stats.get("imbalance_status", "BALANCED")
            },
            "review_queue": review_queue[:reviewed_budget],
            "frame_details": frame_results
        }

    def execute_job_self_healing(
        frames_dict: _autocvat.Dict[str, _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]],
        img_w: int = 1920,
        img_h: int = 1080,
        frame_dimensions: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Dict[str, int]]] = None
    ) -> _autocvat.Dict[str, _autocvat.Any]:
        """
        Thực hiện Tự chữa lành an toàn (Self-Healing) trên toàn bộ Job và sinh file kiểm toán bất biến (Audit Trail):
        - Cắt box/points về biên an toàn của từng frame [0, f_w] và [0, f_h].
        - Nắn các điểm skeleton trùng lặp (< 1.0px) bằng cách cộng +0.5px.
        - Loại bỏ các box trùng lặp cao (> 0.85 IoU).
        - Sinh Audit Trail CSV theo chuẩn Day 09.
        """
        import datetime
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        audit_rows = ["timestamp,frame,shape_id,label,action,before,after,rule_applied"]

        fixed_frames = {}
        total_fixed_actions = 0

        for f_key, s_list in frames_dict.items():
            f_w = img_w
            f_h = img_h
            if frame_dimensions and str(f_key) in frame_dimensions:
                f_w = int(frame_dimensions[str(f_key)].get("width", img_w))
                f_h = int(frame_dimensions[str(f_key)].get("height", img_h))

            audit_res = _autocvat.audit_annotations(s_list, f_w, f_h)
            fixed_s = audit_res.get("fixed_shapes", [])
            fixed_frames[f_key] = fixed_s

            for iss in audit_res.get("issues", []):
                total_fixed_actions += 1
                audit_rows.append(f'"{now_iso}",{f_key},{iss.get("shape_id", "N/A")},"{iss.get("label", "N/A")}","{iss.get("type", "fix")}","[violation]","[fixed]","AutoQC_{iss.get("type", "rule")}"')

        audit_csv = "\n".join(audit_rows)
        return {
            "status": "success",
            "total_fixes": total_fixed_actions,
            "fixed_frames": fixed_frames,
            "audit_trail_csv": audit_csv
        }

    def parse_and_evaluate_golden_dataset(
        zip_bytes: bytes,
        model_name: str = "bdd10_best.pt",
        task: str = "detect",
        conf: float = 0.25,
        iou_thresh: float = 0.50,
        max_images: int = 100,
        contract_preset: str = "day10_standard",
        contract_yaml: _autocvat.Optional[str] = None,
        strict: bool = True,
        expected_sha256: _autocvat.Optional[str] = None,
        use_cocoeval: bool = True,
    ) -> _autocvat.Dict[str, _autocvat.Any]:
        """
        Giải nén và đánh giá mô hình dựa trên tệp Golden Dataset (.zip).
        Tự động hỗ trợ các định dạng:
        1. CVAT XML 1.1 (annotations.xml + images/ hoặc ảnh cùng cấp)
        2. COCO JSON (annotations/*.json + images/)
        3. YOLO Format (labels/*.txt + images/)
        """
        import zipfile
        import io
        import xml.etree.ElementTree as ET

        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            namelist = zf.namelist()
            dataset_format = "Unknown"
            image_annotations = {}
            image_bytes_map = {}

            img_extensions = ('.jpg', '.jpeg', '.png', '.bmp', '.webp')
            for name in namelist:
                if name.lower().endswith(img_extensions) and not name.startswith("__MACOSX"):
                    base_img_name = _autocvat.os.path.basename(name)
                    content = zf.read(name)
                    image_bytes_map[base_img_name] = content
                    image_bytes_map[name] = content

            has_cvat_xml = any(name.endswith("annotations.xml") for name in namelist)
            coco_json_files = [n for n in namelist if n.endswith(".json") and not n.startswith("__MACOSX")]
            has_coco_json = len(coco_json_files) > 0 and not has_cvat_xml

            if has_cvat_xml:
                dataset_format = "CVAT XML 1.1"
                xml_path = [n for n in namelist if n.endswith("annotations.xml")][0]
                xml_data = zf.read(xml_path).decode("utf-8", errors="ignore")
                root = ET.fromstring(xml_data)
                for img_tag in root.findall(".//image"):
                    img_name = img_tag.get("name", "")
                    base_name = _autocvat.os.path.basename(img_name)
                    gt_list = []
                    for box in img_tag.findall(".//box"):
                        lbl = box.get("label", "object")
                        xtl = float(box.get("xtl", 0))
                        ytl = float(box.get("ytl", 0))
                        xbr = float(box.get("xbr", 0))
                        ybr = float(box.get("ybr", 0))
                        gt_list.append({"label": lbl, "box": [xtl, ytl, xbr, ybr], "type": "rectangle"})
                    for poly in img_tag.findall(".//polygon"):
                        lbl = poly.get("label", "object")
                        pts_str = poly.get("points", "")
                        pts = []
                        for pair in pts_str.split(";"):
                            if "," in pair:
                                pts.extend([float(v) for v in pair.split(",")])
                        if pts:
                            xs = pts[0::2]
                            ys = pts[1::2]
                            box_equiv = [min(xs), min(ys), max(xs), max(ys)]
                            gt_list.append({"label": lbl, "box": box_equiv, "poly_points": pts, "type": "polygon"})
                    for pts_tag in img_tag.findall(".//points"):
                        lbl = pts_tag.get("label", "object")
                        pts_str = pts_tag.get("points", "")
                        pts = []
                        for pair in pts_str.split(";"):
                            if "," in pair:
                                pts.extend([float(v) for v in pair.split(",")])
                        if pts:
                            xs = pts[0::2]
                            ys = pts[1::2]
                            box_equiv = [min(xs), min(ys), max(xs), max(ys)]
                            gt_list.append({"label": lbl, "box": box_equiv, "raw_points": pts, "type": "points"})
                    for skel in img_tag.findall(".//skeleton"):
                        lbl = skel.get("label", "object")
                        all_pts = []
                        for p in skel.findall(".//points"):
                            pts_str = p.get("points", "")
                            for pair in pts_str.split(";"):
                                if "," in pair:
                                    all_pts.extend([float(v) for v in pair.split(",")])
                        if all_pts:
                            xs = all_pts[0::2]
                            ys = all_pts[1::2]
                            box_equiv = [min(xs), min(ys), max(xs), max(ys)]
                            gt_list.append({"label": lbl, "box": box_equiv, "raw_points": all_pts, "type": "skeleton"})

                    image_annotations[base_name] = gt_list

            elif has_coco_json:
                dataset_format = "COCO JSON"
                json_path = coco_json_files[0]
                coco_data = _autocvat.json.loads(zf.read(json_path).decode("utf-8", errors="ignore"))
                cat_map = {c["id"]: c.get("name", "object") for c in coco_data.get("categories", [])}
                img_id_to_name = {img["id"]: _autocvat.os.path.basename(img.get("file_name", "")) for img in coco_data.get("images", [])}
                for ann in coco_data.get("annotations", []):
                    i_id = ann.get("image_id")
                    b_name = img_id_to_name.get(i_id)
                    if not b_name: continue
                    bbox = ann.get("bbox", [])
                    if len(bbox) == 4:
                        x1, y1, w, h = bbox
                        x2, y2 = x1 + w, y1 + h
                        lbl = cat_map.get(ann.get("category_id"), "object")
                        if b_name not in image_annotations:
                            image_annotations[b_name] = []
                        image_annotations[b_name].append({"label": lbl, "box": [x1, y1, x2, y2], "type": "rectangle"})

            else:
                txt_files = [n for n in namelist if n.endswith(".txt") and not n.startswith("__MACOSX") and not n.endswith("classes.txt")]
                if txt_files:
                    dataset_format = "YOLO TXT"
                    classes = []
                    for cf in namelist:
                        if cf.endswith("classes.txt") or cf.endswith("obj.names"):
                            classes = [c.strip() for c in zf.read(cf).decode("utf-8", errors="ignore").splitlines() if c.strip()]
                            break
                    for tf in txt_files:
                        stem = _autocvat.Path(tf).stem if hasattr(_autocvat, 'Path') else _autocvat.os.path.splitext(_autocvat.os.path.basename(tf))[0]
                        txt_lines = zf.read(tf).decode("utf-8", errors="ignore").splitlines()
                        gt_list = []
                        for line in txt_lines:
                            parts = line.strip().split()
                            if len(parts) >= 5:
                                cls_id = int(parts[0])
                                lbl = classes[cls_id] if cls_id < len(classes) else f"class_{cls_id}"
                                xc, yc, w, h = [float(v) for v in parts[1:5]]
                                gt_list.append({"label": lbl, "norm_box": [xc, yc, w, h], "type": "rectangle"})
                        for ext in img_extensions:
                            candidate = f"{stem}{ext}"
                            if candidate in image_bytes_map:
                                image_annotations[candidate] = gt_list
                                break
                else:
                    dataset_format = "Folder of Images"

        target_images = [img_name for img_name in image_annotations.keys() if img_name in image_bytes_map]
        if not target_images:
            target_images = list(image_bytes_map.keys())[:max_images]
        else:
            target_images = target_images[:max_images]

        if not target_images:
            raise ValueError("Không tìm thấy tệp ảnh nào hợp lệ trong file zip Golden Dataset.")

        # Fail-closed model identity verification before benchmark execution.
        _autocvat.load_model(model_name, strict=strict, expected_sha256=expected_sha256)
        identity = _autocvat.get_cached_model_identity(model_name) or {
            "model_requested": model_name,
            "model_resolved": model_name,
            "weights_sha256": None,
            "class_names": {},
            "fallback_used": False,
        }

        eval_records = []
        for img_name in target_images:
            raw_bytes = image_bytes_map[img_name]
            img = _autocvat.decode_image_bytes(raw_bytes)
            h_img, w_img = img.shape[:2]

            t0 = _autocvat.time.time()
            inference_res = _autocvat.execute_model_inference(
                img=img,
                model_name=model_name,
                task=task,
                conf=conf,
                iou=iou_thresh
            )
            lat_ms = (_autocvat.time.time() - t0) * 1000.0

            pred_shapes = inference_res.get("shapes", [])
            pred_items = []
            for p in pred_shapes:
                p_box = p.get("points") or []
                if len(p_box) == 4:
                    pred_items.append({
                        "label": (p.get("label_name") or "object").lower(),
                        "box": p_box,
                        "score": p.get("confidence", 0.0),
                    })

            gt_raw = image_annotations.get(img_name, [])
            gt_items = []
            for g in gt_raw:
                lbl = g["label"].lower()
                if "norm_box" in g:
                    xc, yc, w_b, h_b = g["norm_box"]
                    x1 = (xc - w_b / 2.0) * w_img
                    y1 = (yc - h_b / 2.0) * h_img
                    x2 = (xc + w_b / 2.0) * w_img
                    y2 = (yc + h_b / 2.0) * h_img
                    gt_items.append({"label": lbl, "box": [x1, y1, x2, y2]})
                elif "box" in g:
                    gt_items.append({"label": lbl, "box": g["box"]})
                else:
                    gt_items.append({"label": lbl, "box": [0, 0, 0, 0]})

            eval_records.append({
                "image_id": img_name,
                "width": w_img,
                "height": h_img,
                "gts": gt_items,
                "preds": pred_items,
                "latency_ms": lat_ms,
            })

        eval_result = _autocvat.evaluate_detections(eval_records, iou_thresh=iou_thresh, use_cocoeval=use_cocoeval)
        metrics_summary = eval_result["metrics"]
        per_class_table = eval_result["per_class"]
        worst_cases = eval_result["worst_cases"]
        all_fn = metrics_summary.get("fn", 0)
        total_gt = metrics_summary.get("total_gt", 0)

        # Đánh giá Cửa chặn Chất lượng Quality Gate dựa trên ODCS v3.2 Data Contract Engine
        contract_engine = _autocvat.DataContractEngine(contract_yaml_or_dict=contract_yaml, preset_id=contract_preset)
        gate_decision = contract_engine.evaluate_quality_gate(
            audit_summary={"error_rate_pct": round(all_fn / max(1, total_gt) * 100, 1) if total_gt > 0 else 0.0},
            golden_metrics=metrics_summary
        )

        return {
            "status": "success",
            "dataset_format": dataset_format,
            "model_used": identity.get("model_resolved", model_name),
            "model_requested": identity.get("model_requested", model_name),
            "model_resolved": identity.get("model_resolved", model_name),
            "weights_sha256": identity.get("weights_sha256"),
            "class_names": identity.get("class_names", {}),
            "fallback_used": identity.get("fallback_used", False),
            "quality_gate": gate_decision,
            "data_contract": {
                "title": contract_engine.info.get("title", "ODCS v3.2 Data Contract"),
                "version": contract_engine.info.get("version", "1.0.0"),
                "owner": contract_engine.info.get("owner", "Team A-005"),
                "status": gate_decision.get("status", "COMPLIANT"),
                "sla_checks": gate_decision.get("sla_checks", [])
            },
            "metrics": metrics_summary,
            "per_class": per_class_table,
            "worst_cases": worst_cases
        }

    return {
        "audit_annotations": audit_annotations,
        "evaluate_quality_gate": evaluate_quality_gate,
        "calculate_class_distribution_and_entropy": calculate_class_distribution_and_entropy,
        "calculate_sample_risk_score": calculate_sample_risk_score,
        "audit_full_job_annotations": audit_full_job_annotations,
        "execute_job_self_healing": execute_job_self_healing,
        "parse_and_evaluate_golden_dataset": parse_and_evaluate_golden_dataset,
    }
