"""api.routes.audit: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    @_autocvat.app.post("/m31/audit")
    async def m31_audit_endpoint(
        request: _autocvat.Request,
        file: _autocvat.Optional[_autocvat.UploadFile] = _autocvat.File(None),
        model_name: str = _autocvat.Form("yolo11n.pt"),
        image_id: _autocvat.Optional[str] = _autocvat.Form(None),
        conf: float = _autocvat.Form(0.25),
        iou: float = _autocvat.Form(0.65),
        imgsz: int = _autocvat.Form(640),
        scope_id: str = _autocvat.Form("coco7_bdd10_fallback"),
        export_xml: bool = _autocvat.Form(False),
        baseline: str = _autocvat.Form('B1'),
        image_metadata: _autocvat.Optional[str] = _autocvat.Form(None),
        audit_mode: str = _autocvat.Form("detector"),
        existing_boxes_json: _autocvat.Optional[str] = _autocvat.Form(None),
        compare_detector: bool = _autocvat.Form(False),
    ):
        """M31 pre-label audit endpoint.

        Accepts:
          1) JSON matching m31.inference_request.v1 (strictly rejects GT fields with HTTP 400)
          2) JSON with image_base64 (from HTTPS Extension Proxy smartFetch) -> detector or cvat_existing audit
          3) Multipart image upload -> detector or cvat_existing audit -> m31_core audit
        """
        if file is None:
            try:
                body = await request.json()
            except Exception:
                raise _autocvat.HTTPException(status_code=400, detail="Provide either multipart 'file', 'image_base64' JSON, or m31.inference_request.v1 JSON payload.")
            try:
                _autocvat.reject_ground_truth(body)
            except _autocvat.GroundTruthForbiddenError as e:
                raise _autocvat.HTTPException(status_code=400, detail=str(e))

            if isinstance(body, dict) and "image_base64" in body and "prediction" not in body:
                raw_b64 = str(body.get("image_base64") or "")
                if "," in raw_b64 and raw_b64.strip().lower().startswith("data:"):
                    raw_b64 = raw_b64.split(",", 1)[1]
                try:
                    decoded_bytes = _autocvat.base64.b64decode(raw_b64, validate=True)
                except Exception as e:
                    raise _autocvat.HTTPException(status_code=400, detail=f"Invalid image_base64 payload: {e}")
                meta_val = body.get("image_metadata")
                if isinstance(meta_val, str):
                    try:
                        meta_val = _autocvat.json.loads(meta_val)
                    except Exception as e:
                        raise _autocvat.HTTPException(status_code=422, detail=f"Invalid image_metadata JSON: {e}")
                try:
                    req_conf = float(body.get("conf", conf))
                    req_iou = float(body.get("iou", iou))
                    req_imgsz = int(body.get("imgsz", imgsz))
                except (TypeError, ValueError) as e:
                    raise _autocvat.HTTPException(status_code=422, detail=f"Invalid numeric inference parameter: {e}")
                raw_existing = body.get("existing_boxes") if body.get("existing_boxes") is not None else body.get("existing_boxes_json")
                return _autocvat._run_m31_image_bytes_audit(
                    file_bytes=decoded_bytes,
                    filename=body.get("filename"),
                    model_name=str(body.get("model_name") or model_name),
                    image_id=body.get("image_id"),
                    conf=req_conf,
                    iou=req_iou,
                    imgsz=req_imgsz,
                    scope_id=str(body.get("scope_id") or scope_id),
                    export_xml=bool(body.get("export_xml", export_xml)),
                    baseline=str(body.get("baseline") or baseline),
                    metadata=meta_val,
                    audit_mode=str(body.get("audit_mode") or audit_mode),
                    existing_boxes=raw_existing,
                    compare_detector=bool(body.get("compare_detector", compare_detector)),
                )

            try:
                _autocvat.validate_inference_request(body)
            except _autocvat.GroundTruthForbiddenError as e:
                raise _autocvat.HTTPException(status_code=400, detail=str(e))
            except (ValueError, TypeError, AttributeError) as e:
                raise _autocvat.HTTPException(status_code=422, detail=str(e))

            pred = body["prediction"]
            if body.get('image_id') != pred.get('image_id') or body.get('image_width') != pred.get('image_width') or body.get('image_height') != pred.get('image_height'):
                raise _autocvat.HTTPException(status_code=422, detail='Request image identity/dimensions must match prediction.')
            try:
                audit = _autocvat.estimate_and_route(pred, image_metadata=body.get('image_metadata'), baseline=body.get('baseline'))
            except _autocvat.GroundTruthForbiddenError as e:
                raise _autocvat.HTTPException(status_code=400, detail=str(e))
            except ValueError as e:
                raise _autocvat.HTTPException(status_code=422, detail=str(e))
            return {"status": "success", "prediction": pred, "m31_audit": audit}

        file_bytes = await file.read()
        try:
            metadata = _autocvat.json.loads(image_metadata) if image_metadata is not None else None
        except Exception as e:
            raise _autocvat.HTTPException(status_code=422, detail=f"Invalid image_metadata JSON: {e}")
        return _autocvat._run_m31_image_bytes_audit(
            file_bytes=file_bytes,
            filename=file.filename,
            model_name=model_name,
            image_id=image_id,
            conf=conf,
            iou=iou,
            imgsz=imgsz,
            scope_id=scope_id,
            export_xml=export_xml,
            baseline=baseline,
            metadata=metadata,
            audit_mode=audit_mode,
            existing_boxes=existing_boxes_json,
            compare_detector=compare_detector,
        )

    return {
        "m31_audit_endpoint": m31_audit_endpoint,
    }
