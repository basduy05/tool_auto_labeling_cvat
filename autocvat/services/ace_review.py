"""ACE review sessions: evaluate pre-labels, keep the review queue, log observed edits, report by label.

This module wires the existing PAL/ACE pipeline into the server. It does not add a new formula:

  score row  = m31_core.pal.scoring.score_record(CLC, S1 record)      (same as tools/pal_score.py)
  identity   = tools.pal_score.check_identity(...)                      (round / checkpoint / run)
  ace block  = m31_core.ace.review_hints.ace_block(row, record, policy) (hints, effort, route proxy)

Inputs come from a *profile* (configs/ace_profiles.json): one S1 bundle (contract_manifest.json +
predictions.jsonl), the CLC params and the effort policy. All three are checked against each other
before anything is scored; a mismatch is refused with the exact reason, never replaced by other
parameters. Runtime scoring reads S1 only: split manifests and GT files are never opened here.
Reports scored against GT (Calib/Test) are read from files listed in the profile and are shown with
their scope.

Storage (one folder per evaluation, under runs/ace_review/<eval_id>/):
  request.json     what was asked (profile, images/frames, CVAT job, annotation version)
  provenance.json  detector/checkpoint, CLC, policy, created_at; never changes after creation
  status.json      queued | running | done | failed | interrupted | imported, counters
  results.jsonl    one line per processed image (append-only; the pre-review result)
  review.json      review status per image, per-box decisions, saved cursor
  cvat.jsonl       CVAT annotation snapshots (baseline + later syncs) and the derived observed ops
  events.jsonl     widget actions (delete, undo, keep, review status, recorded time)
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from m31_core.ace import review_hints as RH
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth
from m31_core.pal import scoring as PS
from autocvat.services import correction_review as CR
from autocvat.services import live_prelabel as LP

EVAL_SCHEMA = "m31.ace.review_eval.v1"
PROFILES_SCHEMA = "m31.ace.profiles.v1"
STORE_SUBDIR = Path("runs") / "ace_review"
PROFILES_FILE = Path("configs") / "ace_profiles.json"
MATCH_TOL_PX = 1.0           # CVAT shape <-> S1 box: same label, every corner within 1 px
LOW_EVIDENCE_N = 30          # same n_min as the class reports (m31.ace.class_report.v1)
IDLE_CAP_S = 120             # recorded-time rule: a gap longer than this between activity counts as 120 s
PAGE_MAX = 200
HINT_TYPES = tuple(RH.BOX_HINT_TYPES)
ROUTE_RANK = {"Manual": 0, "Hybrid-assisted": 1, "Full-assisted": 2}
REVIEW_STATES = ("unreviewed", "in_review", "reviewed")
BOX_DECISIONS = ("keep", "marked_delete", "none")
TP_EVENT = ("p_tp ước lượng xác suất box là TP: khớp một box GT cùng lớp với IoU ≥ 0,5 "
            "(score_definition_id tp_iou50_same_class_v1). Không bảo đảm tọa độ đủ chính xác cho mọi yêu cầu.")


class ReviewError(ValueError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path: Path) -> Any:
    # Windows: opening a file at the instant another thread os.replace()s it raises PermissionError.
    for attempt in range(50):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(0.02)


def _write_json(path: Path, data: Any) -> None:
    # Unique temp name per write (two threads may write the same file); on Windows os.replace fails with
    # PermissionError while a reader (e.g. a status poll) has the target open, so retry briefly.
    tmp = path.with_suffix(f"{path.suffix}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for attempt in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 49:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.02)


def _append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def image_id_from_name(name: str) -> str:
    """CVAT frame name (may contain folders) -> S1 image_id (file stem)."""
    base = re.split(r"[\\/]", str(name))[-1]
    return base.rsplit(".", 1)[0] if "." in base else base


# ---------------------------------------------------------------- profiles and compatibility checks
def load_profiles(repo_root: Path) -> List[Dict[str, Any]]:
    path = Path(os.environ.get("AUTOCVAT_ACE_PROFILES") or (Path(repo_root) / PROFILES_FILE))
    if not path.is_file():
        return []
    data = _read_json(path)
    if data.get("schema_version") != PROFILES_SCHEMA:
        raise ReviewError(500, "ACE_PROFILES_INVALID", f"{path}: schema_version must be {PROFILES_SCHEMA}")
    return list(data.get("profiles", []))


def _profile_path(repo_root: Path, value: Optional[str], field: str) -> Path:
    if not value:
        raise ReviewError(422, "ACE_PROFILE_INCOMPLETE", f"profile thiếu '{field}'")
    p = Path(value)
    return (p if p.is_absolute() else Path(repo_root) / p).resolve()


class Runtime:
    """S1 bundle + CLC + policy that passed every compatibility check."""

    def __init__(self, repo_root: Path, profile: Mapping[str, Any]):
        self.profile = dict(profile)
        root = Path(repo_root)
        self.root = root
        self._live = None
        self.bundle_dir = _profile_path(root, profile.get("bundle_dir"), "bundle_dir")
        self.clc_path = _profile_path(root, profile.get("clc_params"), "clc_params")
        self.policy_path = _profile_path(root, profile.get("policy"), "policy")
        self.manifest_path = self.bundle_dir / "contract_manifest.json"
        for p, what in ((self.manifest_path, "contract_manifest.json của bundle S1"),
                        (self.clc_path, "clc_params"), (self.policy_path, "effort policy")):
            if not p.is_file():
                raise ReviewError(404, "ACE_INPUT_MISSING", f"Thiếu {what}: {p}")
        self.manifest = _read_json(self.manifest_path)
        s1_name = (self.manifest.get("files") or {}).get("s1")
        if not s1_name:
            raise ReviewError(422, "ACE_BUNDLE_INVALID", "contract_manifest.json không khai báo files.s1")
        self.s1_path = (self.bundle_dir / s1_name).resolve()
        if not self.s1_path.is_file():
            raise ReviewError(404, "ACE_INPUT_MISSING", f"Thiếu S1 predictions: {self.s1_path}")
        try:
            self.model = PS.load_clc(self.clc_path)
        except PS.ScoringInputError as exc:
            raise ReviewError(422, exc.code, f"CLC không đọc được: {exc.message}") from exc
        self.clc_raw = _read_json(self.clc_path)
        self.policy = _read_json(self.policy_path)
        try:
            RH.verify_policy(self.policy)
        except ValueError as exc:
            raise ReviewError(422, "ACE_POLICY_INVALID", f"Policy không hợp lệ: {exc}") from exc
        self.clc_sha = sha256_file(self.clc_path)
        self.policy_sha = sha256_file(self.policy_path)
        self.check_compatibility()
        self.correction = CR.Support(root, self.profile, self.manifest, self.clc_sha)
        self._index: Optional[Dict[str, Tuple[int, int]]] = None
        self._hash_index = None
        self._lock = threading.Lock()

    def check_compatibility(self) -> None:
        m, pol, model = self.manifest, self.policy, self.model
        errors = []
        if pol["estimator_id"] != model.estimator_id:
            errors.append(f"policy estimator_id {pol['estimator_id']} ≠ CLC {model.estimator_id}")
        if pol["clc_params_sha256"] != self.clc_sha:
            errors.append("policy clc_params_sha256 không khớp file CLC đang dùng")
        if pol.get("round_id") != model.round_id:
            errors.append(f"policy round {pol.get('round_id')} ≠ CLC round {model.round_id}")
        if m.get("round_id") != model.round_id:
            errors.append(f"bundle S1 round {m.get('round_id')} ≠ CLC round {model.round_id}")
        if m.get("weights_sha256") != pol.get("checkpoint_sha256"):
            errors.append(f"checkpoint của bundle S1 {str(m.get('weights_sha256'))[:12]} ≠ checkpoint của policy "
                          f"{str(pol.get('checkpoint_sha256'))[:12]}")
        if pol.get("feature_mode") not in (None, model.feature_mode):
            errors.append(f"policy feature_mode {pol.get('feature_mode')} ≠ CLC {model.feature_mode}")
        names = list(m.get("class_names") or [])
        if not names:
            errors.append("bundle S1 không khai báo class_names (class mapping)")
        clc_classes = set(getattr(model, "classes", None) or self.clc_raw.get("per_class", {}))
        unknown = sorted(set(names) - clc_classes)
        if unknown:
            errors.append(f"class mapping {m.get('class_mapping_id')} có lớp CLC không biết: {unknown}")
        unknown = sorted(set(pol["review_hint_rules"].get("aspect_stats", {})) - set(names))
        if unknown:
            errors.append(f"policy có lớp không thuộc class mapping {m.get('class_mapping_id')}: {unknown}")
        expected = self.profile.get("class_mapping_id")
        if expected and expected != m.get("class_mapping_id"):
            errors.append(f"profile yêu cầu class mapping {expected}, bundle là {m.get('class_mapping_id')}")
        if errors:
            raise ReviewError(409, "ACE_INCOMPATIBLE_INPUTS", "Không chấm: " + "; ".join(errors))

    def provenance(self) -> Dict[str, Any]:
        m, pol = self.manifest, self.policy
        return {
            "profile": self.profile.get("name"),
            "detector": {"detector_id": m.get("detector_id"), "run_id": m.get("run_id"),
                         "round_id": m.get("round_id"), "checkpoint_sha256": m.get("weights_sha256"),
                         "class_mapping_id": m.get("class_mapping_id"), "class_names": m.get("class_names"),
                         "inference_config": m.get("inference_config"), "s1_path": str(self.s1_path),
                         "s1_sha256": sha256_file(self.s1_path)},
            "scorer": {"estimator_id": self.model.estimator_id, "feature_mode": self.model.feature_mode,
                       "score_definition_id": self.clc_raw.get("score_definition_id"),
                       "clc_round_id": self.model.round_id, "clc_params_sha256": self.clc_sha,
                       "calibration_status": "uncalibrated", "tp_event": TP_EVENT},
            "policy": {"policy_id": pol["policy_id"], "policy_sha256": self.policy_sha,
                       "effort_validated": bool(pol.get("effort_validated", False)),
                       "thresholds": pol["effort"]["thresholds"],
                       "threshold_basis": pol["effort"].get("threshold_basis"),
                       "hint_params": pol["review_hint_rules"]["params"],
                       "route_note": pol.get("route_note")},
            "created_at": _now(),
            "correction": self.correction.info,
        }

    def index(self) -> Dict[str, Tuple[int, int]]:
        """image_id -> (byte offset, length) in S1; built once, records are read on demand."""
        with self._lock:
            if self._index is None:
                idx: Dict[str, Tuple[int, int]] = {}
                with open(self.s1_path, "rb") as fh:
                    pos = 0
                    for raw in fh:
                        if raw.strip():
                            m = re.search(rb'"image_id"\s*:\s*"([^"]+)"', raw)
                            if not m:
                                raise ReviewError(422, "ACE_BUNDLE_INVALID", f"S1 dòng tại byte {pos} thiếu image_id")
                            iid = m.group(1).decode("utf-8")
                            if iid in idx:
                                raise ReviewError(422, "ACE_BUNDLE_INVALID", f"S1 trùng image_id {iid}")
                            idx[iid] = (pos, len(raw))
                        pos += len(raw)
                self._index = idx
            return self._index

    def record(self, image_id: str) -> Optional[Dict[str, Any]]:
        loc = self.index().get(image_id)
        if loc is None:
            return None
        with open(self.s1_path, "rb") as fh:
            fh.seek(loc[0])
            return json.loads(fh.read(loc[1]).decode("utf-8"))

    def record_for_hash(self, image_sha256: str) -> Optional[Dict[str, Any]]:
        """Look up original image bytes, including renamed XML images. Never reads GT."""
        with self._lock:
            if self._hash_index is None:
                index = {}
                with open(self.s1_path, 'rb') as fh:
                    pos = 0
                    for raw in fh:
                        match = re.search(rb'"image_sha256"\s*:\s*"([a-f0-9]{64})"', raw)
                        if match:
                            index.setdefault(match.group(1).decode(), []).append((pos, len(raw)))
                        pos += len(raw)
                self._hash_index = index
            locations = self._hash_index.get(image_sha256, [])
        if len(locations) != 1:
            return None  # duplicated image evidence is ambiguous; use validated live extraction instead
        with open(self.s1_path, 'rb') as fh:
            fh.seek(locations[0][0])
            return json.loads(fh.read(locations[0][1]).decode('utf-8'))


_RUNTIMES: Dict[Tuple[str, str], Runtime] = {}


def input_profile(root, name):
    """BDD10 intake and image generation need classes, not a PAL/CLC bundle."""
    from types import SimpleNamespace
    from m31_core.ace.common import BDD10_CLASSES
    profile = next((p for p in load_profiles(root) if p.get("name") == name), None)
    if profile and profile.get("class_mapping_id") == "bdd10_canonical_v1":
        return SimpleNamespace(root=root, profile=profile, manifest={"class_names": list(BDD10_CLASSES)})
    return runtime_for(root, name)


def runtime_for(repo_root: Path, name: str) -> Runtime:
    profiles = {p.get("name"): p for p in load_profiles(repo_root)}
    if name not in profiles:
        raise ReviewError(404, "ACE_PROFILE_NOT_FOUND",
                          f"Không có profile '{name}' trong {PROFILES_FILE} (đã có: {sorted(profiles)})")
    profile = profiles[name]
    paths = [profile.get(k) for k in ("clc_params", "policy", "correction_estimator", "proposal_weights", "ops_policy")
             if profile.get(k)]
    live = profile.get("live_detector") or {}
    paths += [live[k] for k in ("weights", "extractor_validation") if live.get(k)]
    bundle = _profile_path(repo_root, profile.get("bundle_dir"), "bundle_dir")
    paths += [str(bundle / "contract_manifest.json")]
    fingerprint = []
    for raw in paths:
        p = Path(raw); p = p if p.is_absolute() else Path(repo_root) / p
        fingerprint.append((str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.is_file() else (str(p), None, None))
    key = (str(repo_root), json.dumps([profile, fingerprint], sort_keys=True))
    if key not in _RUNTIMES:
        _RUNTIMES.clear()
        _RUNTIMES[key] = Runtime(repo_root, profiles[name])
    return _RUNTIMES[key]


def profile_summary(repo_root: Path) -> List[Dict[str, Any]]:
    out = []
    for p in load_profiles(repo_root):
        item = {"name": p.get("name"), "label": p.get("label"), "ready": False, "error": None}
        try:
            rt = runtime_for(repo_root, p.get("name"))
            item.update(ready=True, round_id=rt.model.round_id, policy_id=rt.policy["policy_id"],
                        checkpoint_sha256=rt.manifest.get("weights_sha256"),
                        effort_validated=bool(rt.policy.get("effort_validated", False)),
                        n_images_s1=len(rt.index()))
            item["correction"] = rt.correction.info
        except ReviewError as exc:
            item["error"] = {"code": exc.code, "message": exc.message}
        out.append(item)
    return out


# ---------------------------------------------------------------- per-image scoring (reuses the CLI path)
def score_image(rt: Runtime, image_id: str, ident: Dict[str, set]) -> Dict[str, Any]:
    rec = rt.record(image_id)
    if rec is None:
        return {"image_id": image_id, "status": "missing", "error": {
            "code": "IMAGE_NOT_IN_S1", "message": "Ảnh không có trong S1 của profile: chưa có prediction để chấm."}}
    return _score_record(rt, rec, ident)


def _score_record(rt: Runtime, rec: Mapping[str, Any], ident: Dict[str, set]) -> Dict[str, Any]:
    """One S1-shaped record (from the S1 bundle or from the validated live extractor) -> CLC + ACE + correction."""
    from tools.pal_score import check_identity  # same identity rule as the CLI

    image_id = rec.get("image_id")
    try:
        reject_ground_truth(rec)
        row = PS.score_record(rt.model, rec)
        check_identity(rec, 0, rt.model, rt.policy, ident)
        row["ace"] = RH.ace_block(row, rec, rt.policy)
    except GroundTruthForbiddenError as exc:
        return {"image_id": image_id, "status": "failed", "error": {"code": "GROUND_TRUTH_FORBIDDEN", "message": str(exc)}}
    except PS.ScoringInputError as exc:
        return {"image_id": image_id, "status": "failed", "error": {"code": exc.code, "message": exc.message}}
    except (ValueError, KeyError) as exc:
        return {"image_id": image_id, "status": "failed", "error": {"code": "ACE_SCORE_FAILED", "message": str(exc)}}
    if row["assessment_status"] != "ok":
        status = "unavailable"
    elif not rec.get("boxes"):
        status = "no_detection"
    else:
        status = "ok"
    conf = {b["box_id"]: b.get("conf") for b in rec.get("boxes", [])}
    for b in row["ace"]["boxes"]:
        b["conf"] = conf.get(b["box_id"])
    from autocvat.services import effort_level as EL
    correction = rt.correction.predict(rec)
    return {"image_id": image_id, "status": status, "image_width": rec.get("image_width"),
            "image_height": rec.get("image_height"), "score": row, "error": None,
              "correction": correction, "effort_label": EL.classify(correction, available=status == 'ok')}


# ---------------------------------------------------------------- evaluation store
class Store:
    def __init__(self, repo_root: Path):
        self.root = Path(os.environ.get("AUTOCVAT_ACE_STORE") or (Path(repo_root) / STORE_SUBDIR))
        self.repo_root = Path(repo_root)
        self.locks: Dict[str, threading.Lock] = {}
        self.threads: Dict[str, threading.Thread] = {}
        self.cancel: Dict[str, threading.Event] = {}

    def lock(self, eval_id: str) -> threading.Lock:
        return self.locks.setdefault(eval_id, threading.Lock())

    def dir(self, eval_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", eval_id or ""):
            raise ReviewError(422, "ACE_BAD_EVAL_ID", "eval_id không hợp lệ")
        d = self.root / eval_id
        if not (d / "request.json").is_file():
            raise ReviewError(404, "ACE_EVAL_NOT_FOUND", f"Không có lần đánh giá {eval_id}")
        return d

    # ---- creation
    def create(self, body: Mapping[str, Any], *, start: bool = True) -> Dict[str, Any]:
        if not isinstance(body, dict):
            raise ReviewError(422, "ACE_BAD_BODY", "Cần JSON object")
        try:
            reject_ground_truth(body)
        except GroundTruthForbiddenError as exc:
            raise ReviewError(400, "GROUND_TRUTH_FORBIDDEN", str(exc)) from exc
        scope = body.get("scope", "dataset")
        if scope not in ("dataset", "image"):
            raise ReviewError(422, "ACE_BAD_PARAM", "scope phải là dataset hoặc image")
        rt = runtime_for(self.repo_root, body.get("profile"))
        items = self._items(body, rt)
        if scope == "image" and len(items) != 1:
            raise ReviewError(422, "ACE_BAD_PARAM", "Đánh giá ảnh hiện tại cần đúng một frame/ảnh")
        eval_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        d = self.root / eval_id
        d.mkdir(parents=True, exist_ok=False)
        cvat = body.get("cvat") if isinstance(body.get("cvat"), dict) else None
        _write_json(d / "request.json", {"schema_version": EVAL_SCHEMA, "eval_id": eval_id, "scope": scope,
                                          "profile": rt.profile.get("name"), "cvat": cvat, "items": items,
                                          "created_at": _now()})
        _write_json(d / "provenance.json", {**rt.provenance(), "source": "evaluated_by_server",
                                             "cvat_annotation_version": (cvat or {}).get("annotation_version")})
        _write_json(d / "status.json", {"state": "queued", "total": len(items), "processed": 0,
                                         "counts": {}, "started_at": None, "finished_at": None, "error": None})
        _write_json(d / "review.json", {"images": {}, "cursor": None})
        if start:
            self.start(eval_id)
        return self.status(eval_id)

    def _items(self, body: Mapping[str, Any], rt: Runtime) -> List[Dict[str, Any]]:
        frames = body.get("frames")
        ids = body.get("image_ids")
        if frames is not None:
            if not isinstance(frames, list) or not frames:
                raise ReviewError(422, "ACE_BAD_PARAM", "frames phải là danh sách {frame, name}")
            out, seen = [], set()
            for f in frames:
                if not isinstance(f, dict) or not isinstance(f.get("frame"), int) or not f.get("name"):
                    raise ReviewError(422, "ACE_BAD_PARAM", "mỗi frame cần frame (int) và name")
                iid = image_id_from_name(f["name"])
                if iid in seen:
                    raise ReviewError(422, "ACE_DUPLICATE_IMAGE", f"Job có hai frame cùng ảnh {iid}; không ánh xạ được")
                seen.add(iid)
                out.append({"image_id": iid, "frame": f["frame"], "name": f["name"]})
            return out
        if ids is None:
            ids = sorted(rt.index())
        if not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
            raise ReviewError(422, "ACE_BAD_PARAM", "image_ids phải là danh sách chuỗi không trùng")
        return [{"image_id": i, "frame": None, "name": None} for i in ids]

    # ---- worker
    def start(self, eval_id: str) -> None:
        d = self.dir(eval_id)
        st = _read_json(d / "status.json")
        if st["state"] in ("done", "imported"):
            raise ReviewError(409, "ACE_EVAL_FINISHED", "Lần đánh giá đã hoàn tất")
        t = self.threads.get(eval_id)
        if t is not None and t.is_alive():
            return
        self.cancel[eval_id] = threading.Event()
        t = threading.Thread(target=self._run, args=(eval_id,), daemon=True, name=f"ace-eval-{eval_id}")
        self.threads[eval_id] = t
        t.start()

    def run_sync(self, eval_id: str) -> None:
        """Tests and CLI: process in the caller's thread."""
        self.cancel[eval_id] = threading.Event()
        self._run(eval_id)

    def _run(self, eval_id: str) -> None:
        d = self.root / eval_id
        req = _read_json(d / "request.json")
        st = _read_json(d / "status.json")
        try:
            rt = runtime_for(self.repo_root, req["profile"])
            prov = _read_json(d / "provenance.json")
            if prov["policy"]["policy_sha256"] != rt.policy_sha or prov["scorer"]["clc_params_sha256"] != rt.clc_sha \
                    or prov["detector"]["s1_sha256"] != sha256_file(rt.s1_path) \
                    or prov.get("correction") != rt.correction.info:
                raise ReviewError(409, "ACE_INPUTS_CHANGED",
                                  "File S1/CLC/policy/correction estimator đã thay đổi từ khi tạo lần đánh giá; tạo lần đánh giá mới")
        except ReviewError as exc:
            st.update(state="failed", finished_at=_now(), error={"code": exc.code, "message": exc.message})
            _write_json(d / "status.json", st)
            return
        done = {r["image_id"] for r in _read_jsonl(d / "results.jsonl")}
        st.update(state="running", started_at=st.get("started_at") or _now(), error=None)
        _write_json(d / "status.json", st)
        ident = {"round_id": set(), "weights_sha256": set(), "run_id": set()}
        counts = dict(st.get("counts") or {})
        last_write = time.monotonic()
        for item in req["items"]:
            if self.cancel.get(eval_id) and self.cancel[eval_id].is_set():
                st.update(state="interrupted", error={"code": "ACE_CANCELLED", "message": "Đã dừng theo yêu cầu"})
                break
            if item["image_id"] in done:
                continue
            res = score_image(rt, item["image_id"], ident)
            res.update(frame=item.get("frame"), name=item.get("name"))
            if res["status"] == "failed" and res["error"]["code"] == "ACE_SCORE_FAILED" and "mixes several" in \
                    res["error"]["message"]:
                st.update(state="failed", error=res["error"])
                break
            _append_jsonl(d / "results.jsonl", res)
            counts[res["status"]] = counts.get(res["status"], 0) + 1
            st["processed"] = sum(counts.values())
            st["counts"] = counts
            if time.monotonic() - last_write > 0.5:
                _write_json(d / "status.json", st)
                last_write = time.monotonic()
        else:
            st["state"] = "done"
        st["finished_at"] = _now()
        _write_json(d / "status.json", st)

    def stop(self, eval_id: str) -> Dict[str, Any]:
        self.dir(eval_id)
        ev = self.cancel.get(eval_id)
        if ev:
            ev.set()
        t = self.threads.get(eval_id)
        if t:
            t.join(timeout=10)
        return self.status(eval_id)

    # ---- reading
    def status(self, eval_id: str) -> Dict[str, Any]:
        d = self.dir(eval_id)
        st = _read_json(d / "status.json")
        t = self.threads.get(eval_id)
        if st["state"] in ("running", "queued") and (t is None or not t.is_alive()) and st.get("started_at"):
            st["state"] = "interrupted"  # server restarted while running; resume keeps finished images
            st["error"] = {"code": "ACE_INTERRUPTED", "message": "Server dừng giữa chừng; bấm Tiếp tục để chấm các ảnh còn lại"}
            _write_json(d / "status.json", st)
        req = _read_json(d / "request.json")
        return {"eval_id": eval_id, "scope": req["scope"], "profile": req["profile"], "cvat": req.get("cvat"),
                "created_at": req["created_at"], **st, "provenance": _read_json(d / "provenance.json")}

    def list(self) -> List[Dict[str, Any]]:
        if not self.root.is_dir():
            return []
        out = []
        for d in sorted(self.root.iterdir(), reverse=True):
            if (d / "request.json").is_file():
                try:
                    s = self.status(d.name)
                    out.append({k: s[k] for k in ("eval_id", "scope", "profile", "cvat", "created_at", "state",
                                                  "total", "processed", "counts")})
                except (ReviewError, OSError, ValueError, KeyError):
                    continue
        return out

    def results(self, eval_id: str) -> List[Dict[str, Any]]:
        return _read_jsonl(self.dir(eval_id) / "results.jsonl")

    def review(self, eval_id: str) -> Dict[str, Any]:
        return _read_json(self.dir(eval_id) / "review.json")

    # ---- import of an existing scores.jsonl (research reuse)
    def import_scores(self, body: Mapping[str, Any]) -> Dict[str, Any]:
        text = body.get("scores_jsonl")
        if not isinstance(text, str) or not text.strip():
            raise ReviewError(422, "ACE_BAD_PARAM", "scores_jsonl (nội dung file) là bắt buộc")
        meta = body.get("meta")
        if meta is not None and not isinstance(meta, dict):
            raise ReviewError(422, "ACE_BAD_PARAM", "meta phải là object (scores.jsonl.meta.json)")
        frames = {image_id_from_name(f["name"]): f["frame"] for f in body.get("frames") or []
                  if isinstance(f, dict) and isinstance(f.get("frame"), int) and f.get("name")}
        rows, seen, policies = [], set(), set()
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ReviewError(422, "ACE_IMPORT_INVALID", f"dòng {n}: không phải JSON ({exc.msg})") from exc
            try:
                reject_ground_truth(row)
            except GroundTruthForbiddenError as exc:
                raise ReviewError(400, "GROUND_TRUTH_FORBIDDEN", f"dòng {n}: {exc}") from exc
            ace = row.get("ace") if isinstance(row, dict) else None
            if row.get("schema_version") != PS.SCORE_SCHEMA or not isinstance(ace, dict) or \
                    ace.get("ace_schema_version") != RH.ACE_SCHEMA:
                raise ReviewError(422, "ACE_IMPORT_INVALID",
                                  f"dòng {n}: cần {PS.SCORE_SCHEMA} có khối ace {RH.ACE_SCHEMA} "
                                  "(file S2 assessments.jsonl dùng bảng PAL S2 cũ)")
            iid = row.get("image_id")
            if not isinstance(iid, str) or iid in seen:
                raise ReviewError(422, "ACE_IMPORT_INVALID", f"dòng {n}: image_id thiếu hoặc trùng")
            seen.add(iid)
            policies.add(ace.get("policy_id"))
            status = ("unavailable" if row.get("assessment_status") != "ok" else
                      "no_detection" if not ace.get("boxes") else "ok")
            rows.append({"image_id": iid, "status": status, "image_width": None, "image_height": None,
                         "score": row, "error": None, "frame": frames.get(iid), "name": None})
        if not rows:
            raise ReviewError(422, "ACE_IMPORT_INVALID", "File không có dòng nào")
        if len(policies) != 1:
            raise ReviewError(422, "ACE_IMPORT_INVALID", f"File trộn nhiều policy_id: {sorted(map(str, policies))}")
        if meta and meta.get("policy_id") not in (None, next(iter(policies))):
            raise ReviewError(422, "ACE_IMPORT_INVALID", "meta.policy_id khác policy_id trong các dòng")
        eval_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        d = self.root / eval_id
        d.mkdir(parents=True, exist_ok=False)
        _write_json(d / "request.json", {"schema_version": EVAL_SCHEMA, "eval_id": eval_id, "scope": "imported",
                                          "profile": body.get("profile"), "cvat": body.get("cvat"),
                                          "items": [{"image_id": r["image_id"], "frame": r["frame"], "name": None}
                                                    for r in rows], "created_at": _now()})
        policy_info = {"policy_id": next(iter(policies)), "effort_validated": False, "thresholds": None,
                       "hint_params": None}
        if body.get("profile"):
            try:
                rt = runtime_for(self.repo_root, body["profile"])
                if rt.policy["policy_id"] == policy_info["policy_id"]:
                    policy_info = rt.provenance()["policy"]
            except ReviewError:
                pass
        _write_json(d / "provenance.json", {"source": "imported_file", "file_name": body.get("file_name"),
                                             "meta": meta, "policy": policy_info, "created_at": _now(),
                                             "detector": {"checkpoint_sha256": (meta or {}).get("s1_identity", {}).get(
                                                 "weights_sha256"), "run_id": (meta or {}).get("s1_identity", {}).get("run_id"),
                                                 "round_id": (meta or {}).get("s1_identity", {}).get("round_id")},
                                             "scorer": {"estimator_id": (meta or {}).get("estimator_id"),
                                                        "clc_params_sha256": (meta or {}).get("clc_params_sha256"),
                                                        "tp_event": TP_EVENT}})
        with open(d / "results.jsonl", "w", encoding="utf-8", newline="\n") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        counts: Dict[str, int] = {}
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        _write_json(d / "status.json", {"state": "imported", "total": len(rows), "processed": len(rows),
                                         "counts": counts, "started_at": _now(), "finished_at": _now(), "error": None})
        _write_json(d / "review.json", {"images": {}, "cursor": None})
        return self.status(eval_id)


# ---------------------------------------------------------------- queue, image detail
def _priority(p_tp: Optional[float], params: Optional[Mapping[str, float]]) -> Dict[str, Any]:
    if p_tp is None:
        return {"level": "unscored", "label": "Chưa có điểm"}
    if not params or "t_fp" not in params:
        return {"level": "unknown", "label": "Chưa có ngưỡng policy"}
    if p_tp < params["t_fp"]:
        return {"level": "check_first", "label": "Ưu tiên kiểm tra",
                "source": f"policy: p_tp < t_fp = {params['t_fp']}"}
    return {"level": "less_flagged", "label": "Ít bị cảnh báo", "source": f"policy: p_tp ≥ t_fp = {params['t_fp']}"}


def _image_row(r: Mapping[str, Any], review: Mapping[str, Any], stale: Mapping[str, Any]) -> Dict[str, Any]:
    from autocvat.services import effort_level as EL
    ace = (r.get("score") or {}).get("ace") or {}
    boxes = ace.get("boxes") or []
    hints: Dict[str, int] = {}
    for b in boxes:
        for t in {h["type"] for h in b.get("review_hints", [])}:
            hints[t] = hints.get(t, 0) + 1
    score = r.get("score") or {}
    rv = (review.get("images") or {}).get(r["image_id"], {})
    return {"image_id": r["image_id"], "frame": r.get("frame"), "name": r.get("name"), "status": r["status"],
            "error": r.get("error"), "n_boxes": len(boxes),
            "classes": sorted({b["class_name"] for b in boxes}),
            "effort_score": ace.get("effort_score"), "expected_fp": score.get("expected_fp"),
            "quality_score": score.get("quality_score"), "effort_proxy": ace.get("effort_proxy"),
            "effort_label": EL.classify(r.get('correction'), available=r.get('status') == 'ok' and not stale.get(r['image_id'])),
            "route_proxy": ace.get("route_proxy"), "reasons": ace.get("reasons", []),
            "region_hints": ace.get("region_hints", []), "hint_counts": hints,
            "n_review_boxes": len(ace.get("review_boxes") or []),
            "review_status": rv.get("status", "unreviewed"),
            "stale": bool(stale.get(r["image_id"]))}


def _sort_key(sort: str):
    def total_effort(row):
        label = row.get('effort_label') or {}
        value = label.get('total_edit_units') if label.get('status') == 'available' and not row.get('stale') else None
        return (value is None, -(value or 0.0), row['image_id'])
    def risk(row):
        no_score = row["effort_score"] is None
        return (ROUTE_RANK.get(row["route_proxy"], 0), 0 if no_score else 1,
                -(row["effort_score"] or 0.0), row["image_id"])
    keys = {
        "total_effort": total_effort,
        "risk": risk,
        "effort": lambda r: (r["effort_score"] is None, -(r["effort_score"] or 0.0), r["image_id"]),
        "quality": lambda r: (r["quality_score"] is None, r["quality_score"] or 0.0, r["image_id"]),
        "frame": lambda r: (r["frame"] is None, r["frame"] if r["frame"] is not None else 0, r["image_id"]),
    }
    if sort not in keys:
        raise ReviewError(422, "ACE_BAD_PARAM", f"sort phải thuộc {sorted(keys)}")
    return keys[sort]


def _filter(rows: Iterable[Dict[str, Any]], q: Mapping[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for row in rows:
        if q.get("class") and q["class"] not in row["classes"]:
            continue
        if q.get("hint"):
            if q["hint"] == "suspected_missed":
                if not any(h["type"] == "suspected_missed" for h in row["region_hints"]):
                    continue
            elif not row["hint_counts"].get(q["hint"]):
                continue
        if q.get("route") and row["route_proxy"] != q["route"]:
            continue
        if q.get("ops"):
            if q["ops"] == "none" and row.get("ops_route") is not None:
                continue
            if q["ops"] != "none" and row.get("ops_route") != q["ops"]:
                continue
        if q.get("review") and row["review_status"] != q["review"]:
            continue
        if q.get("status") and row["status"] != q["status"]:
            continue
        out.append(row)
    return out


def queue(store: Store, eval_id: str, q: Mapping[str, Any]) -> Dict[str, Any]:
    results = store.results(eval_id)
    review = store.review(eval_id)
    stale = stale_images(store, eval_id)
    removed = removed_counts(store, eval_id, review)
    from autocvat.services import ace_review_ops as OPSR
    maps = latest_mapping(store, eval_id)
    rows = [{**_image_row(r, review, stale), "n_boxes_removed": removed.get(r["image_id"], 0),
             **OPSR.row_fields(store, eval_id, r, review, maps.get(r["image_id"], {}), bool(stale.get(r["image_id"])))}
            for r in results]
    rows.sort(key=_sort_key(q.get("sort") or "risk"))
    filtered = _filter(rows, q)
    page = max(1, int(q.get("page") or 1))
    size = max(1, min(PAGE_MAX, int(q.get("page_size") or 25)))
    st = store.status(eval_id)
    totals = {"images_requested": st["total"], "images_processed": len(rows),
              "images_pending": st["total"] - len(rows),
              "by_status": {k: sum(1 for r in rows if r["status"] == k)
                            for k in ("ok", "no_detection", "unavailable", "failed", "missing")},
              "boxes": sum(r["n_boxes"] for r in rows),
              "boxes_scored": sum(r["n_boxes"] for r in rows if r["status"] == "ok"),
              "review": {k: sum(1 for r in rows if r["review_status"] == k) for k in REVIEW_STATES},
              "ops": {**{k: sum(1 for r in rows if r.get("ops_route") == k) for k in OPSR.ROUTES},
                      "none": sum(1 for r in rows if r.get("ops_route") is None)},
              "ops_note": "Đếm theo tuyến đề xuất; 'none' là ảnh chưa có đề xuất tự động (chưa chấm được hoặc điểm không thuộc box trên Job), không phải Manual."}
    nxt = next((r for r in filtered if r["review_status"] != "reviewed"), None)
    return {"eval_id": eval_id, "state": st["state"], "totals": totals, "n_filtered": len(filtered),
            "page": page, "page_size": size, "rows": filtered[(page - 1) * size: page * size],
            "next_image": nxt and {"image_id": nxt["image_id"], "frame": nxt["frame"]},
            "cursor": review.get("cursor")}


def image_detail(store: Store, eval_id: str, image_id: str) -> Dict[str, Any]:
    res = next((r for r in store.results(eval_id) if r["image_id"] == image_id), None)
    if res is None:
        raise ReviewError(404, "ACE_IMAGE_NOT_FOUND", f"Ảnh {image_id} chưa có kết quả trong lần đánh giá này")
    prov = _read_json(store.dir(eval_id) / "provenance.json")
    params = (prov.get("policy") or {}).get("hint_params")
    review = store.review(eval_id).get("images", {}).get(image_id, {})
    mapping = latest_mapping(store, eval_id).get(image_id, {})
    ace = (res.get("score") or {}).get("ace") or {}
    score_reasons = {b["box_id"]: b.get("reasons", []) for b in (res.get("score") or {}).get("boxes", [])}
    dispositions = {b["box_id"]: b["probabilities"] for b in (res.get("correction") or {}).get("boxes", [])}
    boxes = []
    for i, b in enumerate(ace.get("boxes") or []):
        m = mapping.get(b["box_id"], {})
        current_shape = mapping.get("_shapes", {}).get(str(m.get("current_shape_id") or m.get("shape_id")))
        current_xyxy = (current_shape.get("points") if current_shape and current_shape.get("type") == "rectangle" else None)
        current_class = (mapping.get("_labels", {}).get(str(current_shape.get("label_id"))) if current_shape else None)
        stale = m.get("state") in ("deleted", "relabeled", "geometry_changed")
        p = None if stale else b.get("p_tp")
        prio = _priority(p, params)
        if prio["level"] == "less_flagged" and b.get("review_hints"):
            prio = {"level": "has_hint", "label": "Nên xem (có gợi ý)", "source": prio["source"] + "; có gợi ý quy tắc"}
        boxes.append({
            "box_id": b["box_id"], "short_id": i + 1, "class_name": current_class or b["class_name"],
            "xyxy": current_xyxy or b["xyxy"], "xyxy_before_edit": b["xyxy"], "class_name_before_edit": b["class_name"],
            "rotation": current_shape.get("rotation", 0) if current_shape else 0,
            "conf": None if stale else b.get("conf"), "conf_before_edit": b.get("conf") if stale else None,
            "p_tp": p, "p_tp_before_edit": b.get("p_tp") if stale else None,
            "score_100": None if p is None else int(round(p * 100)),
            "unscored_reason": ("Đã sửa thủ công/chưa chấm lại" if stale else
                                None if b.get("p_tp") is not None else
                                "Không chấm được: " + ", ".join((res.get("score") or {}).get("reasons", []) or ["thiếu đặc trưng"])),
            "priority": prio if not stale else {"level": "stale", "label": "Đã sửa thủ công/chưa chấm lại"},
            "hints": [] if stale else hint_explanations(b, ace.get("boxes") or []),
            "hints_before_edit": hint_explanations(b, ace.get("boxes") or []) if stale else [],
            "competing_class": b.get("competing_class"), "score_reasons": score_reasons.get(b["box_id"], []),
            "decision": (review.get("boxes") or {}).get(b["box_id"], "none"),
            "cvat": ({**m, "version": mapping.get("_version")} if m else {"state": "not_synced"}),
            "correction_probabilities": None if stale else dispositions.get(b["box_id"]),
        })
    added = [m for m in mapping.get("_added", [])]
    image_stale = bool(added) or any(b["priority"]["level"] == "stale" for b in boxes)
    route = route_explanation(ace, prov)
    if image_stale:
        route = {**route, "stale": True, "label": "Điểm trước khi sửa (không còn hiện hành)",
                 "why": "Pre-label đã bị sửa/xóa/thêm trên CVAT; route và effort dưới đây tính trên prediction gốc. "
                        "Không chấm lại được bộ box đã sửa vì box sửa/thêm không có pre_nms_count. " + route.get("why", "")}
    from autocvat.services import ace_review_ops as OPSR
    try:
        ops = OPSR.decision(store, eval_id, res, mapping, image_stale=image_stale)
        ops_draft, ops_error = OPSR.draft_state(review, ops, mapping), None
    except ReviewError as exc:   # e.g. the evaluation's profile is no longer configured: the rest stays readable
        ops, ops_draft, ops_error = None, None, {"code": exc.code, "message": "Chưa có đề xuất Full/Hybrid/Manual: " + exc.message}
    from autocvat.services import effort_level as EL
    return {"eval_id": eval_id, "image_id": image_id, "frame": res.get("frame"), "status": res["status"],
            "ops": ops, "ops_draft": ops_draft, "ops_error": ops_error,
            "error": res.get("error"), "image_width": res.get("image_width"), "image_height": res.get("image_height"),
            "image_stale": image_stale,
            "effort_proxy": None if image_stale else ace.get("effort_proxy"),
            "effort_label": EL.classify(res.get('correction'), available=res.get('status') == 'ok' and not image_stale),
            "effort_score": None if image_stale else ace.get("effort_score"),
            "effort_score_before_edit": ace.get("effort_score") if image_stale else None,
            "quality_score": None if image_stale else (res.get("score") or {}).get("quality_score"),
            "quality_score_before_edit": (res.get("score") or {}).get("quality_score") if image_stale else None,
            "route": route, "region_hints": [region_hint_text(h) for h in ace.get("region_hints", [])],
            "boxes": boxes, "added_shapes_unscored": added, "review_status": review.get("status", "unreviewed"),
            "tp_event": TP_EVENT, "policy": prov.get("policy"),
            "correction": CR.image_state(sys.modules[__name__], store, eval_id, image_id, res),
            "proposals": CR.proposals(sys.modules[__name__], store, eval_id, image_id)}


def correction_summary(store, eval_id):
    return CR.summary(sys.modules[__name__], store, eval_id)


def import_proposals(store, eval_id, body):
    return CR.import_proposals(sys.modules[__name__], store, eval_id, body)


def proposal_decision(store, eval_id, image_id, candidate_id, body):
    try:
        return CR.proposal_decision(sys.modules[__name__], store, eval_id, image_id, candidate_id, body)
    except (ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, ReviewError):
            raise
        raise ReviewError(422, "PROPOSAL_BAD_BODY", str(exc)) from exc


def generate_proposals(store, eval_id, image_id, image_bytes):
    try:
        return CR.generate_proposals(sys.modules[__name__], store, eval_id, image_id, image_bytes)
    except ReviewError:
        raise
    except (ValueError, KeyError, TypeError, RuntimeError, ImportError, OSError) as exc:
        raise ReviewError(422, "PROPOSAL_GENERATION_FAILED", str(exc)) from exc


HINT_VI = {
    "suspected_spurious": "Nghi box thừa/sai",
    "suspected_duplicate": "Nghi trùng box",
    "class_conflict": "Nghi xung đột lớp",
    "localization_mismatch": "Nghi vị trí/tỷ lệ box cần kiểm tra",
    "suspected_missed": "Nghi có vật bị bỏ sót (cảnh báo toàn ảnh, chưa định vị)",
}
HINT_ACTION = {
    "suspected_spurious": "Xem gần; nếu không có vật thì chọn xóa, nếu sai lớp thì đổi lớp trong CVAT.",
    "suspected_duplicate": "So với box trùng; giữ box đúng hơn, box còn lại có thể chọn xóa.",
    "class_conflict": "Kiểm tra lớp; có thể cần đổi lớp thay vì xóa.",
    "localization_mismatch": "Kiểm tra cạnh box; có thể cần chỉnh tọa độ trong CVAT thay vì xóa.",
}


def hint_explanations(box: Mapping[str, Any], all_boxes: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Vietnamese text + the rule's own evidence. Evidence re-derives only what the rule used (IoU, class)."""
    out = []
    geo = {b["box_id"]: b for b in all_boxes}
    order = {b["box_id"]: i + 1 for i, b in enumerate(all_boxes)}
    for h in box.get("review_hints", []):
        ev: Dict[str, Any] = {"reason_code": h["reason"], "rule_score": round(float(h["score"]), 3)}
        t = h["type"]
        if t == "suspected_spurious":
            ev["text"] = f"Điểm box thấp hơn ngưỡng policy (1 − p_tp = {h['score']:.2f})."
        elif t in ("suspected_duplicate", "class_conflict"):
            same = t == "suspected_duplicate"
            partners = []
            for o in all_boxes:
                if o["box_id"] == box["box_id"] or (o["class_name"] == box["class_name"]) != same:
                    continue
                iou = float(RH.iou_matrix([box["xyxy"], o["xyxy"]])[0, 1])
                if iou >= h["score"] - 1e-6:
                    partners.append({"box_id": o["box_id"], "short_id": order[o["box_id"]],
                                     "class_name": o["class_name"], "iou": round(iou, 2), "conf": o.get("conf")})
            if same:
                partners = [p for p in partners if (p["conf"] or 0) >= (box.get("conf") or 0)]
            ev["partners"] = partners
            ev["text"] = (f"Trùng cùng lớp với box #{', #'.join(str(p['short_id']) for p in partners)} (IoU {h['score']:.2f})."
                          if same else
                          f"Chồng lấn box lớp {box.get('competing_class')} (IoU {h['score']:.2f}); nhãn cạnh tranh: "
                          f"{box.get('competing_class')}.")
        elif t == "localization_mismatch":
            ev["text"] = (f"Tỷ lệ rộng/cao bất thường so với lớp {box['class_name']} (z = {h['score']:.1f})."
                          if h["reason"] == "ASPECT_OUTLIER_REVIEW" else
                          f"Box chạm biên ảnh và điểm box thấp (1 − p_tp = {h['score']:.2f}).")
        out.append({"type": t, "label": HINT_VI.get(t, t), "suggested_check": HINT_ACTION.get(t), "evidence": ev,
                    "note": "Bằng chứng của quy tắc gợi ý, không phải kết luận box sai."})
    _ = geo
    return out


def region_hint_text(h: Mapping[str, Any]) -> Dict[str, Any]:
    return {**h, "label": HINT_VI.get(h["type"], h["type"]),
            "note": "Cảnh báo toàn ảnh: thuật toán không định vị vật bị bỏ sót."}


ROUTE_VI = {"Full-assisted": "Kiểm tra nhanh", "Hybrid-assisted": "Kiểm tra tập trung",
            "Manual": "Kiểm tra đầy đủ/thủ công"}


def route_explanation(ace: Mapping[str, Any], prov: Mapping[str, Any]) -> Dict[str, Any]:
    pol = prov.get("policy") or {}
    th = pol.get("thresholds") or {}
    route = ace.get("route_proxy")
    reasons = ace.get("reasons") or []
    if "NO_BOXES_REVIEW" in reasons:
        why = "Ảnh không có detection: cần xem toàn ảnh (không hiểu điểm 0 là không cần sửa)."
    elif "UNAVAILABLE_SCORE_REVIEW" in reasons:
        why = "Ảnh không chấm được nên chuyển kiểm tra đầy đủ."
    elif ace.get("effort_score") is not None and th:
        why = (f"Tổng rủi ro {ace['effort_score']:.2f} so với ngưỡng policy t50 = {th['t50']:.2f}, "
               f"t85 = {th['t85']:.2f}.")
    else:
        why = "Không có ngưỡng policy để giải thích."
    return {"route_proxy": route, "label": ROUTE_VI.get(route, route or "—"), "why": why,
            "effort_validated": bool(pol.get("effort_validated", False)),
            "validation_note": ("Ngưỡng route chưa được kiểm chứng là dự đoán công sửa (effort_validated = false); "
                                "chỉ là thứ tự ưu tiên."),
            "decision": "review",
            "note": "Mọi tuyến vẫn cần người review; route_proxy không phải phân công job CVAT."}


# ---------------------------------------------------------------- review state and events
def set_review(store: Store, eval_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    d = store.dir(eval_id)
    iid = body.get("image_id")
    results = {r["image_id"] for r in store.results(eval_id)}
    with store.lock(eval_id):
        rv = _read_json(d / "review.json")
        if "cursor" in body:
            cur = body["cursor"]
            if cur is not None and (not isinstance(cur, dict) or cur.get("image_id") not in results):
                raise ReviewError(422, "ACE_BAD_PARAM", "cursor phải trỏ tới ảnh đã có kết quả")
            rv["cursor"] = cur
        if iid is not None:
            if iid not in results:
                raise ReviewError(404, "ACE_IMAGE_NOT_FOUND", f"Ảnh {iid} chưa có kết quả")
            img = rv["images"].setdefault(iid, {"status": "unreviewed", "boxes": {}})
            if "status" in body:
                if body["status"] not in REVIEW_STATES:
                    raise ReviewError(422, "ACE_BAD_PARAM", f"status phải thuộc {REVIEW_STATES}")
                if body["status"] == "reviewed" and body.get("confirmed_by_user") is not True:
                    raise ReviewError(422, "ACE_CONFIRM_REQUIRED", "Đánh dấu đã review cần người dùng xác nhận")
                img["status"] = body["status"]
                img["updated_at"] = _now()
            cvat_map = latest_mapping(store, eval_id).get(iid, {}) if body.get("box_decisions") else {}
            for bid, dec in (body.get("box_decisions") or {}).items():
                if dec not in BOX_DECISIONS:
                    raise ReviewError(422, "ACE_BAD_PARAM", f"quyết định box phải thuộc {BOX_DECISIONS}")
                cstate = (cvat_map.get(bid) or {}).get("state")
                if cstate == "deleted" and dec != "none":
                    raise ReviewError(409, "ACE_BOX_DELETED", f"Box {bid} đã bị xóa trên CVAT; không thể {dec}")
                if dec == "marked_delete" and cstate not in ("unmapped", "label_missing"):
                    raise ReviewError(409, "ACE_BOX_ON_CVAT", f"Box {bid} có shape CVAT ({cstate or 'chưa đồng bộ'}); "
                                      "dùng thao tác xóa có xác minh, không đánh dấu cục bộ")
                img["boxes"][bid] = dec
        _write_json(d / "review.json", rv)
    if iid is not None and ("status" in body or body.get("box_decisions")):
        _append_jsonl(d / "events.jsonl", {"ts": _now(), "type": "review_state", "image_id": iid,
                                           "status": body.get("status"), "box_decisions": body.get("box_decisions"),
                                           "source": "user_action"})
    return rv


EVENT_TYPES = ("widget_delete", "widget_undo_delete", "review_time", "widget_prelabel_import", "note")


def add_event(store: Store, eval_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    d = store.dir(eval_id)
    t = body.get("type")
    if t not in EVENT_TYPES:
        raise ReviewError(422, "ACE_BAD_PARAM", f"type phải thuộc {EVENT_TYPES}")
    op_id = body.get("op_id")
    if op_id is not None:
        if not isinstance(op_id, str) or not op_id or len(op_id) > 100:
            raise ReviewError(422, "ACE_BAD_PARAM", "op_id không hợp lệ")
    elif t in ("widget_delete", "widget_undo_delete"):
        raise ReviewError(422, "ACE_BAD_PARAM", "op_id là bắt buộc cho thao tác xóa/hoàn tác")
    ev = {"ts": _now(), "type": t, "source": "widget_action", **{k: v for k, v in body.items() if k != "type"}}
    if t == "review_time":
        s = body.get("active_seconds")
        if isinstance(s, bool) or not isinstance(s, (int, float)) or s < 0 or s > 86400:
            raise ReviewError(422, "ACE_BAD_PARAM", "active_seconds không hợp lệ")
        ev["rule"] = f"Thời gian thao tác ghi nhận; khoảng nghỉ > {IDLE_CAP_S}s chỉ tính {IDLE_CAP_S}s"
    if t in ("widget_delete", "widget_undo_delete"):
        shapes = body.get("shapes")
        need = ("id", "type", "frame", "label_id", "points")
        if not isinstance(shapes, list) or not shapes or not all(isinstance(s, dict) and all(k in s for k in need)
                                                                 for s in shapes):
            raise ReviewError(422, "ACE_BAD_PARAM", "shapes (đầy đủ shape CVAT: id, type, frame, label_id, points) là bắt buộc")
        if body.get("verified") is not True:
            raise ReviewError(422, "ACE_BAD_PARAM", "chỉ ghi nhật ký thao tác đã xác minh bằng cách đọc lại CVAT (verified=true)")
        if t == "widget_undo_delete":
            restored = body.get("restored")
            if (not isinstance(restored, list) or len(restored) != len(shapes) or
                    not all(isinstance(x, int) and not isinstance(x, bool) for x in restored) or len(set(restored)) != len(restored)):
                raise ReviewError(422, "ACE_BAD_PARAM", "restored phải nêu id mới (khác nhau) cho từng shape đã khôi phục")
    with store.lock(eval_id):
        # idempotent per op_id: a log retried after a lost response is recorded once
        for old in (_read_jsonl(d / "events.jsonl") if op_id is not None else []):
            if old.get("op_id") == op_id:
                if old["type"] != t:
                    raise ReviewError(409, "ACE_OP_CONFLICT", f"op_id {op_id} đã dùng cho {old['type']}")
                return {**old, "duplicate": True}
        _append_jsonl(d / "events.jsonl", ev)
    return ev


# ---------------------------------------------------------------- CVAT sync: mapping, observed ops, stale scores
def _shape_key(s: Mapping[str, Any]) -> str:
    keep = {k: s.get(k) for k in ("type", "frame", "label_id", "points", "rotation", "occluded", "outside",
                                   "z_order", "attributes", "group", "source", "elements")}
    return json.dumps(keep, sort_keys=True)


def _same_box(points: List[float], xyxy: List[float]) -> bool:
    return len(points) == 4 and all(abs(float(a) - float(b)) <= MATCH_TOL_PX for a, b in zip(points, xyxy))


def map_frame(boxes: List[Mapping[str, Any]], shapes: List[Mapping[str, Any]],
              label_names: Mapping[int, str]) -> Dict[str, Dict[str, Any]]:
    """One-to-one box -> shape: same label name, rectangle, every coordinate within 1 px. Anything
    ambiguous is left unmapped: writes are blocked for it (no guessing by array index)."""
    rects = [s for s in shapes if s.get("type") == "rectangle"]
    cand: Dict[str, List[int]] = {}
    for b in boxes:
        cand[b["box_id"]] = [s["id"] for s in rects
                             if label_names.get(s.get("label_id")) == b["class_name"] and float(s.get("rotation") or 0) == 0
                             and _same_box(s.get("points") or [], b["xyxy"])]
    taken: Dict[int, List[str]] = {}
    for bid, ids in cand.items():
        for sid in ids:
            taken.setdefault(sid, []).append(bid)
    out: Dict[str, Dict[str, Any]] = {}
    names = set(label_names.values())
    for b in boxes:
        ids = cand[b["box_id"]]
        if b["class_name"] not in names:
            out[b["box_id"]] = {"state": "label_missing", "shape_id": None,
                                "message": f"Job CVAT không có nhãn '{b['class_name']}'"}
        elif len(ids) == 1 and len(taken[ids[0]]) == 1:
            out[b["box_id"]] = {"state": "mapped", "shape_id": ids[0]}
        elif not ids:
            out[b["box_id"]] = {"state": "unmapped", "shape_id": None,
                                "message": "Không có shape CVAT cùng nhãn và tọa độ (±1 px)"}
        else:
            out[b["box_id"]] = {"state": "ambiguous", "shape_id": None, "candidates": ids,
                                "message": "Nhiều shape khớp; không ghi để tránh sửa nhầm"}
    return out


def cvat_sync(store: Store, eval_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    """Store a CVAT snapshot for some frames. The first snapshot of a frame is its baseline; later ones are
    compared with it to derive the *observed* operations and to mark edited boxes as stale."""
    d = store.dir(eval_id)
    job_id, version = body.get("job_id"), body.get("version")
    if not isinstance(job_id, int) or not isinstance(version, int):
        raise ReviewError(422, "ACE_BAD_PARAM", "job_id và version (int) là bắt buộc")
    labels = {int(l["id"]): l["name"] for l in body.get("labels") or [] if isinstance(l, dict) and "id" in l}
    shapes = body.get("shapes")
    frames = body.get("frames")
    if not isinstance(shapes, list) or not isinstance(frames, list) or not frames:
        raise ReviewError(422, "ACE_BAD_PARAM", "shapes và frames là bắt buộc")
    req = _read_json(d / "request.json")
    if req.get("cvat") and req["cvat"].get("job_id") not in (None, job_id):
        raise ReviewError(409, "ACE_JOB_MISMATCH", f"Lần đánh giá thuộc Job {req['cvat']['job_id']}, không phải {job_id}")
    by_frame = {r["frame"]: r for r in store.results(eval_id) if r.get("frame") is not None}
    restored = _restored_ids(d)
    out = {}
    with store.lock(eval_id):
        snaps = _read_jsonl(d / "cvat.jsonl")
        for fr in frames:
            res = by_frame.get(fr)
            if res is None:
                continue
            fshapes = [s for s in shapes if s.get("frame") == fr]
            boxes = ((res.get("score") or {}).get("ace") or {}).get("boxes") or []
            base = next((s for s in snaps if s["frame"] == fr and s["phase"] == "baseline"), None)
            if base is None:
                mapping = map_frame(boxes, fshapes, labels)
                snap = {"ts": _now(), "phase": "baseline", "job_id": job_id, "version": version, "frame": fr,
                        "image_id": res["image_id"], "shapes": fshapes, "labels": labels, "mapping": mapping,
                        "ops": []}
            else:
                ops, mapping = diff_frame(base, fshapes, labels, restored)
                snap = {"ts": _now(), "phase": body.get("phase") or "sync", "job_id": job_id, "version": version,
                        "frame": fr, "image_id": res["image_id"], "shapes": fshapes, "labels": labels,
                        "mapping": mapping, "ops": ops}
            _append_jsonl(d / "cvat.jsonl", snap)
            snaps.append(snap)
            out[res["image_id"]] = {"frame": fr, "version": version, "mapping": snap["mapping"], "ops": snap["ops"]}
    return {"eval_id": eval_id, "images": out}


def _restored_ids(d: Path) -> Dict[int, int]:
    """new shape id -> ORIGINAL baseline id, from undo events (a restored shape is not a user 'add').

    Chains resolve transitively: delete A, undo -> B, delete B, undo -> C gives {B: A, C: A}, so C is
    the baseline annotation A again (not an add, and A is not counted as deleted)."""
    out: Dict[int, int] = {}
    for ev in _read_jsonl(d / "events.jsonl"):
        if ev["type"] == "widget_undo_delete":
            for old, new in zip(ev["shapes"], ev["restored"]):
                prev = int(old["id"])
                out[int(new)] = out.get(prev, prev)
    return out


def diff_frame(base: Mapping[str, Any], shapes: List[Mapping[str, Any]], labels: Mapping[int, str],
               restored: Mapping[int, int]) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    old = {s["id"]: s for s in base["shapes"]}
    new = {}
    for s in shapes:
        sid = restored.get(s["id"], s["id"])
        new[sid] = {**s, "id": sid, "current_id": s["id"]}
    ops = []
    for sid, s in old.items():
        if sid not in new:
            ops.append({"op": "delete", "shape_id": sid, "label": labels.get(s.get("label_id")) or base["labels"].get(
                str(s.get("label_id"))), "before": s})
            continue
        n = new[sid]
        if n.get("label_id") != s.get("label_id"):
            ops.append({"op": "relabel", "shape_id": sid, "from": labels.get(s.get("label_id")),
                        "to": labels.get(n.get("label_id"))})
        if n.get("points") != s.get("points") or n.get("rotation") != s.get("rotation"):
            ops.append({"op": "geometry", "shape_id": sid, "before": s.get("points"), "after": n.get("points")})
        if n.get("attributes") != s.get("attributes") or n.get("occluded") != s.get("occluded"):
            ops.append({"op": "attributes", "shape_id": sid})
    for sid, n in new.items():
        if sid not in old:
            ops.append({"op": "add", "shape_id": n["current_id"], "label": labels.get(n.get("label_id")),
                        "points": n.get("points"), "scored": False})
    by_shape = {}
    for op in ops:
        by_shape.setdefault(op["shape_id"], []).append(op["op"])
    mapping = {}
    for bid, m in base["mapping"].items():
        m = dict(m)
        if m["state"] == "mapped":
            kinds = by_shape.get(m["shape_id"], [])
            if "delete" in kinds:
                m["state"] = "deleted"
            elif "relabel" in kinds:
                m["state"] = "relabeled"
            elif "geometry" in kinds:
                m["state"] = "geometry_changed"
            if m["shape_id"] in new:
                m["current_shape_id"] = new[m["shape_id"]]["current_id"]
        mapping[bid] = m
    mapping["_added"] = [{"shape_id": op["shape_id"], "label": op["label"], "points": op["points"],
                          "type": new[op["shape_id"]]["type"], "rotation": new[op["shape_id"]].get("rotation", 0),
                          "status": "Đã sửa thủ công/chưa chấm lại"} for op in ops if op["op"] == "add"]
    return ops, mapping


def latest_mapping(store: Store, eval_id: str) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for s in _read_jsonl(store.dir(eval_id) / "cvat.jsonl"):
        out[s["image_id"]] = {**s["mapping"], "_version": s["version"], "_frame": s["frame"],
                              "_shapes": {str(shape["id"]): shape for shape in s.get("shapes", [])},
                              "_labels": {str(k): v for k, v in s.get("labels", {}).items()},
                              "_changed": bool(s.get("ops"))}
    return out


def removed_counts(store: Store, eval_id: str, review: Optional[Mapping[str, Any]] = None) -> Dict[str, int]:
    """Boxes no longer current per image: deleted on CVAT (observed) or marked removed (local prediction only)."""
    review = review or store.review(eval_id)
    mapping = latest_mapping(store, eval_id)
    out: Dict[str, int] = {}
    for iid in set(mapping) | set((review.get("images") or {})):
        m = mapping.get(iid, {})
        dec = ((review.get("images") or {}).get(iid) or {}).get("boxes") or {}
        ids = {k for k, v in m.items() if not k.startswith("_") and isinstance(v, dict) and v.get("state") == "deleted"}
        ids |= {k for k, v in dec.items() if v == "marked_delete"}
        out[iid] = len(ids)
    return out


def stale_images(store: Store, eval_id: str) -> Dict[str, bool]:
    out = {}
    for iid, m in latest_mapping(store, eval_id).items():
        out[iid] = any(isinstance(v, dict) and v.get("state") in ("deleted", "relabeled", "geometry_changed")
                       for k, v in m.items() if not k.startswith("_")) or bool(m.get("_added"))
    return out


def work_log(store: Store, eval_id: str) -> Dict[str, Any]:
    """Observed operations (latest CVAT snapshot vs baseline) + widget actions. Never inferred."""
    d = store.dir(eval_id)
    latest: Dict[int, Mapping[str, Any]] = {}
    for s in _read_jsonl(d / "cvat.jsonl"):
        latest[s["frame"]] = s
    events = _read_jsonl(d / "events.jsonl")
    per_image = {}
    totals = {"delete": 0, "add": 0, "relabel": 0, "geometry": 0, "attributes": 0}
    for fr, s in sorted(latest.items()):
        counts = {k: sum(1 for o in s["ops"] if o["op"] == k) for k in totals}
        for k, v in counts.items():
            totals[k] += v
        per_image[s["image_id"]] = {"frame": fr, "version": s["version"], "ops": counts, "observed_at": s["ts"]}
    secs = sum(float(e["active_seconds"]) for e in events if e["type"] == "review_time")
    rv = store.review(eval_id)
    return {
        "eval_id": eval_id,
        "observed_ops": totals, "per_image": per_image,
        "widget_actions": {t: sum(1 for e in events if e["type"] == t) for t in EVENT_TYPES},
        "n_images_synced": len(latest),
        "n_images_reviewed": sum(1 for v in rv["images"].values() if v.get("status") == "reviewed"),
        "recorded_active_seconds": round(secs, 1),
        "notes": [
            "Thao tác quan sát được = so ảnh chụp annotation CVAT sau review với ảnh chụp ban đầu của frame; "
            "chỉ có cho frame đã đồng bộ.",
            "Shape khôi phục bằng Hoàn tác của widget không bị tính là thêm mới.",
            "Đây là thao tác thực tế của người dùng, không phải edit target do matcher tính từ GT.",
            f"Thời gian là thời gian thao tác ghi nhận (khoảng nghỉ > {IDLE_CAP_S}s tính {IDLE_CAP_S}s), "
            "không phải thời gian công sửa dự đoán.",
            "Dữ liệu review không tự được coi là GT đã nghiệm thu; không dùng để huấn luyện lại hay đổi policy.",
        ] + ([] if latest else ["Chưa có ảnh chụp CVAT nào: chưa ghi nhận được thao tác."]),
    }


# ---------------------------------------------------------------- label report
def label_report(store: Store, eval_id: str) -> Dict[str, Any]:
    results = store.results(eval_id)
    prov = _read_json(store.dir(eval_id) / "provenance.json")
    classes: Dict[str, Dict[str, Any]] = {}
    for r in results:
        ace = ((r.get("score") or {}).get("ace") or {})
        seen = set()
        for b in ace.get("boxes") or []:
            c = classes.setdefault(b["class_name"], {"n_images": 0, "n_boxes": 0, "n_scored": 0, "n_flagged": 0,
                                                     "hints": {t: 0 for t in HINT_TYPES}})
            if b["class_name"] not in seen:
                c["n_images"] += 1
                seen.add(b["class_name"])
            c["n_boxes"] += 1
            if b.get("p_tp") is not None:
                c["n_scored"] += 1
            types = {h["type"] for h in b.get("review_hints", [])}
            if types:
                c["n_flagged"] += 1
            for t in types:
                c["hints"][t] += 1
    rows = []
    for name, c in sorted(classes.items()):
        n = c["n_scored"]
        rows.append({"class_name": name, **c,
                     "rates": {t: (None if n == 0 else c["hints"][t] / n) for t in HINT_TYPES},
                     "flagged_rate": None if n == 0 else c["n_flagged"] / n,
                     "denominator": "box đã chấm điểm của lớp",
                     "low_evidence": n < LOW_EVIDENCE_N,
                     "risk_kinds": {"spurious": c["hints"]["suspected_spurious"] + c["hints"]["suspected_duplicate"],
                                    "class_confusion": c["hints"]["class_conflict"],
                                    "geometry": c["hints"]["localization_mismatch"]}})
    n_no_det = sum(1 for r in results if r["status"] == "no_detection")
    return {
        "eval_id": eval_id, "kind": "no_gt_hints",
        "title": "Nhãn nghi yếu / có rủi ro (không có GT)",
        "scope": {"images": len(results), "policy_id": (prov.get("policy") or {}).get("policy_id"),
                  "checkpoint_sha256": (prov.get("detector") or {}).get("checkpoint_sha256")},
        "classes": rows,
        "missed": {"images_no_detection": n_no_det,
                   "note": "Bỏ sót chỉ có cảnh báo toàn ảnh (ảnh không có detection); không suy ra recall hay "
                           "số vật bị bỏ sót của Pool từ các box đã vẽ."},
        "notes": [f"Bằng chứng ít khi n < {LOW_EVIDENCE_N} box đã chấm.",
                  "Box thừa/trùng, nhầm lớp và hình học được tách riêng; một box có thể có nhiều gợi ý nhưng chỉ "
                  "tính một lần trong n_flagged.",
                  "Đây là tỷ lệ gợi ý review, không phải tỷ lệ lỗi đã xác nhận."],
        "gt_reports": gt_reports(store.repo_root, prov.get("profile")),
    }


def gt_reports(repo_root: Path, profile_name: Optional[str]) -> List[Dict[str, Any]]:
    """Reports scored against GT, listed in the profile, shown with their dataset/checkpoint/scope."""
    prof = next((p for p in load_profiles(repo_root) if p.get("name") == profile_name), None)
    out = []
    for item in (prof or {}).get("gt_reports", []):
        path = _profile_path(repo_root, item.get("path"), "gt_reports.path")
        entry = {"scope": item.get("scope"), "purpose": item.get("purpose"), "path": str(path),
                 "available": path.is_file()}
        if path.is_file():
            data = _read_json(path)
            entry["schema_version"] = data.get("schema_version")
            entry["round_id"] = data.get("round_id")
            entry["policy_id"] = data.get("policy_id")
            if data.get("schema_version") == "m31.ace.class_report.v1":
                entry["n_images"] = data.get("n_images")
                entry["header"] = data.get("header")
                entry["classes"] = {c: {k: {f: v.get(f) for f in ("k", "n", "rate", "status", "reason")}
                                        for k, v in row.get("kinds", {}).items()}
                                    for c, row in data.get("classes", {}).items()}
            elif data.get("schema_version") == "m31.ace.test_eval.v1":
                entry["n_images"] = data.get("n_test_images")
                entry["spearman_effort_bfull"] = (data.get("spearman") or {}).get("effort_score", {}).get("B_full")
                entry["q11"] = data.get("q11")
                entry["routing_table"] = data.get("routing_table")
                entry["hint_precision"] = {k: v.get("precision") for k, v in (data.get("review_hints_vs_ops") or {}).items()
                                           if isinstance(v, dict)}
                entry["ece_note"] = "Hiệu chỉnh p_tp đo trên Test độc lập"
                entry["p_tp_brier"] = {k: (data.get("p_tp_calibration") or {}).get(k)
                                       for k in ("brier_p_tp", "brier_raw_conf")}
        out.append(entry)
    return out


# ---------------------------------------------------------------- export
CSV_FIELDS = ("eval_id", "image_id", "frame", "image_status", "route_proxy", "effort_score", "quality_score",
              "box_id", "class_name", "conf", "p_tp", "score_100", "review_hints", "competing_class",
              "x1", "y1", "x2", "y2")


def export(store: Store, eval_id: str, part: str, fmt: str) -> Tuple[str, str, str]:
    """-> (filename, media type, text). part: pre | events | post | report."""
    d = store.dir(eval_id)
    if part == "correction" and fmt == "json":
        return f"ace_{eval_id}_correction.json", "application/json", json.dumps(correction_summary(store, eval_id), ensure_ascii=False, indent=2)
    if part == "pre":
        if fmt == "jsonl":
            return f"ace_{eval_id}_truoc_sua.jsonl", "application/x-ndjson", (d / "results.jsonl").read_text(encoding="utf-8")
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(CSV_FIELDS)
            for r in store.results(eval_id):
                ace = ((r.get("score") or {}).get("ace") or {})
                base = [eval_id, r["image_id"], r.get("frame"), r["status"], ace.get("route_proxy"),
                        ace.get("effort_score"), (r.get("score") or {}).get("quality_score")]
                boxes = ace.get("boxes") or []
                if not boxes:
                    w.writerow(base + [""] * (len(CSV_FIELDS) - len(base)))
                for b in boxes:
                    p = b.get("p_tp")
                    w.writerow(base + [b["box_id"], b["class_name"], b.get("conf"), p,
                                       None if p is None else int(round(p * 100)),
                                       ";".join(h["type"] for h in b.get("review_hints", [])),
                                       b.get("competing_class"), *b["xyxy"]])
            return f"ace_{eval_id}_truoc_sua.csv", "text/csv", buf.getvalue()
    if part == "events" and fmt == "jsonl":
        lines = [json.dumps({"kind": "widget_or_review_event", **e}, ensure_ascii=False)
                 for e in _read_jsonl(d / "events.jsonl")]
        lines += [json.dumps({"kind": "cvat_snapshot", **{k: s[k] for k in ("ts", "phase", "job_id", "version",
                                                                            "frame", "image_id", "ops")}},
                             ensure_ascii=False) for s in _read_jsonl(d / "cvat.jsonl")]
        return f"ace_{eval_id}_thao_tac.jsonl", "application/x-ndjson", "\n".join(lines) + ("\n" if lines else "")
    if part == "post" and fmt == "jsonl":
        latest: Dict[str, Any] = {}
        for s in _read_jsonl(d / "cvat.jsonl"):
            latest[s["image_id"]] = s
        rv = store.review(eval_id)
        lines = []
        for r in store.results(eval_id):
            s = latest.get(r["image_id"])
            lines.append(json.dumps({"image_id": r["image_id"], "frame": r.get("frame"),
                                     "review": rv["images"].get(r["image_id"], {"status": "unreviewed"}),
                                     "annotation_version": s and s["version"],
                                     "shapes_after": s and s["shapes"],
                                     "box_state": s and s["mapping"]}, ensure_ascii=False))
        return f"ace_{eval_id}_sau_sua.jsonl", "application/x-ndjson", "\n".join(lines) + "\n"
    if part == "ops" and fmt == "jsonl":
        # Full/Hybrid/Manual per image from the same decision source as the screen (and its saved draft)
        from autocvat.services import ace_review_ops as OPSR
        rv = store.review(eval_id)
        maps = latest_mapping(store, eval_id)
        stale = stale_images(store, eval_id)
        lines = []
        for r in store.results(eval_id):
            iid = r["image_id"]
            dec = OPSR.decision(store, eval_id, r, maps.get(iid, {}), image_stale=bool(stale.get(iid)))
            dr = OPSR.draft_state((rv.get("images") or {}).get(iid) or {}, dec, maps.get(iid, {}))
            lines.append(json.dumps({
                "schema_version": "m31.ace.review_ops_export.v1", "eval_id": eval_id, "image_id": iid, "frame": r.get("frame"),
                "suggested_route": dec["route"], "recommendation": dec["recommendation"]["status"],
                "reason_codes": [x["code"] for x in dec["reasons"]], "policy": dec["policy"], "decision_id": dec["decision_id"],
                "score_source": dec["score_source"]["status"], "estimates_pre_filter": dec["estimates"]["values"],
                "boxes": [{k: b[k] for k in ("box_id", "class_name", "p_tp", "decision", "reason_codes")} for b in dec["boxes"]],
                "draft": {"route": dr["route"], "saved": dr["saved"], "override": dr.get("override", False),
                          "override_reason": dr.get("override_reason"), "sent_box_ids": dr["sent_box_ids"],
                          "unused_box_ids": dr["unused_box_ids"]}}, ensure_ascii=False))
        return f"ace_{eval_id}_full_hybrid_manual.jsonl", "application/x-ndjson", "\n".join(lines) + ("\n" if lines else "")
    if part == "report" and fmt == "md":
        return f"ace_{eval_id}_bao_cao.md", "text/markdown", report_markdown(store, eval_id)
    raise ReviewError(422, "ACE_BAD_PARAM", "part/format hợp lệ: pre jsonl|csv, events jsonl, post jsonl, ops jsonl, report md")


def _f(v: Any, nd: int = 2) -> str:
    return "—" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def report_markdown(store: Store, eval_id: str) -> str:
    st = store.status(eval_id)
    prov = st["provenance"]
    q = queue(store, eval_id, {"page_size": 10})
    rep = label_report(store, eval_id)
    work = work_log(store, eval_id)
    det, pol, sc = prov.get("detector") or {}, prov.get("policy") or {}, prov.get("scorer") or {}
    L = [f"# Báo cáo ACE · lần đánh giá {eval_id}", "",
         "## Nguồn", f"- Detector/checkpoint: `{det.get('detector_id')}` · run `{det.get('run_id')}` · round "
         f"{det.get('round_id')} · sha `{str(det.get('checkpoint_sha256'))[:12]}`",
         f"- Bộ chấm: `{sc.get('estimator_id')}` ({sc.get('feature_mode')}), CLC sha `{str(sc.get('clc_params_sha256'))[:12]}`",
         f"- Policy: `{pol.get('policy_id')}` · effort_validated = {pol.get('effort_validated')}",
         f"- Thời điểm đánh giá: {st['created_at']} · nguồn: {prov.get('source')}",
         f"- Phiên bản annotation CVAT lúc đánh giá: {prov.get('cvat_annotation_version')}", "",
         "## Tiến độ", f"- Trạng thái: {st['state']} · {st['processed']}/{st['total']} ảnh",
         f"- Theo trạng thái: {q['totals']['by_status']}", f"- Box: {q['totals']['boxes']} "
         f"(đã chấm {q['totals']['boxes_scored']}) · review: {q['totals']['review']}", "",
         "## 10 ảnh đầu hàng đợi (route → tổng rủi ro)", "| ảnh | frame | trạng thái | tuyến | tổng rủi ro | chất lượng TB | box gợi ý |",
         "|---|---|---|---|---|---|---|"]
    for r in q["rows"]:
        L.append(f"| {r['image_id']} | {_f(r['frame'])} | {r['status']} | {ROUTE_VI.get(r['route_proxy'], '—')} | "
                 f"{_f(r['effort_score'])} | {_f(r['quality_score'])} | {r['n_review_boxes']} |")
    L += ["", "## Nhãn nghi yếu / có rủi ro (không có GT)", "| lớp | ảnh | box | đã chấm | thừa/trùng | nhầm lớp | hình học | bằng chứng |",
          "|---|---|---|---|---|---|---|---|"]
    for c in rep["classes"]:
        n = c["n_scored"] or 1
        rk = c["risk_kinds"]
        L.append(f"| {c['class_name']} | {c['n_images']} | {c['n_boxes']} | {c['n_scored']} | "
                 f"{rk['spurious']} ({rk['spurious']/n:.0%}) | {rk['class_confusion']} ({rk['class_confusion']/n:.0%}) | "
                 f"{rk['geometry']} ({rk['geometry']/n:.0%}) | {'ít' if c['low_evidence'] else 'đủ'} |")
    L += [f"- Ảnh không có detection (cảnh báo bỏ sót toàn ảnh): {rep['missed']['images_no_detection']}"] + \
         [f"- {n}" for n in rep["notes"]] + ["", "## Kết quả đối chiếu GT (đã tính sẵn)"]
    for g in rep["gt_reports"]:
        L.append(f"- **{g.get('scope')}** ({g.get('purpose')}): `{g.get('path')}` · round {g.get('round_id')} · "
                 f"{g.get('n_images')} ảnh" + (f" · ρ(effort, B_full) = {_f(g['spearman_effort_bfull'].get('rho'), 3)}"
                                              if g.get("spearman_effort_bfull") else ""))
    L += ["", "## Thao tác review ghi nhận", f"- Thao tác quan sát được: {work['observed_ops']}",
          f"- Hành động widget: {work['widget_actions']}", f"- Ảnh đã review: {work['n_images_reviewed']}",
          f"- Thời gian thao tác ghi nhận: {work['recorded_active_seconds']} s"] + [f"- {n}" for n in work["notes"]]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- detector output (no pre-NMS support)
def score_detector_output(rt: Runtime, body: Mapping[str, Any], model_sha: Optional[str]) -> Dict[str, Any]:
    """Prediction made by the generic /predict (any model/config). It is never scored: CLC count_conf needs
    pre_nms_count with the S1 definition, and a count sent by the client has no provenance (unknown method,
    config, checkpoint). New images are scored only by POST /m31/ace/live/score, which runs the profile's own
    checkpoint and the validated extractor on the server."""
    boxes = body.get("boxes") or []
    reasons = []
    if model_sha != rt.policy.get("checkpoint_sha256"):
        reasons.append({"code": "CHECKPOINT_MISMATCH",
                        "message": f"Model vừa chạy ({str(model_sha)[:12]}) không phải checkpoint của policy "
                                   f"({str(rt.policy.get('checkpoint_sha256'))[:12]}); CLC không áp dụng được."})
    if rt.model.feature_mode == "count_conf":
        if any(b.get("pre_nms_count") is None for b in boxes):
            reasons.append({"code": PS.REASON_COUNT_MISSING,
                            "message": "/predict không xuất pre_nms_count; CLC count_conf cần đặc trưng này. Không tự bịa đầu vào."})
        else:
            reasons.append({"code": "PRE_NMS_COUNT_UNTRUSTED",
                            "message": "pre_nms_count do client gửi không có nguồn gốc (phương pháp/cấu hình/checkpoint) nên không dùng; "
                                       "chấm ảnh mới qua 'Chấm ảnh mới' (POST /m31/ace/live/score)."})
    return {"status": "unavailable", "label": "Chưa có điểm", "reasons": reasons, "boxes": [],
            "live_endpoint": "/m31/ace/live/score"}


# ---------------------------------------------------------------- new images (not in S1): live pre-label + scoring
LIVE_SUBDIR = Path("runs") / "ace_live"


def live_info(rt: Runtime) -> Dict[str, Any]:
    """Cached per Runtime (a Runtime is rebuilt when any profile input changes). Weights/report file changes are
    caught by their own sha check inside LP.live_status and again before every pass."""
    if getattr(rt, "_live", None) is None:
        rt._live = LP.live_status(rt.root, rt.profile, rt.manifest,
                                  sha256_file(rt.s1_path), rt.clc_sha)
    return rt._live


def score_live(rt: Runtime, body: Mapping[str, Any], *, repo_root: Path, loader=None) -> Dict[str, Any]:
    """Run the profile's checkpoint on an uploaded image, extract pre_nms_count with the validated extractor,
    then score with the SAME CLC/policy/correction estimator. Never reads GT, never reuses S1 scores, never
    writes into the S1/PAL5 bundle. Unavailable inputs -> status 'unavailable' with reasons, no number."""
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as exc:
        raise ReviewError(400, "GROUND_TRUTH_FORBIDDEN", str(exc)) from exc
    info = live_info(rt)
    base = {"schema_version": "m31.ace.live_score.v1", "profile": rt.profile.get("name"),
            "extractor": {k: info.get(k) for k in ("status", "extractor_id", "extractor_version", "variant",
                                                    "weights_sha256", "validation_report_sha256", "validation")},
            "acceptance": "chưa nghiệm thu trên CVAT thật"}
    if info["status"] != "available":
        return {**base, "status": "unavailable", "label": "Chưa có điểm", "reasons": info["reasons"], "boxes": [],
                "record": None, "result": None}
    try:
        data, image = LP.decode_image(body.get("image_base64"))
        sha = LP.sha256_bytes(data)
        name = body.get("name")
        image_id = image_id_from_name(name) if isinstance(name, str) and name else "live_" + sha[:16]
        if not re.fullmatch(r"[^\\/\x00]{1,200}", image_id):
            raise LP.LiveError("LIVE_BAD_NAME", "Tên ảnh không hợp lệ")
        mapping = rt.manifest["extensions"]["p1"]["detector_class_mapping"]
        detector = (loader or LP.load_detector)(Path(info["weights_path"]), rt.manifest["weights_sha256"], mapping)
        if not LP._DETECT_LOCK.acquire(blocking=False):
            raise LP.LiveError("LIVE_BUSY", "Đang chấm ảnh khác; đợi rồi thử lại", 409)
        try:
            extraction = LP.extract(detector, image, rt.manifest, info["variant"])
        finally:
            LP._DETECT_LOCK.release()
    except LP.LiveError as exc:
        raise ReviewError(exc.status, exc.code, exc.message) from exc
    except ReviewError:
        raise
    except Exception as exc:  # detector/runtime failure: report, never substitute
        raise ReviewError(500, "LIVE_DETECTOR_FAILED", f"Detector lỗi: {type(exc).__name__}: {exc}") from exc
    h, w = image.shape[:2]
    ident = LP.extractor_identity(rt.manifest, info["variant"])
    record = LP.build_record(rt.manifest, image_id, data, w, h, extraction, ident, info["validation_report_sha256"])
    result = _score_record(rt, record, {"round_id": set(), "weights_sha256": set(), "run_id": set()})
    s1 = rt.record(image_id)
    in_s1 = None if s1 is None else {"same_bytes": s1.get("image_sha256") == sha,
                                     "note": "Ảnh trùng tên có trong S1; điểm ở đây tính lại từ lượt detector mới, không lấy từ S1."}
    out = {**base, "status": result["status"], "image_id": image_id, "image_sha256": sha,
           "image_width": w, "image_height": h, "record": record, "result": result, "in_s1": in_s1,
           "reasons": [result["error"]] if result.get("error") else [],
           "semantics": {"conf": "confidence của detector", "p_tp": "CLC (uncalibrated): P(box khớp GT cùng lớp IoU≥0,5)",
                         "correction": "số thao tác kỳ vọng từ correction estimator (phát triển trên Calib)",
                         "effort_validated": bool(rt.policy.get("effort_validated", False))},
           "created_at": _now()}
    d = Path(repo_root) / LIVE_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    _write_json(d / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{sha[:12]}.json", out)
    return out
