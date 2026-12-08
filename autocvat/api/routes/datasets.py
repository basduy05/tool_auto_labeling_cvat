"""api.routes.datasets: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    @_autocvat.app.get("/m31/dataset/{batch_id}/frames/{frame}")
    def m31_dataset_frame_report(batch_id: str, frame: int, request: _autocvat.Request):
        from autocvat.api.security import require_local_client
        require_local_client(request)
        return _autocvat._job_frame_report(_autocvat._get_hub_batch_or_404(batch_id), frame)

    @_autocvat.app.post("/m31/telemetry/convert")
    async def m31_telemetry_convert(request: _autocvat.Request):
        """Aggregate raw autocvat.m31.telemetry.v1 events into 5-stage m31.pilot_telemetry.v1."""
        from m31_core.telemetry import build_pilot_telemetry_records

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        events = body.get("events")
        if not isinstance(events, list):
            raise _autocvat.HTTPException(status_code=422, detail="Field 'events' must be a list.")

        records = build_pilot_telemetry_records(
            events,
            autocvat_version=str(body.get("autocvat_version") or _autocvat.get_current_version()),
            default_detector_id=str(body.get("default_detector_id") or "bdd10_best.pt"),
            default_policy_id=str(body.get("default_policy_id") or "policy_r2_v1_tune_locked"),
            default_widget_sha256=body.get("widget_bundle_sha256"),
            qc_ms_by_session_image=body.get("qc_ms_by_session_image"),
            rework_ms_by_session_image=body.get("rework_ms_by_session_image"),
        )
        jsonl_text = "\n".join(_autocvat.json.dumps(r, ensure_ascii=False) for r in records) + ("\n" if records else "")
        return {
            "status": "success",
            "schema_version": "m31.pilot_telemetry.v1",
            "count": len(records),
            "records": records,
            "jsonl": jsonl_text,
        }

    @_autocvat.app.post("/m31/dataset/upload_audit")
    async def m31_dataset_upload_audit(
        file: _autocvat.UploadFile = _autocvat.File(...),
        model_name: str = _autocvat.Form("weights/bdd10_best.pt"),
        scope_id: str = _autocvat.Form("bdd10"),
        baseline: str = _autocvat.Form("r2"),
        prelabel_mode: str = _autocvat.Form("auto"),
        cross_check: bool = _autocvat.Form(False),
        qa_budget_pct: float = _autocvat.Form(20.0),
        conf: float = _autocvat.Form(0.25),
        iou: float = _autocvat.Form(0.65),
        imgsz: int = _autocvat.Form(640),
        default_metadata: _autocvat.Optional[str] = _autocvat.Form(None),
    ):
        """Upload a dataset .zip (images ± CVAT XML/YOLO/COCO prelabels), run M31 audit & cache session."""
        from m31_core.batch_audit import render_executive_html_report, render_qa_queue_csv, run_batch_m31_audit
        from m31_core.zip_ingest import ingest_dataset_zip

        parsed_meta = None
        if default_metadata and default_metadata.strip():
            try:
                parsed_meta = _autocvat.json.loads(default_metadata)
                _autocvat.reject_ground_truth(parsed_meta)
            except _autocvat.GroundTruthForbiddenError as e:
                raise _autocvat.HTTPException(status_code=400, detail=str(e))
            except Exception as e:
                raise _autocvat.HTTPException(status_code=422, detail=f"Invalid default_metadata JSON: {e}")

        zip_bytes = await file.read()
        batch_id = f"b_{int(_autocvat.time.time())}_{_autocvat.uuid.uuid4().hex[:8]}"
        batch_dir = _autocvat._M31_HUB_ROOT / batch_id
        batch_dir.mkdir(parents=True, exist_ok=True)

        # Pre-verify requested model identity only if detector inference may run
        cached_identity: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Any]] = None
        if prelabel_mode in ("auto", "detector") or cross_check:
            try:
                _, cached_identity = await _autocvat.run_in_threadpool(lambda: _autocvat.load_model_with_identity(model_name, strict=True))
            except _autocvat.ModelWeightsNotFoundError as e:
                if prelabel_mode == "detector" or cross_check:
                    raise _autocvat.HTTPException(status_code=404, detail=str(e))
            except ValueError as e:
                raise _autocvat.HTTPException(status_code=400, detail=str(e))

        def _detect_ingested(im_obj):
            _, norm_pred, _ = _autocvat._infer_normalized_from_image_bytes(
                im_obj.abs_path.read_bytes(),
                model_name=model_name,
                scope_id=scope_id,
                image_id=im_obj.image_id,
                filename=im_obj.file_name,
                conf=conf,
                iou=iou,
                imgsz=imgsz,
                cached_identity=cached_identity,
            )
            return norm_pred

        def _run_pipeline():
            ingest = ingest_dataset_zip(
                zip_bytes,
                batch_dir / "extracted",
                scope_id=scope_id,
                prelabel_mode=prelabel_mode,
                detector_fn=_detect_ingested if (cached_identity is not None or prelabel_mode == "detector") else None,
                cross_check_detector=cross_check,
                default_metadata=parsed_meta,
            )
            items_input = []
            image_bytes_by_id: _autocvat.Dict[str, bytes] = {}
            for im in ingest.images:
                if im.corrupt or im.image_id not in ingest.predictions_by_image:
                    continue
                image_bytes_by_id[im.image_id] = im.abs_path.read_bytes()
                reasons = []
                if im.image_id in ingest.confidence_missing_images and not cross_check:
                    reasons.append("prelabel_confidence_missing_default_0.55")
                items_input.append(
                    {
                        "image_id": im.image_id,
                        "file_name": im.file_name,
                        "rel_path": im.rel_path,
                        "abs_path": im.abs_path,
                        "prediction": ingest.predictions_by_image[im.image_id],
                        "metadata": im.metadata,
                        "input_reasons": reasons,
                    }
                )
            audit_bundle = run_batch_m31_audit(
                items_input,
                baseline=baseline,
                qa_budget_pct=qa_budget_pct,
                extra_warnings=ingest.warnings,
            )
            audit_bundle["summary"]["detected_format"] = ingest.detected_format
            audit_bundle["summary"]["corrupt_images_count"] = len(ingest.corrupt_images)
            audit_bundle["summary"]["duplicate_groups_count"] = len(ingest.duplicate_hashes)
            return ingest, audit_bundle, image_bytes_by_id

        try:
            ingest, audit_bundle, image_bytes_by_id = await _autocvat.run_in_threadpool(_run_pipeline)
        except _autocvat.GroundTruthForbiddenError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))
        except ValueError as e:
            raise _autocvat.HTTPException(status_code=422, detail=str(e))

        dataset_title = _autocvat.Path(file.filename or "Dataset").stem
        html_report = render_executive_html_report(dataset_title, audit_bundle)
        (batch_dir / "summary.json").write_text(_autocvat.json.dumps(audit_bundle["summary"], indent=2, ensure_ascii=False), encoding="utf-8")
        (batch_dir / "qa_queue.csv").write_text(render_qa_queue_csv(audit_bundle["qa_queue"]), encoding="utf-8")
        (batch_dir / "report.html").write_text(html_report, encoding="utf-8")

        _autocvat._M31_HUB_BATCHES[batch_id] = {
            "batch_id": batch_id,
            "dataset_name": dataset_title,
            "scope_id": scope_id,
            "batch_dir": batch_dir,
            "audit_bundle": audit_bundle,
            "image_bytes_by_id": image_bytes_by_id,
            "html_report": html_report,
        }
        return _autocvat._serialize_batch_preview(
            batch_id,
            audit_bundle,
            extra={
                "dataset_name": dataset_title,
                "detected_format": ingest.detected_format,
                "corrupt_images": ingest.corrupt_images,
                "duplicate_groups": len(ingest.duplicate_hashes),
            },
        )

    @_autocvat.app.post("/m31/dataset/split_plan")
    async def m31_dataset_split_plan(request: _autocvat.Request):
        """Preview how an audited batch will be partitioned into CVAT Tasks/Jobs."""
        from m31_core.cvat_bridge import plan_cvat_split

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        entry = _autocvat._get_hub_batch_or_404(str(body.get("batch_id") or ""))
        try:
            plan = plan_cvat_split(
                entry["audit_bundle"]["items"],
                strategy=str(body.get("strategy") or "by_route"),
                segment_size=int(body.get("segment_size") or 50),
                num_jobs=int(body.get("num_jobs") or 3),
                hybrid_filter=bool(body.get("hybrid_filter", True)),
                dataset_name=str(body.get("dataset_name") or entry["dataset_name"]),
            )
        except ValueError as e:
            raise _autocvat.HTTPException(status_code=422, detail=str(e))
        return {"status": "success", "batch_id": entry["batch_id"], "split_plan": plan}

    @_autocvat.app.post("/m31/dataset/split_push_cvat")
    async def m31_dataset_split_push_cvat(request: _autocvat.Request):
        """Split audited dataset by M31 strategy and push directly into CVAT via REST API."""
        from m31_core.cvat_bridge import plan_cvat_split, push_split_plan_to_cvat

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        entry = _autocvat._get_hub_batch_or_404(str(body.get("batch_id") or ""))
        cvat_url = str(body.get("cvat_url") or "http://localhost:8080").strip()
        token = str(body.get("token") or "").strip()
        if not token:
            raise _autocvat.HTTPException(status_code=422, detail="CVAT API token is required to push tasks.")
        if not entry.get("image_bytes_by_id"):
            raise _autocvat.HTTPException(status_code=400, detail="Batch contains no uploaded raw image bytes to push.")

        plan = plan_cvat_split(
            entry["audit_bundle"]["items"],
            strategy=str(body.get("strategy") or "by_route"),
            segment_size=int(body.get("segment_size") or 50),
            num_jobs=int(body.get("num_jobs") or 3),
            hybrid_filter=bool(body.get("hybrid_filter", True)),
            dataset_name=str(body.get("dataset_name") or entry["dataset_name"]),
        )
        try:
            cvat_res = await _autocvat.run_in_threadpool(
                push_split_plan_to_cvat,
                cvat_url=cvat_url,
                token=token,
                project_name=str(body.get("project_name") or f"M31_{entry['dataset_name']}"),
                split_plan=plan,
                items=entry["audit_bundle"]["items"],
                image_bytes_by_id=entry["image_bytes_by_id"],
                scope_id=entry.get("scope_id") or "bdd10",
                segment_size_per_task=int(body.get("segment_size_per_task") or 0),
                attach_tags=bool(body.get("attach_tags", True)),
            )
        except Exception as e:
            raise _autocvat.HTTPException(status_code=502, detail=f"CVAT push failed: {e}")

        return {"status": "success", "batch_id": entry["batch_id"], "split_plan": plan, "cvat": cvat_res}

    @_autocvat.app.get("/m31/dataset/{batch_id}/export")
    def m31_dataset_export(
        batch_id: str,
        format: str = "html",
        strategy: str = "by_route",
        segment_size: int = 50,
        num_jobs: int = 3,
        hybrid_filter: bool = True,
    ):
        """Download Executive HTML Report, QA Queue CSV, Summary JSON, or Split CVAT XML ZIP."""
        from m31_core.batch_audit import render_qa_queue_csv
        from m31_core.cvat_bridge import build_split_xml_zip, plan_cvat_split

        entry = _autocvat._get_hub_batch_or_404(batch_id)
        fmt = format.lower().strip()
        bundle = entry["audit_bundle"]
        name = entry["dataset_name"]

        if fmt == "html":
            return _autocvat.HTMLResponse(
                content=entry["html_report"],
                headers={"Content-Disposition": f'attachment; filename="{name}_m31_report.html"'},
            )
        if fmt == "csv":
            return _autocvat.Response(
                content=render_qa_queue_csv(bundle["qa_queue"]),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{name}_qa_queue.csv"'},
            )
        if fmt == "json":
            return _autocvat.Response(
                content=_autocvat.json.dumps(bundle["summary"], indent=2, ensure_ascii=False),
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{name}_summary.json"'},
            )
        if fmt == "split_xml_zip":
            plan = plan_cvat_split(
                bundle["items"],
                strategy=strategy,
                segment_size=segment_size,
                num_jobs=num_jobs,
                hybrid_filter=hybrid_filter,
                dataset_name=name,
            )
            zip_bytes = build_split_xml_zip(bundle["items"], plan, bundle["qa_queue"])
            return _autocvat.Response(
                content=zip_bytes,
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{name}_split_cvat_xml.zip"'},
            )
        raise _autocvat.HTTPException(status_code=422, detail=f"Unsupported export format '{format}'.")

    @_autocvat.app.post("/m31/cvat/audit_task")
    async def m31_cvat_audit_task(request: _autocvat.Request):
        """Fetch an entire existing CVAT Task or Job via REST API and audit its pre-labels."""
        from m31_core.batch_audit import render_executive_html_report
        from m31_core.cvat_bridge import fetch_and_audit_cvat_target

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        try:
            _autocvat.reject_ground_truth(body)
        except _autocvat.GroundTruthForbiddenError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))

        cvat_url = str(body.get("cvat_url") or "http://localhost:8080").strip()
        token = str(body.get("token") or "").strip()
        task_id = int(body["task_id"]) if body.get("task_id") is not None else None
        job_id = int(body["job_id"]) if body.get("job_id") is not None else None
        if not token:
            raise _autocvat.HTTPException(status_code=422, detail="CVAT API token is required.")
        if task_id is None and job_id is None:
            raise _autocvat.HTTPException(status_code=422, detail="Provide 'task_id' or 'job_id'.")

        scope_id = str(body.get("scope_id") or "bdd10")
        model_name = str(body.get("model_name") or "weights/bdd10_best.pt")
        cross_check = bool(body.get("cross_check", False))
        cached_identity: _autocvat.Optional[_autocvat.Dict[str, _autocvat.Any]] = None
        if cross_check:
            _, cached_identity = await _autocvat.run_in_threadpool(lambda: _autocvat.load_model_with_identity(model_name, strict=True))

        def _det_bytes(image_id: str, img_bytes: bytes, _w: int, _h: int):
            _, norm_pred, _ = _autocvat._infer_normalized_from_image_bytes(
                img_bytes,
                model_name=model_name,
                scope_id=scope_id,
                image_id=image_id,
                conf=float(body.get("conf", 0.25)),
                iou=float(body.get("iou", 0.65)),
                imgsz=int(body.get("imgsz", 640)),
                cached_identity=cached_identity,
            )
            return norm_pred

        try:
            res = await _autocvat.run_in_threadpool(
                fetch_and_audit_cvat_target,
                cvat_url=cvat_url,
                token=token,
                task_id=task_id,
                job_id=job_id,
                scope_id=scope_id,
                baseline=str(body.get("baseline") or "r2"),
                qa_budget_pct=float(body.get("qa_budget_pct") or 20.0),
                default_metadata=body.get("default_metadata"),
                detector_fn_bytes=_det_bytes if cross_check else None,
                cross_check_detector=cross_check,
            )
        except Exception as e:
            raise _autocvat.HTTPException(status_code=502, detail=f"CVAT task audit failed: {e}")

        batch_id = f"cvat_t{res['task_id']}_{_autocvat.uuid.uuid4().hex[:6]}"
        title = res.get("task_name") or f"CVAT_Task_{res['task_id']}"
        html_report = render_executive_html_report(title, res)
        _autocvat._M31_HUB_BATCHES[batch_id] = {
            "batch_id": batch_id,
            "dataset_name": title,
            "scope_id": scope_id,
            "batch_dir": None,
            "audit_bundle": res,
            "image_bytes_by_id": {},
            "html_report": html_report,
            "frame_lookup": res["frame_lookup"],
            "cvat_url": res["cvat_url"],
            "task_id": res["task_id"],
        }
        return _autocvat._serialize_batch_preview(
            batch_id,
            res,
            extra={
                "task_id": res["task_id"],
                "task_name": res.get("task_name"),
                "task_url": res.get("task_url"),
                "jobs_audited": res.get("jobs_audited"),
                "frame_lookup": res["frame_lookup"],
            },
        )

    @_autocvat.app.post("/m31/cvat/apply_tags")
    async def m31_cvat_apply_tags(request: _autocvat.Request):
        """Apply M31 frame tags (m31:full/hybrid/manual/qc-required/zero-box) onto CVAT frames without altering boxes."""
        from m31_core.cvat_bridge import apply_cvat_tags

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        entry = _autocvat._get_hub_batch_or_404(str(body.get("batch_id") or ""))
        cvat_url = str(body.get("cvat_url") or entry.get("cvat_url") or "http://localhost:8080").strip()
        token = str(body.get("token") or "").strip()
        task_id = int(body.get("task_id") or entry.get("task_id") or 0)
        if not token or not task_id:
            raise _autocvat.HTTPException(status_code=422, detail="Provide 'token' and 'task_id'.")

        frame_lookup = entry.get("frame_lookup") or {}
        locs = []
        for it in entry["audit_bundle"]["items"]:
            loc = frame_lookup.get(it.image_id)
            if loc:
                locs.append((int(loc["job_id"]), int(loc["frame"]), list(it.tags)))
        try:
            res = await _autocvat.run_in_threadpool(
                apply_cvat_tags,
                cvat_url=cvat_url,
                token=token,
                task_id=task_id,
                items_with_location=locs,
            )
        except Exception as e:
            raise _autocvat.HTTPException(status_code=502, detail=f"Apply CVAT tags failed: {e}")
        return {"status": "success", **res}

    @_autocvat.app.post("/m31/job/audit_batch")
    async def m31_job_audit_batch(request: _autocvat.Request):
        """Audit existing annotations of the active CVAT Job submitted directly by the browser widget."""
        from m31_core.batch_audit import run_batch_m31_audit
        from m31_core.zip_ingest import DEFAULT_MISSING_CONFIDENCE, build_prediction_record

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        try:
            _autocvat.reject_ground_truth(body)
        except _autocvat.GroundTruthForbiddenError as e:
            raise _autocvat.HTTPException(status_code=400, detail=str(e))

        frames = body.get("frames")
        if not isinstance(frames, list) or not frames:
            raise _autocvat.HTTPException(status_code=422, detail="Field 'frames' must be a non-empty list.")

        scope_id = str(body.get("scope_id") or "bdd10")
        baseline = str(body.get("baseline") or "r2")
        qa_budget_pct = float(body.get("qa_budget_pct") or 20.0)
        default_meta = body.get("default_metadata")

        items_input = []
        seen_frames = set()
        seen_ids = set()
        missing_conf_count = 0
        for f in frames:
            if not isinstance(f, dict):
                continue
            frame_num = int(f.get("frame", 0))
            fname = str(f.get("file_name") or f"frame_{frame_num}.jpg")
            if frame_num < 0 or frame_num in seen_frames:
                raise _autocvat.HTTPException(422, "Số frame phải hợp lệ và duy nhất trong Job.")
            seen_frames.add(frame_num)
            img_id = str(f.get("image_id") or _autocvat.Path(fname).stem or f"frame_{frame_num}")
            while img_id in seen_ids:
                img_id += f"_{frame_num}"
            seen_ids.add(img_id)
            w = int(f.get("image_width") or 1280)
            h = int(f.get("image_height") or 720)
            pred, had_missing, _ = build_prediction_record(
                image_id=img_id,
                image_hash="0" * 64,
                width=w,
                height=h,
                raw_boxes=f.get("boxes") or [],
                scope_id=scope_id,
                model_requested="cvat_widget_existing_boxes",
                model_resolved=f"cvat_job_{body.get('job_id', 'active')}",
                weights_sha256="0" * 64,
            )
            reasons = []
            if had_missing:
                missing_conf_count += 1
                reasons.append("prelabel_confidence_missing_default_0.55")
            items_input.append(
                {
                    "image_id": img_id,
                    "file_name": fname,
                    "rel_path": fname,
                    "prediction": pred,
                    "metadata": f.get("image_metadata") or default_meta,
                    "input_reasons": reasons,
                    "frame": frame_num,
                }
            )

        extra_warn = []
        if missing_conf_count:
            extra_warn.append(
                f"{missing_conf_count} frame(s) have CVAT rectangles without confidence attribute (used flagged default {DEFAULT_MISSING_CONFIDENCE})."
            )

        bundle = await _autocvat.run_in_threadpool(
            run_batch_m31_audit,
            items_input,
            baseline=baseline,
            qa_budget_pct=qa_budget_pct,
            extra_warnings=extra_warn,
        )
        from m31_core.batch_audit import render_executive_html_report

        job_label = str(body.get("job_id") or "active")
        batch_id = f"wjob_{_autocvat.re.sub(r'[^A-Za-z0-9_-]', '', job_label)}_{_autocvat.uuid.uuid4().hex[:6]}"
        title = f"CVAT_Job_{job_label}"
        frame_map = {item["image_id"]: item["frame"] for item in items_input}
        frame_items = {frame_map[item.image_id]: item for item in bundle["items"]}
        _autocvat._M31_HUB_BATCHES[batch_id] = {
            "batch_id": batch_id,
            "job_id": job_label,
            "dataset_name": title,
            "scope_id": scope_id,
            "batch_dir": None,
            "audit_bundle": bundle,
            "image_bytes_by_id": {},
            "html_report": render_executive_html_report(title, bundle),
            "frame_items": frame_items,
        }

        res = _autocvat._serialize_batch_preview(batch_id, bundle)
        for row in res["items"]:
            row["job_id"] = job_label
            row["frame"] = frame_map[row["image_id"]]
            item = frame_items[row["frame"]]
            row["geometry_flags"] = _autocvat._frame_geometry_flags(item)
            row["box_decisions"] = _autocvat._frame_box_decisions(item)
            details = _autocvat._frame_box_details(item)
            triage_pri, actual_err_cnt = _autocvat._frame_triage_priority(item, details)
            row["box_details"] = details
            row["actual_problem_boxes"] = actual_err_cnt
            row["triage_priority"] = triage_pri
        for qrow in res["qa_queue"]:
            qrow["frame"] = frame_map.get(qrow["image_id"], 0)
        return res

    return {
        "m31_dataset_frame_report": m31_dataset_frame_report,
        "m31_telemetry_convert": m31_telemetry_convert,
        "m31_dataset_upload_audit": m31_dataset_upload_audit,
        "m31_dataset_split_plan": m31_dataset_split_plan,
        "m31_dataset_split_push_cvat": m31_dataset_split_push_cvat,
        "m31_dataset_export": m31_dataset_export,
        "m31_cvat_audit_task": m31_cvat_audit_task,
        "m31_cvat_apply_tags": m31_cvat_apply_tags,
        "m31_job_audit_batch": m31_job_audit_batch,
    }
