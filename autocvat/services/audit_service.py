"""services.audit_service: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    def _infer_normalized_from_image_bytes(
        file_bytes: bytes,
        *,
        model_name: str,
        scope_id: str,
        image_id: _autocvat.Optional[str] = None,
        filename: _autocvat.Optional[str] = None,
        conf: float = 0.25,
        iou: float = 0.65,
        imgsz: int = 640,
        cached_identity: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Any]] = None,
    ) -> _autocvat.Tuple[_autocvat.np.ndarray, _autocvat.Dict[str, _autocvat.Any], _autocvat.Dict[str, _autocvat.Any]]:
        """Decode bytes, run fail-closed YOLO inference, and return (img_bgr, norm_pred, identity)."""
        if not file_bytes:
            raise _autocvat.HTTPException(status_code=400, detail="Uploaded image is empty.")
        try:
            img = _autocvat.decode_image_bytes(file_bytes)
            if cached_identity is None:
                _, identity = _autocvat.load_model_with_identity(model_name, strict=True)
            else:
                identity = cached_identity
        except _autocvat.ModelWeightsNotFoundError as e:
            raise _autocvat.HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))

        img_hash = _autocvat.hashlib.sha256(file_bytes).hexdigest()
        raw_pred = _autocvat.execute_model_inference(
            img=img,
            model_name=model_name,
            task="detect",
            conf=conf,
            iou=iou,
            imgsz=imgsz,
        )
        resolved_id = str(image_id) if image_id is not None else (_autocvat.Path(filename).stem if filename else img_hash[:12])
        norm_pred = _autocvat.adapt_autocvat_predict_response(
            raw_pred,
            image_id=resolved_id,
            image_hash=img_hash,
            model_requested=identity["model_requested"],
            model_resolved=identity["model_resolved"],
            weights_sha256=identity["weights_sha256"],
            scope_id=scope_id,
            inference_config={
                "imgsz": int(imgsz),
                "conf_threshold": float(conf),
                "iou_threshold": float(iou),
                "device": "cuda:0" if _autocvat.torch.cuda.is_available() else "cpu",
            },
        )
        return img, norm_pred, identity

    def _run_m31_cvat_existing_audit(
        *,
        file_bytes: bytes,
        filename: _autocvat.Optional[str],
        model_name: str,
        image_id: _autocvat.Optional[str],
        conf: float,
        iou: float,
        imgsz: int,
        scope_id: str,
        baseline: str,
        metadata: _autocvat.Any,
        existing_boxes: _autocvat.Any,
        compare_detector: bool,
    ) -> _autocvat.Dict[str, _autocvat.Any]:
        """Audit existing CVAT boxes on an image frame (no fabricated boxes when CVAT is empty)."""
        from m31_core.zip_ingest import _attach_detector_crosscheck_conf, _box_iou, build_prediction_record

        if not file_bytes:
            raise _autocvat.HTTPException(status_code=400, detail="Uploaded image is empty.")
        if isinstance(existing_boxes, str):
            try:
                existing_boxes = _autocvat.json.loads(existing_boxes)
            except Exception as e:
                raise _autocvat.HTTPException(status_code=422, detail=f"Invalid existing_boxes_json: {e}")
        if existing_boxes is None:
            existing_boxes = []
        if not isinstance(existing_boxes, list):
            raise _autocvat.HTTPException(status_code=422, detail="existing_boxes_json must be a JSON array.")

        try:
            img = _autocvat.decode_image_bytes(file_bytes)
        except ValueError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))

        h, w = img.shape[:2]
        img_hash = _autocvat.hashlib.sha256(file_bytes).hexdigest()
        resolved_id = str(image_id) if image_id is not None else (_autocvat.Path(filename).stem if filename else img_hash[:12])

        norm_raw_inputs: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]] = []
        explicit_confs: _autocvat.Dict[str, float] = {}
        for idx, box in enumerate(existing_boxes):
            if not isinstance(box, dict):
                continue
            xyxy = box.get("xyxy") or box.get("points") or box.get("bbox")
            if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
                continue
            bid = str(box.get("box_id") or f"cvat_{box.get('cvat_shape_id', idx)}")
            raw_conf = box.get("confidence")
            if raw_conf is not None:
                try:
                    cval = float(raw_conf)
                    explicit_confs[bid] = cval / 100.0 if cval > 1.0 else max(0.0, min(1.0, cval))
                except (TypeError, ValueError):
                    raw_conf = None
            norm_raw_inputs.append(
                {
                    "box_id": bid,
                    "xyxy": [float(v) for v in xyxy],
                    "confidence": raw_conf,
                    "label": box.get("label") or box.get("class_canonical") or box.get("class_original") or "unknown",
                }
            )

        norm_pred, had_missing_conf, dropped_invalid = build_prediction_record(
            image_id=resolved_id,
            image_hash=img_hash,
            width=int(w),
            height=int(h),
            raw_boxes=norm_raw_inputs,
            scope_id=scope_id,
            model_requested="cvat_existing_annotations",
            model_resolved="cvat_existing_annotations",
            weights_sha256="0" * 64,
        )

        input_reasons: _autocvat.List[str] = []
        if dropped_invalid:
            input_reasons.append(f"cvat_invalid_boxes_dropped:{dropped_invalid}")

        identity: _autocvat.Dict[str, _autocvat.Any] = {
            "model_requested": "cvat_existing_annotations",
            "model_resolved": "cvat_existing_annotations",
            "weights_sha256": "0" * 64,
        }
        detector_comparison: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Any]] = None
        detector_scored_classes: _autocvat.Dict[str, str] = {}
        if compare_detector:
            _, det_pred, det_identity = _autocvat._infer_normalized_from_image_bytes(
                file_bytes,
                model_name=model_name,
                scope_id=scope_id,
                image_id=resolved_id,
                filename=filename,
                conf=conf,
                iou=iou,
                imgsz=imgsz,
            )
            identity = det_identity
            if had_missing_conf and norm_pred["boxes"]:
                detector_scored_classes = _attach_detector_crosscheck_conf(norm_pred, det_pred)
                for box in norm_pred["boxes"]:
                    if box["box_id"] in explicit_confs:
                        box["confidence"] = round(explicit_confs[box["box_id"]], 6)
                input_reasons.append("detector_crosscheck_confidence")

            missing_candidates: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]] = []
            det_boxes = det_pred.get("boxes", [])
            for m_idx, db in enumerate(det_boxes):
                best_iou = max((_box_iou(db["xyxy"], cb["xyxy"]) for cb in norm_pred["boxes"]), default=0.0)
                if best_iou < 0.45:
                    missing_candidates.append(
                        {
                            "box_id": f"miss_{m_idx}",
                            "xyxy": db["xyxy"],
                            "confidence": db["confidence"],
                            "class_canonical": db["class_canonical"],
                        }
                    )
            detector_comparison = {
                "detector_model": det_identity["model_resolved"],
                "n_cvat_boxes": len(norm_pred["boxes"]),
                "n_detector_boxes": len(det_boxes),
                "matched_count": len(det_boxes) - len(missing_candidates),
                "missing_candidates": missing_candidates,
            }
            if missing_candidates:
                input_reasons.append(f"detector_missing_candidates:{len(missing_candidates)}")
        elif had_missing_conf and norm_pred["boxes"]:
            input_reasons.append("prelabel_confidence_missing_default_0.55")

        px_stats = None
        if str(baseline or "").lower() in ("r2", "ml"):
            from m31_core.features import extract_image_quality_proxies

            px_stats = extract_image_quality_proxies(img)
        try:
            audit = _autocvat.estimate_and_route(
                norm_pred,
                image_metadata=metadata,
                baseline=baseline,
                input_reasons=input_reasons,
                image_stats=px_stats,
            )
        except _autocvat.GroundTruthForbiddenError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))
        except (ValueError, TypeError) as e:
            raise _autocvat.HTTPException(status_code=422, detail=str(e))

        resp: _autocvat.Dict[str, _autocvat.Any] = {
            "status": "success",
            "audit_mode": "cvat_existing",
            "confidence_sources": {
                box["box_id"]: (
                    "cvat" if box["box_id"] in explicit_confs
                    else "detector_overlap" if box["box_id"] in detector_scored_classes
                    else "fallback"
                )
                for box in norm_pred["boxes"]
            },
            "detector_overlap_labels": {
                box_id: label for box_id, label in detector_scored_classes.items() if box_id not in explicit_confs
            },
            "model_identity": identity,
            "prediction": norm_pred,
            "m31_audit": audit,
        }
        if detector_comparison is not None:
            resp["detector_comparison"] = detector_comparison
        return resp

    def _run_m31_image_bytes_audit(
        *,
        file_bytes: bytes,
        filename: _autocvat.Optional[str],
        model_name: str,
        image_id: _autocvat.Optional[str],
        conf: float,
        iou: float,
        imgsz: int,
        scope_id: str,
        export_xml: bool,
        baseline: str,
        metadata: _autocvat.Any,
        audit_mode: str = "detector",
        existing_boxes: _autocvat.Optional[_autocvat.Any] = None,
        compare_detector: bool = False,
    ) -> _autocvat.Dict[str, _autocvat.Any]:
        """Shared fail-closed inference + M31 audit path for multipart and HTTPS extension proxy uploads."""
        if str(audit_mode or "detector").strip().lower() == "cvat_existing":
            return _autocvat._run_m31_cvat_existing_audit(
                file_bytes=file_bytes,
                filename=filename,
                model_name=model_name,
                image_id=image_id,
                conf=conf,
                iou=iou,
                imgsz=imgsz,
                scope_id=scope_id,
                baseline=baseline,
                metadata=metadata,
                existing_boxes=existing_boxes,
                compare_detector=compare_detector,
            )

        img, norm_pred, identity = _autocvat._infer_normalized_from_image_bytes(
            file_bytes,
            model_name=model_name,
            scope_id=scope_id,
            image_id=image_id,
            filename=filename,
            conf=conf,
            iou=iou,
            imgsz=imgsz,
        )
        resolved_id = norm_pred["image_id"]
        px_stats = None
        if str(baseline or "").lower() in ("r2", "ml"):
            from m31_core.features import extract_image_quality_proxies

            px_stats = extract_image_quality_proxies(img)
        try:
            audit = _autocvat.estimate_and_route(
                norm_pred,
                image_metadata=metadata,
                baseline=baseline,
                image_stats=px_stats,
            )
        except _autocvat.GroundTruthForbiddenError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))
        except (ValueError, TypeError) as e:
            raise _autocvat.HTTPException(status_code=422, detail=str(e))
        resp: _autocvat.Dict[str, _autocvat.Any] = {
            "status": "success",
            "audit_mode": "detector",
            "model_identity": identity,
            "prediction": norm_pred,
            "m31_audit": audit,
        }
        if export_xml:
            resp["cvat_xml"] = _autocvat.build_cvat_xml([norm_pred], core_outputs={resolved_id: audit}, respect_routes=True)
        return resp

    return {
        "_infer_normalized_from_image_bytes": _infer_normalized_from_image_bytes,
        "_run_m31_cvat_existing_audit": _run_m31_cvat_existing_audit,
        "_run_m31_image_bytes_audit": _run_m31_image_bytes_audit,
    }
