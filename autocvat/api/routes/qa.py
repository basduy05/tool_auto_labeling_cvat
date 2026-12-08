"""api.routes.qa: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    @_autocvat.app.get("/qa/contract/presets")
    async def api_get_contract_presets():
        """Lấy danh sách các preset hợp đồng dữ liệu chuẩn ODCS v3.2."""
        return {
            "status": "success",
            "presets": list(_autocvat.PRESET_CONTRACTS.values()),
            "has_pandera": _autocvat.HAS_PANDERA
        }

    @_autocvat.app.get("/qa/contract/download/{preset_id}")
    async def api_download_contract_preset(preset_id: str):
        """Tải tệp hợp đồng dữ liệu chuẩn ODCS v3.2 dạng .yaml về máy."""
        from fastapi.responses import PlainTextResponse
        preset = _autocvat.PRESET_CONTRACTS.get(preset_id, _autocvat.PRESET_CONTRACTS.get("job33_traffic"))
        if not preset:
            raise _autocvat.HTTPException(status_code=404, detail=f"Không tìm thấy preset '{preset_id}'")
        filename = f"datacontract_{preset_id}.yaml"
        return PlainTextResponse(
            content=preset["yaml"],
            media_type="application/x-yaml",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    @_autocvat.app.post("/qa/contract/validate")
    async def api_validate_contract(request: _autocvat.Request):
        """Thẩm định tính hợp lệ của tệp YAML hợp đồng ODCS v3.2 tải lên."""
        try:
            body = await request.json()
            raw_yaml = body.get("yaml", "")
            engine = _autocvat.DataContractEngine(contract_yaml_or_dict=raw_yaml)
            return {
                "status": "success",
                "is_valid": True,
                "info": engine.info,
                "quality_sla": engine.quality_sla,
                "policy": engine.quality_gate_policy
            }
        except Exception as e:
            return {
                "status": "error",
                "is_valid": False,
                "message": str(e)
            }

    @_autocvat.app.post("/qa/job/audit")
    async def api_qa_job_audit(request: _autocvat.Request):
        """
        API Kiểm thử Toàn diện Toàn Job (Universal AutoQC Live Job):
        Chạy 3 Tier (Cú pháp, Phân phối Entropy, Đánh giá rủi ro) kết hợp
        ODCS v3.2 Data Contract & Pandera Schema Engine để trả về Cửa chặn Gate (Release / Hold / Rework).
        """
        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload")

        frames = body.get("frames", {})
        hold_thresh = float(body.get("hold_threshold", 0.10))
        budget = int(body.get("reviewer_budget", 50))
        img_w = int(body.get("image_width", 1920))
        img_h = int(body.get("image_height", 1080))
        contract_preset = str(body.get("contract_preset", "job33_traffic"))
        contract_yaml = body.get("contract_yaml", None)
        frame_dimensions = body.get("frame_dimensions", None)

        return _autocvat.audit_full_job_annotations(
            frames_dict=frames,
            hold_threshold=hold_thresh,
            reviewed_budget=budget,
            img_w=img_w,
            img_h=img_h,
            contract_preset=contract_preset,
            contract_yaml=contract_yaml,
            frame_dimensions=frame_dimensions
        )

    @_autocvat.app.post("/qa/job/self_heal")
    async def api_qa_job_self_heal(request: _autocvat.Request):
        """
        API Tự chữa lành an toàn (Self-Healing) toàn Job:
        Áp dụng nắn tọa độ, cắt tràn viền, triệt tiêu trùng lặp và xuất Audit Trail bất biến.
        """
        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload")

        frames = body.get("frames", {})
        img_w = int(body.get("image_width", 1920))
        img_h = int(body.get("image_height", 1080))
        frame_dimensions = body.get("frame_dimensions", None)

        return _autocvat.execute_job_self_healing(
            frames_dict=frames,
            img_w=img_w,
            img_h=img_h,
            frame_dimensions=frame_dimensions
        )

    @_autocvat.app.post("/qa/audit")
    async def api_qa_audit(request: _autocvat.Request):
        """
        API Kiểm thử chất lượng dữ liệu nhãn (Data QA Audit):
        Quét và phát hiện các lỗi sai hình học, trùng lặp, tràn biên và trả về phiên bản fixed.
        """
        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload")

        shapes = body.get("shapes", [])
        img_w = int(body.get("image_width", 1920))
        img_h = int(body.get("image_height", 1080))
        return _autocvat.audit_annotations(shapes, img_w, img_h)

    @_autocvat.app.post("/qa/benchmark")
    async def api_qa_benchmark(
        request: _autocvat.Request,
        file: _autocvat.Optional[_autocvat.UploadFile] = _autocvat.File(None),
        model_name: str = _autocvat.Form("auto"),
        task: str = _autocvat.Form("detect"),
        conf: float = _autocvat.Form(0.20),
        iou: float = _autocvat.Form(0.65),
        imgsz: int = _autocvat.Form(1280),
        frame_number: int = _autocvat.Form(0),
        ground_truth: _autocvat.Optional[str] = _autocvat.Form(None)
    ):
        """
        API Chạy kiểm thử đo benchmark năng lực mô hình trên frame dữ liệu:
        Đo tốc độ phản hồi (Latency ms, FPS), đếm số đối tượng, và so sánh với Ground Truth.
        """
        t_start = _autocvat.time.time()
        img = None
        if file is not None:
            file_bytes = await file.read()
            img = _autocvat.decode_image_bytes(file_bytes)
        else:
            try:
                body = await request.json()
                if "image" in body:
                    img = _autocvat.decode_base64_image(body["image"])
                model_name = body.get("model_name", model_name)
                task = body.get("task", task)
                conf = float(body.get("conf", conf))
                iou = float(body.get("iou", iou))
                imgsz = int(body.get("imgsz", imgsz))
                ground_truth = body.get("ground_truth", ground_truth)
            except Exception:
                pass

        if img is None:
            raise _autocvat.HTTPException(status_code=400, detail="No valid image provided for benchmark")

        inference_res = _autocvat.execute_model_inference(
            img=img,
            model_name=model_name,
            task=task,
            conf=conf,
            iou=iou,
            imgsz=imgsz,
            frame_number=frame_number
        )
        t_end = _autocvat.time.time()
        total_ms = round((t_end - t_start) * 1000, 1)
        latency_ms = inference_res.get("timing", {}).get("inference_ms", total_ms)
        fps = round(1000.0 / max(latency_ms, 1.0), 1)

        pred_shapes = inference_res.get("shapes", [])

        confs = [s.get("confidence") for s in pred_shapes if s.get("confidence") is not None]
        conf_summary = {
            "min": min(confs) if confs else 0,
            "max": max(confs) if confs else 0,
            "avg": round(sum(confs) / len(confs), 1) if confs else 0
        }

        gt_comparison = None
        if ground_truth:
            try:
                gt_shapes = _autocvat.json.loads(ground_truth) if isinstance(ground_truth, str) else ground_truth
                if isinstance(gt_shapes, list) and gt_shapes:
                    ious = []
                    tp, fp, fn = 0, 0, 0
                    matched_gt = set()

                    for ps in pred_shapes:
                        pb = ps.get("points") or []
                        best_iou = 0.0
                        best_gt_idx = -1
                        if ps.get("type") == "rectangle" and len(pb) == 4:
                            for g_idx, gs in enumerate(gt_shapes):
                                gb = gs.get("points") or []
                                if gs.get("type") == "rectangle" and len(gb) == 4:
                                    i_val = _autocvat.box_iou(pb, gb)
                                    if i_val > best_iou:
                                        best_iou = i_val
                                        best_gt_idx = g_idx
                        if best_iou >= 0.5:
                            tp += 1
                            matched_gt.add(best_gt_idx)
                            ious.append(best_iou)
                        else:
                            fp += 1

                    fn = len(gt_shapes) - len(matched_gt)
                    precision = round(tp / (tp + fp) * 100, 1) if (tp + fp) > 0 else 0.0
                    recall = round(tp / (tp + fn) * 100, 1) if (tp + fn) > 0 else 0.0
                    mean_iou = round(float(_autocvat.np.mean(ious)) * 100, 1) if ious else 0.0

                    gt_comparison = {
                        "ground_truth_count": len(gt_shapes),
                        "true_positives": tp,
                        "false_positives": fp,
                        "false_negatives": fn,
                        "precision_pct": precision,
                        "recall_pct": recall,
                        "mean_iou_pct": mean_iou
                    }
            except Exception as comp_err:
                print(f"[AutoCVAT Server] Benchmark GT comparison notice: {comp_err}")

        return {
            "status": "success",
            "model_used": inference_res.get("model_used", model_name),
            "task": task,
            "latency_ms": latency_ms,
            "fps_equivalent": fps,
            "total_ms": total_ms,
            "detected_count": len(pred_shapes),
            "confidence_summary": conf_summary,
            "ground_truth_comparison": gt_comparison,
            "shapes": pred_shapes
        }

    @_autocvat.app.post("/qa/golden_dataset/evaluate")
    async def api_evaluate_golden_dataset(
        file: _autocvat.UploadFile = _autocvat.File(...),
        model_name: str = _autocvat.Form("bdd10_best.pt"),
        task: str = _autocvat.Form("detect"),
        conf: float = _autocvat.Form(0.25),
        iou_thresh: float = _autocvat.Form(0.50),
        max_images: int = _autocvat.Form(100),
        contract_preset: str = _autocvat.Form("day10_standard"),
        contract_yaml: _autocvat.Optional[str] = _autocvat.Form(None),
        strict: bool = _autocvat.Form(True),
        expected_sha256: _autocvat.Optional[str] = _autocvat.Form(None),
    ):
        """
        API Kiểm thử mô hình toàn diện dựa trên Golden Dataset (Dataset chuẩn đã gán nhãn, nén tệp zip):
        Giải nén, tự động nhận diện định dạng (CVAT XML, YOLO, COCO), chạy mô hình và tính toán
        AP@50 (COCOeval hoặc N/A), Precision, Recall, F1, Mean IoU và bảng per-class metrics.
        """
        try:
            zip_bytes = await file.read()
            if not zip_bytes or len(zip_bytes) < 22:
                raise _autocvat.HTTPException(status_code=400, detail="Tệp tải lên không phải là file .zip hợp lệ.")

            res = _autocvat.parse_and_evaluate_golden_dataset(
                zip_bytes=zip_bytes,
                model_name=model_name,
                task=task,
                conf=conf,
                iou_thresh=iou_thresh,
                max_images=max_images,
                contract_preset=contract_preset,
                contract_yaml=contract_yaml,
                strict=strict,
                expected_sha256=expected_sha256,
            )
            return res
        except _autocvat.HTTPException:
            raise
        except _autocvat.ModelWeightsNotFoundError as e:
            raise _autocvat.HTTPException(status_code=404, detail=str(e))
        except _autocvat.ModelIdentityMismatchError as e:
            raise _autocvat.HTTPException(status_code=409, detail=str(e))
        except Exception as e:
            print(f"[AutoCVAT Server] Golden Dataset evaluation error: {e}")
            raise _autocvat.HTTPException(status_code=500, detail=f"Lỗi kiểm thử Golden Dataset: {str(e)}")

    return {
        "api_get_contract_presets": api_get_contract_presets,
        "api_download_contract_preset": api_download_contract_preset,
        "api_validate_contract": api_validate_contract,
        "api_qa_job_audit": api_qa_job_audit,
        "api_qa_job_self_heal": api_qa_job_self_heal,
        "api_qa_audit": api_qa_audit,
        "api_qa_benchmark": api_qa_benchmark,
        "api_evaluate_golden_dataset": api_evaluate_golden_dataset,
    }
