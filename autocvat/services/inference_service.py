"""BBox inference and mapping, shared by the API and batch adapters."""


def bind(_autocvat):
    def execute_model_inference(
        img: _autocvat.np.ndarray, model_name: str, task: str = "detect",
        conf: float = 0.20, iou: float = 0.65, imgsz: int = 1280,
        minimize_points: bool = True, frame_number: int = 0,
        parsed_mapping: _autocvat.Dict[int, int] = None,
        name_to_cvat_id: _autocvat.Dict[str, int] = None,
        guideline_rules: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Any]] = None,
    ) -> _autocvat.Dict[str, _autocvat.Any]:
        _autocvat.require_model_feature(model_name, task)
        parsed_mapping = parsed_mapping or {}
        name_to_cvat_id = name_to_cvat_id or {}
        rules = guideline_rules or {}
        img_h, img_w = img.shape[:2]
        try:
            model = _autocvat.load_model(model_name, strict=True)
        except _autocvat.ModelWeightsNotFoundError as error:
            raise _autocvat.HTTPException(status_code=404, detail={"error_code": "MODEL_WEIGHTS_NOT_FOUND",
                "model_requested": model_name, "installed_models": _autocvat.get_installed_models(),
                "message": str(error)}) from error
        except _autocvat.ModelIdentityMismatchError as error:
            raise _autocvat.HTTPException(status_code=409, detail=str(error)) from error
        _autocvat.require_model_feature(model_name, getattr(model, "task", "detect"))
        started = _autocvat.time.time()
        try:
            prediction = model.predict(source=img, conf=conf, iou=iou, imgsz=imgsz, verbose=False)[0]
        except Exception as error:
            raise RuntimeError(f"Inference failed with model '{model_name}': {error}") from error
        ended = _autocvat.time.time()
        detections = []
        names = getattr(model, "names", {})
        identity = _autocvat.get_cached_model_identity(model_name)
        if getattr(prediction, "boxes", None) is not None:
            boxes = prediction.boxes.xyxy.cpu().numpy()
            scores = prediction.boxes.conf.cpu().numpy()
            classes = prediction.boxes.cls.cpu().numpy().astype(int)
            for box, score, cls_id in zip(boxes, scores, classes):
                cls_id = int(cls_id)
                original_name = str(names.get(cls_id, "")).lower()
                name, _ = _autocvat.canonicalize_class_name(original_name, scope_id="bdd10",
                    weights_sha256=identity.get("weights_sha256", ""))
                label_id = _autocvat.resolve_cvat_label_id(name, cls_id, parsed_mapping,
                    name_to_cvat_id, is_coco="vinai" not in model_name)
                if label_id is None:
                    continue
                x1, y1, x2, y2 = map(float, box[:4])
                x1, x2 = [max(0.0, min(float(img_w), x)) for x in (x1, x2)]
                y1, y2 = [max(0.0, min(float(img_h), y)) for y in (y1, y2)]
                if x2 <= x1 or y2 <= y1 or (x2-x1)*(y2-y1) < rules.get("min_box_area", 0):
                    continue
                detections.append({"box": [x1, y1, x2, y2],
                    "conf": round(float(score), 3), "cls_id": cls_id,
                    "detected_name": name, "label_name": name or f"class_{cls_id}",
                    "class_original": original_name, "raw_confidence": float(score),
                    "cvat_label_id": label_id})
        # predict() already performs detector NMS. Legacy vehicle merging can change
        # class/geometry and remove small objects, corrupting later PAL TP/FP targets.
        enriched = _autocvat.calculate_attributes(detections, img_w, img_h, border_margin=rules.get("border_margin", 3.0))
        shapes = [{"type": "rectangle", "frame": frame_number, "label_id": d["cvat_label_id"],
            "label_name": d["label_name"], "confidence": int(d["conf"]*100), "points": d["box"],
            "class_original": d["class_original"], "detector_class_id": d["cls_id"],
            "raw_confidence": d["raw_confidence"],
            "occluded": d["occluded"], "occluded_level": d["occluded_level"],
            "truncated": d["truncated"], "can_review": d["can_review"],
            "attributes": [], "source": "manual"} for d in enriched]
        return {"status": "success", "frame_number": frame_number, "image_width": img_w, "image_height": img_h,
            "detected_count": len(shapes), "model_used": model_name, "model_identity": identity,
            "inference_config": {"conf": conf, "iou": iou, "imgsz": imgsz,
                "min_box_area": rules.get("min_box_area", 0)},
            "timing": {"inference_ms": round((ended-started)*1000, 1)}, "shapes": shapes}

    def parse_label_mapping_data(label_mapping: _autocvat.Any):
        parsed_mapping: _autocvat.Dict[int, int] = {}
        name_to_cvat_id: _autocvat.Dict[str, int] = {}
        if not label_mapping:
            return parsed_mapping, name_to_cvat_id

        try:
            if isinstance(label_mapping, str):
                mapping_data = _autocvat.json.loads(label_mapping)
            else:
                mapping_data = label_mapping

            if isinstance(mapping_data, list):
                for item in mapping_data:
                    if not isinstance(item, dict):
                        raise ValueError("label_mapping entries must be objects")
                    if item.get("enabled", True):
                        y_cls = item.get("yolo_cls")
                        cvat_id = item.get("cvat_id") if item.get("cvat_id") is not None else item.get("id")
                        c_name = item.get("name", "").lower().strip()
                        if cvat_id is None or (not c_name and y_cls is None):
                            raise ValueError("each enabled mapping needs a CVAT ID and a name or detector class ID")
                        if cvat_id is not None:
                            try:
                                cvat_id = int(cvat_id)
                                if cvat_id <= 0:
                                    raise ValueError("CVAT label IDs must be positive")
                                if c_name:
                                    name_to_cvat_id[c_name] = cvat_id
                                if y_cls is not None:
                                    y_cls = int(y_cls)
                                    if y_cls < 0:
                                        raise ValueError("detector class IDs must be non-negative")
                                    parsed_mapping[y_cls] = cvat_id
                            except (ValueError, TypeError) as error:
                                raise ValueError("label_mapping contains an invalid class or label ID") from error
            elif isinstance(mapping_data, dict):
                for k, v in mapping_data.items():
                    k_str = str(k).strip()
                    v_str = str(v).strip()
                    if not k_str.isdigit() and v_str.isdigit():
                        name_to_cvat_id[k_str.lower()] = int(v_str)
                    elif k_str.isdigit() and v_str.isdigit():
                        cvat_id = int(k_str)
                        y_cls = int(v_str)
                        parsed_mapping[y_cls] = cvat_id
                    elif v_str.isdigit():
                        name_to_cvat_id[k_str.lower()] = int(v_str)
                    else:
                        raise ValueError("label_mapping contains an invalid label ID")
            else:
                raise ValueError("label_mapping must be a JSON object or array")
        except Exception as e:
            raise _autocvat.HTTPException(status_code=422, detail=f"Invalid label_mapping: {e}") from e

        return parsed_mapping, name_to_cvat_id


    return {"execute_model_inference": execute_model_inference, "parse_label_mapping_data": parse_label_mapping_data}
