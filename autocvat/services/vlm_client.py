"""Backend-only adapters. Never accept endpoints, keys or prices from the request."""

import base64
import hashlib
import json
import math
import os
import random
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from threading import Lock

import httpx

from autocvat.services import vlm_schema
from autocvat.services.ace_review import ReviewError
from autocvat.services.studio_storage import data_root

URL = {
    "ollama": "http://127.0.0.1:11434/api/chat",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
_SLOT = Lock()
_TESTED = set()
_CONNECTED = set()


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


LOCAL_PROFILES = ("local_4b", "local_4b_deep", "local_4b_tiles")


def check_choice(source, method, pipeline, profile):
    if method != "vlm" and pipeline != "yolo11s_vlm" and not profile:
        return
    if (
        method != "vlm"
        or not isinstance(profile, str)
        or not profile
        or pipeline != ({"detector": "yolo11s_vlm", "annotation": None}.get(source))
        or source not in ("annotation", "detector")
    ):
        raise ReviewError(
            422, "VLM_PROFILE_INVALID", "Chọn đúng nguồn, bộ chấm Qwen3-VL và cấu hình tương ứng."
        )


def config(root, profile=None):
    try:
        cfg = json.loads((root / "configs/vlm_review_v1.json").read_text("utf8"))
        name = profile or cfg["active_profile"]
        p = cfg.pop("profiles").get(name)
        if not p:
            raise ReviewError(422, "VLM_PROFILE_INVALID", "Cấu hình Qwen3-VL không hợp lệ.")
        provider = p["provider"]
        if os.getenv("AUTOCVAT_VLM_LOCAL_ONLY") == "1" and not (
            os.getenv("SPACE_ID") or os.getenv("HF_SPACE_ID")
        ):
            cfg["enabled"] = provider == "ollama" and name in LOCAL_PROFILES
            if cfg["enabled"]:
                try:
                    response = httpx.get("http://127.0.0.1:11434/api/tags", timeout=3, trust_env=False)
                    response.raise_for_status()
                    model = next((m for m in response.json()["models"] if m["name"] == p["model"]), None)
                    if not model:
                        raise ReviewError(
                            503, "VLM_UNAVAILABLE", "Chưa có model. Chạy ollama pull " + p["model"]
                        )
                    p["revision"] = model["digest"]
                except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                    if isinstance(exc, ReviewError):
                        raise
                    raise ReviewError(
                        503,
                        "VLM_UNAVAILABLE",
                        "Không kết nối được Ollama local. Mở lại Start_Qwen_Local.bat.",
                    ) from None
        if provider not in URL or p["concurrency"] != 1 or not p["model"] or p["timeout_s"] <= 0:
            raise ValueError()
        if (
            cfg["coordinate_version"] != "xyxy_norm1000_v1"
            or not cfg["classes"]
            or not 0 < cfg["max_tokens"] <= cfg["num_ctx"]
        ):
            raise ValueError()
        cfg.update(p, profile=name, guideline=(root / "configs/vlm_guidelines/bdd10_v1.md").read_text("utf8"))
        tiles = name == "local_4b_tiles"
        if cfg.get("independent_pass") or cfg.get("scan_missing", False) is not tiles:
            raise ValueError()
        if tiles and (provider != "ollama" or cfg["schema_version"] != "qwen-verdict-scan-v2"):
            raise ValueError()
        if name == "local_4b_deep":
            if provider != "ollama" or cfg["schema_version"] != "qwen-grouped-v1":
                raise ValueError()
            cfg["grouped_review"] = True
        elif not tiles and cfg["schema_version"] != "qwen-verdict-v1" or cfg.get("grouped_review"):
            raise ValueError()
        if provider == "openrouter" and not (
            0 < cfg["reserve_usd"] <= cfg["budget_usd"] and math.isfinite(cfg["budget_usd"])
        ):
            raise ValueError()
        cfg["run"] = digest(
            {
                k: v
                for k, v in cfg.items()
                if k not in ("enabled", "active_profile", "timeout_s", "budget_usd", "reserve_usd")
            }
        )[:16]
        return cfg
    except ReviewError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise ReviewError(
            409, "VLM_DISABLED", "Chưa cấu hình được Qwen3-VL. Kiểm tra tệp cấu hình và guideline."
        ) from None


def ledger(root, cfg, *, reserve=False, settle=None):
    """Integer nano-USD. Unknown charges remain reserved across worker restarts."""
    path = data_root(root) / "vlm_budget.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    scale = 10**9
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS charges (id INTEGER PRIMARY KEY, created REAL, amount INTEGER, pending INTEGER)"
        )
        if settle:
            idx, cost = settle
            db.execute(
                "UPDATE charges SET amount=?,pending=0 WHERE id=? AND pending=1",
                (math.ceil(cost * scale), idx),
            )
        used, pending = db.execute(
            "SELECT coalesce(sum(amount),0),coalesce(sum(pending),0) FROM charges"
        ).fetchone()
        if not reserve:
            return used / scale, pending
        amount = math.ceil(cfg["reserve_usd"] * scale)
        if pending or used + amount > round(cfg["budget_usd"] * scale):
            raise ReviewError(
                409, "VLM_BUDGET_EXHAUSTED", "Không đủ ngân sách hoặc còn giao dịch chưa đối soát."
            )
        return db.execute(
            "INSERT INTO charges(created,amount,pending) VALUES (?,?,1)", (time.time(), amount)
        ).lastrowid


def status(root, profile=None):
    out = {
        "enabled": False,
        "configured": False,
        "ready": False,
        "connected": None,
        "image_tested": False,
        "profile": profile,
        "provider": None,
        "model": None,
        "requires_external_consent": False,
        "concurrency": 1,
        "budget_limit_usd": None,
        "budget_used_usd": None,
        "guideline_version": None,
        "prompt_version": None,
        "coordinate_version": None,
    }
    try:
        cfg = config(root, profile)
        out["scan_missing"] = bool(cfg.get("scan_missing"))
        out["missing_source"] = "yolo11s" if out["scan_missing"] else "qwen"
        out["grouped_review"] = bool(cfg.get("grouped_review"))
        out.update(
            {
                k: cfg[k]
                for k in (
                    "enabled",
                    "model",
                    "profile",
                    "provider",
                    "concurrency",
                    "guideline_version",
                    "prompt_version",
                    "coordinate_version",
                    "schema_version",
                    "policy_version",
                    "run",
                )
            }
        )
        cloud = cfg["provider"] == "openrouter"
        out.update(
            requires_external_consent=cloud,
            provider_slug=cfg.get("provider_slug"),
            connected=True if cfg["run"] in _CONNECTED or (not cloud and cfg.get("revision")) else None,
            image_tested=cfg["run"] in _TESTED,
        )
        if cfg["enabled"] is not True:
            raise ReviewError(409, "VLM_DISABLED", "Qwen3-VL đang tắt trong cấu hình máy chủ.")
        if cloud:
            out["budget_limit_usd"] = cfg["budget_usd"]
            if not cfg.get("provider_slug") or not os.getenv("OPENROUTER_API_KEY"):
                raise ReviewError(409, "VLM_DISABLED", "Cần đặt nhà cung cấp và khóa OpenRouter ở máy chủ.")
            used, pending = ledger(root, cfg)
            out.update(budget_used_usd=used, pending_charges=pending)
            if pending or round(used + cfg["reserve_usd"], 9) > cfg["budget_usd"]:
                raise ReviewError(
                    409, "VLM_BUDGET_EXHAUSTED", "Không đủ ngân sách hoặc còn giao dịch chưa đối soát."
                )
        out.update(configured=True, ready=True)
    except ReviewError as exc:
        out.update(error=exc.message, error_code=exc.code)
    except (OSError, sqlite3.Error):
        out.update(error="Không mở được sổ chi phí.", error_code="VLM_UNAVAILABLE")
    return out


def authorize(root, profile, consent, run=None):
    st = status(root, profile)
    if not st["ready"]:
        raise ReviewError(
            503
            if st["error_code"] == "VLM_UNAVAILABLE"
            else 409
            if st["error_code"] != "VLM_PROFILE_INVALID"
            else 422,
            st["error_code"],
            st["error"],
        )
    if st["requires_external_consent"] and consent is not True:
        raise ReviewError(
            400, "VLM_CONSENT_REQUIRED", "Cần xác nhận quyền gửi ảnh qua OpenRouter cho lượt này."
        )
    cfg = config(root, profile)
    if cfg["run"] != st["run"] or (run and run != cfg["run"]) or not cfg["enabled"]:
        raise ReviewError(422, "VLM_PROFILE_INVALID", "Cấu hình đã đổi. Vui lòng chọn lại bộ chấm.")
    return cfg


@lru_cache(maxsize=2)
def client(provider):
    return httpx.Client(limits=httpx.Limits(max_connections=1), trust_env=False, follow_redirects=False)


def payload(cfg, system, labels, jpeg, spec=None):
    if spec is not None:
        pass
    elif cfg.get("grouped_review"):
        from autocvat.services import vlm_grounding

        spec = vlm_grounding.spec(cfg["classes"])
    else:
        spec = vlm_schema.schema(cfg["classes"])
    encoded = base64.b64encode(jpeg).decode("ascii")
    user = {"role": "user", "content": json.dumps(labels, ensure_ascii=False, separators=(",", ":"))}
    data = {"model": cfg["model"], "stream": False, "messages": [{"role": "system", "content": system}, user]}
    if cfg["provider"] == "ollama":
        user["images"] = [encoded]
        data.update(
            format=spec,
            options={
                "temperature": cfg["temperature"],
                "num_ctx": cfg["num_ctx"],
                "num_predict": cfg["max_tokens"],
            },
        )
    else:
        user["content"] = [
            {"type": "text", "text": user["content"]},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}},
        ]
        data.update(
            temperature=cfg["temperature"],
            max_tokens=cfg["max_tokens"],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "review", "strict": True, "schema": spec},
            },
            provider={
                "only": [cfg["provider_slug"]],
                "allow_fallbacks": False,
                "require_parameters": True,
                "data_collection": "deny",
                "zdr": cfg.get("require_zdr", True),
            },
        )
    return data


def backoff(response, attempt):
    delay = 2**attempt + random.random()
    if response is not None and (header := response.headers.get("Retry-After")):
        try:
            delay = max(delay, float(header))
        except ValueError:
            try:
                delay = max(
                    delay,
                    (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds(),  # noqa: UP017 - Python 3.10
                )
            except (ValueError, TypeError, OverflowError):
                pass
    if delay > 60:
        raise ReviewError(503, "VLM_UNAVAILABLE", "Nhà cung cấp yêu cầu chờ lâu. Hãy thử lại sau.")
    time.sleep(delay)


def request(root, cfg, data, validate, guard, compute):
    provider = cfg["provider"]
    cloud = provider == "openrouter"
    helper = (
        "Kiểm tra OpenRouter, quyền ảnh và hỗ trợ JSON Schema."
        if cloud
        else "Mở Ollama, kiểm tra RAM và chạy ollama pull " + cfg["model"] + "."
    )
    # Never resubmit a local image, even for malformed output or transient failures.
    attempts = 3 if cloud else 1
    partial = None
    repaired = False
    with _SLOT:
        for attempt in range(attempts):
            guard()
            headers = {}
            if cloud:
                headers["Authorization"] = "Bearer " + os.environ["OPENROUTER_API_KEY"]
                charge = ledger(root, cfg, reserve=True)
            compute["attempts"] += 1
            try:
                response = client(provider).post(
                    URL[provider], json=data, headers=headers, timeout=cfg["timeout_s"]
                )
                _CONNECTED.add(cfg["run"])
            except httpx.TimeoutException:
                raise ReviewError(
                    503, "VLM_TIMEOUT", "Quá hạn. Kiểm tra yêu cầu cũ trước khi thử lại."
                ) from None
            except httpx.TransportError as exc:
                if cloud and isinstance(exc, httpx.ConnectError):
                    ledger(root, cfg, settle=(charge, 0))
                elif cloud:
                    raise ReviewError(503, "VLM_TIMEOUT", "Mất kết nối. Cần đối soát chi phí.") from None
                if attempt + 1 < attempts:
                    backoff(None, attempt)
                    continue
                raise ReviewError(503, "VLM_UNAVAILABLE", helper) from None
            code = response.status_code
            try:
                obj = response.json()
                if not isinstance(obj, dict):
                    obj = {}
            except ValueError:
                obj = {}
            if cloud:
                usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
                cost = usage.get("cost")
                if cost is None and code in (400, 401, 402, 403, 404, 422, 429):
                    cost = 0
                if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
                    raise ReviewError(
                        503, "VLM_COST_UNKNOWN", "Chưa rõ chi phí. Đã giữ chỗ, dừng để đối soát."
                    )
                ledger(root, cfg, settle=(charge, cost))
                compute["cost_usd"] = compute.get("cost_usd", 0) + cost
                if isinstance(obj.get("provider"), str):
                    compute["provider"] = obj["provider"][:80]
            else:
                usage = {
                    "prompt_tokens": obj.get("prompt_eval_count"),
                    "completion_tokens": obj.get("eval_count"),
                }
            for k in ("prompt_tokens", "completion_tokens"):
                if type(usage.get(k)) is int:
                    compute[k] = compute.get(k, 0) + usage[k]
            if (code == 429 or code >= 500) and attempt + 1 < attempts:
                backoff(response, attempt)
                continue
            if cloud and code == 402:
                raise ReviewError(409, "VLM_BUDGET_EXHAUSTED", "Hết hạn mức OpenRouter.")
            if code != 200 or obj.get("error"):
                raise ReviewError(503, "VLM_UNAVAILABLE", f"HTTP {code}. " + helper)
            try:
                choice = obj["choices"][0] if cloud else obj
                if (cloud and choice["finish_reason"] != "stop") or (
                    not cloud and (choice["done"] is not True or choice.get("done_reason", "stop") != "stop")
                ):
                    raise ValueError()
                raw = json.loads(choice["message"]["content"])
                result = validate(raw)
                if not result["errors"]:
                    _TESTED.add(cfg["run"])
                    return result
                partial = result
            except (KeyError, ValueError, IndexError, TypeError, RecursionError):
                pass
            if repaired or not cloud:
                break
            repaired = True
            data["messages"][0]["content"] += (
                " Retry: return complete schema JSON, cover every input ID exactly once."
            )
    if partial and (partial["missing"] or any(b["verdict"] != "UNCERTAIN" for b in partial["boxes"])):
        return partial
    raise ReviewError(503, "VLM_INVALID_RESPONSE", "Phản hồi bị cắt, sai JSON hoặc không đủ ID.")
