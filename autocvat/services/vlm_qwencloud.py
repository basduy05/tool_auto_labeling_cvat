"""QwenCloud transport. One image is one HTTP request: no retry, no repair call, no fallback model.

The key comes only from the environment. It never enters results, logs, errors or the browser.
Costs are estimates from token usage and configured prices, not charges read from the account.
"""

import base64
import json
import math
import os

from autocvat.services import vlm_cloud as cloud

PROVIDER = "qwencloud"
KEY_ENV = "DASHSCOPE_API_KEY"
# Requests carry the key and the user's image, so hosts are fixed in code and never read from config.
REGIONS = {
    "ap-southeast-1": {
        "label": "Singapore",
        "endpoint": "https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1/chat/completions",
    },
}
# One image token covers 32x32 pixels. QwenCloud scales larger images down to these totals.
MAX_PIXELS = {True: 16_777_216, False: 2_621_440}
TEXT_TOKEN_ALLOWANCE = 12_000
# QwenCloud rejected these before running the model.
NOT_CHARGED = (400, 401, 402, 403, 404, 422, 429)
LEDGER = cloud.Ledger(PROVIDER, "QwenCloud")


def check(cfg):
    cloud.check_numbers(cfg)  # JSON mode needs thinking off, which this also requires
    if cfg["region"] not in REGIONS or type(cfg["vl_high_resolution_images"]) is not bool:
        raise ValueError("Invalid QwenCloud profile")


def endpoint(cfg):
    return REGIONS[cfg["region"]]["endpoint"]


def _key():
    return (os.getenv(KEY_ENV) or "").strip()


def api_key():
    return cloud.check_key(_key(), KEY_ENV, LEDGER.label)


def image_tokens(cfg, width, height):
    pixels = min((width + 31) * (height + 31), MAX_PIXELS[cfg["vl_high_resolution_images"]] * 1.1)
    return math.ceil(pixels / 1024) + 2


def ceiling(cfg, size=None, text=None):
    """The most one request can cost. A token is never shorter than one UTF-8 byte."""
    width, height = size or (4096, 4096)
    words = TEXT_TOKEN_ALLOWANCE if text is None else len(text.encode("utf8")) + 64
    return cloud.cost(cfg, image_tokens(cfg, width, height) + words, cfg["max_tokens"])


def describe(root, cfg):
    return {
        **cloud.budget_facts(root, cfg, LEDGER, _key(), ceiling(cfg)),
        "region": cfg["region"],
        "region_label": REGIONS[cfg["region"]]["label"],
    }


fit_image = cloud.fit_image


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


def charged(status, body, compute):
    """QwenCloud reports tokens, not money, so the estimate is the best figure. None means unknown."""
    if "estimated_cost_usd" in compute:
        return compute["estimated_cost_usd"]
    return 0 if status in NOT_CHARGED or 300 <= status < 400 else None


def failure(status, body):
    """Map a refusal to one message. Provider text is never shown since it can echo the request."""
    if status == 200 and not body.get("error"):
        return None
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


def quote(cfg, data, size):
    """The most this exact request can cost."""
    return ceiling(cfg, size, data["messages"][0]["content"] + data["messages"][1]["content"][1]["text"])
