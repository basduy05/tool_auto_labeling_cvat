"""Single-worker FIFO for Studio scoring. Durable history uses the existing journal store."""
import asyncio
import logging
import math
import secrets
import time
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone

from autocvat.services import ace_dataset as DS, ace_review as AR, landing_core as LC, landing_updates as updates
from autocvat.services.detector_execution import request_device
from autocvat.services.scoring_diagnostics import clean_diagnostics, exception_diagnostics, safe_text
from autocvat.services.vlm_client import STOP_JOB, is_cloud

QUEUE_LOG = "autocvat_qr:scoring_queue"
ACTIVE = {"queued", "running", "cancelling"}
log = logging.getLogger(__name__)


USAGE = ("prompt_tokens", "completion_tokens", "total_tokens", "estimated_cost_usd", "cost_usd", "cost_unknown")


def _usage(compute, cached=False):
    """Tokens and cost of this run. A cached result spends nothing."""
    if cached:
        return {}
    return {name: compute[name] for name in USAGE if compute.get(name) is not None}


VIETNAM = timezone(timedelta(hours=7))


def _spent(job):
    """Tokens and USD of one Qwen run, from what each image recorded. Cached images spend nothing."""
    rows = [row["usage"] for row in job["results"] if row.get("usage")]
    charged = [row.get("cost_usd", row.get("estimated_cost_usd")) for row in rows]
    return {
        "prompt_tokens": sum(row.get("prompt_tokens", 0) for row in rows),
        "completion_tokens": sum(row.get("completion_tokens", 0) for row in rows),
        "total_tokens": sum(row.get("total_tokens", 0) for row in rows),
        "cost_usd": sum(cost for cost in charged if cost is not None),
        "estimated": any("cost_usd" not in row and row.get("estimated_cost_usd") is not None for row in rows),
        "cost_unknown": any(row.get("cost_unknown") for row in rows),
    }


class ScoringQueue:
    def __init__(self, root, run_in_threadpool):
        self.root = root
        self.call = run_in_threadpool
        self.slot = asyncio.Lock()
        self.jobs = {}
        self.tasks = {}

    def _metadata(self, dataset_id, ids, options):
        _, dataset, _ = DS._dataset(self.root, dataset_id)
        images = {i["image_id"]: {"id": i["image_id"], "name": i["file_name"],
                                  "width": i.get("width"), "height": i.get("height")} for i in dataset["images"]}
        pending = list(images) if ids is None else ids
        if not pending or any(image_id not in images for image_id in pending):
            raise AR.ReviewError(400, "QUEUE_IMAGES_INVALID", "Chọn ảnh có trong bộ dữ liệu để chấm.")
        source = options.get("source")
        if source not in DS.SOURCES:
            raise AR.ReviewError(400, "DS_BAD_SOURCE", "Nguồn nhãn không hợp lệ.")
        method = options.get("scoring_method") or "clc"
        pipeline = options.get("prelabel_pipeline") if source == "detector" else None
        from autocvat.services import annotation_clc as clc, prelabel_roles
        method = clc.method(method)
        profile = dataset["profile"]
        extra = {}
        if method == "vlm" or options.get("vlm_profile") or options.get("prelabel_pipeline") == "yolo11s_vlm":
            from autocvat.services import vlm_client as vc
            vc.check_choice(source, method, options.get("prelabel_pipeline"), options.get("vlm_profile"))
            cfg = vc.authorize(self.root, options["vlm_profile"], options.get("external_consent"), options.get("vlm_run"))
            extra = dict(vlm_profile=cfg["profile"],vlm_run=cfg["run"],vlm_model=cfg["model"],
                         provider=cfg["provider"],prompt_version=cfg["prompt_version"],
                         schema_version=cfg["schema_version"],coordinate_version=cfg["coordinate_version"])
            if dataset.get("owner") and dataset["owner"] != DS.review_actor.get():
                raise AR.ReviewError(403,"VLM_OWNER","Chỉ chủ bộ dữ liệu được chấm bằng Qwen.")
        elif source == "detector":
            try:
                pipeline = prelabel_roles.mode(AR.runtime_for(self.root, profile), pipeline)
            except ValueError as error:
                raise AR.ReviewError(400, "DS_BAD_PIPELINE", "Luồng tạo nhãn không hợp lệ.") from error
        model = {"yolo11s_pal5": "YOLO11s → PAL5", "pal5_prelabel": "PAL5 tạo nhãn",
                 "pal5_clc": "PAL5 → CLC"}.get(pipeline)
        if not model:
            model = {"annotation": "PAL5 · đối chiếu ảnh và nhãn", "reference": "YOLOv8m · đối chiếu nhãn",
                     "clc": "CLC · annotation đã có"}.get(method, method)
        if extra:
            model = ("YOLO11s → " if pipeline else "") + vc.label(cfg) + " · thử nghiệm, chưa kiểm chứng"
        return {
            **extra, "dataset_id": dataset_id, "dataset": dataset.get("name") or dataset_id, "profile": profile,
            "source": source, "scoring_method": method, "prelabel_pipeline": pipeline, "model": model,
            "images": [images[image_id] for image_id in pending],
        }

    async def submit(self, owner, dataset_id, ids, options, *, session_guard=None):
        settings = await self.call(self._metadata, dataset_id, ids, options)
        if is_cloud(settings.get("provider")):
            # A repeated click or a reloaded page must not pay for the same images twice.
            wanted = {image["id"] for image in settings["images"]}
            for other in self.jobs.values():
                if (other["status"] in ACTIVE and other["dataset_id"] == dataset_id
                        and other.get("vlm_run") == settings["vlm_run"] and other["source"] == settings["source"]
                        and wanted & {image["id"] for image in other["images"]}):
                    raise AR.ReviewError(409, "VLM_BUSY", "Ảnh trong lượt này đang được chấm. Chờ lượt trước xong.")
        job_id = secrets.token_hex(12)
        now = time.time()
        visit_id = owner.get("visit_id", "")
        session_id = owner.get("session_id", "")
        track = owner.get("tracking", False)
        owner = {key: value for key, value in owner.items() if key not in ("visit_id", "session_id", "tracking")}
        job = {
            **settings, "id": job_id, "owner": owner, "created_at": now, "status": "queued",
            "total": len(settings["images"]), "done": 0, "failed": 0, "unscored": 0,
            "elapsed_ms": 0, "results": [], "started_at": None,
            "visit_id": visit_id, "session_id": session_id, "track": track,
            "action": "Chấm điểm ảnh" if options.get("scope") == "current" else "Chấm toàn bộ",
        }
        self.jobs[job_id] = job  # Listed before the first await, so a simultaneous copy is refused.
        try:
            await self.call(self._write, job_id, "create", {k: v for k, v in job.items() if k != "results"})
        except BaseException:
            self.jobs.pop(job_id, None)
            raise
        # Each task keeps the submitting request's context for ZeroGPU.
        self.tasks[job_id] = asyncio.create_task(self._run(job, session_guard))
        self._prune(now)
        updates.publish("scoring_queue")
        return self.public(job, False)

    def _prune(self, now):
        for job_id, job in list(self.jobs.items()):
            if job["status"] not in ACTIVE and now - job.get("finished_at", now) > 900:
                del self.jobs[job_id]

    def saturation(self):
        now = time.time()
        waiting = [row["created_at"] for row in self.jobs.values() if row["status"] == "queued"]
        running = [row for row in self.jobs.values() if row["status"] in ("running", "cancelling")]
        return {"waiting": len(waiting), "running": len(running),
                "oldest_wait_seconds": round(now - min(waiting)) if waiting else None,
                "running_seconds": round(now - running[0]["started_at"]) if running else None}

    @staticmethod
    def _write(job_id, kind, data):
        LC.STORE.append_log(QUEUE_LOG, {"id": job_id, "kind": kind, "data": data})

    async def _journal(self, job, kind, data):
        try:
            await self.call(self._write, job["id"], kind, data)
        except Exception:
            log.exception("Could not write scoring queue %s (%s)", job["id"], kind)

    def _process(self, job, image, execution, session_guard=None):
        token = request_device.set(execution)
        try:
            extra = {}
            if job["scoring_method"] == "vlm":
                extra = dict(vlm_profile=job["vlm_profile"],vlm_run=job["vlm_run"],session_guard=session_guard,
                             external_consent=is_cloud(job["provider"]),cancelled=lambda:job["status"]!="running")
            return DS.process_item(self.root, job["dataset_id"], image["id"], job["source"],
                                   scoring_method=job["scoring_method"], prelabel_pipeline=job["prelabel_pipeline"],**extra)
        finally:
            request_device.reset(token)

    async def _run(self, job, session_guard=None):
        loop = asyncio.get_running_loop()
        prefer_cpu = False
        try:
            async with self.slot:
                if job["status"] != "queued":
                    return
                job.update(status="running", started_at=time.time(), wait_ms=round((time.time() - job["created_at"]) * 1000))
                await self._journal(job, "start", {k: job[k] for k in ("status", "started_at", "wait_ms")})
                for image_number, image in enumerate(job["images"], 1):
                    if job["status"] != "running":
                        break
                    job.update(current=image, device=None, fallback=False, image_started_at=time.time())
                    updates.publish("scoring_queue")
                    start = time.perf_counter()

                    def update_device(device, fallback):
                        job.update(device=device, fallback=fallback)
                        updates.publish("scoring_queue")

                    execution = {
                        "prefer_cpu": prefer_cpu, "device": None, "fallback": prefer_cpu, "stage": "prepare",
                        "notify": lambda device, fallback: loop.call_soon_threadsafe(update_device, device, fallback),
                    }
                    diagnostic = {}
                    try:
                        result = await self.call(self._process, job, image, execution, session_guard)
                        execution["stage"] = "classify_result"
                        compute = result.get("compute") or {}
                        execution["device"] = compute.get("device") or execution["device"]
                        execution["fallback"] = bool(compute.get("fallback") or execution["fallback"])
                        raw_stages = result.get("stages") or {}
                        stages = {name: value for name, value in raw_stages.items() if isinstance(value, Mapping)}
                        failure = next(((stage, item) for stage, item in stages.items()
                                        if item.get("status") in ("failed", "error")), None)
                        outcome = result.get("outcome")
                        state = "error" if failure or outcome in ("TECHNICAL_ERROR", "INPUT_ERROR") else (
                            "ok" if stages.get("scoring", {}).get("status") in ("ok", "no_detection") else "unscored")
                        stage, info = failure or ("scoring", stages.get("scoring") or {})
                        model = result.get("model") or {}
                        scorer = result.get("scorer") or {}
                        reference = (result.get("assessment") or {}).get("reference") or {}
                        score = (result.get("decision", {}).get("image") or {}).get("quality_score")
                        score = score if state == "ok" and isinstance(score, (int, float)) and math.isfinite(score) else None
                        diagnostic = {
                            "stages": stages, "box_count": raw_stages.get("n_boxes"),
                            "result_id": result.get("result_id"),
                            "evaluator": reference.get("detector_name"),
                            "reference_checkpoint": reference.get("checkpoint_sha256"),
                            **(execution.get("failure") or {}),
                        }
                        entry = {**image, "status": state, "outcome": outcome, "stage": stage,
                                 "error_code": (info.get("code") or outcome or "SCORING_FAILED") if state == "error" else None,
                                 "detail": safe_text(info.get("message"), 800),
                                 "checkpoint": model.get("checkpoint_sha256") or model.get("weights_sha256") or model.get("sha256"),
                                 "detector": model.get("name") or model.get("detector_id"),
                                 "estimator": scorer.get("estimator_id"), "quality_score": score}
                        if job["scoring_method"]=="vlm":
                            entry.update(result_id=result["result_id"],score_kind=scorer.get("score_kind"),compute=compute,cache_hit=result.get("cache_hit",False),
                                         assessed=result["decision"]["image"]["n_scored"],kept=result["decision"]["image"]["n_keep"])
                            if usage := _usage(compute,result.get("cache_hit") or compute.get("cache_hit")):
                                entry["usage"] = usage
                    except AR.ReviewError as error:
                        diagnostic = {**exception_diagnostics(error), "http_status": error.status}
                        entry = {**image, "status": "error", "stage": execution["stage"],
                                 "error_code": error.code, "detail": safe_text(str(error), 800)}
                        if usage := _usage(getattr(error, "compute", {})):
                            entry["usage"] = usage
                    except Exception as error:
                        diagnostic = exception_diagnostics(error)
                        log.error("Scoring failed for %s (%s) at %s: %s: %s [%s]",
                                  job["id"], image["id"], execution["stage"], diagnostic["exception_type"],
                                  safe_text(diagnostic["technical_detail"], 800), diagnostic["origin"])
                        entry = {**image, "status": "error", "stage": execution["stage"],
                                 "error_code": "QUEUE_SCORING_ERROR",
                                 "detail": "Xử lý ảnh gặp lỗi " + type(error).__name__ + ". Xem chi tiết lượt chấm."}
                    prefer_cpu = prefer_cpu or execution["fallback"]
                    entry.update(device=execution["device"], fallback=execution["fallback"],
                                 elapsed_ms=round((time.perf_counter() - start) * 1000))
                    entry["diagnostics"] = clean_diagnostics({
                        **entry, **diagnostic, "image_number": image_number, "annotation_format": execution.get("annotation_format"),
                        "annotation_boxes": execution.get("annotation_boxes"),
                    })
                    job["results"].append(entry)
                    job["done"] += 1
                    job["failed"] += entry["status"] == "error"
                    job["unscored"] += entry["status"] == "unscored"
                    job["elapsed_ms"] += entry["elapsed_ms"]
                    await self._journal(job, "image", entry)
                    if job["scoring_method"] == "vlm" and entry.get("error_code") in STOP_JOB:
                        break
                status = "cancelled" if job["status"] == "cancelling" else (
                    "failed" if job["failed"] == job["total"] else "partial" if job["failed"] else "completed")
                await self._finish(job, status)
        finally:
            self.tasks.pop(job["id"], None)

    async def _finish(self, job, status):
        job.update(status=status, finished_at=time.time(), current=None, not_run=job["total"]-job["done"])
        job.setdefault("wait_ms", round((job["finished_at"] - job["created_at"]) * 1000))
        await self._journal(job, "finish", {k: job.get(k) for k in
                            ("status", "finished_at", "current", "not_run", "done", "failed", "unscored", "elapsed_ms", "wait_ms")})
        if job.get("session_id"):
            await self.call(self._log_completion, job)
        updates.publish("scoring_queue")

    @staticmethod
    def _log_completion(job):
        owner = job["owner"]
        entries = job["results"]
        sample = next((row for row in entries if row["status"] == "error"), entries[-1] if entries else {})
        diagnostics = (sample.get("diagnostics") or {}) | {
            "job_id": job["id"], "dataset_id": job["dataset_id"], "profile": job["profile"],
            "source": job["source"], "model": job["model"], "scoring_method": job["scoring_method"],
            "total": job["total"], "done": job["done"], "failed": job["failed"], "unscored": job["unscored"],
            "wait_ms": job["wait_ms"], "run_elapsed_ms": job["elapsed_ms"],
        }
        status = "error" if job["status"] == "failed" else (
            "ok" if job["status"] != "cancelled" and job["done"] > job["failed"] + job["unscored"] else "unknown")
        if not job.get("track"):
            if status == "ok":
                with LC._lock:
                    st = LC.STORE.load()
                    field = "users" if owner["kind"] == "user" else "admin_keys"
                    account = next((row for row in st[field] if row["id"] == owner["id"]), None)
                    if owner["id"] == "env" and owner["kind"] == "admin":
                        account = {"id": "env", "username": owner["username"]}
                    LC.record_untracked_milestone(st, account, job["action"])
            return
        detail = (f'{job["dataset"]} · {job["done"]}/{job["total"]} ảnh · {job["failed"]} lỗi · '
                  f'{job["unscored"]} chưa có điểm · Lượt {job["id"]}')
        LC.append_studio_event(
            owner["name"], owner["role"], job["action"], detail, username=owner["username"],
            now=job["finished_at"], duration_ms=job["elapsed_ms"], status=status,
            diagnosis={**sample, "diagnostics": diagnostics}, user_id=owner["id"],
            visit_id=job["visit_id"], session_id=job["session_id"],
        )

    async def cancel(self, job):
        if job["status"] == "queued":
            await self._finish(job, "cancelled")
            task = self.tasks.get(job["id"])
            if task and not task.done():
                task.cancel()
                self.tasks.pop(job["id"], None)
        elif job["status"] == "running":
            job["status"] = "cancelling"
            updates.publish("scoring_queue")
        return self.public(job, False)

    @staticmethod
    def visible(job, user, admin):
        return admin or (job["owner"]["id"] == user["id"] and job["owner"]["kind"] == user["kind"]
                         and (not job.get("session_id") or job["session_id"] == user.get("session_id")))

    def public(self, job, detail):
        data = {key: value for key, value in job.items() if key not in ("images", "results", "track")}
        if job["status"] == "queued":
            ids = [item["id"] for item in self.jobs.values() if item["status"] == "queued"]
            data["position"] = ids.index(job["id"]) + 1 if job["id"] in ids else None
        if totals := [row["usage"] for row in job["results"] if row.get("usage")]:
            data["usage"] = {name: sum(row.get(name, 0) for row in totals)
                             for name in USAGE if name != "cost_usd" or any(name in row for row in totals)}
        if detail:
            results = {item["id"]: item for item in job["results"]}
            data["images"] = [results.get(item["id"], item) for item in job["images"]]
        elif job["results"]:
            data["last"] = job["results"][-1]
            data["first_error"] = next((item for item in job["results"] if item["status"] == "error"), None)
        return data

    def history(self):
        jobs = {}
        for event in LC._log_rows(QUEUE_LOG):
            key, kind, data = event["id"], event["kind"], event["data"]
            if kind == "create":
                jobs[key] = {**data, "results": []}
            elif key in jobs:
                job = jobs[key]
                if kind == "image":
                    job["results"].append(data)
                    job["done"] += 1
                    job["failed"] += data["status"] == "error"
                    job["unscored"] += data["status"] == "unscored"
                    job["elapsed_ms"] += data["elapsed_ms"]
                else:
                    job.update(data)
        for key, job in jobs.items():
            if key not in self.jobs and job["status"] in ACTIVE:
                job["status"] = "interrupted"
        return jobs

    def token_usage(self, page=1, size=10):
        """Every API Qwen run with its tokens, newest first, plus totals. Local Qwen costs nothing and is left out."""
        jobs = self.history()
        jobs.update(self.jobs)
        today = datetime.now(VIETNAM).date()
        totals = {name: {"runs": 0, "images": 0, "total_tokens": 0, "cost_usd": 0} for name in ("today", "all")}
        rows = []
        for job in jobs.values():
            if not is_cloud(job.get("provider")) or not job["results"] and job["status"] not in ACTIVE:
                continue
            spent = _spent(job)
            row = {key: job.get(key) for key in ("id", "status", "created_at", "dataset", "model", "total", "done", "failed")}
            rows.append({**row, **spent, "owner": job["owner"].get("name") or job["owner"].get("username") or ""})
            same_day = datetime.fromtimestamp(job["created_at"], VIETNAM).date() == today
            for total in [totals["all"]] + [totals["today"]] * same_day:
                total["runs"] += 1
                total["images"] += job["done"]
                total["total_tokens"] += spent["total_tokens"]
                total["cost_usd"] += spent["cost_usd"]
        rows.sort(key=lambda row: row["created_at"], reverse=True)
        pages = max(1, -(-len(rows) // size))
        page = min(max(1, page), pages)
        return {"rows": rows[(page - 1) * size:page * size], "page": page, "pages": pages, "total": len(rows), "totals": totals}

    def dataset_history(self, user, dataset_id):
        jobs = self.history()
        jobs.update(self.jobs)
        rows = []
        matching = [job for job in jobs.values()
                    if job["dataset_id"] == dataset_id and job["status"] in ("completed", "partial", "failed")
                    and (job["owner"]["kind"], job["owner"]["id"]) == (user["kind"], user["id"])]
        for job in sorted(matching, key=lambda job: job["finished_at"], reverse=True)[:20]:
            scores = [row["quality_score"] for row in job["results"] if row.get("quality_score") is not None]
            quality = round(sum(scores) / len(scores), 1) if scores else None
            graded = any(row.get("score_kind") == "vlm_box_quality_v1" for row in job["results"])
            if graded:
                complete = [row for row in job["results"] if row["status"] == "ok" and row.get("quality_score") is not None]
                n = sum(row["assessed"] for row in complete)
                quality = round(sum(row["quality_score"] * row["assessed"] for row in complete)/n,1) if n else None
            elif job.get("scoring_method") == "vlm":
                complete = [row for row in job["results"] if row["status"] == "ok"]
                n = sum(row.get("assessed",0) for row in complete)
                quality = round(100*sum(row.get("kept",0) for row in complete)/n,1) if n else None
            rows.append({"status": job["status"], "finished_at": job["finished_at"], "elapsed_ms": job["elapsed_ms"],
                         "total": job["total"], "scored": job["done"] - job["failed"] - job["unscored"],
                         "quality_score":quality, "scoring_method":job.get("scoring_method"), "vlm_run":job.get("vlm_run"),
                         **({"score_kind":"vlm_box_quality_v1"} if graded else {}), "model": job["model"]})
        return {"rows": rows}

    def list(self, user, admin, page, jobs, *, status="", model="", search="", visit="", session=""):
        jobs.update(self.jobs)
        rows = [job for job in reversed(jobs.values()) if self.visible(job, user, admin) and
                (not visit or job.get("visit_id") == visit) and
                (not session or job.get("session_id") == session)]
        models = sorted({job["model"] for job in rows if job.get("model")})
        query = search.strip().casefold()
        rows = [job for job in rows if (not status or job["status"] == status) and
                (not model or job.get("model") == model) and
                (not query or any(query in str(value).casefold() for value in
                 (job["id"], job["dataset"], job["dataset_id"], job["model"], job["profile"],
                  *(job["owner"].get(key, "") for key in ("id", "username", "name")))))]
        pages = max(1, (len(rows) + 19) // 20)
        page = min(max(1, page), pages)
        return {"rows": [self.public(job, False) for job in rows[(page - 1) * 20:page * 20]],
                "page": page, "pages": pages, "total": len(rows), "models": models}
