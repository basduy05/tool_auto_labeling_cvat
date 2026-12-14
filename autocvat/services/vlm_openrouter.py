"""OpenRouter transport, pinned to one endpoint per profile.

OpenRouter only forwards a request. The image is processed by the endpoint named in the profile, so
the public catalog is checked before an image leaves: the endpoint must still accept images, cost no
more than configured and, unless the profile openly gives that up, promise zero data retention. That
check sends no key and no image.
"""

import base64
import json
import math
import os
import re
import time
from threading import Lock

import httpx

from autocvat.services import vlm_cloud as cloud
from autocvat.services import vlm_regions
from autocvat.services.ace_review import ReviewError
from autocvat.services.scoring_diagnostics import safe_text

PROVIDER = "openrouter"
KEY_ENV = "OPENROUTER_API_KEY"
# Requests carry the key and the user's image, so hosts are fixed in code and never read from config.
API = "https://openrouter.ai/api/v1"
LEDGER = cloud.Ledger(PROVIDER, "OpenRouter", legacy=True)
# "prompt" is for endpoints without a JSON mode: the field is left out and the prompt states the shape.
JSON_MODES = ("json_object", "prompt")
TEXT_TOKEN_ALLOWANCE = 12_000
# OpenRouter refused these before any endpoint ran the model.
NOT_CHARGED = (400, 401, 402, 403, 404, 413, 422, 429)
ROUTE_TTL = 600
SLUG = r"[a-z0-9-]+(/[a-z0-9.-]+)*"
# Either nothing may be kept, or the profile says that the endpoint stores data. No half measures.
PRIVACY = ((True, "deny"), (False, "allow"))

_ROUTES = {}
_ROUTE_LOCK = Lock()


def _ignored(cfg):
    return cfg.get("provider_ignore", [])


def check(cfg):
    cloud.check_numbers(cfg)
    ignored = _ignored(cfg)
    if (
        not re.fullmatch(r"qwen/[a-z0-9.-]+", cfg["model"])
        or not re.fullmatch(SLUG, cfg["provider_slug"])
        or not isinstance(ignored, list)
        or not all(re.fullmatch(SLUG, x) and x.startswith(cfg["provider_slug"] + "/") for x in ignored)
        or type(cfg["require_zdr"]) is not bool
        or (cfg["require_zdr"], cfg["data_collection"]) not in PRIVACY
        or cfg["json_mode"] not in JSON_MODES
    ):
        raise ValueError("Invalid OpenRouter profile")


def endpoint(cfg):
    return API + "/chat/completions"


def _key():
    return (os.getenv(KEY_ENV) or "").strip()


def api_key():
    return cloud.check_key(_key(), KEY_ENV, LEDGER.label)


def ceiling(cfg, size=None, text=None):
    """The most one request can cost."""
    words = TEXT_TOKEN_ALLOWANCE if text is None else len(text.encode("utf8")) + 64
    return cloud.cost(cfg, _input_tokens(cfg, size or (4096, 4096), words), cfg["max_tokens"])


def _input_tokens(cfg, size, words):
    """28 pixels per token side is the costlier of Qwen's two patch sizes."""
    sent = vlm_regions.sizes(size, cfg["regions"]) if cfg.get("regions") else [size]
    return words + sum(math.ceil((w + 27) * (h + 27) / 784) + 2 for w, h in sent)


def describe(root, cfg):
    route = _ROUTES.get(_route_key(cfg)) or {}
    return {
        **cloud.budget_facts(root, cfg, LEDGER, _key(), ceiling(cfg)),
        "provider_slug": cfg["provider_slug"],
        "provider_ignore": _ignored(cfg),
        "zdr_required": cfg["require_zdr"],
        "json_mode": cfg["json_mode"],
        "route_checked_at": route.get("checked_at"),
    }


fit_image = cloud.fit_image


def _image(jpeg):
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    return {"type": "image_url", "image_url": {"url": uri}}


def payload(cfg, system, labels, jpeg):
    text = json.dumps(labels, ensure_ascii=False, separators=(",", ":"))
    content = [{"type": "text", "text": "Input labels as JSON data: " + text}, _image(jpeg)]
    if cfg.get("regions"):
        for caption, part in vlm_regions.cut(jpeg, cfg["regions"]):
            content += [{"type": "text", "text": caption}, _image(part)]
    data = {
        "model": cfg["model"],
        "stream": False,
        # Off, not hidden: "exclude" would still run and bill the reasoning.
        "reasoning": {"enabled": False},
        "temperature": cfg["temperature"],
        "max_tokens": cfg["max_tokens"],
        "provider": {
            "only": [cfg["provider_slug"]],
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": cfg["data_collection"],
        },
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
    }
    if cfg["require_zdr"]:
        data["provider"]["zdr"] = True
    if _ignored(cfg):
        data["provider"]["ignore"] = _ignored(cfg)
    if cfg["json_mode"] == "json_object":
        data["response_format"] = {"type": "json_object"}
    return data


# The route


def _route_key(cfg):
    return (
        cfg["model"],
        cfg["provider_slug"],
        *_ignored(cfg),
        cfg["require_zdr"],
        cfg["json_mode"],
        cfg["max_tokens"],
    )


def _catalog(path):
    response = cloud.client().get(API + path, timeout=20)
    response.raise_for_status()
    return response.json()["data"]


def _unfit(reason):
    return ReviewError(
        409, "VLM_ROUTE_UNAVAILABLE", f"Chưa gửi ảnh. {reason} Studio không tự hạ mức bảo mật hay đổi endpoint."
    )


def _find(entries, slug, ignored=()):
    # A slug also selects any region or tier below it, so one exact match must be the only match.
    found = [e for e in entries if e["tag"] == slug or e["tag"].startswith(slug + "/")]
    found = [e for e in found if not any(e["tag"] == x or e["tag"].startswith(x + "/") for x in ignored)]
    return found[0] if len(found) == 1 and found[0]["tag"] == slug else None


def _check_route(cfg):
    slug = cfg["provider_slug"]
    try:
        model = _catalog(f"/models/{cfg['model']}/endpoints")
        route = _find(model["endpoints"], slug, _ignored(cfg))
        if not route:
            raise _unfit(f"OpenRouter không còn đúng một endpoint {slug} cho model này.")
        if cfg["require_zdr"]:
            private = [e for e in _catalog("/endpoints/zdr") if e["model_id"] == cfg["model"]]
            retention = _find(private, slug)
            if not retention or retention.get("safety_retention") is not False:
                raise _unfit(f"Endpoint {slug} không còn cam kết Zero Data Retention.")
        if "image" not in model["architecture"]["input_modalities"]:
            raise _unfit("Model này không nhận ảnh.")
        needed = {"max_tokens", "temperature", "reasoning"}
        if cfg["json_mode"] == "json_object":
            needed.add("response_format")
        if lacking := needed - set(route["supported_parameters"]):
            raise _unfit(f"Endpoint {slug} không hỗ trợ {', '.join(sorted(lacking))}.")
        if (route["max_completion_tokens"] or cfg["max_tokens"]) < cfg["max_tokens"]:
            raise _unfit(f"Endpoint {slug} không cho phép {cfg['max_tokens']} token đầu ra.")
        prices = {k: float(v) * 1_000_000 for k, v in route["pricing"].items() if k != "discount"}
        if any(not math.isfinite(v) or v < 0 for v in prices.values()):
            raise ValueError("Price")
        if route.get("supports_implicit_caching") is False:
            # Cache prices then need a cache_control mark, which this request never carries.
            prices = {k: v for k, v in prices.items() if "cache" not in k}
        extra = {k: v for k, v in prices.items() if k not in ("prompt", "completion") and "cache" not in k and v}
        dearest = max([prices["prompt"], *(v for k, v in prices.items() if "cache" in k)])
        return {
            "checked_at": time.time(),
            "input": dearest,
            "output": prices["completion"],
            "extra": sorted(extra),
            "context": route["context_length"],
        }
    except ReviewError:
        raise
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError, IndexError):
        raise ReviewError(
            503, "VLM_NETWORK", "Chưa gửi ảnh vì không kiểm tra được endpoint OpenRouter. Kiểm tra mạng rồi tự chấm lại."
        ) from None


def verify_route(cfg):
    """Confirm the pinned endpoint from the public catalog. One answer covers a job for ten minutes."""
    with _ROUTE_LOCK:
        key = _route_key(cfg)
        route = _ROUTES.get(key)
        if not route or not 0 <= time.time() - route["checked_at"] < ROUTE_TTL:
            _ROUTES.pop(key, None)
            route = _ROUTES[key] = _check_route(cfg)
    if (
        route["extra"]
        or route["input"] > cfg["price_input_usd_per_million"] + 1e-9
        or route["output"] > cfg["price_output_usd_per_million"] + 1e-9
    ):
        raise _unfit("Đơn giá hiện tại của endpoint cao hơn cấu hình. Cập nhật giá trong configs/vlm_review_v1.json.")
    return route


# The reply


def _error(body):
    """OpenRouter reports a failure during generation inside a 200 reply, at the top or on the choice."""
    if isinstance(body.get("error"), dict):
        return body["error"]
    choices = body.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    if isinstance(first, dict) and isinstance(first.get("error"), dict):
        return first["error"]
    return {"code": None} if body.get("error") else None


def charged(status, body, compute):
    """Credits taken, as reported by OpenRouter. Never derived from tokens, so None means unknown."""
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    if isinstance(body.get("provider"), str):
        compute["provider"] = safe_text(body["provider"], 80)
    details = usage.get("completion_tokens_details")
    if isinstance(details, dict) and type(details.get("reasoning_tokens")) is int:
        compute["reasoning_tokens"] = details["reasoning_tokens"]
    paid = usage.get("cost")
    if type(paid) in (int, float) and math.isfinite(paid) and paid >= 0:
        compute["cost_usd"] = paid
        return paid
    # A documented 503 means that no endpoint met the routing rules, so nothing ran.
    no_route = status == 503 and (_error(body) or {}).get("code") == 503
    return 0 if status in NOT_CHARGED or 300 <= status < 400 or no_route else None


def failure(status, body):
    """Map a refusal to one message. Provider text is never shown since it can echo the request."""
    error = _error(body)
    if status == 200 and not error:
        return None
    error = error or {}
    code = error.get("code") if status == 200 and type(error.get("code")) is int else status
    meta = error.get("metadata") if isinstance(error.get("metadata"), dict) else {}
    source = str(meta.get("limit_source") or "")
    message = str(error.get("message") or "").lower()
    if code == 401:
        return "VLM_KEY_INVALID", "OpenRouter từ chối khóa API. Kiểm tra khóa còn hiệu lực."
    if code == 402:
        if source == "openrouter_in_flight_budget":
            return "VLM_RATE_LIMITED", "OpenRouter đang giữ chỗ chi phí cho yêu cầu khác. Chờ một lúc rồi tự chấm lại."
        return "VLM_BILLING", "Tài khoản hoặc khóa OpenRouter không đủ credit."
    if code == 403:
        if source:
            return "VLM_QUOTA_EXHAUSTED", "Khóa hoặc workspace OpenRouter đã hết hạn mức chi tiêu."
        if "flagged_input" in meta or "reasons" in meta:
            return "VLM_IMAGE_REJECTED", "OpenRouter từ chối nội dung của ảnh này."
        return "VLM_ACCESS_DENIED", "OpenRouter không cho khóa này gửi yêu cầu. Kiểm tra quyền và guardrail của khóa."
    if code == 429 and any(meta.get(k) for k in ("provider_name", "provider_code")):
        return "VLM_RATE_LIMITED", "Endpoint xử lý ảnh đang quá tải, không phải do tài khoản của bạn. Chờ một lúc rồi tự chấm lại."
    if code == 429:
        return "VLM_RATE_LIMITED", "OpenRouter hoặc endpoint đang giới hạn tần suất. Chờ một lúc rồi tự chấm lại."
    if code == 404 or code == 503 or 300 <= code < 400:
        if "data policy" in message or "privacy" in message or "guardrail" in message:
            return "VLM_ENDPOINT", "Cài đặt quyền riêng tư của tài khoản OpenRouter chặn endpoint đã chọn."
        return "VLM_ENDPOINT", "OpenRouter không có endpoint đáp ứng model, ảnh và yêu cầu về dữ liệu."
    if code == 413:
        return "VLM_INPUT_INVALID", "Ảnh quá lớn với OpenRouter."
    if code in (400, 422):
        return "VLM_REQUEST_REJECTED", "OpenRouter không nhận yêu cầu. Kiểm tra cấu hình model và ảnh."
    if code == 408:
        return "VLM_TIMEOUT", "Endpoint xử lý quá hạn. Studio không tự gửi lại."
    return "VLM_UNAVAILABLE", "OpenRouter hoặc endpoint xử lý ảnh đang lỗi. Thử lại sau."


def quote(cfg, data, size):
    """The most this exact request can cost, once the endpoint is confirmed fit to receive the image."""
    text = data["messages"][0]["content"] + "".join(c.get("text", "") for c in data["messages"][1]["content"])
    api_key()
    route = verify_route(cfg)
    if _input_tokens(cfg, size, len(text.encode("utf8"))) + cfg["max_tokens"] > route["context"]:
        raise ReviewError(422, "VLM_INPUT_INVALID", "Ảnh hoặc danh sách nhãn quá lớn cho endpoint đã chọn.")
    return ceiling(cfg, size, text)
