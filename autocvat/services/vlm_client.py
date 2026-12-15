"""Backend-only adapters. Never accept endpoints, keys or prices from the request."""

import base64
import hashlib
import json
import os
import sqlite3
from functools import lru_cache
from threading import Lock

import httpx

from autocvat.services import vlm_cloud, vlm_openrouter, vlm_qwencloud, vlm_schema
from autocvat.services.ace_review import ReviewError

URL = {"ollama": "http://127.0.0.1:11434/api/chat"}
# A cloud provider needs consent per run and its own budget. Add new ones here with the same functions.
CLOUD = {module.PROVIDER: module for module in (vlm_openrouter, vlm_qwencloud)}
_SLOT = Lock()
_TESTED = set()
_CONNECTED = set()


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


LOCAL_PROFILES = ("local_4b", "local_4b_deep", "local_4b_tiles")
QUALITY_PROMPT_VERSION = "bdd10-class-inventory-v4"
# These do not change an answer, so editing them must not open a new result session.
OPERATIONAL = (
    "enabled",
    "active_profile",
    "timeout_s",
    "budget_usd",
    "reserve_usd",
    "max_retries",
    "display_name",
    "price_input_usd_per_million",
    "price_output_usd_per_million",
)
# These affect every following image, so a job stops instead of repeating them.
STOP_JOB = frozenset(
    (
        "SESSION_ENDED",
        "DS_STALE_INPUT",
        "VLM_DISABLED",
        "VLM_CANCELLED",
        "VLM_UNAVAILABLE",
        "VLM_TIMEOUT",
        "VLM_COST_UNKNOWN",
        "VLM_BUDGET_EXHAUSTED",
        "VLM_PROFILE_INVALID",
        "VLM_OWNER",
        "VLM_KEY_MISSING",
        "VLM_KEY_INVALID",
        "VLM_BILLING",
        "VLM_QUOTA_EXHAUSTED",
        "VLM_RATE_LIMITED",
        "VLM_ENDPOINT",
        "VLM_ACCESS_DENIED",
        "VLM_REQUEST_REJECTED",
        "VLM_NETWORK",
        "VLM_ROUTE_UNAVAILABLE",
    )
)


def is_cloud(provider):
    return provider in CLOUD


def label(cfg):
    return cfg.get("display_name") or "Qwen3-VL · " + cfg["profile"]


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
        cloud = CLOUD.get(provider)
        if (not cloud and provider not in URL) or p["concurrency"] != 1 or not p["model"] or p["timeout_s"] <= 0:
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
        elif cloud:
            if name in LOCAL_PROFILES or tiles or cfg["schema_version"] != "qwen-dense-v1":
                raise ValueError()
            cfg.pop("num_ctx")  # An Ollama setting
            cloud.check(cfg)
            cfg["dense_review"] = True
            # Bind the session to the implementation, including across a running server upgrade.
            if name == "openrouter_38_flash_alibaba" and "car" in cfg["classes"]:
                cfg.update(
                    car_inventory=True,
                    prompt_version=QUALITY_PROMPT_VERSION,
                    render_version="jpeg-full-2x-2048-v2",
                )
        elif not tiles and cfg["schema_version"] != "qwen-verdict-v1" or cfg.get("grouped_review"):
            raise ValueError()
        cfg["run"] = digest({k: v for k, v in cfg.items() if k not in OPERATIONAL})[:16]
        return cfg
    except ReviewError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise ReviewError(
            409, "VLM_DISABLED", "Chưa cấu hình được Qwen3-VL. Kiểm tra tệp cấu hình và guideline."
        ) from None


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
        cloud = CLOUD.get(cfg["provider"])
        out.update(
            requires_external_consent=bool(cloud),
            label=label(cfg),
            connected=True if cfg["run"] in _CONNECTED or (not cloud and cfg.get("revision")) else None,
            image_tested=cfg["run"] in _TESTED,
        )
        if cloud:
            out.update(cloud.describe(root, cfg))
        if cfg["enabled"] is not True:
            raise ReviewError(409, "VLM_DISABLED", label(cfg) + " đang tắt trong cấu hình máy chủ.")
        if cloud:
            cloud.api_key()
            cloud.LEDGER.check(
                cfg, out["budget_used_usd"], out["pending_charges"], out["max_cost_per_image_usd"]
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
            400, "VLM_CONSENT_REQUIRED", "Cần xác nhận quyền gửi ảnh lên dịch vụ cloud cho lượt này."
        )
    cfg = config(root, profile)
    if cfg["run"] != st["run"] or (run and run != cfg["run"]) or not cfg["enabled"]:
        raise ReviewError(422, "VLM_PROFILE_INVALID", "Cấu hình đã đổi. Vui lòng chọn lại bộ chấm.")
    return cfg


@lru_cache(maxsize=1)
def client(provider):
    return httpx.Client(limits=httpx.Limits(max_connections=1), trust_env=False, follow_redirects=False)


def payload(cfg, system, labels, jpeg, spec=None):
    """Build the request for the local Ollama server. Cloud providers build their own."""
    if spec is not None:
        pass
    elif cfg.get("grouped_review"):
        from autocvat.services import vlm_grounding

        spec = vlm_grounding.spec(cfg["classes"])
    else:
        spec = vlm_schema.schema(cfg["classes"])
    return {
        "model": cfg["model"],
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": json.dumps(labels, ensure_ascii=False, separators=(",", ":")),
                "images": [base64.b64encode(jpeg).decode("ascii")],
            },
        ],
        "format": spec,
        "options": {
            "temperature": cfg["temperature"],
            "num_ctx": cfg["num_ctx"],
            "num_predict": cfg["max_tokens"],
        },
    }


def usable(result):
    """A reply with some valid verdicts is worth showing. Anything else is a failure, never a pass."""
    if not result["errors"]:
        return True
    return bool(result["missing"]) or any(b["verdict"] != "UNCERTAIN" for b in result["boxes"])


def request(root, cfg, data, validate, guard, compute):
    """One local call. Never resubmit an image, even for malformed output or transient failures."""
    helper = "Mở Ollama, kiểm tra RAM và chạy ollama pull " + cfg["model"] + "."
    with _SLOT:
        guard()
        compute["attempts"] += 1
        try:
            response = client(cfg["provider"]).post(
                URL[cfg["provider"]], json=data, headers={}, timeout=cfg["timeout_s"]
            )
            _CONNECTED.add(cfg["run"])
        except httpx.TimeoutException:
            raise ReviewError(
                503, "VLM_TIMEOUT", "Quá hạn. Kiểm tra yêu cầu cũ trước khi thử lại."
            ) from None
        except httpx.TransportError:
            raise ReviewError(503, "VLM_UNAVAILABLE", helper) from None
        try:
            obj = response.json()
        except ValueError:
            obj = {}
        obj = obj if isinstance(obj, dict) else {}
        for name, key in (("prompt_tokens", "prompt_eval_count"), ("completion_tokens", "eval_count")):
            if type(obj.get(key)) is int:
                compute[name] = compute.get(name, 0) + obj[key]
        if response.status_code != 200 or obj.get("error"):
            raise ReviewError(503, "VLM_UNAVAILABLE", f"HTTP {response.status_code}. " + helper)
        try:
            if obj["done"] is not True or obj.get("done_reason", "stop") != "stop":
                raise ValueError()
            result = validate(json.loads(obj["message"]["content"]))
        except (KeyError, ValueError, IndexError, TypeError, RecursionError):
            result = None
    if result is not None and not result["errors"]:
        _TESTED.add(cfg["run"])
        return result
    # Tile replies carry names instead of boxes and never report errors, so only reviews reach this line.
    if result is not None and usable(result):
        return result
    raise ReviewError(503, "VLM_INVALID_RESPONSE", "Phản hồi bị cắt, sai JSON hoặc không đủ ID.")


def review(root, cfg, system, labels, jpeg, size, validate, guard, compute):
    """Send the whole image once through the provider of this profile."""
    cloud = CLOUD.get(cfg["provider"])
    if not cloud:
        return request(root, cfg, payload(cfg, system, labels, jpeg), validate, guard, compute)
    with vlm_cloud.claim(digest([cfg["run"], labels, hashlib.sha256(jpeg).hexdigest()])):
        guard()
        data = cloud.payload(cfg, system, labels, cloud.fit_image(jpeg, size))
        result = vlm_cloud.send(
            cloud, root, cfg, data, cloud.quote(cfg, data, size), validate, guard, compute
        )
    if not usable(result):
        raise ReviewError(
            503, "VLM_INVALID_RESPONSE", "Qwen không trả kết luận hợp lệ cho nhãn nào. Bạn có thể tự chấm lại."
        )
    _CONNECTED.add(cfg["run"])
    _TESTED.add(cfg["run"])
    return result
