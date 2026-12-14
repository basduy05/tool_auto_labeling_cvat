"""QwenCloud transport. One image is one HTTP request: no retry, no repair call, no fallback model.

The key comes only from the environment. It never enters results, logs, errors or the browser.
Costs are estimates from token usage and configured prices, not charges read from the account.
"""

import base64
import io
import json
import math
import os
import re
import sqlite3
import time
from contextlib import closing
from functools import lru_cache
from threading import Lock

import httpx
from PIL import Image

from autocvat.services.ace_review import ReviewError
from autocvat.services.studio_storage import data_root

PROVIDER = "qwencloud"
KEY_ENV = "DASHSCOPE_API_KEY"
# Requests carry the key and the user's image, so hosts are fixed in code and never read from config.
REGIONS = {
    "ap-southeast-1": {
        "label": "Singapore",
        "endpoint": "https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1/chat/completions",
    },
}
DATA_URI_LIMIT = 10_485_760
MIN_SIDE, MAX_RATIO = 10, 200
# One image token covers 32x32 pixels. QwenCloud scales larger images down to these totals.
MAX_PIXELS = {True: 16_777_216, False: 2_621_440}
TEXT_TOKEN_ALLOWANCE = 12_000
# QwenCloud rejected these before running the model.
NOT_CHARGED = (400, 401, 402, 403, 404, 422, 429)
NANO = 10**9
RECONCILE = "Chạy python tools/qwencloud_budget.py để đối soát."

_SLOT = Lock()


def check(cfg):
    """Raise ValueError when a profile cannot keep the one-request and budget rules."""
    numbers = ("price_input_usd_per_million", "price_output_usd_per_million", "budget_usd", "temperature")
    if (
        cfg["region"] not in REGIONS
        or cfg["max_retries"] != 0
        or cfg["enable_thinking"] is not False  # JSON mode needs thinking off
        or cfg.get("stream", False) is not False
        or type(cfg["vl_high_resolution_images"]) is not bool
        or type(cfg["max_tokens"]) is not int
        or not 256 <= cfg["max_tokens"] <= 131_072
        or any(type(cfg[k]) not in (int, float) or not math.isfinite(cfg[k]) or cfg[k] < 0 for k in numbers)
        or not cfg["budget_usd"]
        or not cfg["price_output_usd_per_million"]
        or cfg["temperature"] >= 2
    ):
        raise ValueError("Invalid QwenCloud profile")


def api_key():
    key = (os.getenv(KEY_ENV) or "").strip()
    if not key:
        raise ReviewError(
            409, "VLM_KEY_MISSING", f"Chưa có khóa API QwenCloud. Đặt biến {KEY_ENV} rồi khởi động lại Studio."
        )
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise ReviewError(409, "VLM_KEY_INVALID", f"Biến {KEY_ENV} chứa ký tự không hợp lệ.")
    return key


def cost(cfg, input_tokens, output_tokens):
    return (
        input_tokens / 1_000_000 * cfg["price_input_usd_per_million"]
        + output_tokens / 1_000_000 * cfg["price_output_usd_per_million"]
    )


def image_tokens(cfg, width, height):
    pixels = min((width + 31) * (height + 31), MAX_PIXELS[cfg["vl_high_resolution_images"]] * 1.1)
    return math.ceil(pixels / 1024) + 2


def ceiling(cfg, size=None, text=None):
    """The most one request can cost. A token is never shorter than one UTF-8 byte."""
    width, height = size or (4096, 4096)
    words = TEXT_TOKEN_ALLOWANCE if text is None else len(text.encode("utf8")) + 64
    return cost(cfg, image_tokens(cfg, width, height) + words, cfg["max_tokens"])


def _db(root):
    path = data_root(root) / "vlm_budget.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute(
        "CREATE TABLE IF NOT EXISTS provider_charges (id INTEGER PRIMARY KEY, provider TEXT, run TEXT,"
        " created REAL, amount INTEGER, pending INTEGER)"
    )
    return db


def spent(root):
    """Estimated USD recorded so far, including held amounts, and how many requests are unresolved."""
    with closing(_db(root)) as db, db:
        used, pending = db.execute(
            "SELECT coalesce(sum(amount),0),coalesce(sum(pending),0) FROM provider_charges WHERE provider=?",
            (PROVIDER,),
        ).fetchone()
    return used / NANO, pending


def check_budget(cfg, used, pending, amount):
    if pending:
        raise ReviewError(
            409, "VLM_COST_UNKNOWN", f"Còn {pending} yêu cầu QwenCloud chưa rõ chi phí. {RECONCILE}"
        )
    if round((used + amount) * NANO) > round(cfg["budget_usd"] * NANO):
        raise ReviewError(
            409,
            "VLM_BUDGET_EXHAUSTED",
            f"Hết ngân sách QwenCloud. Ước tính đã dùng {used:.4f} trên {cfg['budget_usd']:g} USD.",
        )


def reserve(root, cfg, amount):
    with closing(_db(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        used, pending = db.execute(
            "SELECT coalesce(sum(amount),0),coalesce(sum(pending),0) FROM provider_charges WHERE provider=?",
            (PROVIDER,),
        ).fetchone()
        check_budget(cfg, used / NANO, pending, amount)
        return db.execute(
            "INSERT INTO provider_charges(provider,run,created,amount,pending) VALUES (?,?,?,?,1)",
            (PROVIDER, cfg["run"], time.time(), math.ceil(amount * NANO)),
        ).lastrowid


def settle(root, charge, amount):
    with closing(_db(root)) as db, db:
        db.execute(
            "UPDATE provider_charges SET amount=?,pending=0 WHERE id=? AND pending=1",
            (math.ceil(amount * NANO), charge),
        )


def reconcile(root, amount=None):
    """Close unresolved requests. Without an amount, keep the most each one could have cost."""
    with closing(_db(root)) as db, db:
        return db.execute(
            "UPDATE provider_charges SET amount=coalesce(?,amount),pending=0 WHERE pending=1 AND provider=?",
            (None if amount is None else math.ceil(amount * NANO), PROVIDER),
        ).rowcount


def describe(root, cfg):
    """Read-only facts for the Studio. This never contacts QwenCloud."""
    out = {
        "region": cfg["region"],
        "region_label": REGIONS[cfg["region"]]["label"],
        "key_configured": bool((os.getenv(KEY_ENV) or "").strip()),
        "max_cost_per_image_usd": ceiling(cfg),
        "price_input_usd_per_million": cfg["price_input_usd_per_million"],
        "price_output_usd_per_million": cfg["price_output_usd_per_million"],
        "budget_limit_usd": cfg["budget_usd"],
    }
    used, pending = spent(root)
    out.update(budget_used_usd=used, pending_charges=pending)
    return out


def fit_image(jpeg, size):
    """Keep every pixel. Only JPEG quality drops when the encoded image exceeds the API limit."""
    if min(size) < MIN_SIDE or max(size) > MAX_RATIO * min(size):
        raise ReviewError(422, "VLM_INPUT_INVALID", "QwenCloud không nhận ảnh quá nhỏ hoặc quá dài.")
    room = (DATA_URI_LIMIT - 64) // 4 * 3
    if len(jpeg) <= room:
        return jpeg
    with Image.open(io.BytesIO(jpeg)) as frame:
        for quality in (88, 80, 72):
            buf = io.BytesIO()
            frame.save(buf, format="JPEG", quality=quality)
            if buf.tell() <= room:
                return buf.getvalue()
    raise ReviewError(422, "VLM_INPUT_INVALID", "Ảnh vượt giới hạn 10 MB của QwenCloud. Hãy dùng ảnh nhỏ hơn.")


def payload(cfg, system, labels, jpeg):
    text = json.dumps(labels, ensure_ascii=False, separators=(",", ":"))
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    return {
        "model": cfg["model"],
        "stream": False,
        "enable_thinking": False,
        "vl_high_resolution_images": cfg["vl_high_resolution_images"],
        "temperature": cfg["temperature"],
        # QwenCloud deprecated max_tokens in favor of this name.
        "max_completion_tokens": cfg["max_tokens"],
        # Image input does not support json_schema, so the server validates every field.
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": uri}},
                    {"type": "text", "text": "Input labels as JSON data: " + text},
                ],
            },
        ],
    }


@lru_cache(maxsize=1)
def client():
    # httpx retries nothing unless asked. State it, because a resend would cost money.
    return httpx.Client(
        transport=httpx.HTTPTransport(retries=0), trust_env=False, follow_redirects=False
    )


# Documented HTTP 403 causes. Each entry is (text in the code or message, our code, what to fix).
REFUSED = (
    ("unpurchased", "VLM_BILLING",
     "Tài khoản QwenCloud chưa được dùng model này. Hoàn tất thông tin thanh toán trên trang QwenCloud. [Unpurchased]"),
    ("ip access denied", "VLM_ACCESS_DENIED",
     "Khóa API chặn địa chỉ mạng của máy này. Sửa danh sách IP được phép của khóa. [IP]"),
    ("api-key restrictions", "VLM_ACCESS_DENIED",
     "Khóa API không được phép dùng model này. Đổi phạm vi model của khóa thành All. [API-Key restrictions]"),
    ("workspace.accessdenied", "VLM_ACCESS_DENIED",
     "Khóa API không có quyền vào workspace. Tạo khóa ở workspace mặc định. [Workspace.AccessDenied]"),
    ("endpoint.accessdenied", "VLM_ACCESS_DENIED",
     "QwenCloud báo model này đã ngừng ở khu vực đang dùng. [Endpoint.AccessDenied]"),
    ("model.accessdenied", "VLM_ACCESS_DENIED",
     "Workspace của khóa chưa được cấp model này. Cấp quyền hoặc tạo khóa ở workspace mặc định. [Model.AccessDenied]"),
)


def _failure(status, body):
    """Map a refusal to one message. Provider text is never shown since it can echo the request."""
    error = body.get("error") if isinstance(body.get("error"), dict) else body
    code = " ".join(str(error.get(k) or "") for k in ("code", "type"))
    low = code.lower()
    if "freetieronly" in low:
        return "VLM_QUOTA_EXHAUSTED", "Hết hạn mức miễn phí của QwenCloud. Kiểm tra tài khoản trước khi chấm tiếp."
    if "arrearage" in low or status == 402:
        return "VLM_BILLING", "Tài khoản QwenCloud đang bị hạn chế thanh toán. Kiểm tra mục thanh toán."
    if status == 401 or "apikey" in low or "api_key" in low:
        return "VLM_KEY_INVALID", "QwenCloud từ chối khóa API. Kiểm tra khóa có thuộc khu vực Singapore."
    if status == 429:
        if "quota" in low:
            return "VLM_QUOTA_EXHAUSTED", "Đã hết hạn mức QwenCloud của tài khoản. Chờ hạn mức mới hoặc kiểm tra tài khoản."
        return "VLM_RATE_LIMITED", "QwenCloud báo gửi quá nhanh. Chờ một lúc rồi tự chấm lại."
    if status == 404 or 300 <= status < 400:
        return "VLM_ENDPOINT", "Sai địa chỉ, khu vực hoặc tên model QwenCloud. Kiểm tra cấu hình máy chủ."
    if status == 403:
        seen = f"{low} {error.get('message') or ''}".lower()
        for text, name, message in REFUSED:
            if text in seen:
                return name, message
        return "VLM_ACCESS_DENIED", (
            "QwenCloud từ chối nhưng không nêu rõ lý do. Kiểm tra thanh toán, phạm vi model và workspace của khóa."
        )
    if "datainspection" in low.replace("_", ""):
        return "VLM_IMAGE_REJECTED", "QwenCloud từ chối nội dung của ảnh này."
    if status in (400, 422):
        return "VLM_REQUEST_REJECTED", "QwenCloud không nhận yêu cầu. Kiểm tra cấu hình model và ảnh."
    return "VLM_UNAVAILABLE", "QwenCloud đang lỗi. Thử lại sau."


def _usage(body):
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    counts = [usage.get(k) for k in ("prompt_tokens", "completion_tokens")]
    if any(type(n) is not int or n < 0 for n in counts):
        return None
    return counts


def request(root, cfg, data, size, validate, guard, compute):
    """Send one image once. Hold the highest possible cost first, then settle it from real usage."""
    text = data["messages"][0]["content"] + data["messages"][1]["content"][1]["text"]
    with _SLOT:
        guard()
        headers = {"Authorization": "Bearer " + api_key()}
        amount = ceiling(cfg, size, text)
        charge = reserve(root, cfg, amount)
        compute["attempts"] += 1
        try:
            response = client().post(
                REGIONS[cfg["region"]]["endpoint"], json=data, headers=headers, timeout=cfg["timeout_s"]
            )
        except (httpx.ConnectError, httpx.ConnectTimeout):
            settle(root, charge, 0)  # Nothing left this machine.
            raise ReviewError(
                503, "VLM_NETWORK", "Không kết nối được QwenCloud. Kiểm tra mạng rồi tự chấm lại."
            ) from None
        except httpx.TimeoutException:
            compute["cost_unknown"] = True
            raise ReviewError(
                503, "VLM_TIMEOUT", "QwenCloud trả lời quá hạn. Không tự gửi lại vì có thể đã tính phí. " + RECONCILE
            ) from None
        except httpx.HTTPError:
            compute["cost_unknown"] = True
            raise ReviewError(
                503, "VLM_NETWORK", "Mất kết nối khi chờ QwenCloud. Chưa rõ chi phí. " + RECONCILE
            ) from None
        status = response.status_code
        try:
            body = response.json()
        except ValueError:
            body = None
        body = body if isinstance(body, dict) else {}
        tokens = _usage(body)
        if tokens:
            estimated = cost(cfg, *tokens)
            settle(root, charge, estimated)
            compute.update(
                prompt_tokens=tokens[0],
                completion_tokens=tokens[1],
                total_tokens=sum(tokens),
                estimated_cost_usd=estimated,
            )
        elif status in NOT_CHARGED or 300 <= status < 400:
            settle(root, charge, 0)
        else:
            compute["cost_unknown"] = True
        if status != 200 or body.get("error"):
            code, message = _failure(status, body)
            if compute.get("cost_unknown"):
                message += " Chưa rõ chi phí. " + RECONCILE
            raise ReviewError(503, code, f"{message} (HTTP {status})")
    try:
        choice = body["choices"][0]
        finish, content = choice["finish_reason"], choice["message"]["content"]
    except (KeyError, IndexError, TypeError):
        finish, content = None, None
    if finish == "length":
        raise ReviewError(
            503,
            "VLM_TRUNCATED",
            f"Phản hồi bị cắt ở {cfg['max_tokens']} token. Chưa thể kết luận. Tăng max_tokens rồi tự chấm lại.",
        )
    try:
        if finish != "stop" or not isinstance(content, str):
            raise ValueError()
        fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", content, re.S)
        result = validate(json.loads(fenced.group(1) if fenced else content))
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        raise ReviewError(
            503, "VLM_INVALID_RESPONSE", "Qwen trả JSON không hợp lệ. Không gọi lại. Bạn có thể tự chấm lại."
        ) from None
    result["near_limit"] = bool(tokens and tokens[1] >= 0.9 * cfg["max_tokens"])
    return result
