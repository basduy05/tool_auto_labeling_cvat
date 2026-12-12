"""
M31 / AutoCVAT QR Landing - Team A-005 (logic dung chung cho local va Vercel)
-----------------------------------------------------------------------------
Landing page + QR code co the BAT/TAT, HEN GIO, GIOI HAN so nguoi quet.

QR KHONG chua link GitHub truc tiep. QR tro ve server nay (/s/<code>),
server kiem tra trang thai roi moi chuyen huong (302) sang GitHub.

Luu trang thai:
  - Co bien moi truong Upstash/Vercel KV (KV_REST_API_URL + KV_REST_API_TOKEN
    hoac UPSTASH_REDIS_REST_URL + UPSTASH_REDIS_REST_TOKEN) -> luu tren Redis.
  - Khong co -> file data/state.json (local) hoac /tmp (serverless, khong ben).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
from ipaddress import ip_address
import re
import io
import json
import logging
import mimetypes
import os
import secrets
import sqlite3
import sys
import threading
import time
import urllib.request
import csv
from contextlib import closing
from io import StringIO
from functools import lru_cache
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from autocvat.services import landing_updates as updates
from autocvat.services import visit_context as visits
from autocvat.services.scoring_diagnostics import clean_diagnostics, safe_text
from autocvat.services.service_health import StoreMeter, meter_file_operation
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import segno

ROOT = Path(__file__).resolve().parent.parent.parent
STATIC = ROOT / "web_client" / "landing" / "static"
TEMPLATES = ROOT / "web_client" / "landing" / "templates"
DATA = ROOT / "scratch" / "landing_data"

TARGET_URL = "https://github.com/basduy05/tool_auto_labeling_cvat.git"
COOKIE_NAME = "acq_id"
ADMIN_COOKIE = "acq_adm"
USER_COOKIE = "acq_usr"
MAX_LOG = 200
REDIS_KEY = "autocvat_qr:state"
ONLINE_KEY = "autocvat_qr:online"
ADMIN_ONLINE_KEY = "autocvat_qr:admin_online"
USER_ONLINE_KEY = "autocvat_qr:user_online"
AUDIT_KEY = "autocvat_qr:audit"
STUDIO_EVENTS_KEY = "autocvat_qr:studio_events"
TEAM_NOTICE_KEY = "autocvat_qr:team_notice"
_NOT_LOADED = object()
CMS_KEY = "autocvat_qr:cms"
TRIBUTE_LOG_KEY = "autocvat_qr:tribute_logs"
FEEDBACK_LOG_KEY = "autocvat_qr:feedback"
QR_LOG_ARCHIVE = "autocvat_qr:qr_archive"
LANDING_LOG_ARCHIVE = "autocvat_qr:landing_archive"
TRIBUTE_VISIT_KEY = "autocvat_qr:tribute_visit:"
TRIBUTE_DEVICE = re.compile(r"[a-zA-Z0-9_-]{12}")
ONLINE_TTL = 20  # giay: nguoi dung duoc tinh la dang xem truc tuyen
SESSION_TTL = 86400  # 24 gio (1 ngay): tu dong dang xuat sau 1 ngay
GIF_AVATARS_DIR = ROOT / "gifavt"
AVATAR_PREVIEWS = "avatar-previews/v1"
LFS_POINTER = re.compile(rb"version https://git-lfs\.github\.com/spec/v1\r?\noid sha256:([a-f0-9]{64})\r?\nsize ([0-9]+)\r?\n?")

BUILTIN_ROLES = [
    {"id": "annotator", "name": "Người gán nhãn", "is_admin": False, "builtin": True},
    {"id": "reviewer", "name": "Người duyệt", "is_admin": False, "builtin": True},
    {"id": "admin", "name": "Quản trị viên", "is_admin": True, "builtin": True},
]
ROTATE_GRACE = 10  # giay ma cu con dung duoc sau khi tu dong doi
TEAM_KEY = "autocvat_qr:team"
PHOTO_KEY = "autocvat_qr:photo:"
MAX_PHOTO = 450_000  # byte cua data URL anh (anh da nen o trinh duyet)

DEFAULT_TEAM = [
    {"id": "duy", "name": "Nguyễn Bá Duy", "role": "leader",
     "position": "P1 · Inference, Pre-NMS & ViT Embedding",
     "bio": "Phụ trách luồng P1 (đường găng): trích xuất pre_nms_count từ Ultralytics NMS, mã hóa Google ViT embedding (S4) và xuất hợp đồng S1 cho toàn bộ Pool/Calib/Test.",
     "tasks": ["prenms.py: bọc NMS Ultralytics đếm pre_nms_count (dự phòng iou=0.99)",
               "embed.py: trích xuất Google ViT embedding (S4) cho toàn Pool",
               "run_inference_v223.py & cập nhật detector_adapter.py / nodes/Inference.py",
               "Khởi chạy nhánh PAL trên Colab & xuất dữ liệu CLC/LIUS cho Fig. 2/3"]},
    {"id": "nhatanh", "name": "Hoàng Nhật Anh", "role": "member",
     "position": "P2 · Train YOLO11s, Vòng AL & Baselines",
     "bio": "Phụ trách luồng P2 (đường găng): chuyển nhãn BDD→YOLO 10 lớp, dựng vòng Active Learning 4 vòng và chạy song song Random / Entropy / PAL trên Colab & Kaggle T4.",
     "tasks": ["bdd_to_yolo.py & hàm train YOLO11s pretrained COCO (20 epoch, imgsz 640)",
               "pal_al_loop.py (port create_jsons/create_al_dataset từ PPAL)",
               "Baselines random_sampler.py & entropy_sampler.py (port từ PPAL)",
               "Chạy song song 4 vòng AL trên 3 tài khoản Colab + Kaggle T4 dự phòng"]},
    {"id": "cuong", "name": "Nguyễn Đức Cường", "role": "member",
     "position": "P3 · Lõi toán PAL, API & Widget CVAT",
     "bio": "Phụ trách luồng P3: triển khai đúng công thức paper PAL (CLC, LIUS, Class Budget, GUIDE), chốt fixture 20 ảnh, xây dựng API /m31/pal/* và nối Widget CVAT.",
     "tasks": ["m31_core/pal/{lius,budget,guide,selector}.py & tools/pal_select.py",
               "Hợp đồng S2, fixture 20 ảnh (tests/fixtures/pal_v223/) & unit test PAL",
               "Endpoint /m31/pal/score (biến thể CVAT) & /m31/pal/select (PAL gốc)",
               "Nối Widget CVAT hiển thị 3 thanh difficulty/novelty/relevance & phát hành v2.23.0"]},
    {"id": "hung", "name": "Phạm Mạnh Hùng", "role": "member",
     "position": "P4 · Dữ liệu sạch, Chống Leakage & Công sửa",
     "bio": "Phụ trách luồng P4 (Bước 0 chặn mọi bước sau): truy nguồn checkpoint, chia nhóm video + dHash ≤ 6, khóa Test SHA-256, chốt phạm vi và sinh dữ liệu công sửa/tiêm lỗi.",
     "tasks": ["build_split_v223.py: nhóm video + dHash ≤ 6, Pool 10k / Calib / Test 1k (S3)",
               "Báo cáo provenance, leakage.json (passed), bảng 3 trạng thái số liệu cũ",
               "Ma trận điểm yếu & scope_v2.23.json (mặc định pedestrian × night)",
               "edit_cost_v223.py (B_full bằng matcher T-04) & fault_inject.py (5 loại lỗi)"]},
    {"id": "kien", "name": "Đỗ Huy Kiên", "role": "member",
     "position": "P5 · Đánh giá, Thư viện ngoài & Tự sinh Báo cáo",
     "bio": "Phụ trách luồng P5: đánh giá hiệu chuẩn p_tp, tương quan công sửa (B_full & OC-cost), vẽ Fig. 2/3 theo paper PAL và tự sinh báo cáo results.md.",
     "tasks": ["thresholds_prereg.md (chốt ngưỡng Q11–Q12 trước khi xem Test)",
               "eval_v223.py: Brier, biểu đồ hiệu chuẩn 10 nhóm, Spearman ρ & Precision@k",
               "plot_v223.py: Fig. 2 (ranh giới CLC), Fig. 3 (không gian LIUS), đường mAP",
               "Tích hợp OC-cost (MIT, pot) & Cleanlab ObjectLab adapter (Apache-2.0)"]},
]


_OLD_LEADER_MSG_PREFIX = "Thay mặt Team A-005 (Crack The Egg), tôi xin gửi lời cảm ơn chân thành nhất"
DEFAULT_TRIBUTE_CODES = {
    "duy": "2A202603192",
    "nhatanh": "2A202603183",
    "cuong": "2A202603040",
    "hung": "2A202603240",
    "kien": "2A202603216",
}


def _default_cms() -> dict:
    return {
        "announcements": [
            {
                "id": "ann_welcome",
                "title": "Chào mừng đến với AutoCVAT Studio v2.23!",
                "body": "Hệ thống chấm điểm nhãn tiền xử lý theo phương pháp PAL (CVPR 2026) đã sẵn sàng. Hãy hoàn thành các nhiệm vụ để nhận EXP và thăng hạng nhé!",
                "level": "info",
                "active": True,
                "created_at": "2026-12-11 09:00:00",
            }
        ],
        "tribute": {
            "enabled": True,
            "require_setup": True,
            "members": [{"id": mid, "code": code} for mid, code in DEFAULT_TRIBUTE_CODES.items()],
            "leader_name": "Nguyễn Bá Duy",
            "leader_title": "Đôi lời cảm ơn gửi Vingroup, VinUniversity & AI Thực Chiến",
            "leader_msg": "Thay mặt các bạn trong nhóm A-005 (Crack The Egg), em xin gửi lời cảm ơn chân thành tới Vingroup, Trường Đại học VinUniversity và chương trình AI Thực Chiến (AI in Action).\nTrước khi tham gia chương trình, tụi em chủ yếu mới dừng ở lý thuyết. Nhờ có cơ hội được chạm vào bài toán thật và dữ liệu thật, em cùng các bạn mới hiểu rõ hơn khi đưa AI ra thực tế sẽ vướng ở đâu và cần làm cẩn thận từ những điều nhỏ nhất như thế nào. AutoCVAT Studio vẫn còn nhiều điểm có thể hoàn thiện thêm, nhưng đó là toàn bộ tâm huyết mà 5 tụi em đã cố gắng hết sức trong suốt chặng đường vừa qua.",
            "mentor_name": "Anh Doãn Thái Kiên",
            "mentor_title": "Cảm ơn anh Mentor Doãn Thái Kiên",
            "mentor_msg": "Em và cả nhóm cũng muốn gửi một lời cảm ơn thật đặc biệt tới anh Doãn Thái Kiên — người anh, người mentor đã luôn kiên nhẫn đồng hành cùng tụi em từ những ngày đầu.\nCó những lúc nhóm bị rối hướng, loay hoay mãi không ra cách xử lý hay gặp lỗi sát giờ, anh vẫn luôn dành thời gian lắng nghe, góp ý thẳng thắn và kịp thời định hướng để tụi em quay lại đúng quỹ đạo. Nếu không có những lời nhắc đúng lúc và sự tin tưởng của anh, có lẽ tụi em đã khó có thể đi trọn hành trình này cùng nhau.",
            "invite_title": "Cảm ơn {user} đã ghé thăm AutoCVAT Studio",
            "invite_msg": "Cảm ơn {user} đã dành chút thời gian đọc những dòng tâm sự nhỏ này của nhóm em. Mong rằng AutoCVAT Studio sẽ giúp việc chấm điểm và duyệt nhãn của {user} nhẹ nhàng hơn phần nào. Mời {user} cùng tụi em bắt đầu khám phá nhé!",
        },
        "tips_overrides": {},
        "tips_reset_epoch": 0,
    }


def load_cms(raw=_NOT_LOADED) -> dict:
    base = _default_cms()
    if raw is _NOT_LOADED:
        raw = STORE.get(CMS_KEY)
    if not isinstance(raw, dict):
        return base
    if isinstance(raw.get("announcements"), list):
        base["announcements"] = raw["announcements"]
    if isinstance(raw.get("tribute"), dict):
        t = dict(base["tribute"])
        raw_t = raw["tribute"]
        # Tu dong nang cap noi dung mac dinh cu (xung "toi") sang ban moi mem mong (xung "em") neu Admin chua tu sua
        is_legacy_default = str(raw_t.get("leader_msg") or "").startswith(_OLD_LEADER_MSG_PREFIX)
        if is_legacy_default:
            t["enabled"] = bool(raw_t.get("enabled", True))
            t["require_setup"] = bool(raw_t.get("require_setup", True))
            if isinstance(raw_t.get("members"), list) and raw_t["members"]:
                t["members"] = raw_t["members"]
        else:
            t.update({k: v for k, v in raw_t.items() if v is not None})
            if isinstance(raw_t.get("members"), list) and raw_t["members"]:
                t["members"] = raw_t["members"]
        base["tribute"] = t
    if isinstance(raw.get("tips_overrides"), dict):
        base["tips_overrides"] = raw["tips_overrides"]
    base["tips_reset_epoch"] = int(raw.get("tips_reset_epoch") or 0)
    return base


def build_tribute_user_stats(st: dict, logs: list[dict]) -> list[dict]:
    by_key: dict[str, dict] = {}
    for l in logs:
        if l.get("scope") == "landing":
            continue
        uk = str(l.get("username") or "").strip().lower()
        nk = str(l.get("user") or "").strip().lower()
        account_key = "id:" + l["user_id"] if l.get("user_id") else ""
        for k in {x for x in (uk, nk, account_key) if x}:
            rec = by_key.setdefault(k, {"cnt": 0, "sec": 0.0, "last": ""})
            rec["cnt"] += 1
            rec["sec"] += float(l.get("total_sec") or 0.0)
            if not rec["last"] and l.get("t"):
                rec["last"] = str(l.get("t"))
    out = []
    for u in (st.get("users") or []):
        if u.get("status") != "approved":
            continue
        un = (u.get("username") or "").strip().lower()
        nm = (u.get("name") or "").strip().lower()
        lg = (by_key.get("id:" + u["id"]) if u.get("new_history") else by_key.get(un) or by_key.get(nm)) or {}
        vc = max(int(u.get("tribute_views") or 0), int(lg.get("cnt") or 0))
        rinfo = role_info(st, u.get("role") or "annotator")
        out.append({
            "target": "user:" + u["id"],
            "name": u.get("name") or u.get("username") or "User",
            "username": u.get("username") or "",
            "role_label": rinfo["name"],
            "tribute_seen": bool(u.get("tribute_seen_at")),
            "onboarding_done": bool(u.get("onboarding_done_at")),
            "view_count": vc,
            "total_sec": round(float(lg.get("sec") or 0.0), 1),
            "last_at": u.get("tribute_last_at") or lg.get("last") or u.get("tribute_seen_at") or "",
        })
    for k in (st.get("admin_keys") or []):
        un = _admin_username(k).strip().lower()
        nm = (k.get("label") or "").strip().lower()
        lg = by_key.get(un) or by_key.get(nm) or {}
        vc = max(int(k.get("tribute_views") or 0), int(lg.get("cnt") or 0))
        out.append({
            "target": "admin:" + k["id"],
            "name": k.get("label") or "Admin",
            "username": _admin_username(k),
            "role_label": "Toàn quyền" if k.get("role") == "owner" else "Thành viên quản trị",
            "tribute_seen": bool(k.get("tribute_seen_at")),
            "onboarding_done": bool(k.get("onboarding_done_at")),
            "view_count": vc,
            "total_sec": round(float(lg.get("sec") or 0.0), 1),
            "last_at": k.get("tribute_last_at") or lg.get("last") or k.get("tribute_seen_at") or "",
        })
    out.sort(key=lambda x: (-x["view_count"], x["name"].lower()))
    return out


def save_cms(data: dict) -> dict:
    STORE.put(CMS_KEY, data)
    updates.publish("cms")
    return data


def get_tribute_logs() -> list[dict]:
    return _log_rows(TRIBUTE_LOG_KEY)[::-1]


def append_tribute_log(entry: dict) -> None:
    try:
        STORE.append_log(TRIBUTE_LOG_KEY, entry)
        updates.publish("tribute")
    except Exception:
        pass


def _default_state() -> dict:
    return {
        "enabled": True,
        "limit": 50,             # 0 = khong gioi han
        "count_mode": "device",  # device = moi thiet bi chi quet 1 lan | scan = moi lan quet tinh 1 luot
        "open_at": None,         # epoch giay; None = mo ngay
        "close_at": None,        # epoch giay; None = khong tu dong
        "code": secrets.token_urlsafe(6),
        "auto_rotate": False,    # doi ma QR sau moi luot quet thanh cong
        "prev_codes": [],        # [{code, until}] ma cu con hieu luc vai giay (an toan khi 2 nguoi quet cung luc)
        "admin_keys": [],        # [{id, label, hash}]
        "admin_salt": secrets.token_hex(8),
        "users": [],             # [{id, username, name, hash, status: pending|approved|rejected, created_at, reviewed_by}]
        "user_sessions": {},     # token -> {uid, username, name, created}
        "admin_sessions": {},
        "multi_device_login": False,
        "custom_roles": [],      # [{id, name, is_admin}]
        "scanners": {},          # device_id -> {first, last, hits, ua}
        "scan_total": 0,
        "denied_total": 0,
        "session_id": 1,
        "session_label": "Phiên #1",
        "log": [],
        "landing_scans": 0,
        "landing_log": [],
        "device_profiles": {},   # device_id[:6] -> {device_name, specs}
        "site_mode": "open",     # open | maintenance | private
        "site_open_at": None,    # epoch giay; None = khong hen gio tu mo
        "site_note": "",         # ghi chu tuy chinh khi khoa trang
        "target_url": TARGET_URL,
    }


def _merge(raw: dict | None) -> dict:
    st = _default_state()
    if raw:
        st.update(raw)
    # chuyen tu phien ban cu (1 admin_hash) sang danh sach key
    old = st.pop("admin_hash", "")
    if old and not st["admin_keys"]:
        st["admin_keys"] = [{"id": secrets.token_hex(4), "label": "Chủ sở hữu", "hash": old, "role": "owner"}]
    st.pop("admin_key", None)
    # gan phan quyen mac dinh cho key cu (Ba Duy / Chu so huu -> owner; con lai -> editor)
    if st["admin_keys"]:
        for k in st["admin_keys"]:
            if k.get("role") not in ("owner", "editor"):
                lbl = (k.get("label") or "").lower()
                k["role"] = "owner" if ("duy" in lbl or "chủ sở hữu" in lbl) else "editor"
        if not any(k.get("role") == "owner" for k in st["admin_keys"]):
            st["admin_keys"][0]["role"] = "owner"
    return st


# ----------------------------------------------------------------- store ---
class FileStore:
    name = "file"

    def __init__(self):
        folder = DATA
        try:
            folder.mkdir(exist_ok=True)
        except OSError:
            # Serverless (Vercel) chi ghi duoc /tmp va KHONG ben vung -> nen dung Redis
            import tempfile
            folder = Path(tempfile.gettempdir()) / "autocvat_qr"
            folder.mkdir(exist_ok=True)
            self.name = "tmp"
        self.folder = folder
        self.path = folder / "state.json"
        self.meter = StoreMeter()

    def _kpath(self, key: str) -> Path:
        return self.folder / (re.sub(r"[^a-zA-Z0-9_-]", "_", key) + ".json")

    def keys(self):
        out = []
        for path in self.folder.glob("autocvat_qr_*.json"):
            suffix = path.stem.removeprefix("autocvat_qr_")
            for prefix in ("tribute_visit", "photo", "history_user", "history_key"):
                if suffix.startswith(prefix + "_"):
                    suffix = prefix.replace("history_", "history:") + ":" + suffix[len(prefix) + 1:]
                    break
            out.append("autocvat_qr:" + suffix)
        return out

    def log_keys(self):
        path = self.folder / "journal.sqlite3"
        if not path.is_file():
            return []
        with closing(sqlite3.connect(path)) as db:
            return [key for (key,) in db.execute("SELECT DISTINCT kind FROM entries")]

    @meter_file_operation()
    def ping(self):
        self.folder.stat()
        if self.path.is_file():
            json.loads(self.path.read_text(encoding="utf-8"))
        path = self.folder / "journal.sqlite3"
        if path.is_file():
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("SELECT id FROM entries LIMIT 1").fetchone()

    @meter_file_operation()
    def get(self, key: str):
        try:
            return json.loads(self._kpath(key).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    @meter_file_operation(write=True)
    def put(self, key: str, value) -> None:
        p = self._kpath(key)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)

    @meter_file_operation(write=True)
    def delete(self, key: str) -> None:
        try:
            self._kpath(key).unlink()
        except OSError:
            pass

    @meter_file_operation(write=True)
    def append_log(self, key: str, row: dict) -> None:
        with closing(sqlite3.connect(self.folder / "journal.sqlite3")) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS entries (id INTEGER PRIMARY KEY, kind TEXT, body TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS entries_kind_id ON entries(kind, id)")
            db.execute("INSERT INTO entries(kind, body) VALUES (?, ?)", (key, json.dumps(row, ensure_ascii=False)))

    @meter_file_operation()
    def read_log(self, key: str) -> list[dict]:
        path = self.folder / "journal.sqlite3"
        if not path.is_file():
            return []
        with closing(sqlite3.connect(path)) as db:
            return [json.loads(row[0]) for row in db.execute("SELECT body FROM entries WHERE kind = ? ORDER BY id", (key,))]

    @meter_file_operation()
    def load(self) -> dict:
        try:
            return _merge(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            st = _merge(None)
            self.save(st)
            return st

    @meter_file_operation(write=True)
    def save(self, st: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)


class RedisStore:
    """Upstash Redis qua REST API + RAM cache (giảm >90% lệnh đọc/ghi trên gói Free)."""
    name = "redis"
    CACHE_TTL = 5.0          # giây: cache đọc trong RAM
    EPHEMERAL_FLUSH = 15.0   # giây: gộp ghi heartbeat online lên Upstash
    EPHEMERAL_KEYS = {ONLINE_KEY, ADMIN_ONLINE_KEY, USER_ONLINE_KEY}

    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.token = token
        self.meter = StoreMeter()
        self._cache: dict[str, tuple[float, str | None]] = {}
        self._logs: dict[str, tuple[float, list[dict]]] = {}
        self._last_flush: dict[str, float] = {}
        self._clock = threading.Lock()

    def _cmd(self, *args):
        req = urllib.request.Request(
            self.url, data=json.dumps(list(args)).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        started = time.perf_counter()
        success = False
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read())["result"]
            success = True
            return data
        finally:
            command = args[0]
            self.meter.record(int(command in ("GET", "MGET", "LRANGE", "LLEN", "SCAN")),
                              int(command in ("SET", "MSET", "RPUSH", "DEL", "EVAL")), 1, started, success)

    def _keys(self):
        cursor = "0"
        keys = set()
        while True:
            cursor, batch = self._cmd("SCAN", cursor, "MATCH", "autocvat_qr:*", "COUNT", 500)
            keys.update(batch)
            if str(cursor) == "0":
                return keys

    def keys(self):
        return [key for key in self._keys() if not key.endswith(":entries")]

    def log_keys(self):
        return [key.removesuffix(":entries") for key in self._keys() if key.endswith(":entries")]

    def ping(self):
        if self._cmd("PING") != "PONG":
            raise RuntimeError("Redis did not answer PING")

    def _cget(self, key: str):
        now = time.monotonic()
        with self._clock:
            hit = self._cache.get(key)
            if hit is not None and (now - hit[0]) < self.CACHE_TTL:
                return True, hit[1]
        return False, None

    def _cset(self, key: str, raw: str | None) -> None:
        with self._clock:
            self._cache[key] = (time.monotonic(), raw)

    def load(self) -> dict:
        ok, raw = self._cget(REDIS_KEY)
        if not ok:
            raw = self._cmd("GET", REDIS_KEY)
            self._cset(REDIS_KEY, raw)
        if raw is None:
            st = _merge(None)
            self.save(st)
            return st
        return _merge(json.loads(raw))

    def save(self, st: dict) -> None:
        raw = json.dumps(st, ensure_ascii=False)
        self._cmd("SET", REDIS_KEY, raw)
        self._cset(REDIS_KEY, raw)

    def get(self, key: str):
        ok, raw = self._cget(key)
        if not ok:
            raw = self._cmd("GET", key)
            self._cset(key, raw)
        return None if raw is None else json.loads(raw)

    def get_many(self, keys):
        cached = {key: self._cget(key) for key in keys}
        pending = [key for key, (hit, _) in cached.items() if not hit]
        if pending:
            started = time.monotonic()
            values = self._cmd("MGET", *pending) if len(pending) > 1 else [self._cmd("GET", pending[0])]
            with self._clock:
                for key, raw in zip(pending, values, strict=True):
                    newer = self._cache.get(key)
                    if newer is not None and newer[0] >= started:
                        raw = newer[1]
                    else:
                        self._cache[key] = (time.monotonic(), raw)
                    cached[key] = (True, raw)
        return {key: json.loads(raw) if raw is not None else None for key, (_, raw) in cached.items()}

    def put(self, key: str, value) -> None:
        raw = json.dumps(value, ensure_ascii=False)
        self._cset(key, raw)
        if key in self.EPHEMERAL_KEYS:
            now = time.monotonic()
            with self._clock:
                if (now - self._last_flush.get(key, 0.0)) < self.EPHEMERAL_FLUSH:
                    return
                self._last_flush[key] = now
        self._cmd("SET", key, raw)

    def delete(self, key: str) -> None:
        self._cmd("DEL", key)
        self._cset(key, None)

    def append_log(self, key: str, row: dict) -> None:
        size = self._cmd("RPUSH", key + ":entries", json.dumps(row, ensure_ascii=False))
        with self._clock:
            cached = self._logs.get(key)
            if cached and len(cached[1]) == size - 1:
                cached[1].append(row)
            else:
                self._logs.pop(key, None)

    def read_log(self, key: str) -> list[dict]:
        with self._clock:
            cached = self._logs.get(key)
            if cached and time.monotonic() - cached[0] < self.CACHE_TTL:
                return list(cached[1])
            rows = list(cached[1]) if cached else []
        name = key + ":entries"
        size = self._cmd("LLEN", name)
        if size < len(rows):
            rows = []
        for start in range(len(rows), size, 500):
            rows.extend(json.loads(raw) for raw in self._cmd("LRANGE", name, start, min(start + 499, size - 1)))
        with self._clock:
            self._logs[key] = (time.monotonic(), rows)
            return list(rows)


def make_redis_store():
    url = os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL")
    token = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN")
    if url and token:
        return RedisStore(url, token)
    return None


def make_store():
    previous = make_redis_store() or FileStore()
    url = os.environ.get("TURSO_DATABASE_URL")
    token = os.environ.get("TURSO_AUTH_TOKEN")
    if url and token:
        from autocvat.services.turso_store import TursoStore

        return TursoStore(url, token, previous, _merge)
    return previous


STORE = make_store()
_lock = threading.Lock()
logger = logging.getLogger(__name__)


def _append_recent_log(owner: dict, field: str, archive: str, row: dict, keep: int = MAX_LOG) -> None:
    recent = owner[field] = owner.get(field) or []
    if len(recent) >= keep and any(not entry.get("_log_id") for entry in recent):
        # Deterministic IDs make a retry after a failed state save safe for legacy rows.
        seed = hashlib.sha256(json.dumps(recent, sort_keys=True).encode()).hexdigest()[:16]
        for index, entry in enumerate(recent):
            entry.setdefault("_log_id", f"{seed}:{index}")
    recent.append({**row, "_log_id": secrets.token_hex(12)})
    overflow = recent[:-keep]
    if not overflow:
        return
    try:
        for entry in overflow:
            STORE.append_log(archive, entry)
    except Exception:
        logger.exception("Could not archive %s; retaining recent rows", archive)
    else:
        del recent[:-keep]


def _complete_recent_log(owner: dict, field: str, archive: str) -> list[dict]:
    entries = _log_rows(archive) + (owner.get(field) or [])
    unique = {entry.get("_log_id", index): entry for index, entry in enumerate(entries)}
    return [{key: value for key, value in row.items() if key != "_log_id"} for row in unique.values()]


# ------------------------------------------------------------------ util ---
def used_count(st: dict) -> int:
    return len(st["scanners"]) if st["count_mode"] == "device" else st["scan_total"]


def phase(st: dict, now: float) -> str:
    """Trang thai hieu luc cua ma QR tai thoi diem now."""
    if not st["enabled"]:
        return "closed"
    if st["open_at"] and now < st["open_at"]:
        return "scheduled"
    if st["close_at"] and now >= st["close_at"]:
        return "expired"
    if st["limit"] and used_count(st) >= st["limit"]:
        return "full"
    return "open"


def effective_site_mode(st: dict, now: float) -> str:
    """Trang thai thuc te cua landing page tai thoi diem now (tu mo khi het dem nguoc)."""
    mode = st.get("site_mode") or "open"
    if mode not in ("maintenance", "private"):
        return "open"
    open_at = st.get("site_open_at")
    if open_at and now >= float(open_at):
        return "open"
    return mode


def public_status(st: dict, device: str | None = None) -> dict:
    now = time.time()
    used = used_count(st)
    limit = st["limit"]
    s_mode = effective_site_mode(st, now)
    return {
        "state": phase(st, now),
        "enabled": st["enabled"],
        "limit": limit,
        "used": used,
        "remaining": None if limit == 0 else max(limit - used, 0),
        "count_mode": st["count_mode"],
        "open_at": st["open_at"],
        "close_at": st["close_at"],
        "server_now": now,
        "scanned": bool(device and st["count_mode"] == "device" and device in st["scanners"]),
        "auto_rotate": st["auto_rotate"],
        "qr_ver": hashlib.sha1(st["code"].encode()).hexdigest()[:8],
        "site_mode": s_mode,
        "site_open_at": st.get("site_open_at") if s_mode != "open" else None,
        "site_locked": s_mode != "open",
    }


def hash_key(st: dict, key: str) -> str:
    return hashlib.sha256((st["admin_salt"] + key).encode()).hexdigest()


def _key_stream(salt: str, kid: str, n: int) -> bytes:
    out, i = bytearray(), 0
    while len(out) < n:
        out.extend(hashlib.sha256(f"{salt}:kv:{kid}:{i}".encode()).digest())
        i += 1
    return bytes(out[:n])


def seal_key(st: dict, kid: str, plain: str) -> str:
    raw = plain.encode("utf-8")
    pad = _key_stream(st["admin_salt"], kid, len(raw))
    return base64.urlsafe_b64encode(bytes(a ^ b for a, b in zip(raw, pad))).decode("ascii")


def unseal_key(st: dict, kid: str, token: str | None) -> str:
    if not token:
        return ""
    try:
        enc = base64.urlsafe_b64decode(token.encode("ascii"))
        pad = _key_stream(st["admin_salt"], kid, len(enc))
        return bytes(a ^ b for a, b in zip(enc, pad)).decode("utf-8")
    except Exception:
        return ""


def _stored_admin_key(st: dict, key: dict) -> str:
    raw = unseal_key(st, key["id"], key.get("secret"))
    if raw and secrets.compare_digest(hash_key(st, raw), key.get("hash") or ""):
        return raw
    return ""


def _remember_admin_key(st: dict, key: dict, raw: str) -> bool:
    if not raw or not secrets.compare_digest(hash_key(st, raw), key.get("hash") or ""):
        return False
    if _stored_admin_key(st, key):
        return False
    key["secret"] = seal_key(st, key["id"], raw)
    return True


SESSION_FIELDS = {USER_COOKIE: "user_sessions", ADMIN_COOKIE: "admin_sessions"}
SESSION_LOG = "autocvat_qr:login_sessions"


def _session_expires(session: dict) -> float:
    return float(session.get("expires_at") or (float(session.get("created") or 0) + SESSION_TTL))


def _active_session(sessions: dict, uid: str, now: float) -> tuple[str, dict]:
    return max(((token, record) for token, record in sessions.items()
                if isinstance(record, dict) and record.get("uid") == uid and _session_expires(record) > now),
               key=lambda item: (float(item[1].get("created") or 0), item[0]), default=("", {}))


def _multi_device_allowed(st: dict, cookie_name: str, uid: str) -> bool:
    field = "users" if cookie_name == USER_COOKIE else "admin_keys"
    account = next((row for row in st[field] if row["id"] == uid), {})
    return account.get("multi_device_admin", account.get("multi_device_login", st.get("multi_device_login", False)))


def _session_from_cookie(st: dict, cookie_header: str, cookie_name: str) -> dict | None:
    cookie = SimpleCookie(cookie_header).get(cookie_name)
    if not cookie:
        return None
    sessions = st[SESSION_FIELDS[cookie_name]]
    record = sessions.get(cookie.value)
    now = time.time()
    if not isinstance(record, dict) or _session_expires(record) <= now:
        return None
    if _multi_device_allowed(st, cookie_name, record["uid"]):
        return record
    token, active = _active_session(sessions, record["uid"], now)
    return active if token == cookie.value else None


def authenticated_session(st, cookie_header):
    cookies = SimpleCookie(cookie_header)
    for cookie_name in (USER_COOKIE, ADMIN_COOKIE):
        if record := _session_from_cookie(st, cookie_header, cookie_name):
            opaque_id = visits.legacy_session_id(st["admin_salt"], cookies[cookie_name].value)
            return record, opaque_id
    return {}, ""


def authenticated_visit(st, cookie_header):
    record, session_id = authenticated_session(st, cookie_header)
    return record.get("visit_id") or session_id


def _session_log_row(st, token, record, field):
    return {
        "session_id": visits.legacy_session_id(st["admin_salt"], token),
        "user_id": record["uid"], "account_kind": field,
        **{key: record.get(key) for key in ("visit_id", "created", "device", "ip", "location", "time_zone")},
        "expires_at": _session_expires(record),
    }


def _record_session(row):
    try:
        STORE.append_log(SESSION_LOG, row)
    except Exception:
        logger.exception("Could not record login session history")


def session_descriptor(st, session_id):
    row = next((row for row in reversed(_log_rows(SESSION_LOG)) if row["session_id"] == session_id), None)
    if row is not None:
        return row
    for field in SESSION_FIELDS.values():
        for token, record in st[field].items():
            row = _session_log_row(st, token, record, field)
            if row["session_id"] == session_id:
                return row
    return {}


def _member_sessions(st, uid, events, now):
    from collections import Counter

    history = {row["session_id"]: row for row in _log_rows(SESSION_LOG)
               if row.get("account_kind") == "user_sessions" and row.get("user_id") == uid}
    active = {}
    for token, record in st["user_sessions"].items():
        if record["uid"] == uid:
            row = _session_log_row(st, token, record, "user_sessions")
            history.setdefault(row["session_id"], row)
            active[row["session_id"]] = _session_expires(record) > now
    recent = sorted(history.values(), key=lambda row: row.get("created") or 0, reverse=True)[:10]
    groups = {row["session_id"]: [] for row in recent}
    legacy = {row.get("visit_id") or row["session_id"]: row["session_id"] for row in recent}
    for event in events:
        key = event.get("session_id") or legacy.get(event.get("visit_id"))
        if key in groups:
            groups[key].append(event)
    for row in recent:
        key = row["session_id"]
        rows = groups[key]
        used = Counter(ev["action"] for ev in rows if ev.get("action") and
                       ev["action"] not in LOG_NAV_ACTIONS and ev["action"] not in LOG_INTERACTION_ACTIONS)
        started = row.get("created") or 0
        expired = row["expires_at"] <= now
        live = active.get(key, False)
        end = row.get("ended_at") or (now if live else row["expires_at"] if expired else None)
        row.update(active=live, duration_seconds=max(0, round(end - started)) if end and started else None,
                   last_action_at=rows[-1].get("t") if rows else None,
                   active_until=end, event_count=len(rows), features=used.most_common())
    return recent


def _visit_claims():
    return {row["visit_id"]: row for row in _log_rows(visits.CLAIMS_KEY) if row.get("visit_id")}


def _visit_account(row, claims):
    if row.get("account_user") or not (link := claims.get(row.get("visit_id"))):
        return row
    if not link.get("account_id"):
        return row
    return row | {key: link[key] for key in ("account", "account_user", "account_id")} | {"account_linked": True, "linked_at": link.get("t")}


def _legacy_visit_address(row):
    if "ip" in row:
        return row
    value = str(row.get("loc") or "").strip()
    label, _, trailing = value.rpartition(" (")
    raw = trailing.rstrip(")") if label else value
    try:
        ip = ip_address(raw)
    except ValueError:
        return row if value not in ("", "—") else row | {"loc": "", "ip": ""}
    return row | {"loc": label, "ip": str(ip) if ip.is_global else ""}


def _link_login_visit(st, account, cookies, use_guest, kind, now):
    guest = visits.guest_id(st["admin_salt"], cookies, now)
    reserved = account.get("pending_guest_visit") if kind == "user" else None
    if not (guest or reserved) or authenticated_visit(st, cookies):
        return ""
    claims = _visit_claims()
    existing = claims.get(reserved or guest)
    candidate = reserved or guest
    owns_claim = existing and existing.get("account_id") == account["id"] and existing.get("account_kind") == kind
    requested = (reserved and existing and (existing.get("reserved_for") == account["id"] or owns_claim)) or (not reserved and use_guest)
    allowed = requested and studio_tracking_enabled(st, account)
    new_claim = existing is None or bool(reserved and existing.get("reserved_for") == account["id"])
    if new_claim:
        row = {"visit_id": candidate, "t": vn_time(now)}
        if allowed:
            row.update(account_id=account["id"], account_kind=kind, account=account.get("name") or account.get("label"),
                       account_user=account.get("username") or _admin_username(account))
        STORE.append_log(visits.CLAIMS_KEY, row)
    if reserved:
        account.pop("pending_guest_visit", None)
    if guest and guest != candidate and guest not in claims:
        STORE.append_log(visits.CLAIMS_KEY, {"visit_id": guest, "t": vn_time(now)})
    if allowed and (new_claim or owns_claim):
        updates.publish("landing", "qr_log")
        return candidate
    return ""


def _retain_one_session(sessions: dict, preferred: str, now: float) -> dict:
    ranked = sorted(sessions.items(), key=lambda item: (
        item[0] == preferred, float(item[1].get("created") or 0), item[0],
    ), reverse=True)
    kept = {}
    for token, record in ranked:
        if _session_expires(record) > now:
            kept.setdefault(record["uid"], (token, record))
    return dict(kept.values())


def _switch_proof(token: str, expires: int) -> str:
    signature = hmac.new(token.encode(), f"transfer:{expires}".encode(), "sha256").hexdigest()
    return f"{expires}.{signature}"


def _confirm_switch(token: str, proof: str, now: float) -> bool:
    expires, _, _ = proof.partition(".")
    return (len(expires) <= 12 and expires.isascii() and expires.isdigit() and
            now < int(expires) <= now + 180 and
            secrets.compare_digest(_switch_proof(token, int(expires)).encode(), proof.encode()))


def _session_network(headers, client_ip: str) -> tuple[str, str]:
    # Prefer the server's peer address. On hosted deployments an ingress proxy may
    # provide the public client IP and an approximate city/country.
    def address(value):
        try:
            return ip_address(value.strip())
        except ValueError:
            return None

    peer = address(client_ip)
    ip = peer if peer and peer.is_global else None
    city = country = ""
    if os.environ.get("VERCEL") or os.environ.get("SPACE_ID") or os.environ.get("HF_SPACE_ID"):
        city = unquote(headers.get("X-Vercel-IP-City") or headers.get("CF-IPCity") or "")
        country = headers.get("X-Vercel-IP-Country") or headers.get("CF-IPCountry") or ""
        if not ip:
            forwarded = (headers.get("X-Forwarded-For") or "").split(",")
            candidates = [*reversed(forwarded), headers.get("X-Real-IP") or "", headers.get("CF-Connecting-IP") or ""]
            ip = next((value for item in candidates if (value := address(item)) and value.is_global), None)
    if ip and not city and (database := os.environ.get("AUTOCVAT_GEOIP_CITY_DB")):
        inferred_city, inferred_country = _city_for_ip(database, str(ip))
        city = inferred_city
        country = country or inferred_country
    return str(ip or ""), _clean_text(", ".join(part for part in (city.strip(), country.strip()) if part), 100)


@lru_cache(maxsize=512)
def _city_for_ip(database: str, ip: str) -> tuple[str, str]:
    try:
        import maxminddb

        with maxminddb.open_database(database) as reader:
            location = reader.get(ip) or {}
        city = location.get("city", {}).get("names", {}).get("en", "")
        return city, location.get("country", {}).get("iso_code", "")
    except (ImportError, OSError, RuntimeError, ValueError):
        return "", ""


def get_admin_from_cookie(st: dict, cookie_header: str) -> dict | None:
    session = _session_from_cookie(st, cookie_header, ADMIN_COOKIE)
    if not session:
        return None
    kid = session["uid"]
    if kid == "env":
        key = os.environ.get("ADMIN_KEY") or ""
        if key and secrets.compare_digest(session.get("key_version", ""), hash_key(st, key)):
            return check_admin_info(st, key)
        return None
    return next((key for key in st["admin_keys"] if key["id"] == kid), None)


def all_roles(st: dict) -> list[dict]:
    out = [dict(r) for r in BUILTIN_ROLES]
    seen = {r["id"] for r in out}
    for cr in (st.get("custom_roles") or []):
        if isinstance(cr, dict) and cr.get("id") and cr["id"] not in seen:
            out.append({"id": cr["id"], "name": cr.get("name") or cr["id"], "is_admin": bool(cr.get("is_admin")), "builtin": False})
            seen.add(cr["id"])
    return out


def role_info(st: dict, role_id: str) -> dict:
    for r in all_roles(st):
        if r["id"] == role_id:
            return r
    return BUILTIN_ROLES[0]


def is_role_admin(st: dict, role_id: str) -> bool:
    return bool(role_info(st, role_id).get("is_admin"))


def user_admin_role(st: dict, account: dict) -> str | None:
    if account.get("status") != "approved":
        return None
    access = account.get("admin_access", "inherit")
    if access in ("editor", "owner"):
        return access
    if access == "inherit" and is_role_admin(st, account.get("role") or "annotator"):
        return "owner"
    return None


def render_locked_if_needed(cookie_header: str) -> bytes | None:
    """Neu site dang bao tri / chua cong khai va khach khong phai Admin -> tra ve HTML trang khoa."""
    with _lock:
        st_site = STORE.load()
    now = time.time()
    eff_mode = effective_site_mode(st_site, now)
    if eff_mode == "open" or has_admin_cookie(st_site, cookie_header):
        return None
    is_maint = eff_mode == "maintenance"
    icon = "🔧" if is_maint else "🔒"
    badge = "ĐANG BẢO TRÌ" if is_maint else "CHƯA CÔNG KHAI"
    title = "Hệ thống đang bảo trì" if is_maint else "Dự án chưa được công khai"
    default_msg = (
        "Đội ngũ Team A-005 đang nâng cấp hệ thống AutoCVAT. Trang sẽ tự động mở lại ngay khi hoàn tất."
        if is_maint else
        "Dự án AutoCVAT + M31 đang trong giai đoạn chuẩn bị trước giờ công bố chính thức."
    )
    note = _clean_text(st_site.get("site_note"), 220) or default_msg
    open_at = st_site.get("site_open_at")
    return render(
        "locked.html",
        CLS=eff_mode, ICON=icon, BADGE=badge, TITLE=title,
        MSG=html.escape(note),
        OPEN_AT=str(float(open_at)) if open_at else "null",
        SERVER_NOW=str(now),
    )


def append_studio_event(user: str, role: str, action: str, detail: str = "", route: str = "", now: float | None = None, username: str = "", duration_ms: int | None = None, status: str = "", diagnosis=None, *, user_id: str = "", visit_id: str = "", session_id: str = "") -> bool:
    try:
        ts = now or time.time()
        act_clean = _clean_text(action, 44)
        st_norm = str(status or "").strip().lower()
        if st_norm not in ("ok", "error", "unknown"):
            st_norm = "error" if act_clean.startswith("Lỗi") else "ok"
        ev_obj = {
            "t": vn_time(ts),
            "day": vn_time(ts)[:10],
            "user": _clean_text(user, 50) or "Ẩn danh",
            "username": _clean_text(username, 32),
            "role": _clean_text(role, 32),
            "action": act_clean,
            "detail": _clean_text(detail, 1200),
            "route": _clean_text(route, 20),
            "status": st_norm,
        }
        if user_id:
            ev_obj["user_id"] = user_id
        if visit_id:
            ev_obj["visit_id"] = visit_id
        if session_id:
            ev_obj["session_id"] = session_id
        if isinstance(diagnosis, dict):
            for key in ("error_code", "stage", "outcome", "device"):
                if value := safe_text(diagnosis.get(key), 80):
                    ev_obj[key] = value
            if diagnostics := clean_diagnostics(diagnosis.get("diagnostics")):
                ev_obj["diagnostics"] = diagnostics
        if duration_ms is not None:
            try:
                ev_obj["duration_ms"] = max(0, int(duration_ms))
            except Exception:
                pass
        STORE.append_log(STUDIO_EVENTS_KEY, ev_obj)
        uname = ev_obj["username"].lower()
        topics = ["studio", "userlog:" + uname]
        if act_clean in TOPIC_FEATURE_ACTIONS or act_clean in EXP_WEIGHTS:
            topics.append("presence")
            if uname and st_norm == "ok":
                topics.append("quest:" + uname)
        updates.publish(*topics)
        return True
    except Exception:
        logger.exception("Could not append a Studio event")
        return False


TOPIC_FEATURE_ACTIONS = {
    "Tải dataset",
    "Lỗi tải dataset",
    "Mở dataset",
    "Nhập từ CVAT",
    "Kiểm tra cấu hình",
    "Chấm điểm ảnh",
    "Chấm toàn bộ",
    "Dừng chấm hàng loạt",
    "Lưu bản nháp",
    "Khôi phục bản nháp",
    "Xuất kết quả",
    "Kiểm tra CVAT",
    "Gửi CVAT",
    "Đối soát CVAT",
    "Hoàn tác CVAT",
}


def _admin_username(k: dict) -> str:
    u = str(k.get("username") or "").strip().lower()
    if u:
        return u
    kid = str(k.get("id") or "adm")
    return f"admin_{kid}"


def _username_taken(st: dict, uname: str, exclude_uid: str = "", exclude_kid: str = "") -> bool:
    u = uname.strip().lower()
    if not u:
        return False
    for usr in (st.get("users") or []):
        if usr.get("id") != exclude_uid and str(usr.get("username") or "").strip().lower() == u:
            return True
    for k in (st.get("admin_keys") or []):
        if k.get("id") != exclude_kid and _admin_username(k) == u:
            return True
    return False


def _active_username(st: dict, username: str) -> dict | None:
    return next((user for user in reversed(st.get("users") or [])
                 if user.get("username") == username and not user.get("superseded")
                 and user.get("status") in ("approved", "pending")), None)


def _locked_username(st: dict, username: str) -> dict | None:
    return next((user for user in reversed(st.get("users") or [])
                 if user.get("username") == username and not user.get("superseded")
                 and user.get("status") == "rejected" and not user.get("recovery")), None)


def _suspend_studio_user(st: dict, user: dict) -> None:
    user["status"] = "rejected"
    user["admin_access"] = "none"
    st["user_sessions"] = {token: session for token, session in (st.get("user_sessions") or {}).items()
                           if session.get("uid") != user["id"]}


def _has_other_admin_owner(st: dict, user: dict) -> bool:
    return bool(os.environ.get("ADMIN_KEY")) or any(k.get("role") == "owner" for k in st["admin_keys"]) or any(
        u is not user and user_admin_role(st, u) == "owner" for u in st.get("users") or [])


EXP_WEIGHTS = {
    "Gửi CVAT": 30,
    "Chấm toàn bộ": 20,
    "Lưu bản nháp": 15,
    "Duyệt gợi ý PAL5": 15,
    "Tải dataset": 15,
    "Nhập từ CVAT": 15,
    "Chấm điểm ảnh": 10,
    "Xuất kết quả": 10,
    "Đối soát CVAT": 10,
    "Hoàn thành hướng dẫn": 10,
    "Xem mô phỏng 3D": 10,
    "Mở dataset": 5,
    "Kiểm tra CVAT": 5,
    "Kết nối CVAT": 5,
    "Kiểm tra cấu hình": 5,
    "Cập nhật hồ sơ": 5,
}
ONE_TIME_EXP_ACTIONS = {"Hoàn thành hướng dẫn", "Xem mô phỏng 3D"}
QUEST_LEVEL_FIVE_EXP = sum(50 * level for level in range(1, 5))


def _studio_tips_event(event: dict) -> bool:
    return (event.get("action") == "Hoàn thành hướng dẫn"
            and event.get("route") != "landing"
            and "landing" not in str(event.get("detail") or "").casefold())


def _user_event_stats(evs: list[dict], uname: str, display_name: str, *, user_id: str = "") -> tuple[dict, set[str]]:
    keys = {k.strip().lower() for k in (uname or "", display_name or "") if k and k.strip()}
    info = {"count": 0, "exp": 0, "drafts": 0, "cvat": 0, "scores": 0}
    ok_actions: set[str] = set()
    one_time_seen: set[str] = set()
    for ev in evs:
        ev_keys = {str(ev.get("username") or "").strip().lower(), str(ev.get("user") or "").strip().lower()}
        if not (keys & ev_keys) and not (user_id and ev.get("user_id") == user_id):
            continue
        act = ev.get("action") or ""
        ev_status = ev.get("status") or ("error" if act.startswith("Lỗi") else "ok")
        is_ok = (ev_status == "ok")
        info["count"] += 1
        if is_ok:
            if act == "Hoàn thành hướng dẫn" and not _studio_tips_event(ev):
                continue
            ok_actions.add(act)
            if act in ONE_TIME_EXP_ACTIONS:
                if act not in one_time_seen:
                    one_time_seen.add(act)
                    info["exp"] += EXP_WEIGHTS.get(act, 0)
            else:
                info["exp"] += EXP_WEIGHTS.get(act, 0)
            if act in ("Lưu bản nháp", "Duyệt gợi ý PAL5"):
                info["drafts"] += 1
            elif act == "Gửi CVAT":
                info["cvat"] += 1
            elif act in ("Chấm điểm ảnh", "Chấm toàn bộ"):
                info["scores"] += 1
    return info, ok_actions


def compute_user_quests_and_level(account: dict, uname: str, display_name: str, *, event_stats: tuple[dict, set[str]] | None = None) -> dict:
    if event_stats is None:
        evs = _log_rows(STUDIO_EVENTS_KEY)
        if account.get("new_history"):
            evs = [event for event in evs if event.get("user_id") == account["id"]]
        event_stats = _user_event_stats(evs, uname, display_name)
    info, ok_actions = event_stats
    hist = account.get("history") or []
    changed_avatar = any(str(h.get("field") or "").lower() == "avatar" for h in hist if isinstance(h, dict)) or bool(account.get("recent_avatars"))
    has_quote = bool(str(account.get("quote") or "").strip())
    quests = [
        {
            "id": "avatar",
            "title": "Thay đổi Avatar cá nhân",
            "desc": "Chọn một GIF Shin-chan yêu thích hoặc tải ảnh đại diện từ máy.",
            "exp": 5,
            "icon": "camera",
            "done": changed_avatar,
            "cta_label": "Đổi Avatar",
            "cta_action": "settings_avatar",
        },
        {
            "id": "quote",
            "title": "Viết câu Quote cá nhân",
            "desc": "Thêm một câu châm ngôn ngắn (tối đa 50 từ) hiển thị trên thẻ thành viên.",
            "exp": 5,
            "icon": "quote",
            "done": has_quote,
            "cta_label": "Viết Quote",
            "cta_action": "settings_quote",
        },
        {
            "id": "tips",
            "title": "Hoàn thành hướng dẫn Screen Tips",
            "desc": "Đi hết các bước chỉ dẫn trực quan để nắm rõ mọi tính năng trên giao diện.",
            "exp": 10,
            "icon": "sparkles",
            "done": "Hoàn thành hướng dẫn" in ok_actions,
            "cta_label": "Xem hướng dẫn",
            "cta_action": "start_tips",
        },
        {
            "id": "sim3d",
            "title": "Khám phá Mô phỏng 3D trên Landing",
            "desc": "Xem hoạt cảnh mô phỏng 3D luồng Active Learning & PAL trên trang giới thiệu.",
            "exp": 10,
            "icon": "cube",
            "done": "Xem mô phỏng 3D" in ok_actions,
            "cta_label": "Xem 3D",
            "cta_action": "go_landing_3d",
        },
        {
            "id": "preflight",
            "title": "Kiểm tra cấu hình Model AI",
            "desc": "Mở mục Cấu hình model ở Bước 01 và bấm Kiểm tra lại cấu hình.",
            "exp": 5,
            "icon": "sliders",
            "done": "Kiểm tra cấu hình" in ok_actions,
            "cta_label": "Kiểm tra ngay",
            "cta_action": "go_preflight",
        },
        {
            "id": "dataset",
            "title": "Tải lên hoặc mở 1 Bộ dữ liệu",
            "desc": "Tải ảnh/nhãn lên Studio hoặc mở một bộ dữ liệu có sẵn để bắt đầu.",
            "exp": 15,
            "icon": "upload-img",
            "done": bool(ok_actions & {"Tải dataset", "Mở dataset", "Nhập từ CVAT"}),
            "cta_label": "Nhập dữ liệu",
            "cta_action": "go_import",
        },
        {
            "id": "score",
            "title": "Chấm điểm ảnh bằng PAL5 / YOLO11s",
            "desc": "Chạy chấm điểm tự động cho 1 ảnh hoặc toàn bộ bộ dữ liệu ở Bước 02.",
            "exp": 10,
            "icon": "bolt",
            "done": bool(ok_actions & {"Chấm điểm ảnh", "Chấm toàn bộ"}),
            "cta_label": "Chấm điểm",
            "cta_action": "go_review",
        },
        {
            "id": "draft",
            "title": "Duyệt & Lưu ít nhất 1 Bản nháp",
            "desc": "Xác nhận tuyến Full/Hybrid/Manual và lưu bản nháp đã duyệt thành công.",
            "exp": 15,
            "icon": "save",
            "done": bool(ok_actions & {"Lưu bản nháp", "Duyệt gợi ý PAL5"}),
            "cta_label": "Duyệt nhãn",
            "cta_action": "go_review",
        },
    ]
    if account.get("id") == "env":
        quests = [quest for quest in quests if quest["id"] != "avatar"]
    saved = account.get("quest_progress") or {}
    done_ids = set(saved.get("done") or [])
    for quest in quests:
        quest["done"] = quest["done"] or quest["id"] in done_ids
    pending_count = sum(1 for q in quests if not q["done"])
    bonus = saved.get("bonus_exp")
    if pending_count == 0 and bonus is None:
        bonus = max(0, QUEST_LEVEL_FIVE_EXP - info["exp"])
    lvl_info = _quest_level(info, {"bonus_exp": bonus})
    return {**lvl_info, "quests": quests, "pending_quests": pending_count, "quest_bonus_exp": bonus}


def _quest_level(info: dict, progress: dict) -> dict:
    bonus = progress.get("bonus_exp")
    if bonus is not None:
        info = {**info, "exp": max(QUEST_LEVEL_FIVE_EXP, int(info.get("exp", 0)) + bonus)}
    return compute_user_exp_level(info)


def _save_quest_progress(st: dict, account: dict, meta: dict) -> None:
    saved = {"done": [q["id"] for q in meta["quests"] if q["done"]], "bonus_exp": meta["quest_bonus_exp"]}
    if account.get("id") == "env":
        if st.get("env_quest_progress") == saved:
            return
        st["env_quest_progress"] = saved
    elif account.get("quest_progress") == saved:
        return
    account["quest_progress"] = saved
    STORE.save(st)


def compute_user_exp_level(ev_info: dict, has_avt: bool = False, has_quote: bool = False) -> dict:
    # Chỉ cộng EXP từ các chức năng thực hiện thành công (status == "ok")
    exp = int(ev_info.get("exp", 0))
    lvl = 1
    rem = exp
    while rem >= 50 * lvl:
        rem -= 50 * lvl
        lvl += 1
    next_need = 50 * lvl
    if lvl >= 15:
        title = "Huyền thoại A-005"
    elif lvl >= 10:
        title = "Bậc thầy AI"
    elif lvl >= 6:
        title = "Cao thủ gán nhãn"
    elif lvl >= 3:
        title = "Chuyên viên"
    else:
        title = "Tân binh"
    return {
        "exp": exp,
        "level": lvl,
        "level_title": title,
        "exp_in_level": rem,
        "exp_next": next_need,
    }


def _push_recent_avatar(account: dict, avt: str):
    if not avt:
        return
    rec = [a for a in (account.get("recent_avatars") or []) if isinstance(a, str) and a and a != avt]
    rec.insert(0, avt)
    account["recent_avatars"] = rec[:5]


def _append_account_history(account: dict, actor: str, field: str, detail: str, now: float | None = None):
    _append_recent_log(account, "history", _account_history_key(account), {
        "t": vn_time(now or time.time()),
        "by": _clean_text(actor, 50) or "Hệ thống",
        "field": _clean_text(field, 32),
        "detail": _clean_text(detail, 260),
    }, keep=100)


def _account_history_key(account: dict) -> str:
    return f"autocvat_qr:history:{'user' if 'status' in account else 'key'}:{account['id']}"


def _log_rows(key: str) -> list[dict]:
    legacy = []
    try:
        raw = STORE.get(key)
        legacy = list(raw) if isinstance(raw, list) else []
        return legacy + STORE.read_log(key)
    except Exception:
        logger.exception("Could not read journal %s", key)
        return legacy


def get_studio_analytics(events=None) -> tuple[list[dict], dict]:
    if events is None:
        events = _log_rows(STUDIO_EVENTS_KEY)
    by_action: dict[str, int] = {}
    by_route: dict[str, int] = {"Full": 0, "Hybrid": 0, "Manual": 0}
    by_user: dict[str, int] = {}
    by_day: dict[str, int] = {}
    ok_cnt = err_cnt = unk_cnt = 0
    ms_sum = ms_cnt = 0
    for ev in events:
        act = ev.get("action") or "Khác"
        by_action[act] = by_action.get(act, 0) + 1
        rt = ev.get("route") or ""
        if rt in by_route:
            by_route[rt] += 1
        usr = ev.get("user") or "Ẩn danh"
        by_user[usr] = by_user.get(usr, 0) + 1
        day = ev.get("day") or (ev.get("t") or "")[:10]
        if day:
            by_day[day] = by_day.get(day, 0) + 1
        st_v = ev.get("status") or ("error" if act.startswith("Lỗi") else "ok")
        if st_v == "error":
            err_cnt += 1
        elif st_v == "unknown":
            unk_cnt += 1
        else:
            ok_cnt += 1
        if isinstance(ev.get("duration_ms"), (int, float)):
            ms_sum += float(ev["duration_ms"])
            ms_cnt += 1
    now_ts = time.time()
    days7 = []
    for i in range(6, -1, -1):
        d = vn_time(now_ts - i * 86400)[:10]
        days7.append({"day": d[5:], "full_day": d, "count": by_day.get(d, 0)})
    top_users = sorted([{"user": k, "count": v} for k, v in by_user.items()], key=lambda x: -x["count"])[:50]
    stats = {
        "total": len(events),
        "uploads": by_action.get("Tải dataset", 0) + by_action.get("Nhập từ CVAT", 0),
        "scores": by_action.get("Chấm điểm ảnh", 0) + by_action.get("Chấm toàn bộ", 0),
        "drafts": by_action.get("Lưu bản nháp", 0),
        "cvat_sends": by_action.get("Gửi CVAT", 0),
        "ui_clicks": sum(by_action.get(act, 0) for act in ("Nhấn nút", "Đổi tuỳ chọn", "Phím tắt", "Thao tác box", "Chọn box trên ảnh")),
        "hovers": by_action.get("Hover chức năng", 0) + by_action.get("Hover thành viên", 0),
        "ok_count": ok_cnt,
        "err_count": err_cnt,
        "unknown_count": unk_cnt,
        "avg_sec": round((ms_sum / ms_cnt) / 1000.0, 2) if ms_cnt else 0.0,
        "by_action": sorted([{"action": k, "count": v} for k, v in by_action.items()], key=lambda x: -x["count"]),
        "by_route": by_route,
        "days7": days7,
        "top_users": top_users,
    }
    return events[-600:][::-1], stats


def member_hash(m: dict) -> str:
    core = {k: m.get(k) for k in ("name", "role", "position", "bio", "tasks", "code")}
    return hashlib.sha1(json.dumps(core, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def has_admin_cookie(st: dict, cookie_header: str) -> bool:
    if get_admin_from_cookie(st, cookie_header) is not None:
        return True
    usr = get_user_from_cookie(st, cookie_header)
    return bool(usr and user_admin_role(st, usr))


def get_user_from_cookie(st: dict, cookie_header: str) -> dict | None:
    sess = _session_from_cookie(st, cookie_header, USER_COOKIE)
    if not sess:
        return None
    uid = sess.get("uid")
    for u in (st.get("users") or []):
        if u.get("id") == uid and u.get("status") == "approved":
            return u
    return None


def resolve_admin_caller(st: dict, cookie_header: str) -> dict | None:
    info = get_admin_from_cookie(st, cookie_header)
    if info:
        return info
    usr = get_user_from_cookie(st, cookie_header)
    if usr and (admin_role := user_admin_role(st, usr)):
        return {"id": "u_" + usr["id"], "label": usr["name"], "username": usr["username"], "hash": usr.get("hash", ""), "role": admin_role, "is_user_admin": True, "can_edit_name": not _admin_created_user(usr), "avatar": usr.get("avatar") or "", "quote": usr.get("quote") or ""}
    return None


def _admin_created_user(user: dict) -> bool:
    if "created_by_admin" in user:
        return bool(user["created_by_admin"])
    # Legacy self-signups accepted the terms at the same time as registration.
    return bool(user.get("reviewed_by") and (
        not user.get("terms_accepted_at") or user["terms_accepted_at"] != user.get("created_at")
    ))


def _profile_setup_progress(account: dict) -> dict:
    return {
        "avatar": bool(account.get("avatar") and (account.get("recent_avatars") or
                       any(row.get("field") == "Avatar" for row in account.get("history") or [] if isinstance(row, dict)))),
        "quote": bool(str(account.get("quote") or "").strip()),
    }


def has_studio_access(cookie_header: str) -> bool:
    with _lock:
        st = STORE.load()
        if has_admin_cookie(st, cookie_header):
            return True
        return get_user_from_cookie(st, cookie_header) is not None


def admin_configured(st: dict) -> bool:
    return bool(os.environ.get("ADMIN_KEY") or st["admin_keys"])


def studio_tracking_enabled(st: dict, account: dict | None) -> bool:
    return st.get("studio_tracking", True) and (account or {}).get("tracking_enabled", True)


STUDIO_QUEST_MILESTONES = {
    "Kiểm tra cấu hình": "preflight", "Tải dataset": "dataset", "Mở dataset": "dataset", "Nhập từ CVAT": "dataset",
    "Chấm điểm ảnh": "score", "Chấm toàn bộ": "score", "Lưu bản nháp": "draft", "Duyệt gợi ý PAL5": "draft",
}


def record_untracked_milestone(st, account, action):
    milestone = STUDIO_QUEST_MILESTONES.get(action) if account else None
    if not milestone:
        return False
    target, field = (st, "env_quest_progress") if account["id"] == "env" else (account, "quest_progress")
    progress = target.get(field) or {}
    done = progress.get("done") or []
    if milestone in done:
        return False
    target[field] = {**progress, "done": [*done, milestone]}
    STORE.save(st)
    username = account.get("username") or _admin_username(account)
    updates.publish("quest:" + username.lower(), "presence")
    return True


def check_admin(st: dict, key: str) -> str | None:
    """Tra ve ten (label) cua key neu hop le, nguoc lai None."""
    info = check_admin_info(st, key)
    return info["label"] if info else None


def check_admin_info(st: dict, key: str) -> dict | None:
    """Tra ve {id, label, hash, role} cua key neu hop le, nguoc lai None."""
    if not key:
        return None
    env_key = os.environ.get("ADMIN_KEY")
    if env_key and secrets.compare_digest(key, env_key):
        return {"id": "env", "label": "ADMIN_KEY (env)", "hash": "", "role": "owner", "quote": st.get("env_admin_quote", ""),
                "quest_progress": st.get("env_quest_progress", {})}
    h = hash_key(st, key)
    for k in st["admin_keys"]:
        if secrets.compare_digest(h, k["hash"]):
            return k
    return None


def append_audit(who: str, role: str, action: str, detail: str, now: float | None = None, *, state_changed=True) -> None:
    try:
        STORE.append_log(AUDIT_KEY, {
            "t": vn_time(now),
            "who": _clean_text(who, 40),
            "role": role,
            "action": _clean_text(action, 32),
            "detail": _clean_text(detail, 180),
        })
        topics = ("audit", "state", "account", "presence") if state_changed else ("audit",)
        updates.publish(*topics)
    except Exception:
        pass


def get_audit() -> list[dict]:
    return _log_rows(AUDIT_KEY)[-100:][::-1]


LOG_NAV_ACTIONS = {"Chuyển bước", "Mở ảnh", "Chọn ảnh danh sách", "Chuyển ảnh / box", "Mở mục nâng cao",
                   "Cuộn trang", "Rời / Quay lại tab", "Tìm ảnh", "Điều khiển xem ảnh"}
LOG_INTERACTION_ACTIONS = {"Hover thành viên", "Hover chức năng", "Nhấn nút", "Đổi tuỳ chọn", "Chọn tuyến",
                           "Thao tác box", "Chọn box trên ảnh", "Vùng nghi thiếu", "Bỏ tệp đã chọn",
                           "Nhập tên dataset", "Nhập ghi chú duyệt", "Phím tắt", "Xem ảnh đại diện"}


def _event_status(row: dict) -> str:
    status = row.get("status")
    if status in ("ok", "error", "unknown"):
        return status
    return "error" if str(row.get("action") or "").startswith("Lỗi") else "ok"


STUDIO_CSV_FIELDS = (
    ("t", "Thời gian"), ("user", "Người dùng"), ("username", "Tên đăng nhập"), ("action", "Hoạt động"),
    ("status", "Kết quả"), ("error_code", "Mã lỗi"), ("stage", "Bước xử lý"), ("outcome", "Trạng thái xử lý"),
    ("duration_ms", "Thời gian (ms)"), ("device", "Thiết bị xử lý"), ("route", "Tuyến"), ("detail", "Chi tiết"),
    ("diagnostics", "Thông số chẩn đoán (JSON)"),
)


def studio_log_csv(rows: list[dict]) -> bytes:
    def cell(value):
        text = json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else str(value if value is not None else "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text

    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(label for _, label in STUDIO_CSV_FIELDS)
    for row in rows:
        writer.writerow(cell(row.get(key)) for key, _ in STUDIO_CSV_FIELDS)
    return output.getvalue().encode("utf-8-sig")


def _studio_account_events(rows: list[dict], username: str, user_id: str, new_history: bool) -> list[dict]:
    return [row for row in rows if
            (bool(user_id) and row.get("user_id") == user_id)
            or (not new_history and not row.get("user_id")
                and str(row.get("username") or "").casefold() == username.casefold())]


def admin_user_profile(st: dict, user: dict, now: float) -> dict:
    uid, username, name = user["id"], user["username"], user["name"]
    events = _studio_account_events(_log_rows(STUDIO_EVENTS_KEY), username, uid, bool(user.get("new_history")))
    stats = _user_event_stats(events, username, name, user_id=uid)
    level = compute_user_quests_and_level(user, username, name, event_stats=stats)
    presence = updates.online("user", STORE.get(USER_ONLINE_KEY), now).get(uid) or {}
    last = float(presence.get("last") or 0)
    return {
        **{field: user.get(field) for field in (
            "id", "name", "username", "avatar", "quote", "status", "created_at", "reviewed_by", "first_login_at",
        )},
        "role_label": role_info(st, user.get("role") or "annotator")["name"],
        "admin_role": user_admin_role(st, user),
        "last_seen": vn_time(last) if last else "",
        "online": bool(last and now - last <= ONLINE_TTL),
        "onboarding_done": bool(user.get("onboarding_done_at")),
        **{field: level[field] for field in ("exp", "level", "level_title", "exp_in_level", "exp_next")},
        "quests_done": len(level["quests"]) - level["pending_quests"],
        "quests_total": len(level["quests"]),
        "stats": {key: stats[0][key] for key in ("count", "drafts", "cvat", "scores")},
        "sessions": _member_sessions(st, uid, events, now),
        "recent_events": [{
            "t": ev.get("t"), "action": ev.get("action"), "status": _event_status(ev),
            "duration_ms": ev.get("duration_ms"),
        } for ev in reversed(events[-5:])],
    }


def admin_log_page(st: dict, kind: str, query: dict, *, username: str | None = None, user_id: str = "", new_history: bool = False) -> dict | None:
    def param(key, default=""):
        return str((query.get(key) or [default])[0])[:180]

    if kind == "account":
        account_type = param("type")
        if account_type not in ("user", "key"):
            return None
        account = next((x for x in st["users" if account_type == "user" else "admin_keys"] if x["id"] == param("id")), None)
        if account is None:
            return None
        rows = _complete_recent_log(account, "history", _account_history_key(account))
    elif kind == "landing":
        rows = _complete_recent_log(st, "landing_log", LANDING_LOG_ARCHIVE)
    elif kind == "qr":
        rows = _complete_recent_log(st, "log", QR_LOG_ARCHIVE)
    elif kind == "access" and visits.VISIT_ID.fullmatch(param("visit")):
        rows = [*_complete_recent_log(st, "landing_log", LANDING_LOG_ARCHIVE),
                *(row | {"source": "qr"} for row in _complete_recent_log(st, "log", QR_LOG_ARCHIVE))]
        rows.sort(key=lambda row: row.get("t") or "")
    elif kind in ("studio", "audit", "tribute", "feedback"):
        rows = _log_rows({"studio": STUDIO_EVENTS_KEY, "audit": AUDIT_KEY, "tribute": TRIBUTE_LOG_KEY,
                          "feedback": FEEDBACK_LOG_KEY}[kind])
    else:
        return None
    if username is not None:
        rows = _studio_account_events(rows, username, user_id, new_history)
    visit = param("visit")
    if visit:
        rows = [row for row in rows if row.get("visit_id") == visit] if visits.VISIT_ID.fullmatch(visit) else []
    session = param("session")
    if session:
        descriptor = session_descriptor(st, session) if visits.VISIT_ID.fullmatch(session) else {}
        old_visit = descriptor.get("visit_id") or session
        rows = [row for row in rows if row.get("session_id") == session or
                (not row.get("session_id") and row.get("visit_id") == old_visit and
                 (not descriptor or row.get("user_id") == descriptor["user_id"]))] if visits.VISIT_ID.fullmatch(session) else []
    if kind in ("qr", "landing", "access") and rows and any(row.get("visit_id") and not row.get("account_user") for row in rows):
        claims = _visit_claims()
        rows = [_visit_account(row, claims) for row in rows]

    filters = {key: param(key) for key in ("action", "role", "source", "scope", "category", "status", "field", "kind", "tab")}
    search = param("search").strip().casefold()

    def included(row):
        action = row.get("action") or ""
        if filters["category"]:
            category = "navigation" if action in LOG_NAV_ACTIONS else "interaction" if action in LOG_INTERACTION_ACTIONS else "feature"
            if category != filters["category"]:
                return False
        values = {"action": action, "role": "owner" if row.get("role") == "owner" else "editor",
                  "source": row.get("source") or "qr", "scope": row.get("scope") or "studio", "status": _event_status(row),
                  "field": row.get("field"), "kind": row.get("kind"), "tab": row.get("tab")}
        return (all(not value or values.get(key) == value for key, value in filters.items() if key != "category")
                and (not search or any(search in str(row.get(key) or "").casefold() for key in
                    ("who", "user", "username", "user_id", "account", "account_user", "device_name", "loc", "ip", "detail", "comment", "feature", "tab", "error_code",
                     "dataset_id", "image_id", "diagnostics"))))

    filtered = [row for row in rows if included(row)]
    if param("export") == "1":
        return {"rows": filtered[::-1]}
    try:
        page = max(1, int(param("page", "1")))
    except ValueError:
        page = 1
    size = 25
    pages = max(1, (len(filtered) + size - 1) // size)
    page = min(page, pages)
    result = {"rows": filtered[::-1][(page - 1) * size:page * size], "page": page, "pages": pages, "total": len(filtered)}
    if kind in ("landing", "qr", "access"):
        result["rows"] = [_legacy_visit_address(row) for row in result["rows"]]
    if kind in ("studio", "audit", "account"):
        facet = "field" if kind == "account" else "action"
        result["options"] = sorted({r[facet] for r in rows if r.get(facet)})
    if kind == "feedback":
        result["options"] = sorted({row["tab"] for row in rows
                                    if row.get("tab") and (not filters["kind"] or row.get("kind") == filters["kind"])})
    if kind == "studio" and username is None:
        result["stats"] = get_studio_analytics(filtered)[1]
        counts = {}
        for row in filtered:
            key = (row.get("action") or "Khác", _event_status(row))
            counts[key] = counts.get(key, 0) + 1
        result["pie"] = [{"action": action, "status": status, "count": count} for (action, status), count in counts.items()]
    if kind == "tribute":
        result["user_stats"] = build_tribute_user_stats(st, rows[::-1])
    return result


def list_gif_avatars() -> list[dict]:
    if not GIF_AVATARS_DIR.is_dir():
        return []
    out = []
    for p in sorted(GIF_AVATARS_DIR.iterdir(), key=lambda x: x.name.lower()):
        if p.is_file() and p.suffix.lower() in (".gif", ".png", ".jpg", ".jpeg", ".webp"):
            avatar = {"name": p.stem, "file": p.name, "url": f"/avatars/{quote(p.name)}"}
            preview = f"{AVATAR_PREVIEWS}/{p.stem}.webp"
            if (STATIC / preview).is_file():
                avatar["preview_url"] = f"/static/{quote(preview)}"
            out.append(avatar)
    return out


@lru_cache(maxsize=16)
def _download_space_avatar(space_id: str, name: str, expected_hash: bytes, size: int) -> bytes:
    from httpx import HTTPError
    from huggingface_hub import hf_hub_download

    try:
        cached = hf_hub_download(repo_id=space_id, repo_type="space", filename=f"gifavt/{name}")
    except HTTPError as exc:
        raise OSError("Could not download avatar from the Space repository") from exc
    body = Path(cached).read_bytes()
    if len(body) != size or hashlib.sha256(body).hexdigest().encode("ascii") != expected_hash:
        raise OSError("Space avatar does not match its Git LFS pointer")
    return body


def _read_avatar(path: Path) -> bytes:
    body = path.read_bytes()
    if not body.startswith(b"version https://git-lfs.github.com/spec/"):
        return body
    pointer = LFS_POINTER.fullmatch(body)
    space_id = os.environ.get("HF_SPACE_ID") or os.environ.get("SPACE_ID")
    if pointer is None or not space_id:
        raise OSError("Avatar Git LFS content is unavailable")
    return _download_space_avatar(space_id, path.name, pointer[1], int(pointer[2]))


def _random_gif_avatar() -> str:
    avs = list_gif_avatars()
    return secrets.choice(avs)["url"] if avs else ""


def _clean_avatar(val: str | None) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    if s.startswith("/avatars/") and ".." not in s and len(s) < 300:
        return s
    if re.match(r"^data:image/(?:jpeg|png|webp|gif);base64,[A-Za-z0-9+/=]+$", s) and len(s) <= 450_000:
        return s
    return ""


def touch_user_online(uid: str, now: float) -> dict:
    try:
        cur = STORE.get(USER_ONLINE_KEY)
        if not isinstance(cur, dict):
            cur = {}
        prev = cur.get(uid) if isinstance(cur.get(uid), dict) else None
        since = float(prev.get("since") or now) if (prev and (now - float(prev.get("last") or 0)) <= ONLINE_TTL) else now
        cur[uid] = {"since": since, "last": now}
        STORE.put(USER_ONLINE_KEY, cur)
        return cur
    except Exception:
        return {}


def mark_user_offline(uid: str, now: float) -> None:
    try:
        cur = STORE.get(USER_ONLINE_KEY)
        if isinstance(cur, dict) and uid in cur and isinstance(cur[uid], dict):
            cur[uid]["last"] = now - ONLINE_TTL - 1
            STORE.put(USER_ONLINE_KEY, cur)
    except Exception:
        pass


def get_all_presence(st: dict, now: float, include_all_admins: bool = False) -> list[dict]:
    keys = (ADMIN_ONLINE_KEY, USER_ONLINE_KEY)
    records = (STORE.get_many(keys) if isinstance(STORE, RedisStore)
               else {key: STORE.get(key) for key in keys})
    adm_pres = updates.online('admin', records[ADMIN_ONLINE_KEY], now)
    usr_pres = updates.online('user', records[USER_ONLINE_KEY], now)
    evs = _log_rows(STUDIO_EVENTS_KEY)
    ev_by_user: dict[str, dict] = {}
    for ev in evs:
        act = ev.get("action") or ""
        ev_status = ev.get("status") or ("error" if act.startswith("Lỗi") else "ok")
        is_ok = (ev_status == "ok")
        base_gain = EXP_WEIGHTS.get(act, 0) if is_ok else 0
        if act == "Hoàn thành hướng dẫn" and not _studio_tips_event(ev):
            base_gain = 0
        keys_seen = set()
        account_key = "id:" + ev["user_id"] if ev.get("user_id") else ""
        for key_k in (ev.get("username") or "", ev.get("user") or "", account_key):
            kl = key_k.strip().lower()
            if not kl or kl in keys_seen:
                continue
            keys_seen.add(kl)
            info = ev_by_user.setdefault(kl, {"count": 0, "exp": 0, "drafts": 0, "cvat": 0, "scores": 0, "last_action": "", "last_t": "", "last_status": "", "_ot": set()})
            info["count"] += 1
            if base_gain:
                if act in ONE_TIME_EXP_ACTIONS:
                    if act not in info["_ot"]:
                        info["_ot"].add(act)
                        info["exp"] += base_gain
                else:
                    info["exp"] += base_gain
            if is_ok:
                if act in ("Lưu bản nháp", "Duyệt gợi ý PAL5"):
                    info["drafts"] += 1
                elif act == "Gửi CVAT":
                    info["cvat"] += 1
                elif act in ("Chấm điểm ảnh", "Chấm toàn bộ"):
                    info["scores"] += 1
            if act in TOPIC_FEATURE_ACTIONS:
                info["last_action"] = act
                info["last_t"] = ev.get("t") or ""
                info["last_status"] = ev_status if ev_status in ("ok", "error", "unknown") else "ok"

    items = []
    for k in (st.get("admin_keys") or []):
        if not include_all_admins and not k.get("show_in_studio"):
            continue
        rec = adm_pres.get(k["id"]) if isinstance(adm_pres.get(k["id"]), dict) else None
        last = float(rec.get("last") or 0) if rec else 0.0
        since = float(rec.get("since") or last) if rec else 0.0
        on = bool(last and (now - last) <= ONLINE_TTL)
        lbl = k.get("label") or "Admin"
        adm_uname = _admin_username(k)
        st_ev = ev_by_user.get(adm_uname) or ev_by_user.get(lbl.strip().lower()) or {}
        avt_k = k.get("avatar") or ""
        qt_k = k.get("quote") or ""
        lvl_k = _quest_level(st_ev, k.get("quest_progress") or {})
        items.append({
            "id": "adm_" + k["id"],
            "name": lbl,
            "username": adm_uname,
            "role": "admin",
            "role_label": "Toàn quyền" if k.get("role") == "owner" else "Thành viên quản trị",
            "is_admin": True,
            "avatar": avt_k,
            "quote": qt_k,
            "online": on,
            "online_sec": int(max(0, now - since)) if on else 0,
            "last_seen": last if last > 0 else None,
            "created_at": "",
            "joined_at": k.get("first_login_at") or "",
            "action_count": st_ev.get("count", 0),
            "drafts_count": st_ev.get("drafts", 0),
            "cvat_count": st_ev.get("cvat", 0),
            "scores_count": st_ev.get("scores", 0),
            "last_action": st_ev.get("last_action", ""),
            "last_action_t": st_ev.get("last_t", ""),
            "last_action_status": st_ev.get("last_status", ""),
            **lvl_k,
        })
    for u in (st.get("users") or []):
        if u.get("status") != "approved":
            continue
        rec = usr_pres.get(u["id"]) if isinstance(usr_pres.get(u["id"]), dict) else None
        last = float(rec.get("last") or 0) if rec else 0.0
        since = float(rec.get("since") or last) if rec else 0.0
        on = bool(last and (now - last) <= ONLINE_TTL)
        rl = u.get("role") or "annotator"
        rinfo = role_info(st, rl)
        uname = u.get("username") or ""
        name = u.get("name") or uname or "User"
        if u.get("new_history"):
            st_ev = ev_by_user.get("id:" + u["id"].lower()) or {}
        else:
            st_ev = ev_by_user.get(uname.strip().lower()) or ev_by_user.get(name.strip().lower()) or {}
        avt_u = u.get("avatar") or ""
        qt_u = u.get("quote") or ""
        lvl_u = _quest_level(st_ev, u.get("quest_progress") or {})
        items.append({
            "id": "usr_" + u["id"],
            "name": name,
            "username": uname,
            "role": rl,
            "role_label": rinfo["name"],
            "is_admin": bool(user_admin_role(st, u)),
            "avatar": avt_u,
            "quote": qt_u,
            "online": on,
            "online_sec": int(max(0, now - since)) if on else 0,
            "last_seen": last if last > 0 else None,
            "created_at": u.get("created_at") or "",
            "joined_at": u.get("first_login_at") or "",
            "action_count": st_ev.get("count", 0),
            "drafts_count": st_ev.get("drafts", 0),
            "cvat_count": st_ev.get("cvat", 0),
            "scores_count": st_ev.get("scores", 0),
            "last_action": st_ev.get("last_action", ""),
            "last_action_t": st_ev.get("last_t", ""),
            "last_action_status": st_ev.get("last_status", ""),
            **lvl_u,
        })
    items.sort(key=lambda x: (0 if x["online"] else 1, -(x["last_seen"] or 0), x["name"].lower()))
    return items


def touch_admin_online(kid: str, now: float) -> dict:
    try:
        cur = STORE.get(ADMIN_ONLINE_KEY)
        if not isinstance(cur, dict):
            cur = {}
        prev = cur.get(kid) if isinstance(cur.get(kid), dict) else None
        if prev and (now - float(prev.get("last") or 0)) <= ONLINE_TTL:
            since = float(prev.get("since") or now)
        else:
            since = now
        cur[kid] = {"since": since, "last": now}
        STORE.put(ADMIN_ONLINE_KEY, cur)
        return cur
    except Exception:
        return {}


def mark_admin_offline(kid: str, now: float) -> None:
    try:
        cur = STORE.get(ADMIN_ONLINE_KEY)
        if isinstance(cur, dict) and kid in cur and isinstance(cur[kid], dict):
            cur[kid]["last"] = now - ONLINE_TTL - 1
            STORE.put(ADMIN_ONLINE_KEY, cur)
    except Exception:
        pass


def load_team(team=_NOT_LOADED, cms=_NOT_LOADED) -> list[dict]:
    if team is _NOT_LOADED:
        team = STORE.get(TEAM_KEY)
    if not isinstance(team, list) or not team:
        team = [dict(m, photo_ver=None) for m in DEFAULT_TEAM]
    if any("code" not in m for m in team):
        legacy = _legacy_tribute_codes(load_cms(cms)["tribute"], team)
        team = [dict(m, code=m.get("code", legacy.get(m["id"], ""))) for m in team]
    return team


def photo_url(m: dict) -> str:
    if m.get("photo_ver"):
        return f"/team-photo/{m['id']}?v={m['photo_ver']}"
    if (STATIC / "team" / f"{m['id']}.jpg").is_file():
        return f"/static/team/{m['id']}.jpg"
    return ""


def public_team(team: list[dict]) -> list[dict]:
    return [{k: m.get(k) for k in ("id", "name", "role", "position", "bio", "tasks", "code")} | {"photo": photo_url(m)}
            for m in team]


def _legacy_tribute_codes(tribute: dict, team: list[dict]) -> dict:
    names = {m["name"].casefold(): m["id"] for m in [*DEFAULT_TEAM, *team]}
    codes = dict(DEFAULT_TRIBUTE_CODES)
    for member in tribute.get("members") or []:
        if not isinstance(member, dict):
            continue
        photo = str(member.get("photo") or "")
        legacy_id = re.fullmatch(r"/static/team/([a-z0-9_-]{1,32})\.jpg", photo)
        name = str(member.get("name") or "").strip().casefold()
        mid = member.get("id") or names.get(name) or (legacy_id[1] if legacy_id else None)
        if isinstance(mid, str):
            codes[mid] = member.get("code", member.get("student_id", ""))
    return codes


def tribute_seen(st: dict, account: dict | None, device: str | None) -> dict:
    account = account or {}
    studio = bool(account.get("tribute_seen_at") or (account.get("id") == "env" and st.get("env_tribute_seen_at")))
    landing = bool(account.get("tribute_landing_seen_at") or (account.get("id") == "env" and st.get("env_tribute_landing_seen_at")))
    if not (studio or landing) and device and TRIBUTE_DEVICE.fullmatch(device):
        history = STORE.get(TRIBUTE_VISIT_KEY + device)
        reset_at = float(account.get("tribute_reset_at") or 0)
        if isinstance(history, dict):
            landing = bool(history.get("count")) and float(history.get("at") or 0) > reset_at
        elif not reset_at:
            landing = bool(history)
    return {"seen": studio or landing, "studio_seen": studio, "landing_seen": landing}


def tribute_with_team(tribute: dict, team: list[dict]) -> dict:
    members = [{k: m.get(k) for k in ("id", "name", "role", "position", "code")} | {"photo": photo_url(m)} for m in team]
    return {**tribute, "members": members}


def team_rev(team: list[dict]) -> str:
    raw = json.dumps(team, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _clean_text(v, n: int) -> str:
    return str(v or "").strip()[:n]


def _clean_quote(value) -> str:
    return "\n".join(" ".join(line.split()) for line in str(value or "").splitlines()).strip()


def initials(name: str) -> str:
    parts = name.split()
    return ((parts[-2][0] if len(parts) > 1 else "") + (parts[-1][0] if parts else "?")).upper()


def team_html(team: list[dict]) -> str:
    e = html.escape
    out = []
    for m in public_team(team):
        lead = m["role"] == "leader"
        img = (f'<img src="{e(m["photo"])}" alt="Ảnh {e(m["name"])}" loading="lazy" onerror="this.remove()">'
               if m["photo"] else "")
        tasks = "".join(f"<li>{e(x)}</li>" for x in (m["tasks"] or []))
        out.append(f"""
    <article class="card member{' is-lead' if lead else ''} reveal" data-member-id="{e(m['id'])}" tabindex="0">
      <div class="avatar">{img}<span>{e(initials(m['name']))}</span></div>
      <h3>{e(m['name'])}</h3>
      <div class="m-role{' lead' if lead else ''}">{'👑 Leader' if lead else 'Member'}</div>
      <div class="m-info" aria-label="Thông tin {e(m['name'])}">
        <div class="m-info-name">{e(m['name'])}</div>
        <div class="m-info-pos">{e(m['position'] or '')}</div>
        <p>{e(m['bio'] or '')}</p>
        {f'<ul>{tasks}</ul>' if tasks else ''}
      </div>
    </article>""")
    return "".join(out)


def render(name: str, **ctx) -> bytes:
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    for k, v in ctx.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text.encode("utf-8")


def vn_time(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime((ts or time.time()) + 7 * 3600))


MODEL_MAP = (
    ("SM-S938", "Galaxy S25 Ultra"), ("SM-S936", "Galaxy S25+"), ("SM-S931", "Galaxy S25"),
    ("SM-S928", "Galaxy S24 Ultra"), ("SM-S926", "Galaxy S24+"), ("SM-S921", "Galaxy S24"),
    ("SM-S918", "Galaxy S23 Ultra"), ("SM-S916", "Galaxy S23+"), ("SM-S911", "Galaxy S23"),
    ("SM-S908", "Galaxy S22 Ultra"), ("SM-S906", "Galaxy S22+"), ("SM-S901", "Galaxy S22"),
    ("SM-G998", "Galaxy S21 Ultra"), ("SM-G996", "Galaxy S21+"), ("SM-G991", "Galaxy S21"),
    ("SM-F956", "Galaxy Z Fold6"), ("SM-F946", "Galaxy Z Fold5"), ("SM-F936", "Galaxy Z Fold4"),
    ("SM-F741", "Galaxy Z Flip6"), ("SM-F731", "Galaxy Z Flip5"), ("SM-F721", "Galaxy Z Flip4"),
    ("SM-A556", "Galaxy A55"), ("SM-A546", "Galaxy A54"), ("SM-A536", "Galaxy A53"),
    ("SM-A356", "Galaxy A35"), ("SM-A346", "Galaxy A34"), ("SM-A155", "Galaxy A15"),
    ("SM-A156", "Galaxy A15 5G"), ("SM-A055", "Galaxy A05"), ("SM-A057", "Galaxy A05s"),
    ("SM-M546", "Galaxy M54"), ("SM-M346", "Galaxy M34"), ("SM-X", "Galaxy Tab"),
)

IPHONE_SCREENS = {
    (440, 956, 3): "iPhone 16 Pro Max",
    (402, 874, 3): "iPhone 16 Pro",
    (430, 932, 3): "iPhone 14/15/16 Plus·Pro Max",
    (393, 852, 3): "iPhone 14 Pro / 15 / 16",
    (390, 844, 3): "iPhone 12 / 13 / 14",
    (428, 926, 3): "iPhone 12/13 Pro Max · 14 Plus",
    (375, 812, 3): "iPhone X/XS/11 Pro · 12/13 mini",
    (414, 896, 3): "iPhone XS Max / 11 Pro Max",
    (414, 896, 2): "iPhone XR / 11",
    (414, 736, 3): "iPhone 6+/7+/8+",
    (375, 667, 2): "iPhone SE / 6 / 7 / 8",
}


def friendly_model(raw: str) -> str:
    m = raw.strip()
    if not m or m in ("K", "Mobile", "wv", "U", "Linux"):
        return ""
    up = m.upper()
    for prefix, name in MODEL_MAP:
        if up.startswith(prefix):
            return f"Samsung {name} ({m})"
    if up.startswith("SM-"):
        return f"Samsung {m}"
    if up.startswith("PIXEL"):
        return f"Google {m}"
    if up.startswith("CPH"):
        return f"OPPO {m}"
    if up.startswith("RMX"):
        return f"Realme {m}"
    if re.match(r"^V2\d{3}", up):
        return f"vivo {m}"
    if re.match(r"^2[1-5]\d{5,}[A-Z]{1,3}$", up):
        return f"Xiaomi/Redmi {m}"
    return m[:34]


def detect_browser(ua: str) -> str:
    for pat, name in (
        (r"Zalo", "Zalo"),
        (r"FBAN|FBAV", "Facebook"),
        (r"Instagram", "Instagram"),
        (r"MicroMessenger", "WeChat"),
        (r"Line/", "LINE"),
        (r"TikTok|musical_ly", "TikTok"),
        (r"SamsungBrowser", "Samsung"),
        (r"EdgA|EdgiOS|Edg/", "Edge"),
        (r"OPR/|Opera", "Opera"),
        (r"CriOS|Chrome/", "Chrome"),
        (r"FxiOS|Firefox/", "Firefox"),
        (r"Safari/", "Safari"),
    ):
        if re.search(pat, ua):
            return name
    return ""


def parse_device_info(headers, client_ip: str = "", client_meta: dict | None = None) -> tuple[str, str, str, str, str, str]:
    """Tach ten thiet bi/HDH/trinh duyet de doc + khu vuc/IP + thong so phan cung."""
    ua = (headers.get("User-Agent") or "")[:240]
    cm = client_meta or {}

    def integer(key):
        value = cm.get(key)
        return int(value) if isinstance(value, (int, float)) and 0 <= value <= 100_000 else 0

    ch_model = str(cm.get("model") or headers.get("Sec-CH-UA-Model") or "").strip().strip('"')
    ch_ver = str(cm.get("platformVersion") or headers.get("Sec-CH-UA-Platform-Version") or "").strip().strip('"')
    sw, sh = integer("sw"), integer("sh")
    raw_dpr = cm.get("dpr")
    dpr = round(raw_dpr) if isinstance(raw_dpr, (int, float)) and 0 < raw_dpr < 20 else 0

    # 1. OS + model
    if "iPhone" in ua:
        m = re.search(r"OS (\d+(?:_\d+)?)", ua)
        ver = f" iOS {m.group(1).replace('_', '.')}" if m else ""
        key = (min(sw, sh), max(sw, sh), dpr) if sw and sh and dpr else None
        guess = IPHONE_SCREENS.get(key, "iPhone") if key else "iPhone"
        os_part = f"📱 {guess}{ver}"
    elif "iPad" in ua:
        os_part = "📱 iPad"
    elif "Android" in ua:
        m = re.search(r"Android\s+([\d.]+)", ua)
        ver_str = ch_ver.split(".")[0] if ch_ver and ch_ver != "0.0.0" else (m.group(1) if m else "")
        ver = f" {ver_str}" if ver_str else ""
        model = friendly_model(ch_model)
        if not model:
            mm = re.search(r"Android[^;]*;\s*([^;)]+)", ua)
            if mm:
                cand = re.sub(r"\s+Build/.*$", "", mm.group(1)).strip()
                if cand and not cand.startswith("zh-"):
                    model = friendly_model(cand)
        os_part = f"📱 Android{ver}" + (f" · {model}" if model else "")
    elif "Windows" in ua:
        win_v = ""
        if ch_ver:
            try:
                major = int(ch_ver.split(".")[0])
                win_v = " 11" if major >= 13 else (" 10" if major >= 1 else "")
            except ValueError:
                pass
        os_part = f"💻 Windows{win_v}"
    elif "Macintosh" in ua or "Mac OS X" in ua:
        os_part = "💻 macOS"
    elif "Linux" in ua:
        os_part = "💻 Linux"
    else:
        os_part = "🌐 Thiết bị khác"

    app = detect_browser(ua)
    device_name = f"{os_part} · {app}" if app else os_part

    # 2. Extra hardware specs from client_meta
    spec_parts = []
    if sw and sh:
        spec_parts.append(f"{sw}×{sh}" + (f"@{dpr}x" if dpr else ""))
    gpu = _clean_text(cm.get("gpu"), 42)
    if gpu:
        gpu = re.sub(r"^ANGLE\s*\([^,]+,\s*", "", gpu).rstrip(")")
        gpu = re.sub(r"\s*Direct3D.*$", "", gpu).strip()[:36]
        if gpu:
            spec_parts.append(gpu)
    cores = integer("cores")
    mem = cm.get("mem")
    if cores or mem:
        spec_parts.append("/".join(p for p in (f"{cores}C" if cores else "", f"{mem}GB" if mem else "") if p))
    net = _clean_text(cm.get("net"), 12)
    if net:
        spec_parts.append(net.upper())
    vw, vh = integer("vw"), integer("vh")
    if vw and vh:
        orient = "dọc" if vh >= vw else "ngang"
        spec_parts.append(f"VP {vw}×{vh} ({orient})")
    bat = _clean_text(cm.get("bat"), 12)
    if bat:
        spec_parts.append(f"🔋{bat}")
    lang = _clean_text(cm.get("lang"), 12)
    tz = _clean_text(cm.get("tz"), 28)
    if lang:
        spec_parts.append(lang + (f"/{tz.split('/')[-1]}" if tz else ""))
    if cm.get("saveData"):
        spec_parts.append("SaveData")
    if cm.get("reducedMotion"):
        spec_parts.append("ReducedMotion")
    specs = " · ".join(spec_parts)[:180]

    # 2b. Performance telemetry (phuc vu toi uu hieu nang)
    perf_parts = []
    for k, lbl, unit in (("ttfb", "TTFB", "ms"), ("fcp", "FCP", "ms"), ("lcp", "LCP", "ms"), ("load", "Load", "ms")):
        v = cm.get(k)
        if isinstance(v, (int, float)) and 0 < v < 60000:
            perf_parts.append(f"{lbl} {int(round(v))}{unit}")
    cls_v = cm.get("cls")
    if isinstance(cls_v, (int, float)) and 0 <= cls_v < 10:
        if cls_v > 0:
            perf_parts.append(f"CLS {cls_v:.3f}")
    fps = cm.get("fps")
    if isinstance(fps, (int, float)) and 1 <= fps <= 240:
        perf_parts.append(f"{int(round(fps))}fps")
    fps3d = cm.get("fps3d")
    if isinstance(fps3d, (int, float)) and 1 <= fps3d <= 240:
        perf_parts.append(f"3D:{int(round(fps3d))}fps")
    webgl = _clean_text(cm.get("webgl"), 10)
    if webgl:
        perf_parts.append(webgl)
    rtt = cm.get("rtt")
    down = cm.get("down")
    if (isinstance(rtt, (int, float)) and 0 < rtt < 100_000) or (isinstance(down, (int, float)) and 0 < down < 100_000):
        net_s = "/".join(p for p in (
            f"{int(round(rtt))}ms" if isinstance(rtt, (int, float)) and 0 < rtt < 100_000 else "",
            f"{down:g}Mbps" if isinstance(down, (int, float)) and 0 < down < 100_000 else "",
        ) if p)
        if net_s:
            perf_parts.append(net_s)
    perf = " · ".join(perf_parts)[:180]

    # 2c. UX / Engagement & Errors
    ux_parts = []
    dwell = cm.get("dwell")
    if isinstance(dwell, (int, float)) and 1 <= dwell < 365 * 86400:
        ux_parts.append(f"{int(round(dwell))}s")
    scroll = cm.get("scroll")
    if isinstance(scroll, (int, float)) and 0 < scroll <= 100:
        ux_parts.append(f"cuộn {min(100, int(round(scroll)))}%")
    egg_taps = integer("eggTaps")
    if egg_taps > 0:
        ux_parts.append(f"🥚×{egg_taps}")
    if cm.get("qrReveal"):
        ux_parts.append("Mở QR")
    if cm.get("used3d"):
        ux_parts.append("Xem 3D")
    tabs = _clean_text(cm.get("tabs"), 30)
    if tabs:
        ux_parts.append(f"Tab:{tabs}")
    clicks = _clean_text(cm.get("clicks"), 120)
    if clicks:
        ux_parts.append(f"Bấm:{clicks}")
    ref = _clean_text(cm.get("ref"), 40)
    if ref:
        ux_parts.append(f"từ {ref}")
    ux = " · ".join(ux_parts)[:240]
    err = _clean_text(cm.get("err"), 100)

    ip, loc = _session_network(headers, client_ip)
    return device_name[:95], (loc or ip or "—")[:100], specs, perf, ux, err


def _prune_online(raw: dict | None, now: float) -> dict:
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items()
            if isinstance(v, dict) and now - float(v.get("ts") or 0) <= ONLINE_TTL}


def touch_online(vid: str, device_name: str, loc: str, now: float) -> int:
    try:
        cur = _prune_online(STORE.get(ONLINE_KEY), now)
        cur[vid[:24]] = {"ts": now, "dev": device_name, "loc": loc}
        if len(cur) > 500:
            cur = dict(sorted(cur.items(), key=lambda kv: kv[1]["ts"])[-400:])
        STORE.put(ONLINE_KEY, cur)
        return len(cur)
    except Exception:
        return 0


def get_online(now: float, records=_NOT_LOADED) -> list[dict]:
    try:
        if records is _NOT_LOADED:
            records = STORE.get(ONLINE_KEY)
        cur = updates.online('landing', _prune_online(records, now), now)
        items = sorted(cur.items(), key=lambda kv: kv[1]["ts"], reverse=True)
        return [{"id": k[:6], "device_name": v.get("dev") or "—",
                 "loc": v.get("loc") or "—", "ago": max(0, int(now - float(v.get("ts") or now)))}
                for k, v in items]
    except Exception:
        return []


# --------------------------------------------------------------- handler ---
class Handler(BaseHTTPRequestHandler):
    server_version = "AutoCVAT-QR/2.0"
    base_url = ""  # dat khi chay local; rong = lay tu header Host (Vercel)

    # -- helpers --
    def _send(self, code: int, body: bytes, ctype: str, headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if not headers or "Cache-Control" not in headers:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Accept-CH", "Sec-CH-UA-Model, Sec-CH-UA-Platform, Sec-CH-UA-Platform-Version")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self._send_visit_cookie()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _html(self, body: bytes, code: int = 200, headers: dict | None = None):
        self._send(code, body, "text/html; charset=utf-8", headers)

    def _read_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 700_000:
            return {}
        try:
            data = json.loads(self.rfile.read(n))
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _device(self) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie") or "")
        return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else None

    def base(self) -> str:
        if self.base_url:
            return self.base_url
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "127.0.0.1:5001"
        default_proto = "http" if host.startswith(("127.0.0.1", "localhost")) else "https"
        proto = (self.headers.get("X-Forwarded-Proto") or default_proto).split(",")[0].strip()
        return f"{proto}://{host}"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _session_cookie(self, name: str, value="", max_age: int | None = None) -> str:
        secure = "; Secure" if getattr(self, "secure_session_cookie", self.base().startswith("https://")) else ""
        ttl = f"; Max-Age={max_age}" if max_age is not None else ""
        return f"{name}={value}; Path=/; HttpOnly; SameSite=Lax{secure}{ttl}"

    def _session_response(self, data: dict, *cookies: str):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        for cookie in cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def _send_visit_cookie(self):
        if token := getattr(self, "guest_visit_token", ""):
            self.send_header("Set-Cookie", self._session_cookie(visits.COOKIE, token, visits.GUEST_SECONDS))

    def _logged_visit(self, st, now, user, admin):
        cookie = self.headers.get("Cookie") or ""
        account = user or admin
        visit_id = authenticated_visit(st, cookie) if account else visits.guest_id(st["admin_salt"], cookie, now)
        if not visit_id:
            visit_id, self.guest_visit_token = visits.issue(st["admin_salt"], now)
        return {"visit_id": visit_id, "via_host": visits.referrer_host(self.headers.get("Referer") or ""),
                "account": (account.get("name") or account.get("label")) if account else "",
                "account_user": user["username"] if user else (_admin_username(admin) if admin else ""),
                "account_id": account["id"] if account else ""}

    def _login(self, *, admin_key: bool):
        if self.headers.get_content_type() != "application/json":
            return self._json({"error": "Yêu cầu đăng nhập không hợp lệ."}, 415)
        body = self._read_json()
        username = str(body.get("username") or "").strip().lower()
        password = str(body.get("key" if admin_key else "password") or "")
        if not password or (not admin_key and not username):
            return self._json({"error": "Vui lòng nhập đầy đủ thông tin đăng nhập."}, 400)
        cookie_header = self.headers.get("Cookie") or ""
        cookies = SimpleCookie(cookie_header)
        remember = bool(body.get("remember"))
        with _lock:
            now = time.time()
            st = STORE.load()
            user = None if admin_key else _active_username(st, username) or _locked_username(st, username)
            if admin_key:
                admin = check_admin_info(st, password)
            else:
                admin = None if user else next((key for key in st["admin_keys"]
                    if _admin_username(key) == username and
                    secrets.compare_digest(hash_key(st, password), key.get("hash", ""))), None)
            if not admin and (not user or not secrets.compare_digest(hash_key(st, password), user.get("hash", ""))):
                return self._json({"error": "Admin key không đúng." if admin_key else "Tên đăng nhập hoặc mật khẩu không đúng."}, 401)
            if user and user.get("status") != "approved":
                message = ("Tài khoản của bạn đang chờ Admin duyệt. Vui lòng thử lại sau." if user.get("status") == "pending"
                           else "Tài khoản của bạn đã bị từ chối hoặc tạm khoá.")
                return self._json({"error": message}, 403)

            account = admin or user
            cookie_name = ADMIN_COOKIE if admin else USER_COOKIE
            other = USER_COOKIE if admin else ADMIN_COOKIE
            field = SESSION_FIELDS[cookie_name]
            multi_device = _multi_device_allowed(st, cookie_name, account["id"])
            if multi_device:
                current = _session_from_cookie(st, cookie_header, cookie_name)
                token, record = (cookies[cookie_name].value, current) if current and current["uid"] == account["id"] else ("", {})
            else:
                token, record = _active_session(st[field], account["id"], now)
            if admin and account["id"] == "env" and record and record.get("key_version") != hash_key(st, password):
                token, record = "", {}
            own = token and cookie_name in cookies and cookies[cookie_name].value == token
            if token and not own and not _confirm_switch(token, str(body.get("switch_session") or ""), now):
                return self._json({
                    "code": "SESSION_CONFLICT", "error": "Tài khoản đang đăng nhập trên thiết bị khác.",
                    "switch_session": _switch_proof(token, int(now) + 180),
                    "active_session": {key: record.get(key) for key in ("device", "location", "ip", "created", "time_zone")
                                       if key != "time_zone" or record.get(key)},
                }, 409)

            if admin and account["id"] != "env":
                _remember_admin_key(st, account, password)
            if account["id"] != "env" and not account.get("first_login_at"):
                account["first_login_at"] = vn_time(now)
            revoked = []
            closed = []
            alert_targets = []
            linked_visit = False
            if not own:
                device, *_ = parse_device_info(self.headers)
                ip, location = _session_network(self.headers, self.client_address[0])
                record = {"uid": account["id"], "created": now, "expires_at": int(now + SESSION_TTL),
                          "device": device, "ip": ip, "location": location}
                record["visit_id"] = visits.new_id()
                try:
                    linked = _link_login_visit(st, account, cookie_header, body.get("link_guest_visit") is True,
                                               "key" if admin else "user", now)
                    if linked:
                        linked_visit = True
                        record["visit_id"] = linked
                except Exception:
                    logger.exception("Could not link a guest visit after authentication")
                time_zone = str(body.get("time_zone") or "")
                if len(time_zone) <= 80 and (
                    time_zone == "UTC" or re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+){1,3}", time_zone)
                ):
                    record["time_zone"] = time_zone
                if admin and account["id"] == "env":
                    record["key_version"] = hash_key(st, password)
                token = secrets.token_urlsafe(32)
            notice = {"id": visits.legacy_session_id(st["admin_salt"], token), "at": vn_time(now),
                      **{key: record.get(key) for key in ("device", "ip", "location", "time_zone")}}
            for key, value in list(st[field].items()):
                expired = _session_expires(value) <= now
                superseded = not multi_device or value.get("key_version") != record.get("key_version")
                if not own and not expired and value["uid"] == account["id"]:
                    details = notice | {"switched": superseded}
                    alert_targets.append((key, details))
                    if superseded:
                        st.setdefault("session_switch_notices", {})[updates.session_topic(key)] = {
                            "expires": min(now + 86400, _session_expires(value)), "notice": details,
                        }
                    if not superseded:
                        value["login_notices"] = [*value.get("login_notices", [])[-19:], notice]
                if expired or (key != token and value["uid"] == account["id"] and superseded):
                    del st[field][key]
                    revoked.append(key)
                    closed.append(_session_log_row(st, key, value, field) | {
                        "ended_at": min(now, _session_expires(value)),
                        "end_reason": "expired" if expired else "switched",
                    })
            st[field][token] = record | {"remember": remember}

            if prior := _session_from_cookie(st, cookie_header, other):
                other_token = cookies[other].value
                sessions = st[SESSION_FIELDS[other]]
                del sessions[other_token]
                closed.append(_session_log_row(st, other_token, prior, SESSION_FIELDS[other]) |
                              {"ended_at": now, "end_reason": "signed_out"})
                if not _active_session(sessions, prior["uid"], now)[0]:
                    (mark_user_offline if admin else mark_admin_offline)(prior["uid"], now)
                revoked.append(other_token)

            if "session_switch_notices" in st:
                st["session_switch_notices"] = {key: obj for key, obj in st["session_switch_notices"].items()
                                                if obj["expires"] > now}
            STORE.save(st)
            for row in closed:
                _record_session(row)
            if admin and account["id"] != "env":
                touch_admin_online(account["id"], now)
            display = account["label"] if admin else user["name"]
            login_name = _admin_username(account) if admin else user["username"]
            if not own:
                _record_session(_session_log_row(st, token, record, field))
                append_audit(display, account.get("role") if admin else "user", "Đăng nhập Studio",
                             f"@{login_name} " + ("đã chuyển phiên sang thiết bị mới" if body.get("switch_session") and not multi_device else "đã đăng nhập"),
                             now, state_changed=False)
            for old_token, details in alert_targets:
                updates.publish_login(old_token, details)
            for old_token in revoked:
                updates.publish(updates.session_topic(old_token))

        expires = int(_session_expires(record))
        return self._session_response(
            {"ok": True, "is_admin": bool(admin or user_admin_role(st, user)), "remember": remember,
             "expires_at": expires, "guest_visit_linked": linked_visit, "user": {"name": display, "username": login_name}},
            self._session_cookie(cookie_name, token, max(1, expires - int(now)) if remember else None),
            self._session_cookie(other, max_age=0),
            self._session_cookie(visits.COOKIE, max_age=0),
        )

    def _logout(self, *, admin_only: bool):
        names = (ADMIN_COOKIE,) if admin_only else (USER_COOKIE, ADMIN_COOKIE)
        cookie_header = self.headers.get("Cookie") or ""
        cookies = SimpleCookie(cookie_header)
        with _lock:
            st = STORE.load()
            now = time.time()
            revoked = []
            closed = []
            for name in names:
                if name not in cookies:
                    continue
                cookie = cookies[name].value
                active = _session_from_cookie(st, cookie_header, name)
                field = SESSION_FIELDS[name]
                if record := st[field].pop(cookie, None):
                    revoked.append(cookie)
                    closed.append(_session_log_row(st, cookie, record, field) |
                                  {"ended_at": min(now, _session_expires(record)), "end_reason": "signed_out"})
                    if active:
                        if not _multi_device_allowed(st, name, active["uid"]):
                            for key, value in st[field].items():
                                if value["uid"] == active["uid"]:
                                    revoked.append(key)
                                    closed.append(_session_log_row(st, key, value, field) |
                                                  {"ended_at": min(now, _session_expires(value)), "end_reason": "signed_out"})
                            st[field] = {key: value for key, value in st[field].items()
                                         if value["uid"] != active["uid"]}
                        if not _active_session(st[field], active["uid"], now)[0]:
                            (mark_admin_offline if name == ADMIN_COOKIE else mark_user_offline)(active["uid"], now)
            if revoked:
                STORE.save(st)
                for row in closed:
                    _record_session(row)
                for token in revoked:
                    updates.publish(updates.session_topic(token))
        return self._session_response({"ok": True}, *(self._session_cookie(name, max_age=0) for name in (*names, visits.COOKIE)))

    # -- routing --
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/landing", "/landing/", "/m31/ace/landing"):
            return self._send(308, b"", "text/plain", {"Location": "/home" + ("?" + parsed.query if parsed.query else "")})
        if path in ("/", "/index.html", "/home", "/home/"):
            hdrs = None
            qs = parse_qs(parsed.query)
            if self.command != "HEAD":
                try:
                    entry = (qs.get("from") or [""])[0]
                    dev = self._record_landing_visit("web", entry=entry if entry in ("qr", "scan") else "")
                    hdrs = {"Set-Cookie": f"{COOKIE_NAME}={dev}; Max-Age=31536000; Path=/; SameSite=Lax"}
                except Exception:
                    pass
            try:
                with _lock:
                    st_site = STORE.load()
                now = time.time()
                eff_mode = effective_site_mode(st_site, now)
            except Exception:
                st_site, eff_mode, now = {}, "open", time.time()
            if eff_mode != "open" and not has_admin_cookie(st_site, self.headers.get("Cookie") or ""):
                is_maint = eff_mode == "maintenance"
                icon = "🔧" if is_maint else "🔒"
                badge = "ĐANG BẢO TRÌ" if is_maint else "CHƯA CÔNG KHAI"
                title = "Hệ thống đang bảo trì" if is_maint else "Dự án chưa được công khai"
                default_msg = (
                    "Đội ngũ Team A-005 đang nâng cấp hệ thống. Trang sẽ tự động mở lại ngay khi hoàn tất."
                    if is_maint else
                    "Dự án AutoCVAT + M31 đang trong giai đoạn chuẩn bị trước giờ công bố chính thức."
                )
                note = _clean_text(st_site.get("site_note"), 220) or default_msg
                open_at = st_site.get("site_open_at")
                return self._html(render(
                    "locked.html",
                    CLS=eff_mode, ICON=icon, BADGE=badge, TITLE=title,
                    MSG=html.escape(note),
                    OPEN_AT=str(float(open_at)) if open_at else "null",
                    SERVER_NOW=str(now),
                ), 200, headers=hdrs)
            try:
                team = load_team()
            except Exception:  # Redis loi -> van hien trang voi du lieu mac dinh
                team = [dict(m, photo_ver=None) for m in DEFAULT_TEAM]
            cookie = SimpleCookie(self.headers.get("Cookie") or "")
            unlocked = "acq_ok" in cookie and cookie["acq_ok"].value == "1"
            repo_url = html.escape(TARGET_URL) if unlocked else ""
            body = render("index.html", TARGET=html.escape(TARGET_URL), REPO_URL=repo_url,
                          TEAM=team_html(team), TEAM_REV=team_rev(team), SITE_MODE=eff_mode)
            if eff_mode != "open":
                lbl = "ĐANG BẢO TRÌ" if eff_mode == "maintenance" else "CHƯA CÔNG KHAI"
                pill = (
                    f'<a href="/admin" style="position:fixed;left:12px;bottom:12px;z-index:9000;'
                    f'background:#0f172a;color:#fbbf24;border:2px solid #000;border-radius:6px;'
                    f'box-shadow:3px 3px 0 #000;padding:6px 11px;font-size:12px;font-weight:800;'
                    f'text-decoration:none">🔓 Xem trước Admin · Khách đang thấy: {lbl}</a></body>'
                ).encode("utf-8")
                body = body.replace(b"</body>", pill, 1)
            return self._html(body, headers=hdrs)
        if path == "/api/team":
            qs_team = parse_qs(parsed.query)
            with _lock:
                team = load_team()
                rev = team_rev(team)
                if qs_team.get("view") == ["cards"]:
                    result = {"rev": rev}
                    if qs_team.get("rev") != [rev]:
                        result["html"] = team_html(team)
                    return self._json(result)
                notice = STORE.get(TEAM_NOTICE_KEY)
            return self._json({
                "members": public_team(team),
                "rev": rev,
                "hashes": {m["id"]: member_hash(m) for m in team},
                "notice": notice if isinstance(notice, dict) else None,
            })
        if path.startswith("/team-photo/"):
            return self.team_photo(path[len("/team-photo/"):])
        if path == "/admin":
            return self._html(render("admin.html"))
        if path == "/qr.svg":
            return self.qr_svg()
        if path == "/qr-landing.svg":
            return self.qr_landing_svg()
        if path == "/go":
            return self.handle_landing_scan()
        if path == "/api/status":
            qs = parse_qs(parsed.query)
            vid = (qs.get("vid") or [""])[0].strip()[:24]
            dev = self._device()
            now = time.time()
            with _lock:
                st = STORE.load()
                online_now = 0
                if vid:
                    cip = self.client_address[0] if self.client_address else ""
                    dname, loc, _, _, _, _ = parse_device_info(self.headers, cip)
                    if dev:
                        prof = (st.get("device_profiles") or {}).get(dev[:6])
                        if prof and prof.get("device_name"):
                            dname = prof["device_name"]
                    online_now = touch_online(vid, dname, loc, now)
            res = public_status(st, dev)
            res["online_now"] = online_now
            return self._json(res)
        if path == "/api/avatars":
            return self._json({"avatars": list_gif_avatars()})
        if path.startswith("/avatars/"):
            fname = unquote(path[len("/avatars/"):])
            if "/" in fname or "\\" in fname or ".." in fname:
                return self._send(404, b"not found", "text/plain")
            fpath = (GIF_AVATARS_DIR / fname).resolve()
            if not fpath.is_file() or fpath.parent != GIF_AVATARS_DIR.resolve():
                return self._send(404, b"not found", "text/plain")
            ctype = mimetypes.guess_type(str(fpath))[0] or "image/gif"
            try:
                body = _read_avatar(fpath)
            except OSError:
                return self._send(503, b"avatar temporarily unavailable", "text/plain")
            return self._send(200, body, ctype, {"Cache-Control": "public, max-age=86400"})
        if path == "/api/presence":
            now = time.time()
            qs_p = parse_qs(urlparse(self.path).query)
            scope = (qs_p.get("scope", ["studio"])[0] or "studio").lower()
            with _lock:
                st_p = STORE.load()
            include_all_adm = scope == "admin"
            people = get_all_presence(st_p, now, include_all_admins=include_all_adm)
            return self._json({"server_now": now, "people": people, "online_count": sum(1 for x in people if x["online"])})
        if path == "/api/cms/public":
            with _lock:
                cms = load_cms()
                tribute = tribute_with_team(cms["tribute"], load_team())
            active_anns = [a for a in (cms.get("announcements") or []) if a.get("active", True)]
            return self._json({
                "announcements": active_anns,
                "tribute": tribute,
                "tips_overrides": cms.get("tips_overrides") or {},
                "tips_reset_epoch": cms.get("tips_reset_epoch", 0),
            })
        if path == "/api/tribute/status":
            st = STORE.load()
            ck = self.headers.get("Cookie") or ""
            account = get_user_from_cookie(st, ck) or get_admin_from_cookie(st, ck)
            result = tribute_seen(st, account, self._device())
            result["viewed_before"] = result["seen"] or bool((account or {}).get("tribute_views"))
            if account:
                result["viewer"] = {"name": account.get("name") or account.get("label") or "",
                                    "username": account.get("username") or _admin_username(account)}
            return self._json(result)
        if path == "/api/me/studio-log":
            ck = self.headers.get("Cookie") or ""
            st = STORE.load()
            usr = get_user_from_cookie(st, ck)
            adm = get_admin_from_cookie(st, ck) if not usr else None
            if not (usr or adm):
                return self._json({"error": "Cần đăng nhập Studio để xem nhật ký"}, 401)
            username = usr["username"] if usr else _admin_username(adm)
            query = parse_qs(parsed.query)
            result = admin_log_page(st, "studio", query, username=username,
                                    user_id=(usr or adm)["id"], new_history=bool(usr and usr.get("new_history")))
            if query.get("export") == ["1"]:
                return self._send(200, studio_log_csv(result["rows"]), "text/csv; charset=utf-8", {
                    "Content-Disposition": 'attachment; filename="autocvat_studio_log.csv"',
                })
            return self._json(result)
        if path == "/api/me":
            now = time.time()
            with _lock:
                st_m = STORE.load()
                ck = self.headers.get("Cookie") or ""
                adm = get_admin_from_cookie(st_m, ck)
                usr = get_user_from_cookie(st_m, ck)
                configured = admin_configured(st_m)
                session, session_id = authenticated_session(st_m, ck)
                login_notices = session.get("login_notices", [])
                if usr:
                    if not usr.get("first_login_at"):
                        usr["first_login_at"] = vn_time(now)
                        STORE.save(st_m)
                    urole = usr.get("role") or "annotator"
                    cms_pub = load_cms()
                    tips_ep = max(int(cms_pub.get("tips_reset_epoch") or 0), int(usr.get("tips_reset_epoch") or 0))
                    rinfo = role_info(st_m, urole)
                    q_meta = compute_user_quests_and_level(usr, usr.get("username") or "", usr.get("name") or "")
                    _save_quest_progress(st_m, usr, q_meta)
                    seen_letter = tribute_seen(st_m, usr, None)
                    created_by_admin = _admin_created_user(usr)
                    return self._json({
                        "authenticated": True,
                        "is_admin": bool(user_admin_role(st_m, usr)),
                        "configured": configured,
                        "account_type": "user",
                        "login_notices": login_notices,
                        "session_id": session_id,
                        "tracking_enabled": studio_tracking_enabled(st_m, usr),
                        **q_meta,
                        "user": {
                            "id": usr["id"], "name": usr["name"], "username": usr["username"],
                            "created_by_admin": created_by_admin, "can_edit_name": not created_by_admin,
                            "role": urole, "role_name": rinfo["name"], "avatar": usr.get("avatar") or "",
                            "recent_avatars": list(usr.get("recent_avatars") or [])[:5],
                            "quote": usr.get("quote") or "", "terms_accepted": bool(usr.get("terms_accepted_at")),
                            "tribute_seen": seen_letter["seen"], "studio_tribute_seen": seen_letter["studio_seen"],
                            "tribute_views": int(usr.get("tribute_views") or 0),
                            "onboarding_done": bool(usr.get("onboarding_done_at")), "tips_reset_epoch": tips_ep,
                            "setup_progress": _profile_setup_progress(usr),
                            "can_set_multi_device": created_by_admin and bool(usr.get("onboarding_done_at")) and "multi_device_admin" not in usr,
                            "multi_device_managed": "multi_device_admin" in usr,
                            "multi_device_login": _multi_device_allowed(st_m, USER_COOKIE, usr["id"]),
                        },
                    })
                if adm:
                    if adm.get("id") and adm.get("id") != "env":
                        k_ref = next((x for x in (st_m.get("admin_keys") or []) if x.get("id") == adm["id"]), None)
                        if k_ref and not k_ref.get("first_login_at"):
                            k_ref["first_login_at"] = vn_time(now)
                            STORE.save(st_m)
                    cms_pub = load_cms()
                    tips_ep = max(int(cms_pub.get("tips_reset_epoch") or 0), int(adm.get("tips_reset_epoch") or 0))
                    adm_un = _admin_username(adm)
                    adm_nm = adm.get("label") or "Admin"
                    q_meta = compute_user_quests_and_level(adm, adm_un, adm_nm)
                    _save_quest_progress(st_m, adm, q_meta)
                    seen_letter = tribute_seen(st_m, adm, None)["seen"]
                    setup_done = bool(adm.get("onboarding_done_at") or (adm.get("id") == "env" and st_m.get("env_onboarding_done_at")))
                    return self._json({
                        "authenticated": True,
                        "is_admin": True,
                        "configured": configured,
                        "account_type": "admin_key",
                        "login_notices": login_notices,
                        "session_id": session_id,
                        "tracking_enabled": studio_tracking_enabled(st_m, adm),
                        **q_meta,
                        "user": {"id": adm.get("id", ""), "name": adm_nm, "username": adm_un, "role": "admin", "avatar": adm.get("avatar") or "", "recent_avatars": list(adm.get("recent_avatars") or [])[:5], "quote": adm.get("quote") or "", "terms_accepted": True, "tribute_seen": seen_letter, "tribute_views": int(adm.get("tribute_views") or 0), "onboarding_done": setup_done, "tips_reset_epoch": tips_ep, "setup_progress": _profile_setup_progress(adm)},
                    })
            recent_switches = st_m.get("session_switch_notices", {})
            browser_cookies = SimpleCookie(ck)
            for name in SESSION_FIELDS:
                if name in browser_cookies:
                    item = recent_switches.get(updates.session_topic(browser_cookies[name].value), {})
                    if item.get("expires", 0) > now:
                        switch_notice = item["notice"]
                        break
            else:
                switch_notice = None
            return self._json({"authenticated": False, "is_admin": False, "configured": configured,
                               "user": None, "switch_notice": switch_notice})
        if path == "/api/visit/context":
            st = STORE.load()
            ck = self.headers.get("Cookie") or ""
            guest = visits.guest_id(st["admin_salt"], ck, time.time())
            return self._json({"link_available": bool(guest and not authenticated_visit(st, ck) and guest not in _visit_claims())})
        if path.startswith("/api/admin/logs/"):
            with _lock:
                st = STORE.load()
                caller = resolve_admin_caller(st, self.headers.get("Cookie") or "")
            if not caller:
                return self._json({"error": "Cần đăng nhập Admin"}, 401)
            if caller.get("role") != "owner":
                return self._json({"error": "Chỉ tài khoản Toàn quyền được xem nhật ký"}, 403)
            kind = path.rsplit("/", 1)[-1]
            query = parse_qs(parsed.query)
            result = admin_log_page(st, kind, query)
            if kind == "studio" and query.get("format") == ["csv"]:
                return self._send(200, studio_log_csv(result["rows"]), "text/csv; charset=utf-8", {
                    "Content-Disposition": 'attachment; filename="autocvat_studio_events.csv"',
                })
            return self._json(result) if result is not None else self._json({"error": "Không tìm thấy nhật ký"}, 404)
        if path == "/api/admin/user-profile":
            st = STORE.load()
            caller = resolve_admin_caller(st, self.headers.get("Cookie") or "")
            if not caller:
                return self._json({"error": "Cần đăng nhập Admin"}, 401)
            if caller.get("role") != "owner":
                return self._json({"error": "Chỉ tài khoản Toàn quyền được xem hồ sơ Studio"}, 403)
            uid = (parse_qs(parsed.query).get("id") or [""])[0]
            user = next((u for u in st["users"] if u["id"] == uid), None)
            if not user:
                return self._json({"error": "Không tìm thấy tài khoản Studio"}, 404)
            return self._json(admin_user_profile(st, user, time.time()))
        if path == "/api/admin/state":
            compact = parse_qs(parsed.query).get("view") == ["compact"]
            now = time.time()
            with _lock:
                st = STORE.load()
            who_info = resolve_admin_caller(st, self.headers.get("Cookie") or "")
            if not who_info:
                if not admin_configured(st):
                    return self._json({"error": "setup", "setup": True}, 401)
                return self._json({"error": "Sai admin key"}, 401)
            is_owner = who_info.get("role") == "owner"
            linked = [(u, role) for u in st.get("users") or [] if (role := user_admin_role(st, u))]
            metadata_keys = [TEAM_KEY, TEAM_NOTICE_KEY, ADMIN_ONLINE_KEY, ONLINE_KEY]
            if linked:
                metadata_keys.append(USER_ONLINE_KEY)
            if is_owner:
                metadata_keys.append(CMS_KEY)
            metadata = (STORE.get_many(metadata_keys) if isinstance(STORE, RedisStore)
                        else {key: STORE.get(key) for key in metadata_keys})
            online_list = get_online(now, metadata[ONLINE_KEY])
            team = load_team(metadata[TEAM_KEY], metadata.get(CMS_KEY, _NOT_LOADED))
            t_rev = team_rev(team)
            adm_pres = updates.online("admin", metadata[ADMIN_ONLINE_KEY], now)
            keys_out = []
            for k in st["admin_keys"]:
                pr = adm_pres.get(k["id"]) if isinstance(adm_pres.get(k["id"]), dict) else None
                last = float(pr.get("last") or 0) if pr else 0.0
                since = float(pr.get("since") or 0) if pr else 0.0
                is_on = bool(last and (now - last) <= ONLINE_TTL)
                item = {
                    "id": k["id"],
                    "label": k["label"],
                    "username": _admin_username(k),
                    "role": k.get("role", "editor"),
                    "is_me": k["id"] == who_info["id"],
                    "online": is_on,
                    "online_sec": max(0, int(now - since)) if is_on and since else 0,
                    "last_seen": last if last > 0 else None,
                    "avatar": k.get("avatar") or "",
                    "show_in_studio": bool(k.get("show_in_studio")),
                    "multi_device_admin": k.get("multi_device_admin"),
                    "multi_device_login": _multi_device_allowed(st, ADMIN_COOKIE, k["id"]),
                    "tracking_enabled": k.get("tracking_enabled", True),
                    "history": list(k.get("history") or [])[::-1] if is_owner and not compact else [],
                }
                item["can_view_key"] = k["id"] == who_info["id"] or who_info["id"] == "env"
                keys_out.append(item)
            if linked:
                usr_pres = updates.online("user", metadata[USER_ONLINE_KEY], now)
                for u, role in linked:
                    presence = usr_pres.get(u["id"]) or {}
                    last = float(presence.get("last") or 0)
                    is_online = bool(last and now - last <= ONLINE_TTL)
                    keys_out.append({
                        "id": "u_" + u["id"], "user_id": u["id"], "label": u["name"], "username": u["username"],
                        "role": role, "is_me": "u_" + u["id"] == who_info["id"],
                        "online": is_online, "online_sec": max(0, int(now - float(presence.get("since") or last))) if is_online else 0,
                        "last_seen": last or None, "avatar": u.get("avatar") or "",
                        "multi_device_admin": u.get("multi_device_admin"),
                        "multi_device_login": _multi_device_allowed(st, USER_COOKIE, u["id"]),
                    })
            include_logs = is_owner and not compact
            t_logs_out = get_tribute_logs() if include_logs else []
            studio_events, studio_stats = get_studio_analytics() if include_logs else ([], {})
            cms_out = load_cms(metadata[CMS_KEY]) if is_owner else {}
            notice = metadata[TEAM_NOTICE_KEY]
            if cms_out:
                cms_out["tribute"] = tribute_with_team(cms_out["tribute"], team)
            data = public_status(st)
            data.update(scan_url=f"{self.base()}/s/{st['code']}", target_url=st["target_url"],
                        scan_total=st["scan_total"], denied_total=st["denied_total"],
                        devices=len(st["scanners"]), log=st["log"][-80:][::-1] if include_logs else [], store=STORE.name,
                        session_id=st.get("session_id", 1), session_label=st.get("session_label", "Phiên #1"),
                        landing_qr_url=f"{self.base()}/go", landing_scans=st.get("landing_scans", 0),
                        landing_log=st.get("landing_log", [])[-100:][::-1] if include_logs else [],
                        online_now=len(online_list), online_list=online_list if is_owner else [],
                        team_rev=t_rev,
                        team_notice=notice if isinstance(notice, dict) else None,
                        site_mode_cfg=st.get("site_mode", "open"),
                        site_open_at_cfg=st.get("site_open_at"),
                        site_note=st.get("site_note", ""),
                        audit=get_audit() if include_logs else [],
                        roles=all_roles(st),
                        studio_events=studio_events,
                        studio_stats=studio_stats,
                        studio_tracking=st.get("studio_tracking", True),
                        multi_device_login=st.get("multi_device_login", False),
                        cms=cms_out,
                        tribute_logs=t_logs_out,
                        tribute_user_stats=build_tribute_user_stats(st, t_logs_out) if include_logs else [],
                        you=who_info["label"], you_id=who_info["id"], you_username=_admin_username(who_info) if not who_info.get("is_user_admin") else (who_info.get("username") or ""), you_role=who_info.get("role", "editor"),
                        you_avatar=who_info.get("avatar") or "",
                        you_recent_avatars=list(who_info.get("recent_avatars") or [])[:5],
                        you_quote=who_info.get("quote") or "",
                        you_can_edit_name=who_info.get("can_edit_name", who_info["id"] != "env"),
                        keys=keys_out if is_owner else [k for k in keys_out if k["is_me"]],
                        users=[{k: u.get(k) for k in ("id", "username", "name", "role", "status", "created_at", "reviewed_by", "avatar", "deleted_at", "superseded")} | {"role": u.get("role") or "annotator", "avatar": u.get("avatar") or "", "admin_role": user_admin_role(st, u), "recovery_mode": (u.get("recovery") or {}).get("mode"), "tracking_enabled": u.get("tracking_enabled", True), "history": list(u.get("history") or [])[::-1] if not compact else []}
                               for u in (st.get("users") or [])][::-1] if is_owner else [])
            return self._json(data)
        if path.startswith("/s/"):
            return self.handle_scan(path[3:])
        if path.startswith("/static/"):
            return self.static(path[len("/static/"):])
        return self._html(render("blocked.html", ICON="?", TITLE="Không tìm thấy trang",
                                 MSG="Đường dẫn này không tồn tại.", CLS="closed"), 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/visit-meta":
            return self.handle_visit_meta()
        if path == "/api/studio-visit":
            dev = self._record_landing_visit("studio")
            hdrs = {"Set-Cookie": f"{COOKIE_NAME}={dev}; Max-Age=31536000; Path=/; SameSite=Lax"}
            return self._send(200, b'{"ok":true}', "application/json; charset=utf-8", hdrs)
        if path == "/api/tribute/log":
            body = self._read_json()
            ck = self.headers.get("Cookie") or ""
            now = time.time()
            def elapsed(value):
                try:
                    return min(86_400_000, max(0, int(value)))
                except (ValueError, TypeError, OverflowError):
                    return 0

            total_ms = elapsed(body.get("total_ms"))
            chapters = body.get("chapters") if isinstance(body.get("chapters"), dict) else {}
            completed = bool(body.get("completed"))
            is_replay = bool(body.get("replay"))
            scope = "landing" if body.get("scope") == "landing" else "studio"
            device = self._device()
            headers = None
            with _lock:
                st_t = STORE.load()
                usr = get_user_from_cookie(st_t, ck)
                adm = get_admin_from_cookie(st_t, ck)
                who = usr["name"] if usr else (adm.get("label") if adm else "Khách")
                uname = usr.get("username", "") if usr else (_admin_username(adm) if adm else "")
                role = (role_info(st_t, usr.get("role") or "annotator")["name"] if usr else ("Quản trị viên" if adm else "Khách"))
                view_no = 1
                if scope == "landing" or not (usr or adm):
                    scope = "landing"
                    if not device or not TRIBUTE_DEVICE.fullmatch(device):
                        device = secrets.token_urlsafe(9)
                        headers = {"Set-Cookie": f"{COOKIE_NAME}={device}; Max-Age=31536000; Path=/; SameSite=Lax"}
                    view_key = TRIBUTE_VISIT_KEY + device
                    previous = STORE.get(view_key)
                    view_no = int((previous.get("count") if isinstance(previous, dict) else previous) or 0) + 1
                    STORE.put(view_key, {"count": view_no, "at": now})
                    if usr or adm:
                        account = usr or adm
                        if account.get("id") == "env":
                            if not st_t.get("env_tribute_landing_seen_at"):
                                st_t["env_tribute_landing_seen_at"] = vn_time(now)
                                STORE.save(st_t)
                        elif not account.get("tribute_landing_seen_at"):
                            account["tribute_landing_seen_at"] = vn_time(now)
                            STORE.save(st_t)
                    if not (usr or adm):
                        who = "Khách · " + hashlib.sha256(device.encode()).hexdigest()[:8]
                elif usr:
                    finished_letter = completed and bool(usr.get("terms_accepted_at"))
                    if not usr.get("tribute_seen_at") and (finished_letter or not _admin_created_user(usr)):
                        usr["tribute_seen_at"] = vn_time(now)
                    usr["tribute_views"] = int(usr.get("tribute_views") or 0) + 1
                    usr["tribute_last_at"] = vn_time(now)
                    view_no = usr["tribute_views"]
                    STORE.save(st_t)
                elif adm and adm.get("id") and adm.get("id") != "env":
                    k_ref = next((x for x in (st_t.get("admin_keys") or []) if x.get("id") == adm["id"]), None)
                    if k_ref:
                        if not k_ref.get("tribute_seen_at"):
                            k_ref["tribute_seen_at"] = vn_time(now)
                        k_ref["tribute_views"] = int(k_ref.get("tribute_views") or 0) + 1
                        k_ref["tribute_last_at"] = vn_time(now)
                        view_no = k_ref["tribute_views"]
                        STORE.save(st_t)
                elif adm:
                    st_t["env_tribute_seen_at"] = vn_time(now)
                    STORE.save(st_t)
                chapter_seconds = {f"ch{i}_s": round(elapsed(chapters.get(str(i))) / 1000, 1) for i in range(1, 5)}
                ch_summary = ", ".join(f"C{i}:{chapter_seconds[f'ch{i}_s']}s" for i in range(1, 5))
                detail = f"Lần #{view_no} · {'Xem lại · ' if is_replay else ''}{'Đọc trọn vẹn' if completed else 'Đóng sớm'} · Tổng {round(total_ms/1000, 1)}s ({ch_summary})"
                append_tribute_log({
                    "t": vn_time(now),
                    "user": who,
                    "username": uname,
                    "role": role,
                    "view_no": view_no,
                    "total_sec": round(total_ms / 1000.0, 1),
                    **chapter_seconds,
                    "completed": completed,
                    "replay": is_replay,
                    "scope": scope,
                    "visit_id": authenticated_visit(st_t, ck) or visits.guest_id(st_t["admin_salt"], ck, now),
                    **({"user_id": usr["id"]} if usr else {}),
                })
                if scope == "studio" and studio_tracking_enabled(st_t, usr or adm):
                    append_studio_event(who, role, "Đọc lời tri ân", detail, "", now, username=uname, duration_ms=total_ms, status="ok" if completed else "unknown", user_id=usr["id"] if usr else "", visit_id=authenticated_visit(st_t, ck), session_id=authenticated_session(st_t, ck)[1])
            data = json.dumps({"ok": True, "view_no": view_no}).encode()
            return self._send(200, data, "application/json; charset=utf-8", headers)
        if path == "/api/me/onboarding-done":
            ck = self.headers.get("Cookie") or ""
            now = time.time()
            with _lock:
                st_o = STORE.load()
                usr = get_user_from_cookie(st_o, ck)
                adm = get_admin_from_cookie(st_o, ck)
                account = usr or adm
                if not account:
                    return self._json({"error": "Cần đăng nhập để hoàn tất thiết lập"}, 401)
                if account.get("id") == "env":
                    if not st_o.get("env_admin_quote"):
                        return self._json({"error": "Hãy lưu một câu Quote để hoàn tất thiết lập."}, 409)
                    st_o["env_onboarding_done_at"] = vn_time(now)
                elif not account.get("onboarding_done_at"):
                    if not all(_profile_setup_progress(account).values()):
                        return self._json({"error": "Hãy đổi ảnh đại diện và lưu một câu Quote để hoàn tất thiết lập."}, 409)
                    account["onboarding_done_at"] = vn_time(now)
                STORE.save(st_o)
            return self._json({"ok": True})
        if path == "/api/quests/track":
            body = self._read_json()
            action = _clean_text(body.get("action"), 64)
            detail = _clean_text(body.get("detail"), 180)
            if action not in ONE_TIME_EXP_ACTIONS:
                return self._json({"error": "Hành động nhiệm vụ không hợp lệ"}, 400)
            if action == "Hoàn thành hướng dẫn" and (body.get("scope") == "landing" or "landing" in detail.casefold()):
                return self._json({"ok": False, "newly_completed": False})
            ck = self.headers.get("Cookie") or ""
            now = time.time()
            with _lock:
                st_q = STORE.load()
                usr = get_user_from_cookie(st_q, ck)
                adm = get_admin_from_cookie(st_q, ck)
                acc = usr or adm
                if not acc:
                    return self._json({"ok": False, "authenticated": False, "newly_completed": False})
                who = usr["name"] if usr else (adm.get("label") or "Admin")
                uname = usr.get("username", "") if usr else _admin_username(adm)
                role = (role_info(st_q, usr.get("role") or "annotator")["name"] if usr else "Quản trị viên")
                before = compute_user_quests_and_level(acc, uname, who)
                already_done = any(
                    q["done"] for q in before["quests"]
                    if (action == "Hoàn thành hướng dẫn" and q["id"] == "tips") or (action == "Xem mô phỏng 3D" and q["id"] == "sim3d")
                )
                if not already_done:
                    append_studio_event(who, role, action, detail or action, "studio" if action == "Hoàn thành hướng dẫn" else "landing", now, username=uname, status="ok", user_id=usr["id"] if usr else "", visit_id=authenticated_visit(st_q, ck), session_id=authenticated_session(st_q, ck)[1])
                after = compute_user_quests_and_level(acc, uname, who)
                _save_quest_progress(st_q, acc, after)
            return self._json({
                "ok": True,
                "authenticated": True,
                "newly_completed": not already_done,
                "quest_title": "Hoàn thành hướng dẫn Screen Tips" if action == "Hoàn thành hướng dẫn" else "Khám phá Mô phỏng 3D trên Landing",
                "exp_gained": 0 if already_done else EXP_WEIGHTS.get(action, 0),
                "prev_level": before["level"],
                "level_up": after["level"] > before["level"],
                **after,
            })
        if path == "/api/studio/feedback":
            return self.handle_studio_feedback()
        if path == "/api/studio/event":
            body = self._read_json()
            ck = self.headers.get("Cookie") or ""
            now = time.time()
            with _lock:
                st_ev = STORE.load()
                usr = get_user_from_cookie(st_ev, ck)
                adm = get_admin_from_cookie(st_ev, ck)
                record, session_id = authenticated_session(st_ev, ck)
                if body.get("session_id") and body["session_id"] != session_id:
                    return self._json({"ok": True, "tracked": False})
                if not (usr or adm) or not studio_tracking_enabled(st_ev, usr or adm):
                    updated = body.get("status") == "ok" and record_untracked_milestone(
                        st_ev, usr or adm, _clean_text(body.get("action"), 44))
                    return self._json({"ok": True, "tracked": False, "quest_updated": updated})
                who = usr["name"] if usr else (adm.get("label") if adm else "Khách")
                uname = usr.get("username", "") if usr else (_admin_username(adm) if adm else "")
                role = (role_info(st_ev, usr.get("role") or "annotator")["name"] if usr else ("Quản trị viên" if adm else "Khách"))
                written = append_studio_event(who, role, body.get("action") or "Thao tác", body.get("detail") or "", body.get("route") or "", now, username=uname, duration_ms=body.get("duration_ms"), status=body.get("status") or "", diagnosis=body.get("diagnosis"), user_id=(usr or adm)["id"], visit_id=record.get("visit_id") or session_id, session_id=session_id)
            return self._json({"ok": True, "tracked": True}) if written else self._json({"error": "Chưa ghi được nhật ký Studio"}, 503)
        if path == "/api/register":
            body = self._read_json()
            if not body.get("accepted_terms"):
                return self._json({"error": "Bạn cần đọc và đồng ý với Điều khoản sử dụng trước khi đăng ký"}, 400)
            name = _clean_text(body.get("name"), 50)
            username = re.sub(r"[^a-zA-Z0-9_.-]", "", str(body.get("username") or "").strip().lower())[:32]
            pw = str(body.get("password") or "")
            if not name:
                return self._json({"error": "Vui lòng nhập họ tên"}, 400)
            if len(username) < 3:
                return self._json({"error": "Tên đăng nhập cần ít nhất 3 ký tự (chữ, số, _, ., -)"}, 400)
            if len(pw) < 6:
                return self._json({"error": "Mật khẩu cần ít nhất 6 ký tự"}, 400)
            now = time.time()
            with _lock:
                st = STORE.load()
                users = list(st.get("users") or [])
                if _active_username(st, username) or any(_admin_username(k) == username for k in st["admin_keys"]):
                    return self._json({"error": "Tên đăng nhập này đã tồn tại"}, 409)
                previous = _locked_username(st, username)
                mode = str(body.get("recovery_mode") or "")
                recovery = None
                if previous:
                    if mode not in ("restore", "reset") or body.get("previous_id") != previous["id"]:
                        return self._json({"error": "Tên đăng nhập này thuộc một tài khoản đã khóa.",
                                           "code": "USERNAME_LOCKED", "previous_id": previous["id"]}, 409)
                    recovery = {"mode": mode, "previous_id": previous["id"]}
                    if mode == "restore":
                        old_hash = previous.get("hash") or ""
                        if not old_hash or not secrets.compare_digest(hash_key(st, str(body.get("old_password") or "")), old_hash):
                            return self._json({"error": "Mật khẩu cũ không đúng. Bạn có thể chọn đặt lại.", "code": "OLD_PASSWORD_INVALID"}, 403)
                        recovery["credential_version"] = hashlib.sha256(old_hash.encode()).hexdigest()
                elif mode:
                    return self._json({"error": "Trạng thái tài khoản cũ đã thay đổi. Vui lòng đăng ký lại.", "code": "RECOVERY_CHANGED"}, 409)
                uid = secrets.token_hex(5)
                users.append({
                    "id": uid,
                    "username": username,
                    "name": name,
                    "hash": hash_key(st, pw),
                    "role": "annotator",
                    "admin_access": "none",
                    "avatar": _random_gif_avatar(),
                    "status": "pending",
                    "created_by_admin": False,
                    "new_history": True,
                    "created_at": vn_time(now),
                    "terms_accepted_at": vn_time(now),
                    "reviewed_by": "",
                    **({"recovery": recovery} if recovery else {}),
                })
                if not recovery and body.get("link_guest_visit") is True:
                    ck = self.headers.get("Cookie") or ""
                    guest = visits.guest_id(st["admin_salt"], ck, now)
                    if guest and not authenticated_visit(st, ck) and guest not in _visit_claims():
                        STORE.append_log(visits.CLAIMS_KEY, {"visit_id": guest, "reserved_for": uid, "t": vn_time(now)})
                        users[-1]["pending_guest_visit"] = guest
                st["users"] = users
                STORE.save(st)
                request_label = {"restore": "khôi phục tài khoản", "reset": "đặt lại tài khoản"}.get(mode, "đăng ký")
                append_audit(name, "user", "Đăng ký mới", f"@{username} yêu cầu {request_label}, đang chờ Admin duyệt", now)
            message = f"Đã gửi yêu cầu {request_label}. Vui lòng chờ Admin duyệt."
            return self._json({"ok": True, "status": "pending", "message": message})
        if path in ("/api/login", "/api/admin/login"):
            return self._login(admin_key=path == "/api/admin/login")
        if path == "/api/me/accept-terms":
            now = time.time()
            ck = self.headers.get("Cookie") or ""
            with _lock:
                st = STORE.load()
                usr = get_user_from_cookie(st, ck)
                if not usr:
                    return self._json({"error": "Chưa đăng nhập tài khoản người dùng"}, 401)
                if not usr.get("terms_accepted_at"):
                    usr["terms_accepted_at"] = vn_time(now)
                    _append_account_history(usr, usr["name"], "Điều khoản", "Đã đọc và đồng ý Điều khoản sử dụng lần đầu", now)
                    STORE.save(st)
                    append_audit(usr["name"], usr.get("role", "annotator"), "Đồng ý điều khoản", "Chấp nhận điều khoản khi đăng nhập lần đầu", now)
                return self._json({"ok": True, "terms_accepted_at": usr["terms_accepted_at"]})
        if path == "/api/me/settings":
            body = self._read_json()
            now = time.time()
            ck = self.headers.get("Cookie") or ""
            with _lock:
                st = STORE.load()
                usr = get_user_from_cookie(st, ck)
                adm = get_admin_from_cookie(st, ck)
                if "multi_device_login" in body:
                    if usr and "multi_device_admin" in usr:
                        return self._json({"error": "Admin đang quản lý tuỳ chọn đăng nhập của tài khoản này."}, 403)
                    if not usr or not _admin_created_user(usr) or not usr.get("onboarding_done_at"):
                        return self._json({"error": "Tuỳ chọn này dành cho tài khoản do Admin tạo đã hoàn tất thiết lập."}, 403)
                    if not isinstance(body["multi_device_login"], bool):
                        return self._json({"error": "Tuỳ chọn đăng nhập không hợp lệ."}, 400)
                if adm and adm.get("id") == "env" and not usr and set(body) == {"quote"}:
                    q = _clean_quote(body["quote"])
                    if len(q.split()) > 50:
                        return self._json({"error": "Câu quote tối đa 50 từ"}, 400)
                    new_quote = q[:350]
                    changed = new_quote != st.get("env_admin_quote", "")
                    if changed:
                        st["env_admin_quote"] = new_quote
                        STORE.save(st)
                        append_audit(adm["label"], "owner", "Cài đặt tài khoản", "Cập nhật quote", now)
                    return self._json({"ok": True, "changed": changed, "user": {"quote": new_quote}})
                if usr:
                    if ("username" in body and body["username"] != usr["username"]) or ("id" in body and body["id"] != usr["id"]):
                        return self._json({"error": "ID đăng nhập và username không thể thay đổi"}, 403)
                    if "name" in body and _admin_created_user(usr) and _clean_text(body["name"], 50) != usr["name"]:
                        return self._json({"error": "Tên hiển thị của tài khoản do Admin tạo chỉ do Admin quản lý"}, 403)
                    changes = []
                    if "avatar" in body:
                        new_avt = _clean_avatar(body.get("avatar"))
                        if new_avt != (usr.get("avatar") or ""):
                            usr["avatar"] = new_avt
                            _push_recent_avatar(usr, new_avt)
                            _append_account_history(usr, usr["name"], "Avatar", "Đã cập nhật ảnh đại diện mới", now)
                            changes.append("đổi avatar")
                    if "name" in body:
                        nm = _clean_text(body.get("name"), 50)
                        if nm and nm != (usr.get("name") or ""):
                            old_nm = usr.get("name") or ""
                            usr["name"] = nm
                            _append_account_history(usr, nm, "Tên hiển thị", f"Đổi từ \"{old_nm}\" → \"{nm}\"", now)
                            changes.append("đổi tên")
                    if "quote" in body:
                        q = _clean_quote(body.get("quote"))
                        if len(q.split()) > 50:
                            return self._json({"error": "Câu quote tối đa 50 từ"}, 400)
                        new_q = q[:350]
                        if new_q != (usr.get("quote") or ""):
                            old_q = usr.get("quote") or ""
                            usr["quote"] = new_q
                            _append_account_history(usr, usr["name"], "Câu quote", f"\"{old_q or '(trống)'}\" → \"{new_q or '(trống)'}\"", now)
                            changes.append("cập nhật quote")
                    if body.get("new_password"):
                        cur_pw = str(body.get("current_password") or "")
                        new_pw = str(body.get("new_password") or "")
                        if not cur_pw or not secrets.compare_digest(hash_key(st, cur_pw), usr.get("hash", "")):
                            return self._json({"error": "Mật khẩu hiện tại không đúng"}, 403)
                        if len(new_pw) < 6:
                            return self._json({"error": "Mật khẩu mới cần ít nhất 6 ký tự"}, 400)
                        usr["hash"] = hash_key(st, new_pw)
                        _append_account_history(usr, usr["name"], "Mật khẩu", "Người dùng tự đổi mật khẩu đăng nhập", now)
                        changes.append("đổi mật khẩu")
                    profile_changed = bool(changes)
                    revoked = []
                    ended = []
                    if "multi_device_login" in body:
                        enabled = body["multi_device_login"]
                        previous = _multi_device_allowed(st, USER_COOKIE, usr["id"])
                        if enabled != previous or "multi_device_login" not in usr:
                            usr["multi_device_login"] = enabled
                            current_token = SimpleCookie(ck)[USER_COOKIE].value
                            keep = enabled and previous
                            if not keep:
                                for token, session in list(st["user_sessions"].items()):
                                    if session["uid"] == usr["id"] and token != current_token:
                                        del st["user_sessions"][token]
                                        revoked.append(token)
                                        ended.append(_session_log_row(st, token, session, "user_sessions"))
                            changes.append("đăng nhập nhiều thiết bị" if enabled else "đăng nhập một thiết bị")
                    if changes:
                        STORE.save(st)
                    if revoked:
                        for row in ended:
                            _record_session(row | {"ended_at": min(now, row["expires_at"]), "end_reason": "policy"})
                        updates.publish(*(updates.session_topic(token) for token in revoked))
                    if changes:
                        r_lbl = role_info(st, usr.get("role") or "annotator")["name"]
                        append_audit(usr["name"], usr.get("role", "annotator"), "Cài đặt tài khoản", ", ".join(changes), now)
                        if profile_changed:
                            append_studio_event(usr["name"], r_lbl, "Cập nhật hồ sơ", ", ".join(changes), "", now, username=usr.get("username") or "", status="ok", user_id=usr["id"],
                                                visit_id=authenticated_visit(st, ck), session_id=authenticated_session(st, ck)[1])
                    return self._json({"ok": True, "changed": bool(changes), "avatar_changed": "đổi avatar" in changes, "exp_gained": EXP_WEIGHTS["Cập nhật hồ sơ"] if profile_changed else 0, "user": {"name": usr["name"], "avatar": usr.get("avatar") or "", "recent_avatars": list(usr.get("recent_avatars") or [])[:5], "quote": usr.get("quote") or "", "multi_device_login": _multi_device_allowed(st, USER_COOKIE, usr["id"])}})
                if adm and adm.get("id") != "env":
                    target = next((k for k in st["admin_keys"] if k["id"] == adm["id"]), None)
                    if not target:
                        return self._json({"error": "Không tìm thấy tài khoản quản trị"}, 404)
                    if ("username" in body and body["username"] != _admin_username(target)) or ("id" in body and body["id"] != target["id"]):
                        return self._json({"error": "ID đăng nhập và username không thể thay đổi"}, 403)
                    changes = []
                    if "avatar" in body:
                        new_avt = _clean_avatar(body.get("avatar"))
                        if new_avt != (target.get("avatar") or ""):
                            target["avatar"] = new_avt
                            _push_recent_avatar(target, new_avt)
                            _append_account_history(target, target.get("label", "Admin"), "Avatar", "Đã cập nhật ảnh đại diện mới", now)
                            changes.append("đổi avatar")
                    if "name" in body:
                        nm = _clean_text(body.get("name"), 40)
                        if nm and nm != (target.get("label") or ""):
                            old_nm = target.get("label") or ""
                            target["label"] = nm
                            _append_account_history(target, nm, "Tên hiển thị", f"Đổi từ \"{old_nm}\" → \"{nm}\"", now)
                            changes.append("đổi tên")
                    if "quote" in body:
                        q = _clean_quote(body.get("quote"))
                        if len(q.split()) > 50:
                            return self._json({"error": "Câu quote tối đa 50 từ"}, 400)
                        new_q = q[:350]
                        if new_q != (target.get("quote") or ""):
                            old_q = target.get("quote") or ""
                            target["quote"] = new_q
                            _append_account_history(target, target.get("label", "Admin"), "Câu quote", f"\"{old_q or '(trống)'}\" → \"{new_q or '(trống)'}\"", now)
                            changes.append("cập nhật quote")
                    if body.get("new_password"):
                        cur_pw = str(body.get("current_password") or "")
                        new_pw = str(body.get("new_password") or "")
                        if not cur_pw or not secrets.compare_digest(hash_key(st, cur_pw), target.get("hash", "")):
                            return self._json({"error": "Mật khẩu hiện tại không đúng"}, 403)
                        if len(new_pw) < 6:
                            return self._json({"error": "Mật khẩu mới cần ít nhất 6 ký tự"}, 400)
                        target["hash"] = hash_key(st, new_pw)
                        target["secret"] = seal_key(st, target["id"], new_pw)
                        _append_account_history(target, target.get("label", "Admin"), "Mật khẩu", "Admin tự đổi mật khẩu (Admin Key)", now)
                        changes.append("đổi mật khẩu")
                    if changes:
                        STORE.save(st)
                        append_audit(target["label"], target.get("role", "owner"), "Cài đặt tài khoản", ", ".join(changes), now)
                        append_studio_event(target["label"], "Quản trị viên", "Cập nhật hồ sơ", ", ".join(changes), "", now, username=_admin_username(target), status="ok", user_id=target["id"],
                                            visit_id=authenticated_visit(st, ck), session_id=authenticated_session(st, ck)[1])
                    return self._json({"ok": True, "changed": bool(changes), "avatar_changed": "đổi avatar" in changes, "exp_gained": EXP_WEIGHTS["Cập nhật hồ sơ"] if changes else 0, "user": {"name": target["label"], "avatar": target.get("avatar") or "", "quote": target.get("quote") or "", "recent_avatars": list(target.get("recent_avatars") or [])[:5]}})
                return self._json({"error": "Cần đăng nhập để thay đổi cài đặt"}, 401)
        if path in ("/api/logout", "/api/admin/logout"):
            return self._logout(admin_only=path == "/api/admin/logout")
        if not path.startswith("/api/admin/"):
            return self._json({"error": "not found"}, 404)
        action = path[len("/api/admin/"):]
        body = self._read_json()
        with _lock:
            st = STORE.load()
            if action == "setup":
                if admin_configured(st):
                    return self._json({"error": "Admin key đã được thiết lập"}, 409)
                key = str(body.get("key") or "")
                if len(key) < 6:
                    return self._json({"error": "Admin key cần ít nhất 6 ký tự"}, 400)
                kid0 = secrets.token_hex(4)
                st["admin_keys"] = [{"id": kid0, "label": "Bá Duy", "hash": hash_key(st, key), "role": "owner", "secret": seal_key(st, kid0, key)}]
                STORE.save(st)
                append_audit("Bá Duy", "owner", "setup", "Thiết lập admin key đầu tiên (Toàn quyền)")
                return self._json({"ok": True})
            caller = resolve_admin_caller(st, self.headers.get("Cookie") or "")
            if not caller:
                return self._json({"error": "Sai admin key"}, 401)
            if action == "key-secret":
                kid = str(body.get("id") or "")
                if caller["id"] != kid and caller["id"] != "env":
                    return self._json({"error": "Bạn chỉ được xem Admin key của chính mình."}, 403)
                target = next((key for key in st["admin_keys"] if key["id"] == kid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy Admin key đã lưu."}, 404)
                secret = _stored_admin_key(st, target)
                if not secret:
                    return self._json({"error": "Chủ tài khoản cần đăng nhập một lần bằng Admin key hiện tại để có thể xem key tại đây."}, 404)
                return self._send(200, json.dumps({"key": secret}).encode("utf-8"),
                                  "application/json; charset=utf-8", {"Cache-Control": "no-store"})
            is_owner = caller.get("role") == "owner"
            owner_only = ("state", "tracking", "multi-device-login", "account-multi-device", "schedule", "site", "reset", "rotate", "key-add", "key-role", "key-studio-toggle", "role-add", "role-delete", "user-add", "user-update", "user-approve", "user-reject", "user-delete", "user-purge", "cms-save")
            if action in owner_only and not is_owner:
                return self._json({"error": "Bạn chỉ có quyền chỉnh sửa mục Thành viên"}, 403)

            now = time.time()
            if action == "account-multi-device":
                account_id = str(body.get("id") or "")
                mode = body.get("mode")
                if mode not in ("default", "allow", "single"):
                    return self._json({"error": "Chế độ đăng nhập không hợp lệ."}, 400)
                linked = account_id.startswith("u_")
                cookie = USER_COOKIE if linked else ADMIN_COOKIE
                uid = account_id[2:] if linked else account_id
                field = "users" if linked else "admin_keys"
                target = next((row for row in st[field] if row["id"] == uid), None)
                if not target or (linked and not user_admin_role(st, target)):
                    return self._json({"error": "Không tìm thấy tài khoản được cấp quyền Admin."}, 404)
                flags = {"default": None, "allow": True, "single": False}
                override = flags[mode]
                revoked = []
                ended = []
                if target.get("multi_device_admin") != override:
                    if override is None:
                        target.pop("multi_device_admin", None)
                    else:
                        target["multi_device_admin"] = override
                    if not _multi_device_allowed(st, cookie, uid):
                        sessions = st[SESSION_FIELDS[cookie]]
                        current = SimpleCookie(self.headers.get("Cookie") or "").get(cookie)
                        active, _ = _active_session(sessions, uid, now)
                        preferred = current.value if caller["id"] == account_id and current else active
                        for token, session in list(sessions.items()):
                            if session["uid"] == uid and token != preferred:
                                del sessions[token]
                                revoked.append(token)
                                ended.append(_session_log_row(st, token, session, SESSION_FIELDS[cookie]))
                    STORE.save(st)
                    for row in ended:
                        _record_session(row | {"ended_at": min(now, row["expires_at"]), "end_reason": "policy"})
                    labels = {"default": "Theo mặc định", "allow": "Nhiều thiết bị", "single": "Một thiết bị"}
                    append_audit(caller["label"], caller["role"], "Đăng nhập nhiều thiết bị", f"{target.get('name') or target.get('label')} · {labels[mode]}", now)
                    updates.publish("state", *(updates.session_topic(token) for token in revoked))
                return self._json({"ok": True, "multi_device_admin": override,
                                   "multi_device_login": _multi_device_allowed(st, cookie, uid)})
            if action == "key-add" and ("user_ids" in body or "user_id" in body):
                user_ids = body.get("user_ids", [body.get("user_id")])
                role = body.get("role")
                if not isinstance(user_ids, list) or not user_ids or any(not isinstance(uid, str) or not uid for uid in user_ids):
                    return self._json({"error": "Hãy chọn ít nhất một tài khoản Studio đã duyệt."}, 400)
                if role not in ("owner", "editor"):
                    return self._json({"error": "Quyền không hợp lệ."}, 400)
                by_id = {user["id"]: user for user in st.get("users") or []}
                targets = [by_id.get(uid) for uid in dict.fromkeys(user_ids)]
                if any(not user or user.get("status") != "approved" for user in targets):
                    return self._json({"error": "Có tài khoản đã thay đổi trạng thái. Hãy chọn lại từ danh sách đã duyệt."}, 409)
                if any(user_admin_role(st, user) for user in targets):
                    return self._json({"error": "Có tài khoản đã được cấp quyền Admin. Hãy chọn lại."}, 409)
                detail = "Toàn quyền" if role == "owner" else "Chỉ sửa Thành viên"
                for user in targets:
                    user["admin_access"] = role
                    _append_account_history(user, caller["label"], "Quyền vào Admin", detail, now)
                STORE.save(st)
                names = ", ".join("@" + user["username"] for user in targets)
                append_audit(caller["label"], caller["role"], "Phân quyền", f"{len(targets)} tài khoản · {detail}: {names}", now)
                return self._json({"ok": True, "granted_count": len(targets), "logged_out": False})
            if action in ("key-role", "key-delete") and str(body.get("id") or "").startswith("u_"):
                linked_id = body["id"][2:]
                if not is_owner:
                    return self._json({"error": "Chỉ Admin toàn quyền được thay đổi quyền tài khoản Studio."}, 403)
                target = next((u for u in st.get("users") or [] if u["id"] == linked_id and u.get("status") == "approved"), None)
                if not target:
                    return self._json({"error": "Hãy chọn tài khoản Studio đã duyệt."}, 404)
                old_role = user_admin_role(st, target)
                if not old_role:
                    return self._json({"error": "Tài khoản này chưa có quyền Admin."}, 404)
                new_role = "none" if action == "key-delete" else body.get("role")
                if new_role not in ("owner", "editor") and action != "key-delete":
                    return self._json({"error": "Quyền không hợp lệ."}, 400)
                if action == "key-delete":
                    confirm_key = str(body.get("confirm_key") or "")
                    ok_match = (secrets.compare_digest(confirm_key, os.environ.get("ADMIN_KEY", "")) if caller["id"] == "env"
                                else bool(caller.get("hash")) and secrets.compare_digest(hash_key(st, confirm_key), caller["hash"]))
                    if not confirm_key or not ok_match:
                        return self._json({"error": "Mật khẩu xác nhận không đúng"}, 403)
                if new_role != old_role:
                    if old_role == "owner" and new_role != "owner" and not _has_other_admin_owner(st, target):
                        return self._json({"error": "Phải giữ lại ít nhất một Admin toàn quyền."}, 409)
                    target["admin_access"] = new_role
                    detail = {"owner": "Toàn quyền", "editor": "Chỉ sửa Thành viên", "none": "Thu hồi quyền Admin"}[new_role]
                    _append_account_history(target, caller["label"], "Quyền vào Admin", detail, now)
                    STORE.save(st)
                    append_audit(caller["label"], caller["role"], "Phân quyền", f"@{target['username']}: {detail}", now)
                return self._json({"ok": True, "logged_out": new_role == "none" and caller["id"] == "u_" + target["id"]})
            if action == "cms-save":
                cms = load_cms()
                kind = str(body.get("kind") or "")
                if kind == "announcement_add":
                    title = _clean_text(body.get("title"), 120)
                    msg_b = _clean_text(body.get("body"), 600)
                    lvl = body.get("level") if body.get("level") in ("info", "important", "update") else "info"
                    if not title or not msg_b:
                        return self._json({"error": "Vui lòng nhập đầy đủ tiêu đề và nội dung thông báo"}, 400)
                    anns = list(cms.get("announcements") or [])
                    anns.insert(0, {"id": "ann_" + secrets.token_hex(4), "title": title, "body": msg_b, "level": lvl, "active": True, "created_at": vn_time(now)})
                    cms["announcements"] = anns[:50]
                    save_cms(cms)
                    append_audit(caller["label"], caller.get("role", "owner"), "Thêm thông báo", title, now)
                    return self._json({"ok": True, "cms": cms})
                if kind == "announcement_toggle":
                    aid = str(body.get("id") or "")
                    for a in (cms.get("announcements") or []):
                        if a.get("id") == aid:
                            a["active"] = not bool(a.get("active", True))
                    save_cms(cms)
                    return self._json({"ok": True, "cms": cms})
                if kind == "announcement_delete":
                    aid = str(body.get("id") or "")
                    cms["announcements"] = [a for a in (cms.get("announcements") or []) if a.get("id") != aid]
                    save_cms(cms)
                    append_audit(caller["label"], caller.get("role", "owner"), "Xoá thông báo", aid, now)
                    return self._json({"ok": True, "cms": cms})
                if kind == "tribute":
                    src_t = body.get("tribute") if isinstance(body.get("tribute"), dict) else body
                    tr = dict(cms.get("tribute") or _default_cms()["tribute"])
                    tr["enabled"] = bool(src_t.get("enabled", True))
                    tr["require_setup"] = bool(src_t.get("require_setup", True))
                    for fld, mx in (("leader_name", 80), ("leader_title", 140), ("leader_msg", 1200), ("mentor_name", 80), ("mentor_title", 140), ("mentor_msg", 1200), ("invite_title", 140), ("invite_msg", 600)):
                        if fld in src_t:
                            tr[fld] = str(src_t.get(fld) or "").strip()[:mx]
                    cms["tribute"] = tr
                    save_cms(cms)
                    append_audit(caller["label"], caller.get("role", "owner"), "Cập nhật nội dung Tri ân", f"Bật={tr['enabled']}, Setup={tr['require_setup']}", now)
                    return self._json({"ok": True, "cms": dict(cms, tribute=tribute_with_team(tr, load_team()))})
                if kind == "tips":
                    if isinstance(body.get("tips_overrides"), dict):
                        clean_t = {}
                        for k, v in body["tips_overrides"].items():
                            if not isinstance(v, dict):
                                continue
                            # Ho tro ca nested {studio: {"0": {...}}} lan phang {"studio_0": {...}}
                            if k in ("studio", "landing"):
                                for idx_k, step_v in v.items():
                                    if isinstance(step_v, dict):
                                        clean_t[f"{k}_{idx_k}"[:80]] = {
                                            "enabled": bool(step_v.get("enabled", True)),
                                            "title": _clean_text(step_v.get("title"), 120),
                                            "body": _clean_text(step_v.get("body"), 420),
                                            "tip": _clean_text(step_v.get("tip"), 240),
                                        }
                            else:
                                clean_t[str(k)[:80]] = {
                                    "enabled": bool(v.get("enabled", True)),
                                    "title": _clean_text(v.get("title"), 120),
                                    "body": _clean_text(v.get("body"), 420),
                                    "tip": _clean_text(v.get("tip"), 240),
                                }
                        cms["tips_overrides"] = clean_t
                        save_cms(cms)
                        append_audit(caller["label"], caller.get("role", "owner"), "Cập nhật Screen Tips", f"{len(clean_t)} mục tuỳ chỉnh", now)
                    return self._json({"ok": True, "cms": cms})
                if kind in ("reset_tribute", "reset_tips", "reset_all"):
                    target = str(body.get("target") or "all").strip()
                    also_setup = bool(body.get("also_setup", False))
                    do_tr = kind in ("reset_tribute", "reset_all")
                    do_tp = kind in ("reset_tips", "reset_all")
                    ep = int(now)
                    affected = 0
                    target_lbl = "Tất cả tài khoản"
                    if target == "all":
                        for u in (st.get("users") or []):
                            if do_tr:
                                u["tribute_seen_at"] = ""
                                u["tribute_landing_seen_at"] = ""
                                u["tribute_reset_at"] = now
                                if also_setup:
                                    u["onboarding_done_at"] = ""
                            if do_tp:
                                u["tips_reset_epoch"] = ep
                            affected += 1
                        for k_i in (st.get("admin_keys") or []):
                            if do_tr:
                                k_i["tribute_seen_at"] = ""
                                k_i["tribute_landing_seen_at"] = ""
                                k_i["tribute_reset_at"] = now
                                if also_setup:
                                    k_i["onboarding_done_at"] = ""
                            if do_tp:
                                k_i["tips_reset_epoch"] = ep
                            affected += 1
                        if do_tp:
                            cms["tips_reset_epoch"] = ep
                            save_cms(cms)
                        STORE.save(st)
                    elif target.startswith("user:"):
                        uid_t = target[5:]
                        u_ref = next((x for x in (st.get("users") or []) if x.get("id") == uid_t), None)
                        if not u_ref:
                            return self._json({"error": "Không tìm thấy tài khoản người dùng"}, 404)
                        target_lbl = u_ref.get("name") or u_ref.get("username") or uid_t
                        if do_tr:
                            u_ref["tribute_seen_at"] = ""
                            u_ref["tribute_landing_seen_at"] = ""
                            u_ref["tribute_reset_at"] = now
                            if also_setup:
                                u_ref["onboarding_done_at"] = ""
                        if do_tp:
                            u_ref["tips_reset_epoch"] = ep
                        affected = 1
                        STORE.save(st)
                    elif target.startswith("admin:"):
                        aid_t = target[6:]
                        k_ref = next((x for x in (st.get("admin_keys") or []) if x.get("id") == aid_t), None)
                        if not k_ref:
                            return self._json({"error": "Không tìm thấy tài khoản Admin"}, 404)
                        target_lbl = k_ref.get("label") or aid_t
                        if do_tr:
                            k_ref["tribute_seen_at"] = ""
                            k_ref["tribute_landing_seen_at"] = ""
                            k_ref["tribute_reset_at"] = now
                            if also_setup:
                                k_ref["onboarding_done_at"] = ""
                        if do_tp:
                            k_ref["tips_reset_epoch"] = ep
                        affected = 1
                        STORE.save(st)
                    else:
                        return self._json({"error": "Đối tượng reset không hợp lệ"}, 400)
                    act_lbl = "Reset Tri ân & Tips" if kind == "reset_all" else ("Reset Tri ân" if kind == "reset_tribute" else "Reset Screen Tips")
                    append_audit(caller["label"], caller.get("role", "owner"), act_lbl, f"{target_lbl} ({affected} tài khoản)", now)
                    return self._json({"ok": True, "affected": affected, "tips_reset_epoch": ep, "cms": cms})
                return self._json({"error": "Loại cập nhật CMS không hợp lệ"}, 400)
            if action == "multi-device-login":
                enabled = body.get("enabled")
                if not isinstance(enabled, bool):
                    return self._json({"error": "Chế độ đăng nhập không hợp lệ."}, 400)
                if enabled != st.get("multi_device_login", False):
                    cookies = SimpleCookie(self.headers.get("Cookie") or "")
                    caller_cookie = USER_COOKIE if caller.get("is_user_admin") else ADMIN_COOKIE
                    preferred = cookies[caller_cookie].value
                    revoked = []
                    ended = []
                    overrides = {
                        "user_sessions": {u["id"] for u in st["users"] if "multi_device_login" in u or "multi_device_admin" in u},
                        "admin_sessions": {k["id"] for k in st["admin_keys"] if "multi_device_admin" in k},
                    }
                    for field in SESSION_FIELDS.values() if not enabled else ():
                        sessions = st[field]
                        excluded = {key: value for key, value in sessions.items()
                                    if value["uid"] in overrides[field]}
                        retained = _retain_one_session({key: value for key, value in sessions.items()
                                                        if key not in excluded}, preferred, now) | excluded
                        for key in sessions.keys() - retained.keys():
                            revoked.append(key)
                            ended.append(_session_log_row(st, key, sessions[key], field))
                        st[field] = retained
                    st["multi_device_login"] = enabled
                    STORE.save(st)
                    for row in ended:
                        _record_session(row | {"ended_at": min(now, row["expires_at"]), "end_reason": "policy"})
                    append_audit(caller["label"], caller["role"], "Đăng nhập nhiều thiết bị",
                                 "Bật đăng nhập nhiều thiết bị" if enabled else "Giữ một phiên cho mỗi tài khoản", now)
                    updates.publish("state", *(updates.session_topic(token) for token in revoked))
                return self._json({"ok": True, "multi_device_login": enabled})
            if action == "tracking":
                tracking = body.get("enabled")
                if not isinstance(tracking, bool):
                    return self._json({"error": "Trạng thái tracking không hợp lệ"}, 400)
                if "id" in body:
                    account = next((u for field in ("users", "admin_keys") for u in st[field] if u["id"] == body["id"]), None)
                    if account is None:
                        return self._json({"error": "Không tìm thấy tài khoản"}, 404)
                    account["tracking_enabled"] = tracking
                    label = account.get("name") or account.get("label")
                else:
                    st["studio_tracking"] = tracking
                    label = "Toàn bộ Studio"
                STORE.save(st)
                append_audit(caller["label"], caller["role"], "Tracking Studio", f"{label} · {'Bật' if tracking else 'Tắt'}", now)
                updates.publish("state")
                return self._json({"ok": True, "tracking_enabled": tracking})
            if action == "state":
                changes = []
                if "enabled" in body:
                    st["enabled"] = bool(body["enabled"])
                    changes.append("Mở QR" if st["enabled"] else "Đóng QR")
                if "limit" in body:
                    try:
                        st["limit"] = max(0, min(int(body["limit"]), 1_000_000))
                        changes.append(f"Giới hạn={st['limit']}")
                    except (TypeError, ValueError):
                        return self._json({"error": "Giới hạn phải là số nguyên ≥ 0"}, 400)
                if body.get("count_mode") in ("device", "scan"):
                    st["count_mode"] = body["count_mode"]
                    changes.append(f"Đếm={st['count_mode']}")
                if "auto_rotate" in body:
                    st["auto_rotate"] = bool(body["auto_rotate"])
                    changes.append("Tự đổi mã=" + ("Bật" if st["auto_rotate"] else "Tắt"))
                if changes:
                    append_audit(caller["label"], caller["role"], "Cài đặt QR", ", ".join(changes), now)
            elif action == "schedule":
                try:
                    if body.get("clear"):
                        st["open_at"] = st["close_at"] = None
                        append_audit(caller["label"], caller["role"], "Hẹn giờ QR", "Xoá lịch hẹn giờ", now)
                    elif "extend_min" in body:
                        extra = float(body["extend_min"]) * 60
                        base = st["close_at"] if st["close_at"] and st["close_at"] > now else now
                        st["close_at"] = base + extra
                        append_audit(caller["label"], caller["role"], "Hẹn giờ QR", f"Gia hạn +{body['extend_min']} phút", now)
                    else:
                        delay_min = max(0.0, float(body.get("delay_min") or 0))
                        dur_min = max(0.0, float(body.get("duration_min") or 0))
                        delay = delay_min * 60
                        dur = dur_min * 60
                        st["open_at"] = now + delay if delay else None
                        st["close_at"] = (now + delay + dur) if dur else None
                        st["enabled"] = True
                        # Tạo phiên mới và tự đặt lại bộ đếm nhưng giữ nguyên lịch sử
                        sid = int(st.get("session_id") or 1) + 1
                        dur_txt = f"{dur_min:g}p" if dur_min else "mở vô hạn"
                        delay_txt = f"chờ {delay_min:g}p · " if delay_min else ""
                        label = f"Phiên #{sid} · {vn_time(now)[11:16]} ({delay_txt}{dur_txt})"
                        st["session_id"] = sid
                        st["session_label"] = label
                        st.update(scanners={}, scan_total=0, denied_total=0)
                        _append_recent_log(st, "log", QR_LOG_ARCHIVE, {
                            "t": vn_time(now),
                            "result": "session",
                            "device": "ADMIN",
                            "session": label,
                            "ua": f"Bắt đầu {label} · tự đặt lại bộ đếm",
                        })
                        append_audit(caller["label"], caller["role"], "Hẹn giờ QR", f"Bắt đầu {label}", now)
                except (TypeError, ValueError):
                    return self._json({"error": "Số phút không hợp lệ"}, 400)
            elif action == "site":
                mode = body.get("site_mode")
                s_changes = []
                if mode in ("open", "maintenance", "private"):
                    st["site_mode"] = mode
                    if mode == "open":
                        st["site_open_at"] = None
                    s_changes.append(f"Chế độ={mode}")
                if "site_note" in body:
                    st["site_note"] = _clean_text(body.get("site_note"), 220)
                    s_changes.append("Cập nhật ghi chú")
                if body.get("clear_timer"):
                    st["site_open_at"] = None
                    s_changes.append("Xoá đếm ngược")
                elif "delay_min" in body:
                    try:
                        dm = max(0.0, float(body["delay_min"]))
                        st["site_open_at"] = (now + dm * 60) if dm > 0 else None
                        if dm > 0 and st.get("site_mode") == "open":
                            st["site_mode"] = "private"
                        s_changes.append(f"Mở sau {dm:g}p")
                    except (TypeError, ValueError):
                        return self._json({"error": "Số phút không hợp lệ"}, 400)
                elif "open_at" in body:
                    try:
                        val = body["open_at"]
                        st["site_open_at"] = float(val) if val else None
                        if st["site_open_at"] and st.get("site_mode") == "open":
                            st["site_mode"] = "private"
                        s_changes.append(f"Hẹn mở {vn_time(st['site_open_at'])}" if st["site_open_at"] else "Bỏ lịch mở")
                    except (TypeError, ValueError):
                        return self._json({"error": "Thời gian mở không hợp lệ"}, 400)
                if s_changes:
                    append_audit(caller["label"], caller["role"], "Khoá Landing", ", ".join(s_changes), now)
            elif action == "reset":
                sid = int(st.get("session_id") or 1) + 1
                label = f"Phiên #{sid} · {vn_time(now)[11:16]} (reset)"
                st["session_id"] = sid
                st["session_label"] = label
                st.update(scanners={}, scan_total=0, denied_total=0)
                _append_recent_log(st, "log", QR_LOG_ARCHIVE, {
                    "t": vn_time(now),
                    "result": "reset",
                    "device": "ADMIN",
                    "session": label,
                    "ua": "Đặt lại bộ đếm (giữ nguyên lịch sử quét)",
                })
                append_audit(caller["label"], caller["role"], "Reset bộ đếm", f"Tạo {label}", now)
            elif action == "rotate":
                st["code"] = secrets.token_urlsafe(6)
                st["prev_codes"] = []
                append_audit(caller["label"], caller["role"], "Đổi mã QR", "Tạo mã QR mới (vô hiệu mã cũ)", now)
            elif action == "key-add":
                label = str(body.get("label") or "").strip()[:40]
                uname = re.sub(r"[^a-zA-Z0-9_.-]", "", str(body.get("username") or "").strip().lower())[:32]
                key = str(body.get("key") or "")
                role = "owner" if body.get("role") == "owner" else "editor"
                if not label:
                    return self._json({"error": "Cần đặt tên cho key"}, 400)
                if uname and len(uname) < 3:
                    return self._json({"error": "ID đăng nhập cần ít nhất 3 ký tự"}, 400)
                if len(key) < 6:
                    return self._json({"error": "Admin key cần ít nhất 6 ký tự"}, 400)
                h = hash_key(st, key)
                if any(k["hash"] == h for k in st["admin_keys"]):
                    return self._json({"error": "Key này đã tồn tại"}, 409)
                kid_new = secrets.token_hex(4)
                final_uname = uname or f"admin_{kid_new}"
                if _username_taken(st, final_uname):
                    return self._json({"error": "ID đăng nhập này đã tồn tại"}, 409)
                st["admin_keys"].append({"id": kid_new, "label": label, "username": final_uname, "hash": h, "role": role, "secret": seal_key(st, kid_new, key), "avatar": _clean_avatar(body.get("avatar")) or _random_gif_avatar()})
                append_audit(caller["label"], caller["role"], "Thêm key", f"{label} (@{final_uname} · {'Toàn quyền' if role == 'owner' else 'Chỉ sửa Thành viên'})", now)
            elif action == "key-role":
                kid = body.get("id")
                role = body.get("role")
                if role not in ("owner", "editor"):
                    return self._json({"error": "Quyền không hợp lệ"}, 400)
                target = next((k for k in st["admin_keys"] if k["id"] == kid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy admin key này"}, 404)
                if target.get("role") == "owner" and role != "owner":
                    owners = [k for k in st["admin_keys"] if k.get("role") == "owner"]
                    if len(owners) <= 1:
                        return self._json({"error": "Phải giữ lại ít nhất 1 key Toàn quyền"}, 400)
                target["role"] = role
                _append_account_history(target, caller["label"], "Phân quyền", f"Đổi quyền Admin sang {'Toàn quyền' if role == 'owner' else 'Chỉ sửa Thành viên'}", now)
                append_audit(caller["label"], caller["role"], "Phân quyền", f"{target['label']} → {'Toàn quyền' if role == 'owner' else 'Chỉ sửa Thành viên'}", now)
            elif action == "key-studio-toggle":
                kid = body.get("id")
                show = bool(body.get("show_in_studio"))
                target = next((k for k in st["admin_keys"] if k["id"] == kid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy admin key này"}, 404)
                target["show_in_studio"] = show
                _append_account_history(target, caller["label"], "Hiển thị Studio", "Bật hiển thị trên thanh Thành viên Studio" if show else "Ẩn khỏi thanh Thành viên Studio", now)
                append_audit(caller["label"], caller["role"], "Phân quyền", f"{target['label']}: {'Hiện' if show else 'Ẩn'} trên Studio", now)
            elif action == "role-add":
                rname = _clean_text(body.get("name"), 32)
                is_adm = bool(body.get("is_admin"))
                if not rname:
                    return self._json({"error": "Vui lòng nhập tên vai trò"}, 400)
                rid = re.sub(r"[^a-z0-9_]+", "_", rname.lower()).strip("_")[:24] or ("role_" + secrets.token_hex(3))
                if any(r["id"] == rid or r["name"].lower() == rname.lower() for r in all_roles(st)):
                    return self._json({"error": "Vai trò này đã tồn tại"}, 409)
                crs = list(st.get("custom_roles") or [])
                created_role = {"id": rid, "name": rname, "is_admin": is_adm}
                crs.append(created_role)
                st["custom_roles"] = crs
                append_audit(caller["label"], caller["role"], "Thêm vai trò", f"{rname} ({'Có quyền Admin' if is_adm else 'Chỉ Studio'})", now)
            elif action == "role-delete":
                rid = str(body.get("id") or "")
                if any(r["id"] == rid for r in BUILTIN_ROLES):
                    return self._json({"error": "Không thể xoá vai trò mặc định"}, 400)
                crs = [r for r in (st.get("custom_roles") or []) if r.get("id") != rid]
                st["custom_roles"] = crs
                for u in (st.get("users") or []):
                    if u.get("role") == rid:
                        u["role"] = "annotator"
                append_audit(caller["label"], caller["role"], "Xoá vai trò", f"Đã xoá vai trò: {rid}", now)
            elif action == "user-add":
                name = _clean_text(body.get("name"), 50)
                username = re.sub(r"[^a-zA-Z0-9_.-]", "", str(body.get("username") or "").strip().lower())[:32]
                pw = str(body.get("password") or "")
                valid_rids = {r["id"] for r in all_roles(st)}
                role = body.get("role") if body.get("role") in valid_rids else "annotator"
                if not name:
                    return self._json({"error": "Vui lòng nhập họ tên"}, 400)
                if len(username) < 3:
                    return self._json({"error": "Username cần ít nhất 3 ký tự (chữ, số, _, ., -)"}, 400)
                if len(pw) < 6:
                    return self._json({"error": "Mật khẩu cần ít nhất 6 ký tự"}, 400)
                users = list(st.get("users") or [])
                if _username_taken(st, username):
                    return self._json({"error": "Username này đã tồn tại"}, 409)
                users.append({
                    "id": secrets.token_hex(5),
                    "username": username,
                    "name": name,
                    "hash": hash_key(st, pw),
                    "role": role,
                    "admin_access": "none",
                    "avatar": _clean_avatar(body.get("avatar")) or _random_gif_avatar(),
                    "status": "approved",
                    "created_by_admin": True,
                    "new_history": True,
                    "created_at": vn_time(now),
                    "reviewed_by": caller["label"],
                    "terms_accepted_at": "",
                })
                st["users"] = users
                append_audit(caller["label"], caller["role"], "Tạo tài khoản", f"@{username} ({name} · {role})", now)
            elif action == "user-update":
                uid = str(body.get("id") or "")
                target = next((u for u in (st.get("users") or []) if u.get("id") == uid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy tài khoản người dùng"}, 404)
                if "username" in body and body["username"] != target["username"]:
                    return self._json({"error": "Username không thể thay đổi"}, 403)
                if "admin_access" in body:
                    return self._json({"error": "Hãy chỉnh quyền này trong Admin key & Phân quyền."}, 400)
                changes = []
                if "name" in body:
                    nm = _clean_text(body.get("name"), 50)
                    if not nm:
                        return self._json({"error": "Họ tên không được để trống"}, 400)
                    if nm != target.get("name"):
                        if caller["id"] == "u_" + uid and _admin_created_user(target):
                            return self._json({"error": "Không thể tự đổi tên hiển thị của tài khoản do Admin tạo"}, 403)
                        old_nm = target.get("name") or ""
                        target["name"] = nm
                        _append_account_history(target, caller["label"], "Tên hiển thị", f"Admin đổi từ \"{old_nm}\" → \"{nm}\"", now)
                        changes.append(f"tên={nm}")
                if "role" in body:
                    rl = body.get("role")
                    if rl not in {r["id"] for r in all_roles(st)}:
                        return self._json({"error": "Phân quyền không hợp lệ"}, 400)
                    if rl != target.get("role"):
                        old_rl = role_info(st, target.get("role") or "annotator")["name"]
                        new_rl = role_info(st, rl)["name"]
                        if target.get("admin_access", "inherit") == "inherit":
                            target["admin_access"] = user_admin_role(st, target) or "none"
                        target["role"] = rl
                        _append_account_history(target, caller["label"], "Phân quyền", f"Đổi vai trò từ \"{old_rl}\" → \"{new_rl}\"", now)
                        changes.append(f"quyền={rl}")
                if "avatar" in body:
                    av = _clean_avatar(body.get("avatar"))
                    if av != target.get("avatar", ""):
                        target["avatar"] = av
                        _push_recent_avatar(target, av)
                        _append_account_history(target, caller["label"], "Avatar", "Admin thay đổi ảnh đại diện", now)
                        changes.append("đổi avatar")
                if body.get("password"):
                    pw = str(body.get("password") or "")
                    if len(pw) < 6:
                        return self._json({"error": "Mật khẩu mới cần ít nhất 6 ký tự"}, 400)
                    target["hash"] = hash_key(st, pw)
                    _append_account_history(target, caller["label"], "Mật khẩu", "Admin đặt lại mật khẩu mới", now)
                    changes.append("đổi mật khẩu")
                if changes:
                    STORE.save(st)
                    append_audit(caller["label"], caller["role"], "Sửa tài khoản", f"@{target['username']}: {', '.join(changes)}", now)
                return self._json({"ok": True, "user": {key: target.get(key) for key in ("id", "name", "role", "avatar")}
                                   | {"admin_role": user_admin_role(st, target)}})
            elif action == "user-approve":
                uid = str(body.get("id") or "")
                target = next((u for u in (st.get("users") or []) if u.get("id") == uid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy tài khoản người dùng"}, 404)
                if target.get("superseded") or (target.get("recovery") and target.get("status") != "pending"):
                    return self._json({"error": "Hồ sơ này đã đóng. Hãy duyệt yêu cầu đăng ký mới nếu có."}, 409)
                current = _active_username(st, target["username"])
                if current and current["id"] != uid:
                    return self._json({"error": "Hãy duyệt yêu cầu đang chờ của username này."}, 409)
                recovery = target.get("recovery")
                detail = "Admin duyệt tài khoản"
                if recovery:
                    mode = recovery["mode"]
                    if body.get("recovery_mode") != mode:
                        return self._json({"error": "Xác nhận lựa chọn khôi phục hoặc đặt lại của người đăng ký."}, 409)
                    previous = _locked_username(st, target["username"])
                    if not previous or previous["id"] != recovery["previous_id"]:
                        return self._json({"error": "Tài khoản cũ đã thay đổi. Hãy kiểm tra lại yêu cầu."}, 409)
                    if mode == "restore":
                        verifier = hashlib.sha256((previous.get("hash") or "").encode()).hexdigest()
                        if verifier != recovery.get("credential_version"):
                            return self._json({"error": "Mật khẩu cũ đã đổi. Hãy từ chối yêu cầu để người dùng gửi lại."}, 409)
                        _suspend_studio_user(st, previous)
                        previous.update(hash=target["hash"], terms_accepted_at=target["terms_accepted_at"], admin_access="none")
                        previous.pop("deleted_at", None)
                        st["users"] = [u for u in st["users"] if u["id"] != uid]
                        target = previous
                        detail = "Admin khôi phục tài khoản sau khi xác minh mật khẩu cũ"
                    else:
                        previous["superseded"] = True
                        _suspend_studio_user(st, previous)
                        _append_account_history(previous, caller["label"], "Trạng thái", "Giữ hồ sơ cũ sau khi duyệt yêu cầu đặt lại", now)
                        target.update(new_history=True, role="annotator", admin_access="none")
                        target.pop("recovery", None)
                        detail = "Admin duyệt đặt lại và tạo hồ sơ mới"
                target["status"] = "approved"
                target["reviewed_by"] = caller["label"]
                target.pop("deleted_at", None)
                _append_account_history(target, caller["label"], "Trạng thái", detail, now)
                append_audit(caller["label"], caller["role"], "Duyệt tài khoản", f"@{target['username']}: {detail}", now)
            elif action == "user-purge":
                uid = str(body.get("id") or "")
                users = st.get("users") or []
                target = next((u for u in users if u.get("id") == uid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy tài khoản người dùng"}, 404)
                if target.get("status") != "rejected":
                    return self._json({"error": "Chuyển tài khoản vào Từ chối / Khoá trước khi xoá vĩnh viễn."}, 409)
                if any(u.get("status") == "pending" and (u.get("recovery") or {}).get("previous_id") == uid for u in users):
                    return self._json({"error": "Tài khoản đang có yêu cầu khôi phục hoặc đặt lại chờ duyệt. Hãy xử lý yêu cầu đó trước."}, 409)
                _suspend_studio_user(st, target)
                st["users"] = [u for u in users if u["id"] != uid]
                STORE.save(st)
                try:
                    presence = STORE.get(USER_ONLINE_KEY)
                    if isinstance(presence, dict) and uid in presence:
                        presence.pop(uid)
                        STORE.put(USER_ONLINE_KEY, presence)
                except Exception:
                    logger.exception("Could not remove presence for deleted user %s", uid)
                append_audit(caller["label"], caller["role"], "Xoá vĩnh viễn tài khoản", f"@{target['username']} ({uid})", now)
                return self._json({"ok": True})
            elif action in ("user-reject", "user-delete"):
                uid = str(body.get("id") or "")
                target = next((u for u in (st.get("users") or []) if u.get("id") == uid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy tài khoản người dùng"}, 404)
                if user_admin_role(st, target) == "owner" and not _has_other_admin_owner(st, target):
                    return self._json({"error": "Phải giữ lại ít nhất một Admin toàn quyền."}, 409)
                _suspend_studio_user(st, target)
                target["reviewed_by"] = caller["label"]
                if action == "user-delete":
                    target["deleted_at"] = vn_time(now)
                    detail = "Admin chuyển tài khoản vào Từ chối / Khoá và giữ hồ sơ"
                else:
                    detail = "Admin từ chối / khoá tài khoản"
                _append_account_history(target, caller["label"], "Trạng thái", detail, now)
                append_audit(caller["label"], caller["role"], "Xoá tài khoản" if action == "user-delete" else "Từ chối tài khoản",
                             f"@{target['username']}: {detail}", now)
            elif action in ("team-save", "team-photo", "team-photo-reset"):
                return self.team_admin(action, body, caller)
            elif action == "key-delete":
                kid = body.get("id")
                if len(st["admin_keys"]) <= 1:
                    return self._json({"error": "Phải giữ lại ít nhất 1 admin key"}, 400)
                target = next((k for k in st["admin_keys"] if k["id"] == kid), None)
                if not target:
                    return self._json({"error": "Không tìm thấy admin key này"}, 404)
                is_self = caller["id"] == target["id"]
                if not is_self and not is_owner:
                    return self._json({"error": "Chỉ Toàn quyền hoặc chính chủ key mới được xoá"}, 403)
                if target.get("role") == "owner":
                    owners = [k for k in st["admin_keys"] if k.get("role") == "owner"]
                    if len(owners) <= 1:
                        return self._json({"error": "Phải giữ lại ít nhất 1 key Toàn quyền"}, 400)
                confirm_key = str(body.get("confirm_key") or "")
                if not confirm_key:
                    return self._json({"error": "Cần nhập mật khẩu của bạn để xác nhận xoá"}, 400)
                if caller.get("id") == "env":
                    ok_match = secrets.compare_digest(confirm_key, os.environ.get("ADMIN_KEY", ""))
                else:
                    ok_match = bool(caller.get("hash")) and secrets.compare_digest(hash_key(st, confirm_key), caller["hash"])
                if not ok_match:
                    return self._json({"error": "Mật khẩu xác nhận không đúng"}, 403)
                st["admin_keys"] = [k for k in st["admin_keys"] if k["id"] != kid]
                mark_admin_offline(kid, now)
                append_audit(caller["label"], caller["role"], "Xoá key", f"Đã xoá key: {target['label']}", now)
                STORE.save(st)
                if is_self:
                    clr = {"Set-Cookie": f"{ADMIN_COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"}
                    return self._send(200, json.dumps({"ok": True, "logged_out": True}, ensure_ascii=False).encode(), "application/json; charset=utf-8", clr)
                return self._json({"ok": True, "logged_out": False})
            else:
                return self._json({"error": "unknown action"}, 404)
            STORE.save(st)
            if action == "role-add":
                updates.publish("roles")
                return self._json({"ok": True, "role": created_role, "roles": all_roles(st), **public_status(st)})
            if action == "role-delete":
                updates.publish("roles")
            if action == "site":
                updates.publish("site")
            if action in ("state", "schedule", "site", "reset", "rotate"):
                updates.publish("qr")
            if action == "site":
                return self._json({"ok": True, **public_status(st), "site_note": st.get("site_note", "")})
            return self._json({"ok": True, **public_status(st)})

    # -- features --
    def qr_svg(self):
        with _lock:
            code = STORE.load()["code"]
        dl = "dl" in parse_qs(urlparse(self.path).query)
        qr = segno.make(f"{self.base()}/s/{code}", error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="svg", scale=10, border=4, dark="#000000", light="#ffffff",
                xmldecl=False, svgns=True, omitsize=True)
        headers = {"Content-Disposition": 'attachment; filename="m31_autocvat_qr.svg"'} if dl else None
        self._send(200, buf.getvalue(), "image/svg+xml", headers)

    def qr_landing_svg(self):
        dl = "dl" in parse_qs(urlparse(self.path).query)
        qr = segno.make(f"{self.base()}/go", error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="svg", scale=10, border=4, dark="#000000", light="#ffffff",
                xmldecl=False, svgns=True, omitsize=True)
        headers = {"Content-Disposition": 'attachment; filename="m31_landing_qr.svg"'} if dl else None
        self._send(200, buf.getvalue(), "image/svg+xml", headers)

    def handle_studio_feedback(self):
        body = self._read_json()
        cookie = self.headers.get("Cookie") or ""
        with _lock:
            st = STORE.load()
            user = get_user_from_cookie(st, cookie)
            account = user or get_admin_from_cookie(st, cookie)
            if not account:
                return self._json({"error": "Cần đăng nhập Studio"}, 401)
            uid = account["id"]
            if body.get("operation") == "claim":
                owner = st if not user and uid == "env" else account
                field = "env_feedback_prompted" if owner is st else "feedback_prompted"
                if owner.get(field):
                    return self._json({"show": False})
                owner[field] = True
                STORE.save(st)
                return self._json({"show": True})

            kind = body.get("kind")
            report_id = str(body.get("id") or "")
            if kind not in ("feedback", "error") or not re.fullmatch(r"(?:[0-9a-f]{32}|[0-9a-f-]{36})", report_id):
                return self._json({"error": "Góp ý hoặc báo lỗi không hợp lệ"}, 400)
            context = body.get("context")
            if not isinstance(context, dict):
                return self._json({"error": "Thiếu ngữ cảnh Studio"}, 400)

            def clean(value, size):
                text = _clean_text(value, size)
                text = re.sub(r"(?i)\b(bearer|token|password|api[_-]?key)\s*[:= ]\s*[^\s,;]+", r"\1 [đã ẩn]", text)
                return re.sub(r"(https?://)[^/\s@]+@", r"\1", text)

            comment = clean(body.get("comment"), 1600)
            detail = clean(context.get("detail"), 1200)
            if not comment and (kind != "error" or not detail):
                return self._json({"error": "Vui lòng nhập nội dung trước khi gửi"}, 400)
            if any(row.get("id") == report_id and row.get("user_id") == uid and row.get("account_type") == ("user" if user else "admin_key")
                   for row in _log_rows(FEEDBACK_LOG_KEY)):
                return self._json({"ok": True, "id": report_id})
            row = {
                "id": report_id, "t": vn_time(time.time()), "kind": kind, "user_id": uid,
                "visit_id": authenticated_visit(st, cookie),
                "session_id": authenticated_session(st, cookie)[1],
                "account_type": "user" if user else "admin_key",
                "user": account.get("name") or account.get("label"),
                "username": account["username"] if user else _admin_username(account),
                "role": role_info(st, user.get("role") or "annotator")["name"] if user else "Quản trị viên",
                "comment": comment, "detail": detail,
            }
            for field, size in (
                ("tab", 32), ("feature", 120), ("stage", 80), ("error_code", 80), ("outcome", 80),
                ("dataset_id", 100), ("image_id", 160), ("task_id", 60),
            ):
                row[field] = clean(context.get(field), size)
            if diagnostics := clean_diagnostics(context.get("diagnostics")):
                row["diagnostics"] = diagnostics
            try:
                STORE.append_log(FEEDBACK_LOG_KEY, row)
            except Exception:
                return self._json({"error": "Chưa lưu được. Vui lòng thử lại."}, 503)
            updates.publish("feedback")
            return self._json({"ok": True, "id": report_id}, 201)

    def _record_landing_visit(self, source: str = "web", *, entry: str = "") -> str:
        ua = (self.headers.get("User-Agent") or "")[:160]
        cip = self.client_address[0] if self.client_address else ""
        device_name, _, specs, perf, ux, err = parse_device_info(self.headers, cip)
        ip, location = _session_network(self.headers, cip)
        device = self._device() or secrets.token_urlsafe(9)
        dev6 = device[:6]
        now = time.time()
        ck = self.headers.get("Cookie") or ""
        with _lock:
            st = STORE.load()
            usr = get_user_from_cookie(st, ck)
            adm = get_admin_from_cookie(st, ck)
            if source == "studio" and (not (usr or adm) or not studio_tracking_enabled(st, usr or adm)):
                return device
            prof = (st.get("device_profiles") or {}).get(device)
            if prof:
                if prof.get("device_name"):
                    device_name = prof["device_name"]
                if prof.get("specs") and not specs:
                    specs = prof["specs"]
            if entry != "qr":
                st["landing_scans"] = int(st.get("landing_scans") or 0) + 1
            _append_recent_log(st, "landing_log", LANDING_LOG_ARCHIVE, {
                "t": vn_time(now), "device": dev6, "device_name": device_name,
                "specs": specs, "perf": perf, "ux": ux, "err": err,
                "loc": location, "ip": ip, "source": source, "entry_source": entry, "ua": ua,
                **self._logged_visit(st, now, usr, adm),
            })
            STORE.save(st)
            updates.publish("landing")
        return device

    def handle_visit_meta(self):
        """Nhan thong tin phan cung / model / hieu nang / hanh vi tu client JS."""
        body = self._read_json()
        device = self._device()
        if not device:
            return self._json({"ok": False})
        cip = self.client_address[0] if self.client_address else ""
        device_name, _, specs, perf, ux, err = parse_device_info(self.headers, cip, body)
        with _lock:
            st = STORE.load()
            ck = self.headers.get("Cookie") or ""
            visit_id = authenticated_visit(st, ck) or visits.guest_id(st["admin_salt"], ck, time.time())
            if not visit_id:
                return self._json({"ok": False})
            profs = dict(st.get("device_profiles") or {})
            profs[device] = {"device_name": device_name, "specs": specs}
            if len(profs) > 300:
                for k in list(profs.keys())[:-250]:
                    profs.pop(k, None)
            st["device_profiles"] = profs
            # Cap nhat ban ghi gan nhat cua thiet bi nay trong landing_log & log
            for row in reversed(st.get("landing_log") or []):
                if row.get("visit_id") == visit_id:
                    row["device_name"] = device_name
                    if specs:
                        row["specs"] = specs
                    if perf:
                        row["perf"] = perf
                    if ux:
                        row["ux"] = ux
                    if err:
                        row["err"] = err
                    break
            for row in reversed(st.get("log") or []):
                if row.get("visit_id") == visit_id:
                    row["device_name"] = device_name
                    if specs:
                        row["specs"] = specs
                    if perf:
                        row["perf"] = perf
                    if ux:
                        row["ux"] = ux
                    if err:
                        row["err"] = err
                    break
            STORE.save(st)
            updates.publish("landing", "qr_log")
        return self._json({"ok": True})

    def handle_landing_scan(self):
        device = self._record_landing_visit("qr")
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", "/home?from=qr")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Accept-CH", "Sec-CH-UA-Model, Sec-CH-UA-Platform, Sec-CH-UA-Platform-Version")
        self.send_header("Set-Cookie", f"{COOKIE_NAME}={device}; Max-Age=31536000; Path=/; SameSite=Lax")
        self._send_visit_cookie()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def team_photo(self, mid: str):
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", mid):
            return self._send(404, b"not found", "text/plain")
        with _lock:
            data = STORE.get(PHOTO_KEY + mid)
        m = re.match(r"data:(image/(?:jpeg|png|webp));base64,(.+)$", data or "", re.S)
        if not m:
            return self._send(404, b"not found", "text/plain")
        body = base64.b64decode(m.group(2))
        self.send_response(200)
        self.send_header("Content-Type", m.group(1))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")  # URL co ?v=
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def team_admin(self, action: str, body: dict, caller: dict | None = None):
        """Goi trong _lock. Luu thong tin thanh vien (key rieng, tach khoi state QR)."""
        team = load_team()
        by_id = {m["id"]: m for m in team}
        who = (caller or {}).get("label", "Admin")
        role = (caller or {}).get("role", "editor")
        if action == "team-save":
            cur_rev = team_rev(team)
            base_rev = str(body.get("base_rev") or "").strip()
            base_hashes = body.get("base_hashes") if isinstance(body.get("base_hashes"), dict) else {}
            items = body.get("members")
            if not isinstance(items, list) or not 1 <= len(items) <= 12:
                return self._json({"error": "Danh sách thành viên không hợp lệ (1–12 người)"}, 400)
            new = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                name = _clean_text(it.get("name"), 60)
                if not name:
                    return self._json({"error": "Thành viên nào cũng cần có tên"}, 400)
                mid = _clean_text(it.get("id"), 32).lower()
                if not re.fullmatch(r"[a-z0-9_-]{1,32}", mid or ""):
                    mid = "m" + secrets.token_hex(3)
                tasks = it.get("tasks") or []
                if isinstance(tasks, str):
                    tasks = tasks.splitlines()
                new.append({
                    "id": mid, "name": name,
                    "role": "leader" if it.get("role") == "leader" else "member",
                    "position": _clean_text(it.get("position"), 80),
                    "code": _clean_text(it.get("code", (by_id.get(mid) or {}).get("code", "")), 32),
                    "bio": _clean_text(it.get("bio"), 400),
                    "tasks": [_clean_text(x, 80) for x in tasks if str(x).strip()][:8],
                    "photo_ver": (by_id.get(mid) or {}).get("photo_ver"),
                })
            if len({m["id"] for m in new}) != len(new):
                return self._json({"error": "Trùng mã thành viên"}, 400)

            merged = False
            if base_rev and base_rev != cur_rev and not body.get("force"):
                if not base_hashes:
                    return self._json({
                        "error": "Danh sách thành viên vừa được người khác cập nhật! Hãy tải bản mới nhất trước khi lưu.",
                        "conflict": True, "conflict_names": [],
                        "rev": cur_rev, "members": public_team(team),
                        "hashes": {m["id"]: member_hash(m) for m in team},
                    }, 409)
                # Smart per-member merge: chi chan neu 2 nguoi cung sua 1 thanh vien
                client_by_id = {m["id"]: m for m in new}
                conflicts = []
                merged_list = []
                seen_ids = set()
                for m_srv in team:
                    mid_k = m_srv["id"]
                    srv_h = member_hash(m_srv)
                    base_h = base_hashes.get(mid_k)
                    m_cli = client_by_id.get(mid_k)
                    if m_cli is None:
                        if base_h and srv_h != base_h:
                            conflicts.append(m_srv["name"])
                        continue
                    cli_h = member_hash(m_cli)
                    srv_changed = (base_h is not None and srv_h != base_h)
                    cli_changed = (base_h is not None and cli_h != base_h)
                    if srv_changed and cli_changed and srv_h != cli_h:
                        conflicts.append(m_srv["name"])
                    elif cli_changed:
                        merged_list.append(m_cli)
                    else:
                        merged_list.append(m_srv)
                    seen_ids.add(mid_k)
                for m_cli in new:
                    if m_cli["id"] not in seen_ids:
                        merged_list.append(m_cli)
                        seen_ids.add(m_cli["id"])
                if conflicts:
                    return self._json({
                        "error": f"Xung đột trên thành viên: {', '.join(conflicts)} (người khác vừa sửa cùng thành viên này).",
                        "conflict": True, "conflict_names": conflicts,
                        "rev": cur_rev, "members": public_team(team),
                        "hashes": {m["id"]: member_hash(m) for m in team},
                    }, 409)
                new = merged_list
                merged = True

            for gone in set(by_id) - {m["id"] for m in new}:
                if by_id[gone].get("photo_ver"):
                    STORE.delete(PHOTO_KEY + gone)
            STORE.put(TEAM_KEY, new)
            changed = []
            new_by_id = {m["id"]: m for m in new}
            for mid_k, m_new in new_by_id.items():
                if mid_k not in by_id:
                    changed.append("+" + m_new["name"])
                elif member_hash(by_id[mid_k]) != member_hash(m_new):
                    changed.append("sửa " + m_new["name"])
            for mid_k in set(by_id) - set(new_by_id):
                changed.append("-" + by_id[mid_k].get("name", mid_k))
            detail = (", ".join(changed) if changed else f"Lưu danh sách ({len(new)} thành viên)")
            if merged:
                detail = "[Tự động gộp] " + detail
            append_audit(who, role, "Sửa Thành viên", detail)
            notice = {"by": who, "detail": detail, "merged": merged, "t": vn_time(), "ts": time.time()}
            STORE.put(TEAM_NOTICE_KEY, notice)
            updates.publish("team")
            return self._json({
                "ok": True, "merged": merged, "notice": notice,
                "members": public_team(new), "rev": team_rev(new),
                "hashes": {m["id"]: member_hash(m) for m in new},
            })

        mid = str(body.get("id") or "")
        if mid not in by_id:
            return self._json({"error": "Không tìm thấy thành viên (hãy lưu danh sách trước)"}, 404)
        if action == "team-photo":
            data = str(body.get("data") or "")
            if not re.match(r"data:image/(jpeg|png|webp);base64,", data):
                return self._json({"error": "Ảnh phải là JPEG/PNG/WebP"}, 400)
            if len(data) > MAX_PHOTO:
                return self._json({"error": "Ảnh quá lớn"}, 413)
            STORE.put(PHOTO_KEY + mid, data)
            by_id[mid]["photo_ver"] = secrets.token_hex(4)
            append_audit(who, role, "Đổi ảnh TV", f"Cập nhật ảnh: {by_id[mid].get('name', mid)}")
        else:  # team-photo-reset
            STORE.delete(PHOTO_KEY + mid)
            by_id[mid]["photo_ver"] = None
            append_audit(who, role, "Khôi phục ảnh", f"Dùng ảnh gốc: {by_id[mid].get('name', mid)}")
        STORE.put(TEAM_KEY, team)
        updates.publish("team")
        return self._json({"ok": True, "members": public_team(team), "rev": team_rev(team)})

    def handle_scan(self, code: str):
        ua = (self.headers.get("User-Agent") or "")[:160]
        cip = self.client_address[0] if self.client_address else ""
        device_name, _, specs, perf, ux, err = parse_device_info(self.headers, cip)
        ip, location = _session_network(self.headers, cip)
        device = self._device() or secrets.token_urlsafe(9)
        dev6 = device[:6]
        set_cookie = {"Set-Cookie": f"{COOKIE_NAME}={device}; Max-Age=31536000; Path=/; SameSite=Lax"}
        now = time.time()

        with _lock:
            st = STORE.load()
            prof = (st.get("device_profiles") or {}).get(device)
            if prof:
                if prof.get("device_name"):
                    device_name = prof["device_name"]
                if prof.get("specs") and not specs:
                    specs = prof["specs"]
            st["prev_codes"] = [c for c in st["prev_codes"] if c["until"] > now]
            valid = code == st["code"] or any(c["code"] == code for c in st["prev_codes"])
            if not valid:
                result = "invalid"
            else:
                p = phase(st, now)
                if p in ("closed", "scheduled", "expired"):
                    result = p
                elif st["count_mode"] == "device" and device in st["scanners"]:
                    result = "already"  # moi thiet bi chi duoc quet 1 lan
                elif p == "full":
                    result = "full"
                else:
                    result = "ok"
                    st["scan_total"] += 1
                    if st["auto_rotate"]:
                        st["prev_codes"].append({"code": st["code"], "until": now + ROTATE_GRACE})
                        st["code"] = secrets.token_urlsafe(6)

            if result == "ok":
                rec = st["scanners"].setdefault(device, {"first": vn_time(now), "hits": 0, "ua": ua})
                rec["last"] = vn_time(now)
                rec["hits"] += 1
            else:
                st["denied_total"] += 1
            ck = self.headers.get("Cookie") or ""
            usr_s = get_user_from_cookie(st, ck)
            adm_s = get_admin_from_cookie(st, ck)
            _append_recent_log(st, "log", QR_LOG_ARCHIVE, {
                "t": vn_time(now), "result": result, "device": dev6,
                "device_name": device_name, "specs": specs, "perf": perf, "ux": ux, "err": err, "loc": location, "ip": ip,
                "session": st.get("session_label") or "Phiên #1", "ua": ua,
                **self._logged_visit(st, now, usr_s, adm_s),
            })
            STORE.save(st)
            status = public_status(st)
            target = st["target_url"]
            updates.publish("qr", "qr_log")

        if result == "ok":
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/home?from=scan")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Accept-CH", "Sec-CH-UA-Model, Sec-CH-UA-Platform, Sec-CH-UA-Platform-Version")
            self.send_header("Set-Cookie", f"{COOKIE_NAME}={device}; Max-Age=31536000; Path=/; SameSite=Lax")
            self._send_visit_cookie()
            self.send_header("Set-Cookie", "acq_ok=1; Max-Age=600; Path=/; SameSite=Lax")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        pages = {
            "closed": ("⏸", "Mã QR đang tạm đóng",
                       "Ban tổ chức đã tạm khoá mã QR này. Vui lòng thử lại sau."),
            "scheduled": ("⏳", "Chưa tới giờ mở mã",
                          "Mã QR sẽ được mở theo lịch. Hãy xem đồng hồ đếm ngược trên trang giới thiệu."),
            "expired": ("⌛", "Phiên quét đã kết thúc",
                        "Thời gian mở mã QR đã hết. Cảm ơn bạn đã quan tâm tới M31!"),
            "already": ("✓", "Bạn đã quét mã này rồi",
                        "Mỗi thiết bị chỉ được quét một lần để nhường lượt cho người khác."),
            "full": ("⛔", "Đã hết lượt quét",
                     f"Mã QR đã đạt giới hạn {status['limit']} lượt. Liên hệ Team A-005 để được mở thêm."),
            "invalid": ("✕", "Mã QR không còn hiệu lực",
                        "Mã này đã được thay mới. Hãy quét mã QR mới nhất trên trang giới thiệu."),
        }
        icon, title, msg = pages[result]
        self._html(render("blocked.html", ICON=icon, TITLE=title, MSG=msg, CLS=result), 403, set_cookie)

    def static(self, rel: str):
        p = (STATIC / rel).resolve()
        if STATIC not in p.parents or not p.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = "font/woff2" if p.suffix == ".woff2" else ("audio/mpeg" if p.suffix == ".mp3" else (mimetypes.guess_type(p.name)[0] or "application/octet-stream"))
        if p.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        body = p.read_bytes()
        total_len = len(body)
        cacheable = (rel.startswith(f"{AVATAR_PREVIEWS}/") or rel.startswith(("tribute/", "team/"))
                     or (rel.startswith("fonts/") and p.suffix == ".woff2")
                     or rel in {"page-transition.css", "page-transition.js"})
        rng = self.headers.get("Range") or ""
        if rng.startswith("bytes="):
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                start = int(m.group(1)) if m.group(1) else 0
                end = int(m.group(2)) if m.group(2) else (total_len - 1)
                start = max(0, min(start, total_len - 1))
                end = max(start, min(end, total_len - 1))
                chunk = body[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{total_len}")
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Cache-Control", "public, max-age=86400" if cacheable else "no-cache")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(chunk)
                return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(total_len))
        self.send_header("Cache-Control", "public, max-age=86400" if cacheable else "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
