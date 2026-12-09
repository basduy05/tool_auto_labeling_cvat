"""Expected T-04 edit units from a trusted, JSON-only fitted artifact.

CLC TP probabilities and T-04 dispositions have different targets. This module
never interprets 1-p_tp as delete probability, nor hint counts as edit counts.
GT access and optimization belong to the separate offline training module.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from m31_core.guards import reject_ground_truth

SCHEMA = "m31.correction.estimator.v1"
OUTPUT_SCHEMA = "m31.correction.estimate.v1"
FEATURE_VERSION = "s1_geometry_counts_v1"
MATCHER = "t04_primary_snapshot:pair0.50:keep0.75"
OUTCOMES = ("TP", "delete", "relabel", "resize", "both")
METRICS = ("delete_boxes", "edited_boxes", "relabel_operations", "resize_operations",
           "both_boxes", "add_boxes", "visible_edit_units", "total_edit_units")
BOX_BASE = ("conf", "log1p_pre_nms_count", "count_present", "x", "y", "width", "height",
            "area", "log_aspect", "touches_edge", "log1p_n_predictions")
IMAGE_BASE = ("log1p_n_predictions", "no_detection", "mean_conf", "conf_present", "std_conf",
              "mean_area", "small_fraction", "mean_log_count", "count_present", "log_aspect_image")


class CorrectionError(ValueError):
    pass


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                                    allow_nan=False).encode("utf-8")).hexdigest()


def file_sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(manifest, clc_sha):
    return {"checkpoint_sha256": manifest.get("weights_sha256"), "round_id": manifest.get("round_id"),
            "class_mapping_id": manifest.get("class_mapping_id"), "class_names": manifest.get("class_names"),
            "inference_config_sha256": digest(manifest.get("inference_config", {})), "clc_params_sha256": clc_sha}


def unavailable(reason, *, status="unavailable", source=None):
    return {"schema_version": OUTPUT_SCHEMA, "status": status, "reason": reason, "source": source,
            "unit": "t04_edit_unit", "estimates": {k: None for k in METRICS}, "boxes": [],
            "component_status": dict.fromkeys(METRICS, "unavailable"),
            "n_predictions": None, "n_supported_predictions": 0, "n_excluded_predictions": None,
            "interval": None, "interval_status": "not_supported", "reference": "not_read_at_runtime",
            "note": "Số kỳ vọng, không phải lỗi chắc chắn, số lần bấm chuột hoặc số phút."}


def feature_names(classes):
    return (list(BOX_BASE) + ["class:" + c for c in classes],
            list(IMAGE_BASE) + ["log1p_class_count:" + c for c in classes])


def features(record, classes):
    """Finite features from S1 only; missing count/conf have explicit masks."""
    reject_ground_truth(record)
    w, h = float(record.get("image_width", 0)), float(record.get("image_height", 0))
    if not math.isfinite(w + h) or min(w, h) <= 0:
        raise CorrectionError("Thiếu kích thước ảnh hợp lệ")
    boxes = record.get("boxes", [])
    if not isinstance(boxes, list):
        raise CorrectionError("boxes phải là danh sách")
    rows, accepted, excluded, confs, areas, counts = [], [], [], [], [], []
    class_count = dict.fromkeys(classes, 0)
    seen = set()
    for b in boxes:
        if not isinstance(b, dict):
            raise CorrectionError("Prediction phải là JSON object")
        bid = b.get("box_id")
        if not isinstance(bid, str) or not bid or bid in seen:
            raise CorrectionError("box_id thiếu hoặc trùng trong ảnh")
        seen.add(bid)
        try:
            x1, y1, x2, y2 = map(float, b["xyxy"])
            if not all(map(math.isfinite, (x1, y1, x2, y2))) or not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
                raise ValueError()
            cls = b["class_name"]
            if cls not in class_count:
                raise ValueError()
            conf = float(b["conf"])
            if not math.isfinite(conf) or not 0 <= conf <= 1:
                raise ValueError()
            cnt = b.get("pre_nms_count")
            if cnt is not None and (isinstance(cnt, bool) or not isinstance(cnt, (int, float)) or not math.isfinite(cnt) or cnt < 0):
                raise ValueError()
        except (KeyError, ValueError, TypeError):
            excluded.append(bid)
            continue
        bw, bh = (x2 - x1) / w, (y2 - y1) / h
        area = bw * bh
        log_count = math.log1p(cnt) if cnt is not None else 0.0
        rows.append([conf, log_count, float(cnt is not None), x1 / w, y1 / h, bw, bh, area,
                     math.log(bw / bh), float(x1 <= 1 or y1 <= 1 or x2 >= w - 1 or y2 >= h - 1),
                     math.log1p(len(boxes))] + [float(cls == c) for c in classes])
        accepted.append(bid); confs.append(conf); areas.append(area)
        if cnt is not None:
            counts.append(log_count)
        class_count[cls] += 1
    mean = lambda x: float(np.mean(x)) if x else 0.0
    image = [math.log1p(len(boxes)), float(not boxes), mean(confs), float(bool(confs)),
             float(np.std(confs)) if confs else 0.0, mean(areas), mean([a < 0.0025 for a in areas]),
             mean(counts), float(bool(counts)), math.log(w / h)]
    image += [math.log1p(class_count[c]) for c in classes]
    if not np.isfinite(rows).all() or not np.isfinite(image).all():
        raise CorrectionError("Feature không hữu hạn")
    return np.asarray(rows, dtype=float).reshape(len(rows), len(BOX_BASE) + len(classes)), np.asarray(image), accepted, excluded


def aggregate(probabilities, expected_add):
    """Mutually exclusive T-04 dispositions. both is one edited box, two units."""
    p = np.asarray(probabilities, dtype=float).reshape(-1, len(OUTCOMES))
    if not np.isfinite(p).all() or (p < 0).any() or (p > 1).any() or (len(p) and not np.allclose(p.sum(axis=1), 1)):
        raise CorrectionError("Xác suất disposition không hợp lệ")
    _, delete, relabel, resize, both = p.sum(axis=0)
    add = expected_add
    if add is not None and (not math.isfinite(add) or add < 0):
        raise CorrectionError("Số add kỳ vọng không hợp lệ")
    visible = float(delete + relabel + resize + 2 * both)
    return {"delete_boxes": float(delete), "edited_boxes": float(relabel + resize + both),
            "relabel_operations": float(relabel + both), "resize_operations": float(resize + both),
            "both_boxes": float(both), "add_boxes": add, "visible_edit_units": visible,
            "total_edit_units": None if add is None else visible + add}


class CorrectionEstimator:
    def __init__(self, artifact, expected_identity):
        if not isinstance(artifact, dict):
            raise CorrectionError("Artifact phải là JSON object")
        self.data = artifact
        if artifact.get("schema_version") != SCHEMA:
            raise CorrectionError("Sai schema correction estimator")
        if artifact.get("artifact_id") != digest({k: v for k, v in artifact.items() if k != "artifact_id"}):
            raise CorrectionError("artifact_id không khớp nội dung")
        if artifact.get("identity") != expected_identity:
            raise CorrectionError("Correction artifact không khớp checkpoint/round/CLC/class mapping/config inference")
        if artifact.get("matcher") != MATCHER or artifact.get("feature_version") != FEATURE_VERSION:
            raise CorrectionError("Sai matcher hoặc feature version")
        self.classes = artifact["identity"]["class_names"]
        if (not isinstance(self.classes, list) or not self.classes or
                any(not isinstance(c, str) or not c for c in self.classes) or len(set(self.classes)) != len(self.classes)):
            raise CorrectionError("class_names không hợp lệ")
        if not isinstance(artifact.get("training", {}), dict) or not isinstance(artifact.get("validation"), dict):
            raise CorrectionError("Metadata training/validation không hợp lệ")
        bf, imf = feature_names(self.classes)
        if artifact.get("box_features") != bf or artifact.get("image_features") != imf:
            raise CorrectionError("Sai thứ tự feature")
        box = artifact.get("box_model")
        if box is not None:
            if not isinstance(box, dict) or box.get("kind") != "softmax_t04" or box.get("outcomes") != list(OUTCOMES):
                raise CorrectionError("Sai disposition classifier")
            self._check_linear(box, len(bf), len(OUTCOMES))
        add = artifact.get("add_model")
        if add is not None:
            if not isinstance(add, dict) or add.get("kind") != "poisson_log_link":
                raise CorrectionError("Sai mô hình add")
            self._check_linear(add, len(imf), 1)
        if artifact.get("validation", {}).get("status") != "development_calib_only":
            raise CorrectionError("Artifact phải khai báo kết quả phát triển trên Calib; không tự nhận Test đã kiểm chứng")

    @staticmethod
    def _check_linear(model, nfeatures, nout):
        try:
            mean = np.asarray(model["mean"], dtype=float)
            scale = np.asarray(model["scale"], dtype=float)
            coef = np.asarray(model["coef"], dtype=float)
            intercept = np.asarray(model["intercept"], dtype=float)
            if mean.shape != (nfeatures,) or scale.shape != (nfeatures,) or coef.shape != (nout, nfeatures) or intercept.shape != (nout,):
                raise ValueError()
            if not all(np.isfinite(a).all() for a in (mean, scale, coef, intercept)) or (scale <= 0).any():
                raise ValueError()
        except (KeyError, TypeError, ValueError) as exc:
            raise CorrectionError("Tham số mô hình không hợp lệ") from exc

    @classmethod
    def load(cls, path, expected_identity):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")), expected_identity)

    def description(self):
        return {"artifact_id": self.data["artifact_id"], "schema_version": SCHEMA,
                "validation_status": "development_calib_only", "matcher": MATCHER,
                "training": self.data.get("training"), "validation": self.data["validation"],
                "note": "Đang phát triển; Calib không phải kiểm chứng độc lập. Không dùng Test cũ để tối ưu lặp."}

    @staticmethod
    def _linear(model, x):
        return ((x - np.asarray(model["mean"])) / np.asarray(model["scale"])) @ np.asarray(model["coef"]).T + np.asarray(model["intercept"])

    def predict(self, record):
        reject_ground_truth(record)
        if record.get("weights_sha256") != self.data["identity"]["checkpoint_sha256"] or record.get("round_id") != self.data["identity"]["round_id"]:
            raise CorrectionError("S1 không thuộc correction estimator này")
        x, image, ids, excluded = features(record, self.classes)
        out = unavailable("Chưa có đủ mô hình thành phần", status="partial", source=self.description())
        out.update(n_predictions=len(record.get("boxes", [])), n_supported_predictions=len(ids),
                   n_excluded_predictions=len(excluded), excluded_box_ids=excluded)
        box_model, add_model = self.data.get("box_model"), self.data.get("add_model")
        add = None
        unseen_empty = not record.get("boxes") and not self.data.get("training", {}).get("n_no_detection_images", 0)
        if add_model and not unseen_empty:
            log_mean = float(self._linear(add_model, image)[0])
            if not math.isfinite(log_mean) or not -40 <= log_mean <= 30:
                return {**out, "status": "unavailable", "reason": "Ngoài miền số của mô hình add; không gán 0"}
            add = math.exp(log_mean)
        if box_model:
            logits = self._linear(box_model, x)
            if not np.isfinite(logits).all():
                raise CorrectionError("Ngoài miền số của classifier disposition")
            if len(logits):
                logits -= logits.max(axis=1, keepdims=True)
            p = np.exp(logits)
            if len(p):
                p /= p.sum(axis=1, keepdims=True)
            estimates = aggregate(p, add)
            out["boxes"] = [{"box_id": bid, "probabilities": dict(zip(OUTCOMES, map(float, values))),
                             "target": MATCHER} for bid, values in zip(ids, p)]
            out["estimates"] = estimates
            if excluded:
                out["estimates"]["total_edit_units"] = None
                out.update(status="partial", reason="Có prediction ngoài phạm vi/không hợp lệ; số hiển thị chỉ cho phần hỗ trợ")
            elif add is not None:
                out.update(status="available", reason="Ước lượng phát triển trên Calib, chưa kiểm chứng tổng quát")
            else:
                out["reason"] = ("Chưa có ảnh không detection trong L để hỗ trợ nhóm này; không gán add=0" if unseen_empty else
                                 "Chỉ ước lượng phần box hiện có; thiếu mô hình đếm add")
        else:
            out["estimates"]["add_boxes"] = add
            out["reason"] = "Chưa có classifier disposition T-04; không dùng p_tp CLC thay thế"
        out["component_status"] = {k: ("unavailable" if value is None else "partial" if excluded else "available")
                                   for k, value in out["estimates"].items()}
        return out


def summarize(items, total, *, stale_ids=()):
    """Coverage-aware totals. Missing images/components are never replaced by zero."""
    items = list(items)
    sums = dict.fromkeys(METRICS, 0.0)
    coverage = dict.fromkeys(METRICS, 0)
    partial = dict.fromkeys(METRICS, 0)
    for iid, result in items:
        if iid in stale_ids:
            continue
        for k in METRICS:
            value = (result.get("estimates") or {}).get(k)
            component = (result.get("component_status") or {}).get(k)
            if value is not None and component == "partial":
                partial[k] += 1
            elif value is not None and component == "available":
                sums[k] += value; coverage[k] += 1
    return {"schema_version": "m31.correction.summary.v1", "n_images_requested": total,
            "n_images_with_result": len(items), "n_images_stale": len(set(stale_ids)),
            "unit": "t04_edit_unit", "coverage": coverage, "n_images_partial_by_component": partial, "supported_subset_sums": sums,
            "dataset_totals": {k: sums[k] if total > 0 and coverage[k] == total else None for k in METRICS},
            "note": "Tổng toàn bộ chỉ có khi mọi ảnh đều có thành phần hợp lệ; số phần hỗ trợ không phải tổng dataset."}
