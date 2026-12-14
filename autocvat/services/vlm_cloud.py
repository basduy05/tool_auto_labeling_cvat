"""Rules shared by every cloud evaluator: one image is one request, paid for from a local budget.

There is no retry, repair call or fallback model here. A provider module supplies the endpoint, the
key, the price of an answer and the meaning of its errors.
"""

import io
import json
import math
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from functools import lru_cache
from threading import Lock

import httpx
from PIL import Image

from autocvat.services.ace_review import ReviewError
from autocvat.services.studio_storage import data_root

DATA_URI_LIMIT = 10_485_760
MIN_SIDE, MAX_RATIO = 10, 200
REPLY_LIMIT = 8_000_000
NANO = 10**9
RECONCILE = "Chạy python tools/vlm_budget.py để đối soát."

_SLOT = Lock()
_SENDING = set()


class Ledger:
    """Integer nano-USD per provider. An unknown charge stays held across restarts and blocks new ones."""

    def __init__(self, provider, label, legacy=False):
        self.provider, self.label = provider, label
        self.active = set()  # Requests on their way now. Their cost is not unknown yet.
        self.legacy = legacy  # The first OpenRouter profile kept its charges in another table.

    def _db(self, root):
        path = data_root(root) / "vlm_budget.sqlite3"
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=10)
        db.execute(
            "CREATE TABLE IF NOT EXISTS provider_charges (id INTEGER PRIMARY KEY, provider TEXT, run TEXT,"
            " created REAL, amount INTEGER, pending INTEGER)"
        )
        return db

    def _has_legacy(self, db):
        return self.legacy and db.execute("SELECT 1 FROM sqlite_master WHERE name='charges'").fetchone()

    def _total(self, db, path):
        rows = db.execute(
            "SELECT id,amount,pending FROM provider_charges WHERE provider=?", (self.provider,)
        ).fetchall()
        used = sum(row[1] for row in rows)
        pending = sum(1 for row in rows if row[2] and (str(path), row[0]) not in self.active)
        if self._has_legacy(db):
            old = db.execute("SELECT coalesce(sum(amount),0),coalesce(sum(pending),0) FROM charges").fetchone()
            used, pending = used + old[0], pending + old[1]
        return used / NANO, pending

    def spent(self, root):
        """USD recorded so far, including held amounts, and how many requests are unresolved."""
        with closing(self._db(root)) as db, db:
            return self._total(db, data_root(root))

    def check(self, cfg, used, pending, amount):
        if pending:
            raise ReviewError(
                409, "VLM_COST_UNKNOWN", f"Còn {pending} yêu cầu {self.label} chưa rõ chi phí. {RECONCILE}"
            )
        if round((used + amount) * NANO) > round(cfg["budget_usd"] * NANO):
            raise ReviewError(
                409,
                "VLM_BUDGET_EXHAUSTED",
                f"Hết ngân sách {self.label}. Đã ghi {used:.4f} trên {cfg['budget_usd']:g} USD.",
            )

    def reserve(self, root, cfg, amount):
        with closing(self._db(root)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.check(cfg, *self._total(db, data_root(root)), amount)
            charge = db.execute(
                "INSERT INTO provider_charges(provider,run,created,amount,pending) VALUES (?,?,?,?,1)",
                (self.provider, cfg["run"], time.time(), math.ceil(amount * NANO)),
            ).lastrowid
        self.active.add((str(data_root(root)), charge))
        return charge

    def release(self, root, charge):
        """The request ended. If nothing settled it, its cost is now unknown."""
        self.active.discard((str(data_root(root)), charge))

    def settle(self, root, charge, amount):
        with closing(self._db(root)) as db, db:
            db.execute(
                "UPDATE provider_charges SET amount=?,pending=0 WHERE id=? AND pending=1",
                (math.ceil(amount * NANO), charge),
            )

    def reconcile(self, root, amount=None):
        """Close unresolved requests. Without an amount, keep the most each one could have cost."""
        value = None if amount is None else math.ceil(amount * NANO)
        with closing(self._db(root)) as db, db:
            done = db.execute(
                "UPDATE provider_charges SET amount=coalesce(?,amount),pending=0 WHERE pending=1 AND provider=?",
                (value, self.provider),
            ).rowcount
            if self._has_legacy(db):
                done += db.execute(
                    "UPDATE charges SET amount=coalesce(?,amount),pending=0 WHERE pending=1", (value,)
                ).rowcount
            return done


def check_numbers(cfg):
    """Raise ValueError when a profile cannot keep the one-request and budget rules."""
    numbers = ("price_input_usd_per_million", "price_output_usd_per_million", "budget_usd", "temperature")
    if (
        cfg["max_retries"] != 0
        or cfg["enable_thinking"] is not False
        or cfg.get("stream", False) is not False
        or type(cfg["max_tokens"]) is not int
        or not 256 <= cfg["max_tokens"] <= 131_072
        or any(type(cfg[k]) not in (int, float) or not math.isfinite(cfg[k]) or cfg[k] < 0 for k in numbers)
        or not cfg["budget_usd"]
        or not cfg["price_output_usd_per_million"]
        or cfg["temperature"] >= 2
    ):
        raise ValueError("Invalid cloud profile")


def check_key(key, env, label):
    if not key:
        raise ReviewError(
            409, "VLM_KEY_MISSING", f"Chưa có khóa API {label}. Đặt biến {env} rồi khởi động lại Studio."
        )
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise ReviewError(409, "VLM_KEY_INVALID", f"Biến {env} chứa ký tự không hợp lệ.")
    return key


def cost(cfg, input_tokens, output_tokens):
    return (
        input_tokens / 1_000_000 * cfg["price_input_usd_per_million"]
        + output_tokens / 1_000_000 * cfg["price_output_usd_per_million"]
    )


def budget_facts(root, cfg, ledger, key, most):
    """Read-only facts for the Studio. This never contacts the provider."""
    used, pending = ledger.spent(root)
    return {
        "provider_label": ledger.label,
        "key_configured": bool(key),
        "max_cost_per_image_usd": most,
        "price_input_usd_per_million": cfg["price_input_usd_per_million"],
        "price_output_usd_per_million": cfg["price_output_usd_per_million"],
        "budget_limit_usd": cfg["budget_usd"],
        "budget_used_usd": used,
        "pending_charges": pending,
    }


def fit_image(jpeg, size):
    """Keep every pixel. Only JPEG quality drops when the encoded image exceeds the limit."""
    if min(size) < MIN_SIDE or max(size) > MAX_RATIO * min(size):
        raise ReviewError(422, "VLM_INPUT_INVALID", "Qwen không nhận ảnh quá nhỏ hoặc quá dài.")
    room = (DATA_URI_LIMIT - 64) // 4 * 3
    if len(jpeg) <= room:
        return jpeg
    with Image.open(io.BytesIO(jpeg)) as frame:
        for quality in (88, 80, 72):
            buf = io.BytesIO()
            frame.save(buf, format="JPEG", quality=quality)
            if buf.tell() <= room:
                return buf.getvalue()
    raise ReviewError(422, "VLM_INPUT_INVALID", "Ảnh sau mã hóa vượt giới hạn 10 MB. Hãy dùng ảnh nhỏ hơn.")


@lru_cache(maxsize=1)
def client():
    # httpx retries nothing unless asked. State it, because a resend would cost money.
    return httpx.Client(
        transport=httpx.HTTPTransport(retries=0), trust_env=False, follow_redirects=False
    )


def count_tokens(cfg, body, compute):
    """Copy the token counts into compute with their estimated cost. Return them, or None if absent."""
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    counts = [usage.get(k) for k in ("prompt_tokens", "completion_tokens")]
    if any(type(n) is not int or n < 0 for n in counts):
        return None
    compute.update(
        prompt_tokens=counts[0],
        completion_tokens=counts[1],
        total_tokens=sum(counts),
        estimated_cost_usd=cost(cfg, *counts),
    )
    return counts


def _post(url, data, key, limit):
    """One POST. httpx limits each read, so a slow trickle needs this overall deadline."""
    deadline = time.monotonic() + limit
    raw = bytearray()
    with client().stream(
        "POST", url, json=data, headers={"Authorization": "Bearer " + key}, timeout=limit
    ) as response:
        for chunk in response.iter_bytes():
            raw += chunk
            if time.monotonic() > deadline:
                raise httpx.ReadTimeout("Total time exceeded")
            if len(raw) > REPLY_LIMIT:
                raise httpx.ReadError("Reply too large")
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        body = None
    wait = response.headers.get("Retry-After", "")
    wait = int(wait) if re.fullmatch(r"\d{1,6}", wait) else None
    return response.status_code, body if isinstance(body, dict) else {}, wait


def read_json(content):
    """Parse one JSON object, with or without a code fence or a short sentence around it."""
    try:
        return json.loads(content)
    except ValueError:
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end < start:
            raise
        return json.loads(content[start : end + 1])


@contextmanager
def claim(key):
    """Refuse a second copy of an image that is still being sent, such as after a double click."""
    if key in _SENDING:
        raise ReviewError(409, "VLM_BUSY", "Ảnh này đang được gửi. Chờ kết quả, Studio không gửi trùng.")
    _SENDING.add(key)
    try:
        yield
    finally:
        _SENDING.discard(key)


def send(provider, root, cfg, data, amount, validate, guard, compute):
    """Send one image once. Hold the highest possible cost first, then settle what the reply reports."""
    ledger, name = provider.LEDGER, provider.LEDGER.label
    with _SLOT:
        guard()
        key = provider.api_key()
        charge = ledger.reserve(root, cfg, amount)
        try:
            compute["attempts"] += 1
            try:
                status, body, wait = _post(provider.endpoint(cfg), data, key, cfg["timeout_s"])
            except (httpx.ConnectError, httpx.ConnectTimeout):
                ledger.settle(root, charge, 0)  # Nothing left this machine.
                raise ReviewError(
                    503, "VLM_NETWORK", f"Không kết nối được {name}. Kiểm tra mạng rồi tự chấm lại."
                ) from None
            except httpx.TimeoutException:
                compute["cost_unknown"] = True
                raise ReviewError(
                    503, "VLM_TIMEOUT", f"{name} trả lời quá hạn. Không tự gửi lại vì có thể đã tính phí. {RECONCILE}"
                ) from None
            except httpx.HTTPError:
                compute["cost_unknown"] = True
                raise ReviewError(
                    503, "VLM_NETWORK", f"Mất kết nối khi chờ {name}. Chưa rõ chi phí. {RECONCILE}"
                ) from None
            tokens = count_tokens(cfg, body, compute)
            charged = provider.charged(status, body, compute)
            if charged is None:
                compute["cost_unknown"] = True
            else:
                ledger.settle(root, charge, charged)
            refusal = provider.failure(status, body)
            if refusal:
                code, message = refusal
                if wait:  # Shown to the user, never acted on: this evaluator does not resend.
                    message += f" Nhà cung cấp yêu cầu chờ {wait} giây."
                if compute.get("cost_unknown"):
                    message += " Chưa rõ chi phí. " + RECONCILE
                raise ReviewError(503, code, message if status == 200 else f"{message} (HTTP {status})")
        finally:
            ledger.release(root, charge)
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
    # The reply itself can echo the labels, so only the kind of fault and its length are reported.
    fault = "Qwen không trả nội dung"
    try:
        if finish != "stop" or not isinstance(content, str) or not content.strip():
            raise ValueError()
        fault = "Qwen trả JSON không hợp lệ"
        parsed = read_json(content)
        fault = "Qwen trả lời thiếu phần bắt buộc"
        result = validate(parsed)
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        length = f" (viết {tokens[1]} token rồi dừng)" if tokens else ""
        raise ReviewError(
            503, "VLM_INVALID_RESPONSE", f"{fault}{length}. Không gọi lại. Bạn có thể tự chấm lại."
        ) from None
    result["near_limit"] = bool(tokens and tokens[1] >= 0.9 * cfg["max_tokens"])
    return result
