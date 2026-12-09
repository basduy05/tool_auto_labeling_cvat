"""Unit and synthetic end-to-end tests for PAL v2.23 offline evaluation and plotting (P5)."""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest
import uuid
import zipfile

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import eval_v223, plot_v223  # noqa: E402
from tools.validate_pal_contract import ContractError  # noqa: E402


def _binary_entropy(p: float) -> float:
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -p * math.log(p) - (1.0 - p) * math.log(1.0 - p)


def _write_json(path: Path, payload: object) -> str:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _jsonl_bytes(rows: list[dict]) -> bytes:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")


def _json_bytes(payload: object) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _zip_members(members: dict, zip_path: Path) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, raw in members.items():
            zf.writestr(name, raw)
    return zip_path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _read_jsonl_bytes(raw: bytes) -> list[dict]:
    return [json.loads(ln) for ln in raw.decode("utf-8").splitlines() if ln.strip()]


def _build_p1_package(bundle_dir: Path, *, n_rounds: int = 2) -> dict:
    """Create the members of a P1-like Test inference package from the synthetic bundle.

    Returns the zip members (name -> bytes) plus the bookkeeping needed to build the matching
    al_round_metrics.csv, so tests can mutate single members and re-zip.
    """
    from detector_adapter import BDD10_CLASSES

    test_rows = _read_jsonl(bundle_dir / "test_s1.jsonl")
    s3_raw = (bundle_dir / "split_manifest.jsonl").read_bytes()
    s3_test = [r for r in _read_jsonl(bundle_dir / "split_manifest.jsonl") if r["split"] == "test"]
    lock = {
        "schema_version": "m31.v223.test_lock.v1",
        "split_manifest_sha256": hashlib.sha256(s3_raw).hexdigest(),
        "entries": [
            {"image_id": r["image_id"], "group_id": r["group_id"], "sha256": r["sha256"], "gt_sha256": r["gt_sha256"]}
            for r in s3_test
        ],
    }
    config = {
        "schema_version": "m31.v223.test_inference_config.v1",
        "split": "test",
        "n_test_images": len(s3_test),
        "test_lock_file": "test.lock.json",
        "class_names_order": list(BDD10_CLASSES),
        "s1_pal_eval": {**eval_v223.EXPECTED_TEST_INFERENCE_CONFIG["s1_pal_eval"], "method": "model.predict"},
        "ap_test_eval": {**eval_v223.EXPECTED_TEST_INFERENCE_CONFIG["ap_test_eval"], "method": "model.val"},
    }
    lock_raw, config_raw = _json_bytes(lock), _json_bytes(config)

    members = {"test.lock.json": lock_raw, "test_inference_config.json": config_raw}
    rounds_by_profile = {"s1_pal_eval": [], "ap_test_eval": []}
    validation = {"status": "passed", "profiles": {"s1_pal_eval": [], "ap_test_eval": []}}
    weights_by_round = {}
    for rid in range(1, n_rounds + 1):
        weights = hashlib.sha256(f"synth-ckpt-{rid}".encode()).hexdigest()
        weights_by_round[rid] = weights
        identity = {"round_id": rid, "detector_id": "yolo11s_synth", "weights_sha256": weights}
        base_rows = [{**row, **identity} for row in test_rows]
        ap_rows = []
        for row in base_rows:
            boxes = [
                {"xyxy": box["xyxy"], "class_id": BDD10_CLASSES.index(box["class_name"]),
                 "class_name": box["class_name"], "conf": box["conf"]}
                for box in row["boxes"]
            ]
            if rid >= 2 and boxes:
                # One extra confident false positive per image: precision drops, so AP cannot improve.
                boxes.append({"xyxy": [600.0, 300.0, 630.0, 350.0], "class_id": 2, "class_name": "car", "conf": 0.95})
            ap_rows.append({
                "image_id": row["image_id"], "image_sha256": row["image_sha256"],
                "image_width": row["image_width"], "image_height": row["image_height"], "boxes": boxes,
            })
        for profile, plain_rows in (("s1_pal_eval", base_rows), ("ap_test_eval", ap_rows)):
            profile_identity = {**identity, "run_id": f"synth_{profile}_round{rid}"}
            rows = [{**row, **profile_identity} for row in plain_rows]
            fname = f"random_round{rid}_predictions.jsonl"
            raw = _jsonl_bytes(rows)
            members[f"{profile}/{fname}"] = raw
            meta_row = {
                **profile_identity,
                "images": len(rows),
                "boxes": sum(len(r["boxes"]) for r in rows),
                "empty_images": sum(1 for r in rows if not r["boxes"]),
                "predictions_sha256": hashlib.sha256(raw).hexdigest(),
                "file": fname,
                "training_images": 250 * rid,
            }
            rounds_by_profile[profile].append(meta_row)
            validation["profiles"][profile].append(
                {k: meta_row[k] for k in ("round_id", "images", "boxes", "empty_images", "weights_sha256")}
            )
    members["validation.json"] = _json_bytes(validation)
    for profile in ("s1_pal_eval", "ap_test_eval"):
        meta = {
            "purpose": profile,
            "seed": 31,
            "split": "test",
            "split_manifest_sha256": lock["split_manifest_sha256"],
            "test_lock_sha256": hashlib.sha256(lock_raw).hexdigest(),
            "inference_config": dict(config[profile]),
            "locked_config_sha256": hashlib.sha256(config_raw).hexdigest(),
            "rounds": rounds_by_profile[profile],
        }
        if profile == "s1_pal_eval":
            meta["pre_nms_method"] = "exact_iou_assigned"
        members[f"{profile}/test_inference.json"] = _json_bytes(meta)

    csv_rows = []
    for rid, weights in weights_by_round.items():
        csv_rows.append({
            "method": "initial_shared" if rid == 1 else "random", "seed": 31, "round_id": rid,
            "n_labeled": 250 * rid, "checkpoint_sha256": weights,
        })
    return {"members": members, "weights_by_round": weights_by_round, "csv_rows": csv_rows}


def _write_al_metrics_csv(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=eval_v223.AL_METRICS_FIELDNAMES)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in eval_v223.AL_METRICS_FIELDNAMES})
    return path


def _read_csv_rows(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _build_synthetic_bundle(root: Path, *, strong_correlation: bool = True) -> dict:
    """Create a schema-valid 60-image bundle (30 calib + 30 test) with non-null PAL scores."""
    rng = random.Random(31)
    root.mkdir(parents=True, exist_ok=True)
    (root / "images").mkdir(exist_ok=True)
    (root / "gt").mkdir(exist_ok=True)

    classes = [
        "pedestrian", "rider", "car", "truck", "bus",
        "train", "motorcycle", "bicycle", "traffic light", "traffic sign",
    ]
    s1_rows, s2_rows, s3_rows = [], [], []
    test_lock_images = []
    fig2_records, fig3_records = [], []
    run_id = "synth-pal-eval-v1"
    weights_sha = "a" * 64

    for idx in range(60):
        split = "calib" if idx < 30 else "test"
        split_idx = idx if idx < 30 else idx - 30
        iid = f"synth_{split}_{split_idx:03d}"
        is_night = (split_idx % 2 == 0)
        attrs = {
            "weather": "clear" if split_idx % 3 != 0 else "rainy",
            "scene": "city street",
            "timeofday": "night" if is_night else "daytime",
        }
        img_bytes = f"SYNTH_IMG_{iid}".encode("utf-8")
        img_rel = f"images/{iid}.jpg"
        (root / img_rel).write_bytes(img_bytes)
        img_sha = hashlib.sha256(img_bytes).hexdigest()

        # Deterministic error patterns: 2 zero-box images per split with missed GTs (FN),
        # plus graded error counts across the remaining images to exercise Q11 cleanly.
        gt_boxes = []
        pred_boxes = []
        s2_boxes = []

        if split_idx in (0, 1):
            # Zero-detection images with 2 missed pedestrian GTs (FN -> quality_score=null)
            for g_i in range(2):
                x0 = 40 + g_i * 120
                gt_boxes.append({
                    "gt_id": f"{iid}_g{g_i}",
                    "xyxy": [x0, 60, x0 + 60, 180],
                    "class_name": "pedestrian",
                })
            s1_rows.append({
                "schema_version": "m31.pal.prediction.v1",
                "image_id": iid,
                "is_fixture": False,
                "run_id": run_id,
                "round_id": 2,
                "detector_id": "yolo11s_synth",
                "weights_sha256": weights_sha,
                "image_sha256": img_sha,
                "image_width": 640,
                "image_height": 360,
                "pre_nms_method": "exact_iou_assigned",
                "boxes": [],
                "extensions": {"attributes": attrs},
            })
            s2_rows.append({
                "schema_version": "m31.pal.assessment.v1",
                "image_id": iid,
                "is_fixture": False,
                "run_id": run_id,
                "round_id": 2,
                "detector_id": "yolo11s_synth",
                "estimator_id": "clc_logreg_v1",
                "score_definition_id": "tp_iou50_same_class_v1",
                "assessment_status": "ok",
                "calibration_status": "calibrated",
                "calibration_id": "cal_synth_v1",
                "selection_context_id": None,
                "reference_set_id": None,
                "priority_policy_id": None,
                "effort_policy_id": "effort_calib_p50_p85_v1",
                "effort_validation_id": None,
                "difficulty": None,
                "novelty": None,
                "relevance": None,
                "pal_score": None,
                "priority_level": None,
                "quality_score": None,
                "expected_fp": 0.0,
                "effort_proxy": "low",
                "effort_level": None,
                "decision": ["review"],
                "reasons": ["NO_DETECTIONS"],
                "boxes": [],
                "extensions": {},
            })
        else:
            severity = (split_idx - 2) % 6  # 0..5 errors
            if not strong_correlation:
                severity = (split_idx * 7) % 6
            n_boxes = 4
            for b_i in range(n_boxes):
                bx1 = 30 + b_i * 140
                by1 = 50
                bx2 = bx1 + 80
                by2 = 210
                cls_name = "pedestrian" if b_i < 2 else classes[(b_i + split_idx) % len(classes)]
                is_err = b_i < min(severity, n_boxes)
                if not strong_correlation:
                    # Break correlation between p_tp/effort_proxy and actual error
                    p_tp = 0.88 if (split_idx % 2 == 0) else 0.18
                    conf = 0.85 if b_i % 2 == 0 else 0.42
                else:
                    p_tp = 0.12 if is_err else 0.91
                    conf = 0.38 if is_err else 0.87

                bid = f"{iid}_b{b_i}"
                pred_boxes.append({
                    "box_id": bid,
                    "xyxy": [bx1, by1, bx2, by2],
                    "class_name": cls_name,
                    "conf": conf,
                    "pre_nms_count": 2 if is_err else 12,
                })
                s2_boxes.append({
                    "box_id": bid,
                    "p_tp": p_tp,
                    "lius": _binary_entropy(p_tp),
                })

                # Construct matching GT: TP if not error, else delete/relabel/resize
                if not is_err:
                    gt_boxes.append({
                        "gt_id": f"{iid}_g{b_i}",
                        "xyxy": [bx1, by1, bx2, by2],
                        "class_name": cls_name,
                    })
                elif b_i % 3 == 1:
                    # Wrong class -> relabel
                    gt_boxes.append({
                        "gt_id": f"{iid}_g{b_i}",
                        "xyxy": [bx1, by1, bx2, by2],
                        "class_name": "rider" if cls_name == "pedestrian" else "car",
                    })
                elif b_i % 3 == 2:
                    # Shifted box (IoU ~ 0.56) -> resize
                    gt_boxes.append({
                        "gt_id": f"{iid}_g{b_i}",
                        "xyxy": [bx1 + 22, by1, bx2 + 22, by2],
                        "class_name": cls_name,
                    })
                # else: delete (no GT for this pred)

                fig2_records.append({
                    "round_id": 1 if b_i % 2 == 0 else 2,
                    "class_name": cls_name,
                    "conf": conf,
                    "pre_nms_count": 2 if is_err else 12,
                    "is_tp": 0 if is_err else 1,
                })
                fig3_records.append({
                    "round_id": 1 if b_i % 2 == 0 else 2,
                    "box_id": bid,
                    "x": conf + rng.uniform(-0.03, 0.03),
                    "y": math.log1p(2 if is_err else 12) + rng.uniform(-0.05, 0.05),
                    "lius": _binary_entropy(p_tp),
                    "selected": is_err and (b_i == 0),
                })

            # Add 1 extra missed GT on every 5th image
            if split_idx % 5 == 0:
                gt_boxes.append({
                    "gt_id": f"{iid}_g_fn",
                    "xyxy": [520, 220, 580, 320],
                    "class_name": "pedestrian",
                })

            ps = [b["p_tp"] for b in s2_boxes]
            q_score = round(100.0 * sum(ps) / len(ps), 6)
            exp_fp = round(sum(1.0 - p for p in ps), 6)
            diff = max(b["lius"] for b in s2_boxes)
            tier = "high" if exp_fp >= 2.0 else ("medium" if exp_fp >= 0.9 else "low")
            if not strong_correlation:
                tier = "low" if (split_idx % 3 == 0) else ("high" if split_idx % 3 == 1 else "medium")

            s1_rows.append({
                "schema_version": "m31.pal.prediction.v1",
                "image_id": iid,
                "is_fixture": False,
                "run_id": run_id,
                "round_id": 2,
                "detector_id": "yolo11s_synth",
                "weights_sha256": weights_sha,
                "image_sha256": img_sha,
                "image_width": 640,
                "image_height": 360,
                "pre_nms_method": "exact_iou_assigned",
                "boxes": pred_boxes,
                "extensions": {"attributes": attrs},
            })
            s2_rows.append({
                "schema_version": "m31.pal.assessment.v1",
                "image_id": iid,
                "is_fixture": False,
                "run_id": run_id,
                "round_id": 2,
                "detector_id": "yolo11s_synth",
                "estimator_id": "clc_logreg_v1",
                "score_definition_id": "tp_iou50_same_class_v1",
                "assessment_status": "ok",
                "calibration_status": "calibrated",
                "calibration_id": "cal_synth_v1",
                "selection_context_id": "ctx_round2_v1",
                "reference_set_id": "ref_round1_v1",
                "priority_policy_id": "prio_calib_50_85_v1",
                "effort_policy_id": "effort_calib_p50_p85_v1",
                "effort_validation_id": None,
                "difficulty": diff,
                "novelty": 0.45,
                "relevance": 0.60,
                "pal_score": round(0.9 * diff + 0.02 * 0.5 + 0.04 * (0.4 + 0.6), 6),
                "priority_level": "medium",
                "quality_score": q_score,
                "expected_fp": exp_fp,
                "effort_proxy": tier,
                "effort_level": None,
                "decision": ["review"],
                "reasons": ["SYNTHETIC_EVAL_TEST"],
                "boxes": s2_boxes,
                "extensions": {},
            })

        gt_rel = f"gt/{iid}.json"
        gt_sha = _write_json(root / gt_rel, {
            "schema_version": "m31.pal.ground_truth.v1",
            "image_id": iid,
            "is_fixture": False,
            "image_width": 640,
            "image_height": 360,
            "boxes": gt_boxes,
        })
        s3_row = {
            "schema_version": "m31.pal.split.v1",
            "image_id": iid,
            "is_fixture": False,
            "group_id": f"grp_{split}_{split_idx:03d}",
            "split": split,
            "image_path": img_rel,
            "gt_path": gt_rel,
            "sha256": img_sha,
            "gt_sha256": gt_sha,
            "image_width": 640,
            "image_height": 360,
            "labeled_round": None,
            "extensions": {"attributes": attrs},
        }
        s3_rows.append(s3_row)
        if split == "test":
            test_lock_images.append({
                "image_id": iid,
                "group_id": s3_row["group_id"],
                "sha256": img_sha,
                "gt_sha256": gt_sha,
            })

    # Synthetic embeddings for S4 contract completeness
    vecs = np.ones((len(s3_rows), 8), dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    np.save(root / "embeddings.npy", vecs, allow_pickle=False)
    emb_sha = hashlib.sha256((root / "embeddings.npy").read_bytes()).hexdigest()
    _write_json(root / "embedding_ids.json", {
        "schema_version": "m31.pal.embeddings.v1",
        "is_fixture": False,
        "embedding_set_id": "synth-emb-v1",
        "encoder_id": "synthetic-test-only",
        "encoder_revision": "v1",
        "dimension": 8,
        "dtype": "float32",
        "normalized": True,
        "embedding_sha256": emb_sha,
        "image_ids": [r["image_id"] for r in s3_rows],
        "image_sha256s": [r["sha256"] for r in s3_rows],
        "extensions": {},
    })

    _write_jsonl(root / "predictions.jsonl", s1_rows)
    _write_jsonl(root / "assessments.jsonl", s2_rows)
    _write_jsonl(root / "split_manifest.jsonl", s3_rows)
    _write_json(root / "contract_manifest.json", {
        "schema_version": "m31.pal.bundle.v1",
        "contract_version": "1.0",
        "is_fixture": False,
        "run_id": run_id,
        "round_id": 2,
        "detector_id": "yolo11s_synth",
        "weights_sha256": weights_sha,
        "class_mapping_id": "bdd10_canonical_v1",
        "class_names": classes,
        "inference_config": {
            "imgsz": 640,
            "conf_threshold": 0.3,
            "nms_iou": 0.5,
            "pre_nms_topk": 1000,
            "pre_nms_assign_iou": 0.5,
            "pre_nms_same_class": True,
        },
        "files": {
            "s1": "predictions.jsonl",
            "s2": "assessments.jsonl",
            "s3": "split_manifest.jsonl",
            "embeddings": "embeddings.npy",
            "embedding_ids": "embedding_ids.json",
        },
        "extensions": {},
    })
    _write_json(root / "test.lock.json", {
        "schema_version": "m31.v223.test_lock.v1",
        "split_manifest_sha256": hashlib.sha256((root / "split_manifest.jsonl").read_bytes()).hexdigest(),
        "entries": test_lock_images,
    })
    _write_json(root / "leakage.json", {"passed": True, "group_leakage_count": 0, "cross_split_duplicate_count": 0})
    _write_json(root / "fig2_data.json", {"boxes": fig2_records})
    _write_json(root / "fig3_data.json", {"boxes": fig3_records})
    _write_json(root / "fault_injection.json", {
        "false_alarm_clean": 0.04,
        "by_fault": [
            {"fault_type": "shift_30_60pct", "count": 20, "recall": 0.75, "note": "label_critic + p_tp"},
            {"fault_type": "scale_0.5_1.8x", "count": 20, "recall": 0.70, "note": "label_critic + p_tp"},
            {"fault_type": "duplicate", "count": 12, "recall": 0.92, "note": "autoqc duplicate_shape"},
            {"fault_type": "class_swap", "count": 20, "recall": 0.65, "note": "p_tp drop"},
            {"fault_type": "missing_box_fn", "count": 20, "recall": 0.00, "note": "FN outside quality_score scope"},
        ],
    })

    with (root / "al_metrics.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["method", "round_id", "n_labeled", "seed", "map50", "slice_ap50", "rare_class_pct", "select_seconds"],
        )
        writer.writeheader()
        for method, base in (("Random", 26.0), ("Entropy", 26.0), ("PAL", 26.0)):
            gain = {"Random": 2.5, "Entropy": 3.8, "PAL": 5.0}[method]
            for r_id in range(1, 5):
                for seed in (1, 2):
                    delta = 0.2 if seed == 1 else -0.2
                    writer.writerow({
                        "method": method,
                        "round_id": r_id,
                        "n_labeled": 250 * r_id,
                        "seed": seed,
                        "map50": round(base + gain * (r_id - 1) + delta, 2),
                        "slice_ap50": round(base - 6.0 + gain * 0.9 * (r_id - 1) + delta, 2),
                        "rare_class_pct": 18.0 if method == "PAL" else 9.0,
                        "select_seconds": 12.5 if method == "PAL" else 1.5,
                    })

    # Write calib-only S1 and test-only S1 for Step 0.7 before/after test
    _write_jsonl(root / "calib_s1.jsonl", [r for r in s1_rows if r["image_id"].startswith("synth_calib_")])
    _write_jsonl(root / "test_s1.jsonl", [r for r in s1_rows if r["image_id"].startswith("synth_test_")])
    _write_jsonl(root / "test_s2.jsonl", [r for r in s2_rows if r["image_id"].startswith("synth_test_")])
    return {"n_calib": 30, "n_test": 30}


class EvalV223Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = REPO / "reports/plans" / ("eval_v223_checks_" + uuid.uuid4().hex)
        cls.scratch.mkdir(parents=True, exist_ok=True)
        assert cls.scratch.resolve().is_relative_to((REPO / "reports/plans").resolve())

    @classmethod
    def tearDownClass(cls):
        target = cls.scratch.resolve()
        assert target.is_relative_to((REPO / "reports/plans").resolve())
        if target.exists():
            shutil.rmtree(target)

    def test_hand_calculated_matching_brier_ece_and_b_full(self):
        # 3 preds vs 3 GTs: 1 TP, 1 duplicate FP, 1 wrong-class FP, plus 1 ignored region
        preds = [
            {"box_id": "b1", "xyxy": [10, 10, 50, 50], "class_name": "car", "conf": 0.90},
            {"box_id": "b2", "xyxy": [10, 10, 50, 50], "class_name": "car", "conf": 0.60},
            {"box_id": "b3", "xyxy": [100, 100, 140, 140], "class_name": "pedestrian", "conf": 0.80},
            {"box_id": "b4", "xyxy": [200, 200, 240, 240], "class_name": "car", "conf": 0.75},
        ]
        gts = [
            {"gt_id": "g1", "xyxy": [10, 10, 50, 50], "class_name": "car"},
            {"gt_id": "g2", "xyxy": [100, 100, 140, 140], "class_name": "rider"},
            {"gt_id": "g3", "xyxy": [200, 200, 240, 240], "class_name": "car", "ignore": True},
            {"gt_id": "g4", "xyxy": [300, 300, 330, 330], "class_name": "bus"},
        ]
        outcomes = eval_v223.match_clc_tp_fp(preds, gts, iou_thresh=0.50)
        self.assertEqual(outcomes["b1"], 1)      # highest conf car matched g1
        self.assertEqual(outcomes["b2"], 0)      # duplicate car -> FP
        self.assertEqual(outcomes["b3"], 0)      # pedestrian != rider -> FP
        self.assertIsNone(outcomes["b4"])        # inside car ignore region

        # T-04 primary B_full: b1=TP(0), b2=delete(1), b3=relabel(1), b4=ignore(0), g4=add(1) => B_full=3
        bf = eval_v223.compute_b_full_t04(preds, gts)
        self.assertEqual(bf["B_full"], 3)
        self.assertEqual(bf["B_existing"], 2)    # delete(1) + relabel(1)
        self.assertEqual(bf["B_missed"], 1)      # add(1)

        # Hand-calculated Brier & ECE including edge p_tp=1.0 and null box
        box_recs = [
            {"p_tp": 0.9, "conf": 0.9, "y_tp": 1},
            {"p_tp": 0.2, "conf": 0.6, "y_tp": 0},
            {"p_tp": 1.0, "conf": 0.8, "y_tp": 1},
            {"p_tp": None, "conf": 0.7, "y_tp": 0},
        ]
        cal = eval_v223.compute_calibration_metrics(box_recs)
        self.assertEqual(cal["n_boxes_total"], 4)
        self.assertEqual(cal["n_boxes_scored"], 3)
        self.assertEqual(cal["n_boxes_null"], 1)
        expected_brier_p = ((0.9 - 1) ** 2 + (0.2 - 0) ** 2 + (1.0 - 1) ** 2) / 3.0
        expected_brier_c = ((0.9 - 1) ** 2 + (0.6 - 0) ** 2 + (0.8 - 1) ** 2) / 3.0
        self.assertAlmostEqual(cal["brier_p_tp"], expected_brier_p, places=5)
        self.assertAlmostEqual(cal["brier_conf"], expected_brier_c, places=5)
        # Bin [0.2, 0.3): n=1, mean=0.2, emp=0.0 -> 0.2; Bin [0.9, 1.0]: n=2, mean=0.95, emp=1.0 -> 0.05
        expected_ece = (1 * 0.2 + 2 * 0.05) / 3.0
        self.assertAlmostEqual(cal["ece_p_tp"], expected_ece, places=5)

    def test_q11_gate_pass_fail_and_constant_safety(self):
        passed = eval_v223.evaluate_q11_gate(
            [0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2],
            [0, 1, 0, 1, 3, 4, 3, 5, 7, 8, 9, 10],
        )
        self.assertTrue(passed["effort_level_enabled"])
        self.assertEqual(passed["gate_status"], "PASSED_ENABLE_EFFORT_LEVEL")
        self.assertEqual(passed["display_field"], "effort_level")

        failed = eval_v223.evaluate_q11_gate(
            [0, 1, 2, 0, 1, 2, 0, 1, 2],
            [5, 2, 3, 4, 6, 1, 7, 3, 2],
        )
        self.assertFalse(failed["effort_level_enabled"])
        self.assertEqual(failed["gate_status"], "FAILED_KEEP_EFFORT_PROXY")
        self.assertEqual(failed["display_field"], "effort_proxy")

        const = eval_v223.evaluate_q11_gate([1, 1, 1, 1], [1, 2, 3, 4])
        self.assertFalse(const["effort_level_enabled"])
        self.assertEqual(const["gate_status"], "NOT_EVALUABLE_MISSING_OR_CONSTANT")

    def test_fixture_bundle_runs_cleanly_and_preserves_nulls(self):
        out_dir = self.scratch / "fixture_out"
        summary = eval_v223.evaluate_bundle(
            bundle_dir=REPO / "tests/fixtures/pal_v223",
            splits=("all",),
            out_md=out_dir / "results.md",
            json_out=out_dir / "eval_summary.json",
        )
        self.assertTrue(summary["run_metadata"]["is_fixture"])
        self.assertEqual(summary["run_metadata"]["n_images_evaluated"], 20)
        self.assertEqual(summary["image_groups"]["n_scored_with_boxes"], 0)
        self.assertEqual(summary["image_groups"]["zero_detection"]["n_images"], 2)
        self.assertEqual(summary["calibration"]["all"]["status"], "unavailable")
        self.assertEqual(summary["gates"]["q11_all_assessed"]["gate_status"], "NOT_EVALUABLE_MISSING_OR_CONSTANT")
        self.assertGreater(summary["b_full_totals"]["total_b_full"], 0)
        self.assertTrue((out_dir / "results.md").is_file())

        # Plot generator gracefully skips plots when fixture has no scored boxes
        plot_manifest = plot_v223.generate_plots(
            eval_json_path=out_dir / "eval_summary.json",
            out_dir=out_dir / "plots",
        )
        self.assertEqual(plot_manifest["generated"], {})
        self.assertIn("calibration_curve", plot_manifest["skipped"])

    def test_end_to_end_synthetic_eval_plots_shuffle_invariance_and_step07(self):
        bdir = self.scratch / "synth_pass"
        _build_synthetic_bundle(bdir, strong_correlation=True)
        out_dir = self.scratch / "synth_pass_out"

        rc = eval_v223.main([
            "--bundle", str(bdir),
            "--test-lock", str(bdir / "test.lock.json"),
            "--leakage-report", str(bdir / "leakage.json"),
            "--al-metrics", str(bdir / "al_metrics.csv"),
            "--fault-injection", str(bdir / "fault_injection.json"),
            "--calib-s1", str(bdir / "calib_s1.jsonl"),
            "--before-after-out", str(out_dir / "before_after.md"),
            "--out", str(out_dir / "results.md"),
            "--json-out", str(out_dir / "eval_summary.json"),
        ])
        self.assertEqual(rc, 0)
        summary = json.loads((out_dir / "eval_summary.json").read_text(encoding="utf-8"))
        self.assertTrue(summary["gates"]["q11_all_assessed"]["effort_level_enabled"])
        self.assertEqual(summary["gates"]["q11_all_assessed"]["gate_status"], "PASSED_ENABLE_EFFORT_LEVEL")
        self.assertEqual(summary["calibration"]["all"]["status"], "ok")
        self.assertEqual(summary["calibration"]["target_slice"]["status"], "ok")
        self.assertLess(summary["calibration"]["all"]["brier_p_tp"], summary["calibration"]["all"]["brier_conf"])
        self.assertEqual(summary["image_groups"]["zero_detection"]["n_images"], 2)
        self.assertGreater(summary["image_groups"]["zero_detection"]["mean_b_full"], 0.0)
        self.assertIsNotNone(summary["step07_before_after"])
        self.assertTrue((out_dir / "before_after.md").is_file())

        md_text = (out_dir / "results.md").read_text(encoding="utf-8")
        for expected_heading in (
            "PASSED_ENABLE_EFFORT_LEVEL",
            "pedestrian × night",
            "Hiệu chuẩn xác suất `p_tp`",
            "Kết quả Active Learning theo vòng",
            "Tiêm lỗi bản nhỏ",
        ):
            self.assertIn(expected_heading, md_text)

        # Verify join invariance when S1/S2/S3 line order and box order are shuffled
        bdir_shuf = self.scratch / "synth_shuffled"
        shutil.copytree(bdir, bdir_shuf)
        for fname in ("predictions.jsonl", "assessments.jsonl", "split_manifest.jsonl"):
            p = bdir_shuf / fname
            rows = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]
            rows.reverse()
            if fname == "assessments.jsonl":
                for row in rows:
                    row["boxes"].reverse()
            _write_jsonl(p, rows)
        summary_shuf = eval_v223.evaluate_bundle(
            bundle_dir=bdir_shuf,
            out_md=None,
            json_out=None,
        )
        self.assertEqual(summary_shuf["calibration"]["all"]["brier_p_tp"], summary["calibration"]["all"]["brier_p_tp"])
        self.assertEqual(summary_shuf["gates"]["q11_all_assessed"]["rho"], summary["gates"]["q11_all_assessed"]["rho"])

        # Test plot_v223 CLI rendering all 5 PNG plots
        plot_rc = plot_v223.main([
            "--eval-json", str(out_dir / "eval_summary.json"),
            "--al-metrics", str(bdir / "al_metrics.csv"),
            "--fig2-data", str(bdir / "fig2_data.json"),
            "--fig3-data", str(bdir / "fig3_data.json"),
            "--out-dir", str(out_dir / "plots"),
        ])
        self.assertEqual(plot_rc, 0)
        for png_name in (
            "calibration_curve.png",
            "effort_vs_bfull.png",
            "al_map_curve.png",
            "fig2_clc_boundary.png",
            "fig3_lius_feature_space.png",
        ):
            png = out_dir / "plots" / png_name
            self.assertTrue(png.is_file(), f"Missing PNG: {png_name}")
            raw = png.read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"), f"Invalid PNG header: {png_name}")
            self.assertGreater(len(raw), 5000, f"Suspiciously small PNG: {png_name}")

        # Test external B_full CSV + standalone S1/S2/S3 invocation
        b_csv = self.scratch / "external_bfull.csv"
        with b_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["image_id", "B_full", "delete", "add", "relabel", "resize", "both"])
            writer.writeheader()
            for r in summary["per_image"]:
                writer.writerow({
                    "image_id": r["image_id"],
                    "B_full": r["B_full"],
                    "delete": r["B_existing"],
                    "add": r["B_missed"],
                    "relabel": 0,
                    "resize": 0,
                    "both": 0,
                })
        ext_summary = eval_v223.evaluate_bundle(
            s1_path=bdir / "test_s1.jsonl",
            s2_path=bdir / "test_s2.jsonl",
            s3_path=bdir / "split_manifest.jsonl",
            b_full_path=b_csv,
            splits=("test",),
            out_md=None,
        )
        self.assertEqual(ext_summary["b_full_totals"]["total_b_full"], summary["b_full_totals"]["total_b_full"])

    def test_q11_negative_gate_and_contract_rejection(self):
        bdir_fail = self.scratch / "synth_fail"
        _build_synthetic_bundle(bdir_fail, strong_correlation=False)
        fail_summary = eval_v223.evaluate_bundle(bundle_dir=bdir_fail, out_md=None)
        self.assertFalse(fail_summary["gates"]["q11_all_assessed"]["effort_level_enabled"])
        self.assertEqual(fail_summary["gates"]["q11_all_assessed"]["gate_status"], "FAILED_KEEP_EFFORT_PROXY")

        # Forbidden GT field inside S1 extensions must fail closed
        s1_path = bdir_fail / "predictions.jsonl"
        rows = [json.loads(line) for line in s1_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["extensions"]["B_full"] = 99
        _write_jsonl(s1_path, rows)
        with self.assertRaisesRegex(ContractError, "GT/target field"):
            eval_v223.evaluate_bundle(bundle_dir=bdir_fail, out_md=None)

    def test_fig2_fig3_fallback_builders_and_pca_projection(self):
        bdir = self.scratch / "synth_fig_fb"
        _build_synthetic_bundle(bdir, strong_correlation=True)
        out_dir = self.scratch / "synth_fig_fb_out"

        by_round, bounds = plot_v223.build_fig2_from_s1_gt(
            [(2, bdir / "test_s1.jsonl", bdir / "gt")],
            target_class="pedestrian",
        )
        self.assertIn(2, by_round)
        self.assertTrue(plot_v223.plot_fig2_clc_boundary(by_round, bounds, "pedestrian", out_dir / "fig2_fb.png"))
        self.assertTrue((out_dir / "fig2_fb.png").is_file())

        # Fig. 3 fallback directly from S1 + S2
        fb_manifest = plot_v223.generate_plots(
            s1_path=bdir / "test_s1.jsonl",
            s2_path=bdir / "test_s2.jsonl",
            out_dir=out_dir / "plots_s1_s2",
        )
        self.assertIn("fig3_lius_feature_space", fb_manifest["generated"])
        self.assertTrue(Path(fb_manifest["generated"]["fig3_lius_feature_space"]).is_file())

        # Fig. 3 with 16-D feature vectors (auto SVD/PCA 2D projection)
        fig3_hd = self.scratch / "fig3_hd.json"
        _write_json(fig3_hd, [
            {"round_id": 1, "box_id": f"b{i}", "features": [float((i + d) % 7) for d in range(16)], "lius": 0.1 + 0.03 * i}
            for i in range(18)
        ])
        hd_manifest = plot_v223.generate_plots(fig3_data_path=fig3_hd, out_dir=out_dir / "plots_hd")
        self.assertIn("fig3_lius_feature_space", hd_manifest["generated"])

    def test_al_metrics_new_p2_columns_and_calib_safety(self):
        csv_calib_only = self.scratch / "al_calib_only.csv"
        with csv_calib_only.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "method", "seed", "round_id", "n_labeled", "map50_all", "ap50_scope",
                    "rare_class_selected_pct", "selection_time_sec", "train_time_min", "calib_map50",
                ],
            )
            writer.writeheader()
            writer.writerow({
                "method": "initial_shared", "seed": 31, "round_id": 1, "n_labeled": 250,
                "map50_all": "", "ap50_scope": "", "rare_class_selected_pct": "",
                "selection_time_sec": "", "train_time_min": 5.44, "calib_map50": 0.31691,
            })
            writer.writerow({
                "method": "random", "seed": 31, "round_id": 2, "n_labeled": 500,
                "map50_all": "", "ap50_scope": "", "rare_class_selected_pct": "",
                "selection_time_sec": "", "train_time_min": 9.75, "calib_map50": 0.34324,
            })

        parsed = eval_v223.load_al_metrics(csv_calib_only)
        self.assertEqual(len(parsed["aggregated"]), 2)
        self.assertIsNone(parsed["aggregated"][0]["map50_mean"])
        self.assertAlmostEqual(parsed["aggregated"][1]["calib_map50_mean"], 0.3432, places=4)
        self.assertAlmostEqual(parsed["aggregated"][1]["train_time_min_mean"], 9.75, places=2)
        # Plot must skip AL curve instead of plotting Calib mAP50 as Test
        self.assertFalse(
            plot_v223.plot_al_map_curve(parsed, "pedestrian × night", self.scratch / "should_not_exist.png")
        )

        # With real Test map50_all + ap50_scope + initial_shared r1 -> curve renders cleanly
        csv_test = self.scratch / "al_with_test.csv"
        with csv_test.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "method", "seed", "round_id", "n_labeled", "map50_all", "ap50_scope",
                    "rare_class_selected_pct", "selection_time_sec", "train_time_min",
                ],
            )
            writer.writeheader()
            writer.writerow({
                "method": "initial_shared", "seed": 31, "round_id": 1, "n_labeled": 250,
                "map50_all": 28.5, "ap50_scope": 21.0, "rare_class_selected_pct": 12.0,
                "selection_time_sec": 0.1, "train_time_min": 5.4,
            })
            writer.writerow({
                "method": "random", "seed": 31, "round_id": 2, "n_labeled": 500,
                "map50_all": 32.1, "ap50_scope": 24.4, "rare_class_selected_pct": 11.5,
                "selection_time_sec": 0.1, "train_time_min": 9.8,
            })
        parsed_test = eval_v223.load_al_metrics(csv_test)
        out_png = self.scratch / "al_curve_new_cols.png"
        self.assertTrue(plot_v223.plot_al_map_curve(parsed_test, "pedestrian × night", out_png))
        self.assertTrue(out_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_p2_handoff_zip_verification_and_leakage_refusal(self):
        pkg = self.scratch / "p2_pkg_src"
        pkg.mkdir(parents=True, exist_ok=True)
        pool_gt_dir = self.scratch / "p2_pool_gt"
        pool_gt_dir.mkdir(parents=True, exist_ok=True)

        s3_rows = []
        for i in range(6):
            split = "pool" if i < 4 else ("calib" if i == 4 else "test")
            iid = f"img_{i:03d}"
            s3_rows.append({
                "schema_version": "m31.pal.split.v1", "image_id": iid, "is_fixture": False,
                "group_id": f"g_{i}", "split": split, "image_path": f"images/{iid}.jpg",
                "gt_path": f"gt/{iid}.json", "sha256": "a" * 64, "gt_sha256": "b" * 64,
                "image_width": 640, "image_height": 360, "labeled_round": 1 if i < 2 else None,
                "extensions": {},
            })
            if split == "pool":
                _write_json(pool_gt_dir / f"{iid}.json", {
                    "schema_version": "m31.pal.ground_truth.v1",
                    "image_id": iid,
                    "is_fixture": False,
                    "image_width": 640,
                    "image_height": 360,
                    "boxes": [{"gt_id": "g0", "xyxy": [10, 10, 50, 50], "class_name": "train" if i % 2 == 0 else "car"}],
                })

        _write_jsonl(pkg / "p4/split_manifest.jsonl", s3_rows)
        s3_sha = hashlib.sha256((pkg / "p4/split_manifest.jsonl").read_bytes()).hexdigest()
        _write_json(pkg / "p4/leakage.json", {"passed": True})
        _write_json(pkg / "p4/test.lock.json", {"entries": [{"image_id": "img_005"}]})

        files_meta = {}
        rounds_meta = []
        for rid, method, sel_ids, lab_ids in (
            (1, "initial_shared", ["img_000", "img_001"], ["img_000", "img_001"]),
            (2, "random", ["img_002", "img_003"], ["img_000", "img_001", "img_002", "img_003"]),
        ):
            ckpt_rel = f"r{rid}/last.pt"
            run_rel = f"r{rid}/run.json"
            sel_rel = f"r{rid}/selection.json"
            (pkg / ckpt_rel).parent.mkdir(parents=True, exist_ok=True)
            (pkg / ckpt_rel).write_bytes(f"FAKE_CKPT_{rid}".encode("utf-8"))
            _write_json(pkg / run_rel, {"round_id": rid, "method": method})
            _write_json(pkg / sel_rel, {
                "round_id": rid, "method": method, "seed": 31,
                "selected_ids": sel_ids, "labeled_ids": lab_ids,
            })
            files_meta[ckpt_rel] = hashlib.sha256((pkg / ckpt_rel).read_bytes()).hexdigest()
            files_meta[run_rel] = hashlib.sha256((pkg / run_rel).read_bytes()).hexdigest()
            files_meta[sel_rel] = hashlib.sha256((pkg / sel_rel).read_bytes()).hexdigest()
            rounds_meta.append({
                "round_id": rid, "method": method, "train_images": len(lab_ids), "seed": 31,
                "seconds": 300.0 * rid,
                "checkpoint_sha256": files_meta[ckpt_rel],
                "run_sha256": files_meta[run_rel],
                "selection_sha256": files_meta[sel_rel],
                "checkpoint_path": ckpt_rel, "run_path": run_rel, "selection_path": sel_rel,
                "calib_csv_epoch20": {"metrics/mAP50(B)": 0.30 + 0.03 * rid},
            })

        _write_json(pkg / "random_handoff_manifest.json", {
            "experiment": "Synth Random", "training_status": "done",
            "test_evaluation_status": "pending_P5", "Test_evaluated": False,
            "source_split_manifest_sha256": s3_sha, "rounds": rounds_meta,
        })
        for rel in ("p4/split_manifest.jsonl", "p4/leakage.json", "p4/test.lock.json", "random_handoff_manifest.json"):
            files_meta[rel] = hashlib.sha256((pkg / rel).read_bytes()).hexdigest()
        _write_json(pkg / "file_hashes.json", files_meta)

        zip_ok = self.scratch / "p2_synth.zip"
        with zipfile.ZipFile(zip_ok, "w") as zf:
            for p in sorted(pkg.rglob("*")):
                if p.is_file():
                    zf.write(p, p.relative_to(pkg).as_posix())

        out_dir = self.scratch / "p2_out"
        audit = eval_v223.verify_and_ingest_p2_handoff([zip_ok], pool_gt_dir=pool_gt_dir, out_dir=out_dir)
        self.assertEqual(len(audit["al_round_metrics_rows"]), 2)
        self.assertEqual(audit["al_round_metrics_rows"][0]["rare_class_selected_pct"], 50.0)
        self.assertIsNone(audit["al_round_metrics_rows"][0]["map50_all"])
        self.assertAlmostEqual(audit["al_round_metrics_rows"][1]["train_time_min"], 10.0, places=2)
        self.assertTrue((out_dir / "al_round_metrics.csv").is_file())
        self.assertTrue((out_dir / "al_selected_ids_by_round.json").is_file())
        self.assertTrue((out_dir / "p2_handoff_audit.md").is_file())

        # Corrupting selection to include a Test image ID must fail closed
        sel2_bad = pkg / "r2/selection.json"
        _write_json(sel2_bad, {
            "round_id": 2, "method": "random", "seed": 31,
            "selected_ids": ["img_002", "img_005"],
            "labeled_ids": ["img_000", "img_001", "img_002", "img_005"],
        })
        files_meta["r2/selection.json"] = hashlib.sha256(sel2_bad.read_bytes()).hexdigest()
        rounds_meta[1]["selection_sha256"] = files_meta["r2/selection.json"]
        _write_json(pkg / "random_handoff_manifest.json", {
            "experiment": "Synth Random", "training_status": "done",
            "test_evaluation_status": "pending_P5", "Test_evaluated": False,
            "source_split_manifest_sha256": s3_sha, "rounds": rounds_meta,
        })
        files_meta["random_handoff_manifest.json"] = hashlib.sha256((pkg / "random_handoff_manifest.json").read_bytes()).hexdigest()
        _write_json(pkg / "file_hashes.json", files_meta)
        with self.assertRaisesRegex(ContractError, "leaked outside pool"):
            eval_v223.verify_and_ingest_p2_handoff([pkg])

    def test_real_p2_random_handoff_if_present(self):
        real_zip = REPO.parent / "P2_Random_All_Rounds_Handoff.zip"
        if not real_zip.is_file():
            self.skipTest("P2_Random_All_Rounds_Handoff.zip not present in parent workspace")
        audit = eval_v223.verify_and_ingest_p2_handoff([real_zip])
        pkg = audit["packages"][0]
        self.assertEqual(pkg["file_hashes_verified"], 35)
        self.assertEqual(pkg["n_rounds"], 5)
        self.assertFalse(pkg["test_evaluated"])
        self.assertEqual([r["n_labeled"] for r in pkg["rounds"]], [250, 500, 750, 1000, 1250])
        self.assertTrue(all(r["map50_all"] is None for r in pkg["rounds"]))

    def test_p3_handoff_zip_calib_policy_clc_plot_and_leakage_refusal(self):
        bdir = self.scratch / "p3_synth_bundle"
        _build_synthetic_bundle(bdir)

        s3_rows = [json.loads(ln) for ln in (bdir / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        s2_rows = [json.loads(ln) for ln in (bdir / "assessments.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        calib_ids = [r["image_id"] for r in s3_rows if r["split"] == "calib"]

        # Simulate P3 round 1 output where effort_policy was not yet locked (effort_proxy=None)
        uncalibrated_s2 = []
        for r in s2_rows:
            row = dict(r)
            row["calibration_status"] = "uncalibrated"
            row["effort_proxy"] = None
            row["effort_policy_id"] = None
            uncalibrated_s2.append(row)

        # Include 4 pool rows for P3 handoff selection tests alongside calib+test
        s3_p3_rows = list(s3_rows)
        p3_s2_rows = list(uncalibrated_s2)
        pool_ids = []
        for k in range(4):
            pid = f"synth_pool_{k:03d}"
            pool_ids.append(pid)
            tmpl_s3 = dict(s3_rows[0])
            tmpl_s3["image_id"] = pid
            tmpl_s3["group_id"] = f"grp_pool_{k:03d}"
            tmpl_s3["split"] = "pool"
            s3_p3_rows.append(tmpl_s3)
            tmpl_s2 = dict(uncalibrated_s2[0])
            tmpl_s2["image_id"] = pid
            tmpl_s2["boxes"] = [
                {**bx, "box_id": f"{pid}_b{bi}"}
                for bi, bx in enumerate(tmpl_s2["boxes"])
            ]
            p3_s2_rows.append(tmpl_s2)

        s3_p3_path = self.scratch / "p3_split_manifest.jsonl"
        with s3_p3_path.open("w", encoding="utf-8", newline="\n") as fh:
            for row in s3_p3_rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

        pkg_src = self.scratch / "p3_pkg_src"
        pkg_src.mkdir(parents=True, exist_ok=True)
        with (pkg_src / "assessments.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for row in p3_s2_rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

        clc_params = {
            "estimator_id": "lius_clc_v1:test12345678",
            "estimator_family": "lius_clc_v1",
            "score_definition_id": "tp_iou50_same_class_v1",
            "feature_mode": "count_conf",
            "features": ["log1p_pre_nms_count", "conf"],
            "round_id": 1,
            "pooled": {
                "kind": "logistic",
                "source": "pooled",
                "coef": [0.35, 1.50],
                "intercept": 2.50,
                "mean": [1.60, 0.62],
                "scale": [0.60, 0.20],
                "n_tp": 260,
                "n_fp": 52,
            },
            "per_class": {
                "pedestrian": {
                    "kind": "logistic",
                    "source": "class",
                    "coef": [0.65, 1.36],
                    "intercept": 2.23,
                    "mean": [1.75, 0.58],
                    "scale": [0.60, 0.18],
                    "n_tp": 18,
                    "n_fp": 5,
                }
            },
        }
        _write_json(pkg_src / "clc_params.json", clc_params)
        _write_json(pkg_src / "pal_report.json", {
            "schema_version": "m31.pal.report.v1",
            "run_id": uncalibrated_s2[0]["run_id"],
            "source_round_id": 1,
            "next_labeled_round": 2,
            "checkpoint_sha256": "c" * 64,
            "selection_context_id": "pal_ctx_test",
            "calibration_holdout": {"brier": 0.145, "tp_rate": 0.76, "n_boxes": 50, "per_class": {"pedestrian": {"n": 10, "brier": 0.16}}},
            "per_class": {"pedestrian": pool_ids[:2], "car": pool_ids[2:4]},
        })
        _write_json(pkg_src / "selection.json", {
            "method": "pal",
            "round_id": 2,
            "seed": 31,
            "budget": 4,
            "selected_ids": pool_ids[:4],
            "labeled_ids": pool_ids[:6],
        })

        p3_zip = self.scratch / "p3_handoff.zip"
        with zipfile.ZipFile(p3_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fname in ["assessments.jsonl", "clc_params.json", "pal_report.json", "selection.json"]:
                zf.write(pkg_src / fname, fname)

        p3_out = self.scratch / "p3_out"
        audit = eval_v223.verify_and_ingest_p3_handoff(
            p3_zip,
            s3_path=s3_p3_path,
            out_dir=p3_out,
        )
        self.assertEqual(audit["n_s2_rows"], len(p3_s2_rows))
        self.assertEqual(audit["calib_effort_policy"]["frozen_on_split"], "calib")
        self.assertEqual(audit["calib_effort_policy"]["n_calib_images"], len(calib_ids))
        self.assertTrue((p3_out / "calib_effort_policy_v1.json").is_file())
        self.assertTrue((p3_out / "clc_params_r1.json").is_file())
        self.assertTrue((p3_out / "p3_handoff_audit.md").is_file())

        # Verify CLC Fig. 2 plotter accepts P3 clc_params.json schema directly
        clc_png = self.scratch / "fig2_p3_clc.png"
        sample_points = [
            {"round_id": 1, "class_name": "pedestrian", "conf": 0.85, "pre_nms_count": 4.0, "is_tp": 1},
            {"round_id": 1, "class_name": "pedestrian", "conf": 0.80, "pre_nms_count": 3.0, "is_tp": 1},
            {"round_id": 1, "class_name": "pedestrian", "conf": 0.42, "pre_nms_count": 1.0, "is_tp": 0},
            {"round_id": 1, "class_name": "pedestrian", "conf": 0.35, "pre_nms_count": 2.0, "is_tp": 0},
            {"round_id": 1, "class_name": "pedestrian", "conf": 0.65, "pre_nms_count": 2.0, "is_tp": 1},
        ]
        by_round, norm_bounds = plot_v223._normalize_fig2_payload(
            {**clc_params, "records": sample_points},
            "pedestrian",
        )
        self.assertIn(1, norm_bounds)
        self.assertTrue(plot_v223.plot_fig2_clc_boundary(by_round, norm_bounds, "pedestrian", clc_png))
        self.assertTrue(clc_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

        # Verify evaluate_bundle applies frozen Calib effort_policy when S2 has effort_proxy=None
        with (bdir / "assessments.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for row in uncalibrated_s2:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        summary = eval_v223.evaluate_bundle(
            bundle_dir=bdir,
            prereg_path=None,
            out_md=None,
            splits=("test",),
            effort_policy_path=p3_out / "calib_effort_policy_v1.json",
        )
        self.assertEqual(
            summary["run_metadata"]["effort_policy_id"],
            audit["calib_effort_policy"]["effort_policy_id"],
        )
        test_rows = [r for r in summary["per_image"] if r["split"] == "test" and r["n_boxes"] > 0]
        self.assertTrue(all(r["effort_proxy"] in ("low", "medium", "high") for r in test_rows))
        self.assertTrue(all(r["effort_proxy_ord"] in (0, 1, 2) for r in test_rows))

        # Verify refusal if selection.json leaks a calib/test image ID
        bad_zip = self.scratch / "p3_bad_leak.zip"
        _write_json(pkg_src / "selection.json", {
            "method": "pal",
            "round_id": 2,
            "seed": 31,
            "budget": 2,
            "selected_ids": [pool_ids[0], calib_ids[0]],
            "labeled_ids": [pool_ids[0], calib_ids[0]],
        })
        with zipfile.ZipFile(bad_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fname in ["assessments.jsonl", "clc_params.json", "pal_report.json", "selection.json"]:
                zf.write(pkg_src / fname, fname)
        with self.assertRaises(ContractError):
            eval_v223.verify_and_ingest_p3_handoff(
                bad_zip,
                s3_path=s3_p3_path,
            )

    def test_p3_effort_policy_freeze_is_never_refit_on_later_round(self):
        bdir = self.scratch / "p3_freeze"
        _build_synthetic_bundle(bdir)
        s3_path = bdir / "split_manifest.jsonl"
        s2_rows = [json.loads(ln) for ln in (bdir / "assessments.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        pkg_src = self.scratch / "p3_freeze_src"
        pkg_src.mkdir(parents=True, exist_ok=True)

        def _build_round_package(round_id: int, efp_scale: float, zip_name: str) -> Path:
            rows = []
            for r in s2_rows:
                row = dict(r)
                row["round_id"] = round_id
                row["effort_proxy"] = None
                row["effort_policy_id"] = None
                if row["expected_fp"] is not None:
                    row["expected_fp"] = round(row["expected_fp"] * efp_scale, 6)
                rows.append(row)
            _write_jsonl(pkg_src / "assessments.jsonl", rows)
            _write_json(pkg_src / "clc_params.json", {
                "estimator_id": "lius_clc_v1:test", "round_id": round_id,
                "pooled": {"source": "pooled", "coef": [0.3, 1.5], "intercept": 2.5,
                           "mean": [1.6, 0.6], "scale": [0.6, 0.2], "n_tp": 20, "n_fp": 2},
                "per_class": {},
            })
            _write_json(pkg_src / "pal_report.json", {
                "run_id": f"round{round_id}", "source_round_id": round_id,
                "next_labeled_round": round_id + 1, "checkpoint_sha256": "c" * 64,
                "calibration_holdout": {"brier": 0.14, "tp_rate": 0.76, "n_boxes": 50, "per_class": {}},
                "per_class": {},
            })
            _write_json(pkg_src / "selection.json", {
                "method": "pal", "round_id": round_id + 1, "seed": 31,
                "budget": 0, "selected_ids": [], "labeled_ids": [],
            })
            zp = self.scratch / zip_name
            with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fname in ["assessments.jsonl", "clc_params.json", "pal_report.json", "selection.json"]:
                    zf.write(pkg_src / fname, fname)
            return zp

        out_dir = self.scratch / "p3_freeze_out"
        r1 = eval_v223.verify_and_ingest_p3_handoff(_build_round_package(1, 1.0, "p3_r1.zip"), s3_path=s3_path, out_dir=out_dir)
        frozen_bytes = (out_dir / "calib_effort_policy_v1.json").read_bytes()
        self.assertIn("_r1:", r1["calib_effort_policy"]["effort_policy_id"])
        self.assertIsNone(r1["frozen_policy_reused_from_round"])

        # Re-running the same round may refresh the frozen file, never a later one.
        eval_v223.verify_and_ingest_p3_handoff(_build_round_package(1, 1.0, "p3_r1_again.zip"), s3_path=s3_path, out_dir=out_dir)
        self.assertEqual((out_dir / "calib_effort_policy_v1.json").read_bytes(), frozen_bytes)

        r2 = eval_v223.verify_and_ingest_p3_handoff(_build_round_package(2, 3.0, "p3_r2.zip"), s3_path=s3_path, out_dir=out_dir)
        self.assertEqual((out_dir / "calib_effort_policy_v1.json").read_bytes(), frozen_bytes)
        self.assertEqual(r2["frozen_policy_reused_from_round"], 1)
        self.assertEqual(r2["calib_effort_policy"]["effort_policy_id"], r1["calib_effort_policy"]["effort_policy_id"])
        later = r2["calib_effort_policy"]["later_round_diagnostics"]
        self.assertEqual(later["source_round_id"], 2)
        self.assertGreater(
            later["quantiles_not_applied"]["high_ge_p85"],
            r1["calib_effort_policy"]["quantiles"]["high_ge_p85"],
        )
        self.assertTrue((out_dir / "clc_params_r2.json").is_file())
        md_text = (out_dir / "p3_handoff_audit.md").read_text(encoding="utf-8")
        self.assertIn("GIỮ NGUYÊN chính sách khóa từ vòng `1`", md_text)
        self.assertIn("PAL từ P3 (`p3_r2.zip`)", md_text)

    def test_real_p3_handoff_if_present(self):
        real_zip = REPO.parent / "P3_to_P2_round1_v2.zip"
        if not real_zip.is_file():
            self.skipTest("P3_to_P2_round1_v2.zip not present in parent workspace")
        audit = eval_v223.verify_and_ingest_p3_handoff(real_zip)
        self.assertEqual(audit["n_s2_rows"], 11500)
        self.assertEqual(audit["split_counts"], {"calib": 500, "pool": 10000, "test": 1000})
        self.assertEqual(audit["n_selected"], 250)
        self.assertEqual(audit["calib_effort_policy"]["n_calib_images"], 500)

    def test_map50_replica_matches_ultralytics_and_hand_case(self):
        # Hand case, one class: confidence order .9 TP, .8 TP, .6 FP, .4 TP over 3 GT.
        # The envelope is 1.0 up to recall 2/3 and 0.75 after it; np.interp returns the trailing
        # sentinel (0.0) at recall 1.0, so the 101-point trapezoid gives 0.9125.
        pred = {
            "img_a": (np.array([[0, 0, 10, 10]], dtype=np.float64), np.array([2]), np.array([0.9])),
            "img_b": (
                np.array([[0, 0, 10, 10], [100, 100, 110, 110], [20, 20, 30, 30]], dtype=np.float64),
                np.array([2, 2, 2]),
                np.array([0.8, 0.6, 0.4]),
            ),
        }
        gt = {
            "img_a": {"boxes": [{"gt_id": "a0", "xyxy": [0, 0, 10, 10], "class_name": "car"}]},
            "img_b": {
                "boxes": [
                    {"gt_id": "b0", "xyxy": [0, 0, 10, 10], "class_name": "car"},
                    {"gt_id": "b1", "xyxy": [20, 20, 30, 30], "class_name": "car"},
                    {"gt_id": "b2", "xyxy": [50, 50, 60, 60], "class_name": "train", "ignore": True},
                    {"gt_id": "b3", "xyxy": [70, 70, 80, 80], "class_name": "trailer"},
                ]
            },
        }
        result = eval_v223.compute_map50(["img_a", "img_b"], pred.get, gt)
        self.assertEqual((result["n_gt_boxes"], result["n_pred_boxes"], result["n_classes_with_gt"]), (3, 4, 1))
        self.assertEqual(result["n_ignored_gt_boxes"], 2)  # ignore flag + class outside BDD10
        self.assertAlmostEqual(result["map50"], 0.9125, places=9)
        self.assertAlmostEqual(result["ap50"]["car"], 0.9125, places=9)

        # A class with ground truth but no prediction scores 0 and still enters the mean.
        gt["img_a"]["boxes"].append({"gt_id": "a9", "xyxy": [40, 40, 60, 60], "class_name": "rider"})
        result_two = eval_v223.compute_map50(["img_a", "img_b"], pred.get, gt)
        self.assertEqual(result_two["n_classes_with_gt"], 2)
        self.assertEqual(result_two["ap50"]["rider"], 0.0)
        self.assertAlmostEqual(result_two["map50"], 0.9125 / 2, places=6)

        # Same numbers as Ultralytics' own match_predictions + ap_per_class/compute_ap on randomised data.
        try:
            import torch
            from ultralytics.models.yolo.detect.val import DetectionValidator
            from ultralytics.utils.metrics import ap_per_class, box_iou, compute_ap as lib_compute_ap
        except Exception as exc:  # pragma: no cover - depends on the optional heavy dependency
            self.skipTest(f"ultralytics not importable: {exc}")
        self.assertAlmostEqual(
            lib_compute_ap([1 / 3, 2 / 3, 2 / 3, 1.0], [1.0, 1.0, 2 / 3, 0.75])[0], 0.9125, places=12
        )
        rng = np.random.default_rng(31)
        names = list(eval_v223.BDD10_CLASSES[:4])
        gt_docs, preds, ids = {}, {}, []
        tp_rows, conf_rows, pred_cls_rows, target_cls_rows = [], [], [], []
        validator = DetectionValidator.__new__(DetectionValidator)
        validator.iouv = torch.linspace(0.5, 0.95, 10)
        for i in range(60):
            iid = f"lib_{i:03d}"
            ids.append(iid)
            n_gt = int(rng.integers(0, 6))
            gt_xyxy = np.column_stack(
                [rng.uniform(0, 300, n_gt), rng.uniform(0, 300, n_gt), rng.uniform(30, 110, n_gt), rng.uniform(30, 110, n_gt)]
            )
            gt_xyxy[:, 2:] += gt_xyxy[:, :2]
            gt_cls = rng.integers(0, len(names), n_gt)
            gt_docs[iid] = {
                "boxes": [
                    {"gt_id": f"{iid}_g{j}", "xyxy": [float(v) for v in gt_xyxy[j]], "class_name": names[int(gt_cls[j])]}
                    for j in range(n_gt)
                ]
            }
            keep = rng.random(n_gt) < 0.7
            jitter = rng.uniform(-14, 14, (int(keep.sum()), 4))
            noise = np.column_stack([
                rng.uniform(0, 300, 3), rng.uniform(0, 300, 3), rng.uniform(40, 120, 3), rng.uniform(40, 120, 3)
            ])
            det_xyxy = np.vstack([gt_xyxy[keep] + jitter, noise])
            det_cls = np.concatenate([gt_cls[keep], rng.integers(0, len(names), 3)]).astype(np.int64)
            conf = rng.uniform(0.05, 0.99, len(det_cls))
            preds[iid] = (det_xyxy.astype(np.float64), det_cls, conf)
            target_cls_rows.append(gt_cls.astype(np.int64))
            conf_rows.append(conf)
            pred_cls_rows.append(det_cls)
            if n_gt and len(det_cls):
                iou = box_iou(torch.tensor(gt_xyxy, dtype=torch.float32), torch.tensor(det_xyxy, dtype=torch.float32))
                tp_rows.append(validator.match_predictions(torch.tensor(det_cls), torch.tensor(gt_cls.astype(np.int64)), iou).numpy())
            else:
                tp_rows.append(np.zeros((len(det_cls), 10), dtype=bool))
        lib = ap_per_class(np.concatenate(tp_rows), np.concatenate(conf_rows), np.concatenate(pred_cls_rows), np.concatenate(target_cls_rows))
        ap_lib, unique = lib[5][:, 0], lib[6]
        mine = eval_v223.compute_map50(ids, preds.get, gt_docs, names)
        for idx, c in enumerate(unique):
            self.assertAlmostEqual(mine["ap50"][names[int(c)]], float(ap_lib[idx]), places=6, msg=names[int(c)])
        self.assertAlmostEqual(mine["map50"], float(ap_lib.mean()), places=6)

    def test_p1_handoff_package_verification_map_and_refusals(self):
        bdir = self.scratch / "p1_pkg_bundle"
        _build_synthetic_bundle(bdir)
        pkg = _build_p1_package(bdir, n_rounds=2)
        zip_ok = _zip_members(pkg["members"], self.scratch / "p1_pkg_ok.zip")
        s3_path = bdir / "split_manifest.jsonl"
        csv_path = _write_al_metrics_csv(self.scratch / "p1_metrics.csv", pkg["csv_rows"])
        s2_test_rows = [r for r in _read_jsonl(bdir / "assessments.jsonl") if r["image_id"].startswith("synth_test_")]

        store = eval_v223.GtStore(bdir / "gt")
        try:
            audit = eval_v223.verify_and_ingest_p1_handoff(
                zip_ok, method="random", s3_path=s3_path, s2_rows=s2_test_rows, s2_round_id=1,
                al_metrics_path=csv_path, gt_store=store, out_dir=self.scratch / "p1_pkg_out",
            )
        finally:
            store.close()
        self.assertEqual([r["round_id"] for r in audit["rounds"]], [1, 2])
        self.assertEqual(audit["map_status"], "COMPUTED")
        self.assertEqual(audit["s2_join"]["images_matched"], 30)
        self.assertTrue(all(r["checkpoint_matches_p2"] for r in audit["rounds"]))
        map_r1, map_r2 = (r["map50"]["all"]["map50"] for r in audit["rounds"])
        self.assertTrue(0.0 < map_r1 <= 1.0)
        self.assertLess(map_r2, map_r1)  # the confident false positives of round 2 lower precision
        self.assertIsNone(audit["rounds"][0]["map50"]["scope"])  # no image metadata -> no scope cell
        rows = _read_csv_rows(csv_path)
        self.assertEqual([r["method"] for r in rows], ["initial_shared", "random"])
        self.assertTrue(all(r["test_predictions_verified"] == "True" and r["test_evaluated"] == "True" and r["map50_all"] for r in rows))
        self.assertEqual([r["ap50_scope"] for r in rows], ["", ""])
        md_text = (self.scratch / "p1_pkg_out" / "p1_handoff_audit.md").read_text(encoding="utf-8")
        self.assertIn("Đã tính trên `Test`", md_text)
        self.assertIn("30 / 30", md_text)

        # With per-image timeofday the scope cell (pedestrian x night) is filled in.
        attrs = {r["image_id"]: r["extensions"]["attributes"] for r in _read_jsonl(bdir / "test_s1.jsonl")}
        meta_path = self.scratch / "p1_metadata.jsonl"
        _write_jsonl(meta_path, [{"image_id": iid, **a} for iid, a in attrs.items()])
        store = eval_v223.GtStore(bdir / "gt")
        try:
            audit_meta = eval_v223.verify_and_ingest_p1_handoff(
                zip_ok, s3_path=s3_path, gt_store=store, metadata_map=eval_v223.load_metadata_map(meta_path),
                scope_cfg=eval_v223.load_scope_config(None),
            )
        finally:
            store.close()
        self.assertEqual(audit_meta["scope_metadata_images"], 15)
        scope_cell = audit_meta["rounds"][0]["map50"]["scope"]
        self.assertEqual(scope_cell["focus_class"], "pedestrian")
        self.assertGreater(scope_cell["n_gt_focus_class"], 0)
        self.assertIsNotNone(scope_cell["ap50_focus_class"])

        counter = iter(range(1000))

        def _rezip(**changes):
            return _zip_members({**pkg["members"], **changes}, self.scratch / f"p1_pkg_bad_{next(counter)}.zip")

        base = dict(method="random", s3_path=s3_path)
        # (a) a prediction file hash that does not match its declaration
        s1_meta = json.loads(pkg["members"]["s1_pal_eval/test_inference.json"])
        s1_meta["rounds"][0]["predictions_sha256"] = "0" * 64
        with self.assertRaisesRegex(ContractError, "predictions_sha256 mismatch"):
            eval_v223.verify_and_ingest_p1_handoff(_rezip(**{"s1_pal_eval/test_inference.json": _json_bytes(s1_meta)}), **base)
        # (b) inference config drift from the spec locked by P2 + P5
        cfg = json.loads(pkg["members"]["test_inference_config.json"])
        cfg["ap_test_eval"]["nms_iou"] = 0.6
        with self.assertRaisesRegex(ContractError, "drifted from the locked spec"):
            eval_v223.verify_and_ingest_p1_handoff(_rezip(**{"test_inference_config.json": _json_bytes(cfg)}), **base)
        # (c) a lock file that no longer matches the S3 image hashes
        lock = json.loads(pkg["members"]["test.lock.json"])
        lock["entries"][0]["sha256"] = "f" * 64
        with self.assertRaisesRegex(ContractError, "image sha256 mismatch"):
            eval_v223.verify_and_ingest_p1_handoff(_rezip(**{"test.lock.json": _json_bytes(lock)}), **base)
        # (d) a declared hash that is fine but S1 content violating the cache floor
        member = "s1_pal_eval/random_round1_predictions.jsonl"
        s1_rows = _read_jsonl_bytes(pkg["members"][member])
        target = next(r for r in s1_rows if r["boxes"])
        target["boxes"][0]["conf"] = 0.2
        bad_raw = _jsonl_bytes(s1_rows)
        s1_meta = json.loads(pkg["members"]["s1_pal_eval/test_inference.json"])
        s1_meta["rounds"][0]["predictions_sha256"] = hashlib.sha256(bad_raw).hexdigest()
        with self.assertRaisesRegex(ContractError, "conf below the declared cache floor"):
            eval_v223.verify_and_ingest_p1_handoff(
                _rezip(**{member: bad_raw, "s1_pal_eval/test_inference.json": _json_bytes(s1_meta)}), **base
            )
        # (e) S1/P1 boxes that cannot be joined with S2/P3 of the same round
        ghost = {**s2_test_rows[2], "boxes": s2_test_rows[2]["boxes"] + [{"box_id": "ghost", "p_tp": 0.5, "lius": 0.7}]}
        with self.assertRaisesRegex(ContractError, "box_id sets differ"):
            eval_v223.verify_and_ingest_p1_handoff(zip_ok, s2_rows=s2_test_rows[:2] + [ghost] + s2_test_rows[3:], s2_round_id=1, **base)
        # (f) a checkpoint that is not the one P2 handed off for this round
        wrong = [dict(r, checkpoint_sha256="b" * 64) if r["round_id"] == 2 else r for r in pkg["csv_rows"]]
        wrong_csv = _write_al_metrics_csv(self.scratch / "p1_metrics_wrong.csv", wrong)
        with self.assertRaisesRegex(ContractError, "is not the checkpoint P2 handed off"):
            eval_v223.verify_and_ingest_p1_handoff(zip_ok, al_metrics_path=wrong_csv, **base)
        # (g) GT for a subset of Test only: mAP stays pending instead of being computed on a subset
        partial_gt = self.scratch / "p1_partial_gt"
        shutil.copytree(bdir / "gt", partial_gt)
        (partial_gt / "synth_test_002.json").unlink()
        store = eval_v223.GtStore(partial_gt)
        try:
            audit_partial = eval_v223.verify_and_ingest_p1_handoff(zip_ok, gt_store=store, **base)
        finally:
            store.close()
        self.assertEqual(audit_partial["map_status"], "PENDING_GT_TEST")
        self.assertEqual(audit_partial["gt_missing"], 1)
        self.assertTrue(all(r["map50"] is None for r in audit_partial["rounds"]))

    def test_p4_inputs_scope_fault_schemas_and_one_command_round_evaluation(self):
        bdir = self.scratch / "p4_e2e_bundle"
        _build_synthetic_bundle(bdir)
        out_dir = self.scratch / "p4_e2e_out"
        pkg = _build_p1_package(bdir, n_rounds=1)
        zip_ok = _zip_members(pkg["members"], self.scratch / "p4_e2e_p1.zip")
        s3_path = bdir / "split_manifest.jsonl"
        csv_path = _write_al_metrics_csv(self.scratch / "p4_e2e_metrics.csv", pkg["csv_rows"])
        # Like the real P3 package: effort_proxy is null, so the frozen Calib policy has to assign it.
        s2_test_rows = [
            {**r, "effort_proxy": None, "effort_policy_id": None}
            for r in _read_jsonl(bdir / "assessments.jsonl") if r["image_id"].startswith("synth_test_")
        ]
        weights = pkg["weights_by_round"][1]

        store = eval_v223.GtStore(bdir / "gt")
        try:
            p1_audit = eval_v223.verify_and_ingest_p1_handoff(
                zip_ok, method="random", s3_path=s3_path, s2_rows=s2_test_rows, s2_round_id=1,
                al_metrics_path=csv_path, gt_store=store, out_dir=out_dir,
            )
        finally:
            store.close()
        fake_p3 = {
            "package": "synth_p3.zip",
            "source_round_id": 1,
            "s2_rows_by_split": {"test": s2_test_rows},
            "member_sha256": {"assessments.jsonl": "d" * 64},
            "calibration_holdout": {
                "n_images": 30, "n_boxes": 100, "brier": 0.2, "tp_rate": 0.7,
                "per_class": {"pedestrian": {"n": 10, "brier": 0.21, "tp_rate": 0.6}},
            },
            "clc_bundle": {
                "round_id": 1,
                "decision_boundaries_fig2": [{
                    "round_id": 1, "class_name": "pedestrian", "source": "class", "beta0": 2.23, "beta1": 0.65,
                    "beta2": 1.36, "scaler_mean": [1.75, 0.58], "scaler_scale": [0.6, 0.18], "use_log1p": True,
                }],
            },
        }

        # P4's published inputs, laid out like the repo, built from a GT-based run of the same S1.
        base = eval_v223.evaluate_bundle(bundle_dir=bdir, splits=("test",), out_md=None)
        ec_rows = [
            {
                "schema_version": "m31.v223.edit_cost.v1", "image_id": r["image_id"], "split": "test",
                "run_id": "synth-pal-eval-v1", "round_id": 1, "detector_id": "yolo11s_synth",
                "weights_sha256": weights, "matching_policy": dict(eval_v223.P4_T04_POLICY),
                "n_pred": r["n_boxes"], "is_zero_detection": r["n_boxes"] == 0,
                "B_full": r["B_full"], "B_visible": r["B_existing"], "B_add": r["B_missed"],
                "counts": {"TP": 0, "delete": r["B_existing"], "add": r["B_missed"], "relabel": 0, "resize": 0,
                           "both": 0, "ignore": 0, "invalid_geometry": 0, "unsupported": 0},
            }
            for r in base["per_image"]
        ]
        ec_raw = _jsonl_bytes(ec_rows)
        totals: dict = {}
        for row in ec_rows:
            for key, value in row["counts"].items():
                totals[key] = totals.get(key, 0) + value
        s3_sha = hashlib.sha256(s3_path.read_bytes()).hexdigest()
        matrix_raw = _json_bytes({"schema_version": "m31.v223.calib_slice_matrix.v1", "pedestrian_night_cell": {"n_gt_objects": 59}})
        p4_root = self.scratch / "p4_root"
        for rel, raw in {
            "m31/scope_v2.23.json": _json_bytes({
                "schema_version": "m31.v223.scope.v1", "kept_q13_default": True,
                "focus_class": "pedestrian", "focus_condition": {"axis": "timeofday", "value": "night"},
                "evidence": {
                    "split_manifest_sha256": s3_sha,
                    "calib_slice_matrix_sha256": hashlib.sha256(matrix_raw).hexdigest(),
                    "detector_run": {"weights_sha256": weights},
                },
            }),
            "reports/m31_v223/edit_cost_test_round1.jsonl": ec_raw,
            "reports/m31_v223/edit_cost_test_round1_summary.json": _json_bytes({
                "schema_version": "m31.v223.edit_cost_summary.v1", "split": "test", "n_images": len(ec_rows),
                "matching_policy": dict(eval_v223.P4_T04_POLICY),
                "detector_run": {"weights_sha256": weights},
                "disposition_totals": totals,
                "hashes": {"edit_cost_jsonl_sha256": hashlib.sha256(ec_raw).hexdigest()},
            }),
            "reports/m31_v223/fault_injection_round1.json": _json_bytes({
                "schema_version": "m31.v223.fault_injection_report.v1", "seed": 31, "split": "test", "n_test_images": 30,
                "estimator": {"estimator_id": "lius_clc_v1:test"},
                "calib_thresholds": {"quality_score_p15": 74.89, "expected_fp_p85": 3.2597},
                "scenarios": [
                    {"scenario": "shift", "n_injected_boxes": 10, "n_injected_images": 6,
                     "image_level": {"autoqc_delta_recall": 0.0, "pal_calib_thr_recall": 0.3,
                                     "combined_calib_thr_recall": 0.35, "clean_false_alarm_combined": 0.3},
                     "box_level": {"combined_calib_thr_recall": 0.1}},
                    {"scenario": "class_swap", "n_injected_boxes": 8, "n_injected_images": 5,
                     "image_level": {"autoqc_delta_recall": 0.0, "pal_calib_thr_recall": 0.6,
                                     "combined_calib_thr_recall": 0.7, "clean_false_alarm_combined": 0.31},
                     "box_level": {"combined_calib_thr_recall": 0.5}},
                ],
            }),
            "reports/m31_v223/leakage.json": _json_bytes({"passed": True, "group_leakage_count": 0}),
            "reports/m31_v223/calib_slice_matrix_round1.json": matrix_raw,
        }.items():
            path = p4_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)

        p4 = eval_v223.load_p4_published_inputs(round_id=1, local_dir=p4_root, s3_sha=s3_sha)
        self.assertEqual(p4["b_full_summary"]["n_images"], 30)
        self.assertEqual(p4["source"]["kind"], "directory")
        self.assertEqual(p4["fault_injection"]["by_fault"][0]["recall"], 0.35)
        self.assertEqual(p4["fault_injection"]["false_alarm_clean_range"], [0.3, 0.31])
        scope = eval_v223.load_scope_config(p4["scope"])
        self.assertEqual((scope["class_name"], scope["condition_key"], scope["condition_value"]), ("pedestrian", "timeofday", "night"))
        self.assertTrue(scope["kept_q13_default"])
        self.assertEqual(eval_v223.load_scope_config({**p4["scope"], "focus_class": "rider", "focus_condition": {"axis": "weather", "value": "rainy"}})["label"], "rider × rainy")

        # P4 inputs are refused when they are internally inconsistent.
        summary_path = p4_root / "reports/m31_v223/edit_cost_test_round1_summary.json"
        summary_doc = json.loads(summary_path.read_text(encoding="utf-8"))
        summary_doc["hashes"]["edit_cost_jsonl_sha256"] = "0" * 64
        summary_path.write_bytes(_json_bytes(summary_doc))
        with self.assertRaisesRegex(ContractError, "differs from its own summary"):
            eval_v223.load_p4_published_inputs(round_id=1, local_dir=p4_root)
        summary_doc["hashes"]["edit_cost_jsonl_sha256"] = hashlib.sha256(ec_raw).hexdigest()
        summary_doc["matching_policy"]["keep_iou"] = 0.5
        summary_path.write_bytes(_json_bytes(summary_doc))
        with self.assertRaisesRegex(ContractError, "not the T-04 primary matcher"):
            eval_v223.load_p4_published_inputs(round_id=1, local_dir=p4_root)

        # An external B_full table must describe the very S1 under evaluation (bundle S1 uses weights "a"*64).
        table = [{"image_id": r["image_id"], "B_full": r["B_full"], "n_pred": r["n_boxes"], "weights_sha256": "a" * 64,
                  "counts": {"delete": r["B_existing"], "add": r["B_missed"]}} for r in base["per_image"]]
        same = eval_v223.evaluate_bundle(bundle_dir=bdir, splits=("test",), b_full_path=table, out_md=None)
        self.assertEqual(same["b_full_totals"]["total_b_full"], base["b_full_totals"]["total_b_full"])
        self.assertTrue(same["b_full_source"]["external_table"])
        with self.assertRaisesRegex(ContractError, "was computed on"):
            eval_v223.evaluate_bundle(bundle_dir=bdir, splits=("test",), b_full_path=[dict(table[0], n_pred=table[0]["n_pred"] + 1)] + table[1:], out_md=None)
        with self.assertRaisesRegex(ContractError, "partial table"):
            eval_v223.evaluate_bundle(bundle_dir=bdir, splits=("test",), b_full_path=table[:-1], out_md=None)
        with self.assertRaisesRegex(ContractError, "comes from checkpoint"):
            eval_v223.evaluate_bundle(bundle_dir=bdir, splits=("test",), b_full_path=[dict(r, weights_sha256="e" * 64) for r in table], out_md=None)

        policy_path = self.scratch / "p4_e2e_policy.json"
        _write_json(policy_path, {
            "effort_policy_id": "calib_efp_q50_q85_r1:test", "schema_version": "m31.v223.calib_effort_policy.v1",
            "frozen_on_split": "calib", "source_round_id": 1, "quantiles": {"low_lt_p50": 0.9, "high_ge_p85": 2.0},
        })
        attrs = {r["image_id"]: r["extensions"]["attributes"] for r in _read_jsonl(bdir / "test_s1.jsonl")}
        meta_path = self.scratch / "p4_e2e_metadata.jsonl"
        _write_jsonl(meta_path, [{"image_id": iid, **a} for iid, a in attrs.items()])

        # One command, everything available: GT Test as a ZIP archive.
        gt_zip = self.scratch / "p4_e2e_gt.zip"
        with zipfile.ZipFile(gt_zip, "w") as zf:
            for gt_file in sorted((bdir / "gt").glob("*.json")):
                zf.write(gt_file, f"gt_test/{gt_file.name}")
        common = dict(p1_audit=p1_audit, round_id=1, p3_audit=fake_p3, p4_inputs=p4, metadata_path=meta_path,
                      al_metrics_path=csv_path, effort_policy_path=policy_path, prereg_path=None)
        summary = eval_v223.evaluate_round_from_handoffs(
            **common, gt_dir=gt_zip, out_md=out_dir / "results.md", json_out=out_dir / "eval_summary.json",
            fig_data_out_dir=out_dir,
        )
        meta = summary["run_metadata"]
        self.assertEqual((meta["round_id"], meta["n_images_evaluated"], meta["n_images_with_gt"]), (1, 30, 30))
        self.assertEqual(summary["calibration"]["all"]["status"], "ok")
        self.assertEqual(summary["b_full_totals"]["total_b_full"], base["b_full_totals"]["total_b_full"])
        self.assertEqual(summary["gates"]["test_lock"]["passed"], True)
        self.assertGreater(meta["n_effort_proxy_assigned_by_frozen_policy"], 0)
        self.assertEqual(summary["inputs"]["gt_test"]["status"], "available")
        self.assertEqual(summary["inputs"]["b_full"]["status"], "verified")
        self.assertEqual(summary["inputs"]["scope"]["status"], "kept_q13_default")
        md_text = (out_dir / "results.md").read_text(encoding="utf-8")
        for expected in (
            "## 0. Nguồn dữ liệu", "ĐÃ KIỂM CHỨNG", "Recall ảnh — AutoQC (Δ)", "lius_clc_v1:test",
            "Tham chiếu chẩn đoán trên `Calib` holdout", "bảng T-04 primary ngoài",
        ):
            self.assertIn(expected, md_text)
        self.assertNotIn("Đang chặn các phép đo sau", md_text)
        self.assertTrue(all(v["n_records"] > 0 for v in summary["figure_data"].values()))
        json.loads((out_dir / "eval_summary.json").read_text(encoding="utf-8"))  # strictly serialisable

        manifest = plot_v223.generate_plots(
            eval_summary=summary, al_metrics_path=csv_path,
            fig2_data_path=Path(summary["figure_data"]["fig2"]["path"]),
            fig3_data_path=Path(summary["figure_data"]["fig3"]["path"]),
            clc_params=fake_p3["clc_bundle"], out_dir=out_dir / "plots",
        )
        self.assertEqual(
            set(manifest["generated"]),
            {"calibration_curve", "effort_vs_bfull", "al_map_curve", "fig2_clc_boundary", "fig3_lius_feature_space"},
        )

        # Without GT Test the same command still runs and states exactly what stays blocked.
        summary_nogt = eval_v223.evaluate_round_from_handoffs(
            **common, gt_dir=None, out_md=out_dir / "results_nogt.md", json_out=out_dir / "eval_summary_nogt.json",
            fig_data_out_dir=self.scratch / "p4_e2e_fig_nogt",
        )
        self.assertEqual(summary_nogt["calibration"]["all"]["status"], "unavailable")
        self.assertEqual(summary_nogt["inputs"]["gt_test"]["status"], "MISSING")
        self.assertEqual(summary_nogt["figure_data"]["fig2"]["n_records"], 0)
        md_nogt = (out_dir / "results_nogt.md").read_text(encoding="utf-8")
        self.assertIn("Đang chặn các phép đo sau", md_nogt)
        self.assertIn("Brier/ECE trên `Test`, mAP@0.5 trên `Test` và Fig. 2", md_nogt)
        manifest_nogt = plot_v223.generate_plots(
            eval_summary=summary_nogt, al_metrics_path=csv_path,
            fig2_data_path=Path(summary_nogt["figure_data"]["fig2"]["path"]),
            fig3_data_path=Path(summary_nogt["figure_data"]["fig3"]["path"]), out_dir=out_dir / "plots_nogt",
        )
        self.assertEqual(set(manifest_nogt["generated"]), {"effort_vs_bfull", "al_map_curve", "fig3_lius_feature_space"})
        self.assertIn("requires GT", manifest_nogt["skipped"].get("fig2_clc_boundary", ""))

        # GT for only part of the evaluated images is refused rather than scored on a subset.
        partial_gt = self.scratch / "p4_e2e_partial_gt"
        shutil.copytree(bdir / "gt", partial_gt)
        (partial_gt / "synth_test_003.json").unlink()
        s1_rows = {str(r["image_id"]): r for r in p1_audit["rounds"][0]["s1"]["rows"]}
        with self.assertRaisesRegex(ContractError, "partial GT set"):
            eval_v223.evaluate_bundle(
                s1_rows=s1_rows, s2_rows={str(r["image_id"]): r for r in s2_test_rows},
                s3_rows=p1_audit["s3_all"], gt_dir=partial_gt, splits=("test",), out_md=None,
            )

    def test_real_p1_handoff_if_present(self):
        real_zip = REPO.parent / "P1_to_P5_Random_Test.zip"
        if not real_zip.is_file():
            self.skipTest("P1_to_P5_Random_Test.zip not present in parent workspace")
        audit = eval_v223.verify_and_ingest_p1_handoff(real_zip)
        self.assertEqual([r["round_id"] for r in audit["rounds"]], [1, 2, 3, 4, 5])
        self.assertEqual(audit["n_test_images"], 1000)
        self.assertEqual(audit["map_status"], "PENDING_GT_TEST")
        self.assertEqual([r["s1"]["boxes"] for r in audit["rounds"]], [10233, 11350, 11814, 11975, 12874])
        self.assertTrue(all(r["s1"]["images"] == 1000 for r in audit["rounds"]))
        self.assertTrue(audit["chain"]["lock_matches_p4_branch"])


if __name__ == "__main__":
    unittest.main()


class PalRoundCheckpointsAndS3CrlfTests(unittest.TestCase):
    """CRLF-tolerant S3 hashing + P2 PAL trained-checkpoint rows (added 2026-12-09)."""

    def test_normalize_lf_bytes_hashes_like_git_blob(self):
        lf = b'{"image_id": "a"}\n{"image_id": "b"}\n'
        crlf = lf.replace(b"\n", b"\r\n")
        self.assertEqual(eval_v223._normalize_lf_bytes(crlf), lf)
        self.assertEqual(
            hashlib.sha256(eval_v223._normalize_lf_bytes(crlf)).hexdigest(),
            hashlib.sha256(lf).hexdigest(),
        )

    def test_merge_pal_checkpoint_rows_upserts_and_protects_tested_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "al_round_metrics.csv"
            fieldnames = list(eval_v223.AL_METRICS_FIELDNAMES)
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerow({
                    "method": "pal", "seed": 31, "round_id": 2, "n_labeled": 500,
                    "map50_all": 30.0, "ap50_scope": 40.0, "rare_class_selected_pct": 49.6,
                    "test_evaluated": "True", "checkpoint_sha256": "old",
                    "test_predictions_verified": "True",
                })
            meta_path = Path(tmp) / "pal_round_checkpoints.json"
            meta_path.write_text(json.dumps({
                "rounds": [
                    {"round_id": 2, "n_labeled": 500, "checkpoint_sha256": "c72f",
                     "rare_class_selected_pct": 57.6, "calib_map50": 0.37332, "train_time_min": 9.75},
                    {"round_id": 3, "n_labeled": 750, "checkpoint_sha256": "f79c",
                     "rare_class_selected_pct": 58.0, "calib_map50": 0.39771, "train_time_min": 16.78},
                ]
            }), encoding="utf-8")
            touched = eval_v223.merge_pal_checkpoint_rows(csv_path, meta_path)
            self.assertEqual(touched, 2)
            rows = {
                int(r["round_id"]): r
                for r in csv.DictReader(csv_path.open(encoding="utf-8-sig"))
                if r["method"] == "pal"
            }
            self.assertEqual(rows[2]["checkpoint_sha256"], "c72f")
            self.assertEqual(rows[2]["rare_class_selected_pct"], "57.6")
            self.assertEqual(rows[2]["calib_map50"], "0.37332")
            # đã chấm Test trước đó: không bị merge ghi đè số Test
            self.assertEqual(rows[2]["test_evaluated"], "True")
            self.assertEqual(rows[2]["map50_all"], "30.0")
            self.assertEqual(rows[2]["test_predictions_verified"], "True")
            self.assertEqual(rows[3]["checkpoint_sha256"], "f79c")
            self.assertEqual(rows[3]["test_evaluated"], "False")
            self.assertEqual(rows[3]["map50_all"], "")
            self.assertEqual(rows[3]["test_predictions_verified"], "False")

    def test_pool_rare_pct_counts_images_not_per_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            gt_dir = Path(tmp) / "gt"
            gt_dir.mkdir()
            boxes = {
                "img_a": [{"class_name": "car"}],
                "img_b": [{"class_name": "bus"}, {"class_name": "motorcycle"}],
                "img_c": [{"class_name": "train"}],
                "img_d": [{"class_name": "traffic light"}],
                "img_e": [{"class_name": "bicycle"}],
            }
            for iid, bs in boxes.items():
                (gt_dir / f"{iid}.json").write_text(
                    json.dumps({"image_id": iid, "boxes": bs}), encoding="utf-8"
                )
            ids = list(boxes)
            self.assertEqual(eval_v223._pool_rare_pct(ids, gt_dir), 60.0)
            self.assertIsNone(eval_v223._pool_rare_pct(ids, None))
