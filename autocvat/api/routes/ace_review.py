"""ACE review endpoints (/m31/ace/...): evaluate pre-labels from the UI, queue, review state, observed edits,
label report and export. Logic lives in autocvat.services.ace_review; this file only maps HTTP to it."""
from pathlib import Path
from typing import Any, Dict

from autocvat.services import ace_review as AR
from autocvat.services import ops_route_service as OPS


def bind(_autocvat):
    repo_root = Path(_autocvat.ROOT)
    store = AR.Store(repo_root)
    app = _autocvat.app

    def fail(err: AR.ReviewError):
        raise _autocvat.HTTPException(status_code=err.status, detail={"error_code": err.code, "message": err.message})

    async def body_of(request) -> Dict[str, Any]:
        try:
            data = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        return data

    async def call(fn, *args):
        try:
            return await _autocvat.run_in_threadpool(fn, *args)
        except AR.ReviewError as err:
            fail(err)

    @app.get("/m31/ace/profiles")
    async def ace_profiles():
        """Prepared S1 bundle + CLC + policy sets, with their compatibility check result."""
        return {"profiles": await call(AR.profile_summary, repo_root)}

    @app.post("/m31/ace/evaluations")
    async def ace_create(request: _autocvat.Request):
        """Start an evaluation (dataset or current image). Returns at once; poll GET /m31/ace/evaluations/{id}."""
        return await call(store.create, await body_of(request))

    @app.post("/m31/ace/evaluations/import")
    async def ace_import(request: _autocvat.Request):
        """Import an existing ACE scores.jsonl (m31.pal.score.v1 + ace) for review/research reuse."""
        return await call(store.import_scores, await body_of(request))

    @app.get("/m31/ace/evaluations")
    async def ace_list():
        return {"evaluations": await call(store.list)}

    @app.get("/m31/ace/evaluations/{eval_id}")
    async def ace_status(eval_id: str):
        return await call(store.status, eval_id)

    @app.post("/m31/ace/evaluations/{eval_id}/resume")
    async def ace_resume(eval_id: str):
        def go():
            store.start(eval_id)
            return store.status(eval_id)
        return await call(go)

    @app.post("/m31/ace/evaluations/{eval_id}/stop")
    async def ace_stop(eval_id: str):
        return await call(store.stop, eval_id)

    @app.get("/m31/ace/evaluations/{eval_id}/queue")
    async def ace_queue(eval_id: str, request: _autocvat.Request):
        q = dict(request.query_params)
        return await call(AR.queue, store, eval_id, q)

    @app.get("/m31/ace/evaluations/{eval_id}/images/{image_id}")
    async def ace_image(eval_id: str, image_id: str):
        return await call(AR.image_detail, store, eval_id, image_id)

    @app.post("/m31/ace/evaluations/{eval_id}/images/{image_id}/ops-draft")
    async def ace_ops_draft(eval_id: str, image_id: str, request: _autocvat.Request):
        from autocvat.services import ace_review_ops as OPSR
        return await call(OPSR.save_draft, store, eval_id, image_id, await body_of(request))

    @app.delete("/m31/ace/evaluations/{eval_id}/images/{image_id}/ops-draft")
    async def ace_ops_draft_reset(eval_id: str, image_id: str):
        from autocvat.services import ace_review_ops as OPSR
        return await call(OPSR.reset_draft, store, eval_id, image_id)

    @app.post("/m31/ace/evaluations/{eval_id}/review")
    async def ace_review_state(eval_id: str, request: _autocvat.Request):
        return await call(AR.set_review, store, eval_id, await body_of(request))

    @app.post("/m31/ace/evaluations/{eval_id}/events")
    async def ace_event(eval_id: str, request: _autocvat.Request):
        return await call(AR.add_event, store, eval_id, await body_of(request))

    @app.post("/m31/ace/evaluations/{eval_id}/cvat-sync")
    async def ace_cvat_sync(eval_id: str, request: _autocvat.Request):
        """CVAT annotation snapshot for some frames: box<->shape mapping, observed edits, stale scores."""
        return await call(AR.cvat_sync, store, eval_id, await body_of(request))

    @app.get("/m31/ace/evaluations/{eval_id}/work")
    async def ace_work(eval_id: str):
        return await call(AR.work_log, store, eval_id)

    @app.get("/m31/ace/evaluations/{eval_id}/correction")
    async def ace_correction_summary(eval_id: str):
        return await call(AR.correction_summary, store, eval_id)

    @app.post("/m31/ace/evaluations/{eval_id}/proposals/import")
    async def ace_proposals_import(eval_id: str, request: _autocvat.Request):
        return await call(AR.import_proposals, store, eval_id, await body_of(request))

    @app.post("/m31/ace/evaluations/{eval_id}/images/{image_id}/proposals/{candidate_id}")
    async def ace_proposal_decision(eval_id: str, image_id: str, candidate_id: str, request: _autocvat.Request):
        return await call(AR.proposal_decision, store, eval_id, image_id, candidate_id, await body_of(request))

    @app.post("/m31/ace/evaluations/{eval_id}/images/{image_id}/proposal-pass")
    async def ace_proposal_pass(eval_id: str, image_id: str, request: _autocvat.Request):
        form = await request.form()
        uploaded = form.get("file")
        if uploaded is None or not hasattr(uploaded, "read"):
            raise _autocvat.HTTPException(status_code=422, detail="Cần file ảnh gốc của frame")
        data = await uploaded.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            raise _autocvat.HTTPException(status_code=413, detail="Ảnh vượt 20MB")
        return await call(AR.generate_proposals, store, eval_id, image_id, data)

    @app.get("/m31/ace/evaluations/{eval_id}/report")
    async def ace_report(eval_id: str):
        return await call(AR.label_report, store, eval_id)

    @app.get("/m31/ace/evaluations/{eval_id}/export")
    async def ace_export(eval_id: str, part: str = "pre", format: str = "jsonl"):
        name, media, text = await call(AR.export, store, eval_id, part, format)
        return _autocvat.Response(content=text.encode("utf-8"), media_type=media + "; charset=utf-8",
                                  headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/m31/ace/score-detector")
    async def ace_score_detector(request: _autocvat.Request):
        """Score a prediction the server just made, only if it is really scorable (checkpoint, pre_nms_count)."""
        body = await body_of(request)

        def go():
            rt = AR.runtime_for(repo_root, body.get("profile"))
            sha = None
            name = body.get("model_name")
            if name:
                try:
                    _, sha, _ = _autocvat.resolve_weights(name, allow_fallback=False)
                except Exception as exc:  # weights missing or not a known model
                    raise AR.ReviewError(404, "MODEL_NOT_FOUND", f"Không xác định được weights của {name}: {exc}")
            return AR.score_detector_output(rt, body, sha)
        return await call(go)

    @app.get("/m31/ace/live/status")
    async def ace_live_status(profile: str):
        """Can this profile score NEW images (weights + validated pre_nms_count extractor)? Never loads a detector."""
        return await call(lambda: AR.live_info(AR.runtime_for(repo_root, profile)))

    @app.post("/m31/ace/live/score")
    async def ace_live_score(request: _autocvat.Request):
        """Pre-label + score one new image with the profile's checkpoint. Body: {profile, name, image_base64}."""
        body = await body_of(request)
        return await call(lambda: AR.score_live(AR.runtime_for(repo_root, body.get("profile")), body, repo_root=repo_root))

    # ---- operational routing: pre-label -> score -> Full/Hybrid/Manual -> preview -> confirm (widget writes CVAT)
    @app.get("/m31/ace/ops/status")
    async def ace_ops_status(profile: str):
        """Ops policy (experimental/validated), live scorer and correction estimator availability."""
        return await call(lambda: OPS.status(AR.runtime_for(repo_root, profile)))

    @app.post("/m31/ace/ops/frame")
    async def ace_ops_frame(request: _autocvat.Request):
        """Body {profile, job_id, frame, name, image_base64}: pre-label with the profile checkpoint, score, route, snapshot."""
        body = await body_of(request)
        return await call(lambda: OPS.route_live_frame(AR.runtime_for(repo_root, body.get("profile")), body, repo_root=repo_root))

    @app.post("/m31/ace/ops/detector")
    async def ace_ops_detector(request: _autocvat.Request):
        """Body {profile, job_id, frame, name, model_name, image_width, image_height, shapes}: /predict output.
        Not scorable by CLC -> Manual only, Full/Hybrid blocked; snapshot kept for the log."""
        body = await body_of(request)

        def go():
            rt = AR.runtime_for(repo_root, body.get("profile"))
            sha = None
            if body.get("model_name"):
                try:
                    _, sha, _ = _autocvat.resolve_weights(body["model_name"], allow_fallback=False)
                except Exception:
                    sha = None
            return OPS.route_detector_output(rt, body, sha, repo_root=repo_root)
        return await call(go)

    @app.get("/m31/ace/ops/snapshot/{job_id}/{snapshot_id}")
    async def ace_ops_snapshot(job_id: str, snapshot_id: str):
        return await call(OPS.load_snapshot, repo_root, job_id, snapshot_id)

    @app.post("/m31/ace/ops/log")
    async def ace_ops_log(request: _autocvat.Request):
        """Append a confirmation/write/verify/undo/manual event; route + box selection re-checked against the snapshot."""
        return await call(OPS.log_event, repo_root, await body_of(request))

    @app.get("/m31/ace/ops/job/{job_id}")
    async def ace_ops_job(job_id: str, n_frames: int = None, route: str = None):
        """Route counts and per-frame list for the frames of this Job that were routed (coverage stated)."""
        return await call(OPS.job_summary, repo_root, job_id, n_frames, route)

    return {"ace_store": store}
