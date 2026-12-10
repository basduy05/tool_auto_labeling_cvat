"""Prepare only selected pool GT and Calib; train a fixed recipe without opening Test GT."""
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
import time

from PIL import Image

from tools.bdd_to_yolo import archive_index, convert_document, load_classes, open_source, ROOT, write_json, yolo_text
from tools.p2.handoff import digest, require, safe_child
from tools.validate_pal_contract import check_boxes, check_schema, load_json

ULTRALYTICS_VERSION = "8.4.208"
RECIPE = {"epochs": 20, "imgsz": 640, "batch": 16, "optimizer": "SGD", "lr0": 0.01,
          "lrf": 0.01, "momentum": 0.937, "weight_decay": 0.0005, "warmup_epochs": 3.0,
          "cos_lr": False, "patience": 0, "amp": False, "workers": 0,
          "deterministic": True, "resume": False, "save": True, "val": False, "plots": False,
          "cache": False}


def validate_selection(selection, handoff):
    require(selection.get("schema_version") == "m31.p2.selection.v1", "Unsupported selection state")
    require(selection.get("split_manifest_sha256") == handoff["split_manifest_sha256"] and
            selection.get("evidence_sha256") == handoff["evidence_sha256"], "Selection/P4 evidence mismatch")
    ids = selection.get("labeled_ids", [])
    round_id = selection.get("round_id")
    require(type(round_id) is int and 1 <= round_id <= 5 and
            len(ids) == round_id*250 and len(ids) == len(set(ids)), "Expected 250 images per round, rounds 1–5")
    require(all(k in handoff["rows"] and handoff["rows"][k]["split"] == "pool" for k in ids),
            "Train selection contains non-pool IDs")
    require(all(handoff["rows"][k]["labeled_round"] in (None, 1) for k in ids),
            "S3 must describe a base pool; keep changing AL state in P2 selection files")
    require(type(selection.get("seed")) is int, "Selection seed must be an integer")
    return ids


def canonical_to_legacy(document, row):
    check_schema(document, "ground_truth", "P4 selected GT")
    require(document["is_fixture"] is False and document["image_id"] == row["image_id"] and
            document["image_width"] == row["image_width"] and
            document["image_height"] == row["image_height"], "Canonical GT identity/dimensions mismatch")
    check_boxes(document["boxes"], row["image_width"], row["image_height"], "gt_id", row["image_id"])
    objects = []
    for b in document["boxes"]:
        objects.append({"id": b["gt_id"], "category": b["class_name"],
                        "box2d": dict(zip(("x1", "y1", "x2", "y2"), b["xyxy"])),
                        "attributes": b.get("attributes", {}), "ignore": b.get("ignore", False)})
    return {"name": row["image_id"], "frames": [{"objects": objects}]}


def prepare_dataset(handoff, selection_path, images_zip, labels_zip, output):
    selection = load_json(selection_path)
    train_ids = validate_selection(selection, handoff)
    calib_ids = sorted(k for k, r in handoff["rows"].items() if r["split"] == "calib")
    output = Path(output).resolve()
    require(not output.exists(), "Prepared output exists; choose a new directory")
    classes = load_classes(ROOT / "configs/m31/scope_bdd10.json")
    prepared = {"schema_version": "m31.p2.prepared.v1", "status": "running",
                "selection": selection, "selection_sha256": digest(selection_path),
                "class_names": classes, "recipe": RECIPE, "ultralytics_version": ULTRALYTICS_VERSION,
                "label_release": "BDD100K 2018", "files": [], "train_ids": train_ids,
                "calib_ids": calib_ids, "test_gt_read": False, "gt_recovery_events": [], "errors": []}
    output.mkdir(parents=True)
    write_json(output / "selection.json", selection)
    try:
        with open_source(images_zip) as iz, open_source(labels_zip) as lz:
            images = {split: archive_index(iz, split, ".jpg") for split in ("train", "val")}
            labels = {split: archive_index(lz, split, ".json") for split in ("train", "val")}
            for role, ids in (("train", train_ids), ("calib", calib_ids)):
                for kind in ("images", "labels"):
                    (output / kind / role).mkdir(parents=True)
                for key in ids:
                    row = handoff["rows"][key]
                    splits = [s for s in images if key in images[s]]
                    require(len(splits) == 1, "Missing/ambiguous image in source ZIP: " + key)
                    source_split = splits[0]
                    require(role != "train" or source_split == "train", "Pool train ID is not BDD source train")
                    declared = Path(row["image_path"]).parts
                    require(declared[-1] == key + ".jpg" and source_split in declared[:-1],
                            "S3 image_path disagrees with BDD ZIP split")
                    raw_image = iz.read(images[source_split][key])
                    require(sha256(raw_image).hexdigest() == row["sha256"], "S3 image hash mismatch: " + key)
                    provided_gt = safe_child(handoff["root"], row["gt_path"], exists=False)
                    if provided_gt.is_file():
                        raw_gt = provided_gt.read_bytes()
                    else:
                        require(key in labels[source_split], "Missing selected GT: " + key)
                        raw_gt = lz.read(labels[source_split][key])
                        if (sha256(raw_gt).hexdigest() != row["gt_sha256"] and
                                handoff.get("normalization_policy") is not None):
                            from tools.p2.p4_gt import normalized_bytes
                            scope = load_json(ROOT / "configs/m31/scope_bdd10.json")
                            source_hash = sha256(raw_gt).hexdigest()
                            raw_gt, events = normalized_bytes(json.loads(raw_gt), row, classes, scope["gt_aliases"])
                            prepared["gt_recovery_events"].append({"image_id": key,
                                "source_gt_sha256": source_hash, "p4_gt_sha256": row["gt_sha256"], "events": events})
                    require(sha256(raw_gt).hexdigest() == row["gt_sha256"],
                            "GT hash mismatch: ask P4 to include exact gt_path bytes for " + key)
                    doc = json.loads(raw_gt)
                    if doc.get("schema_version") == "m31.pal.ground_truth.v1":
                        doc = canonical_to_legacy(doc, row)
                    with Image.open(BytesIO(raw_image)) as image:
                        image.load()
                        require(image.size == (row["image_width"], row["image_height"]), "S3 image size mismatch")
                        boxes, _ = convert_document(doc, key, *image.size, classes)
                    for relative, data in ((f"images/{role}/{key}.jpg", raw_image),
                                           (f"labels/{role}/{key}.txt", yolo_text(boxes).encode())):
                        (output / relative).write_bytes(data)
                        prepared["files"].append({"path": relative, "sha256": sha256(data).hexdigest()})
            for role, ids in (("train", train_ids), ("calib", calib_ids)):
                (output / (role + "_ids.txt")).write_text("\n".join(ids) + "\n", encoding="utf-8", newline="\n")
        prepared["status"] = "prepared"
    except Exception as exc:
        prepared["status"] = "failed"
        prepared["errors"].append(str(exc))
        raise
    finally:
        write_json(output / "prepared.json", prepared)
    return prepared


def train_round(handoff, prepared_dir, weights, output, *, device="0", execute=False):
    prepared_dir, output, weights = Path(prepared_dir).resolve(), Path(output).resolve(), Path(weights).resolve()
    prepared = load_json(prepared_dir / "prepared.json")
    require(prepared.get("status") == "prepared", "Dataset not successfully prepared")
    validate_selection(prepared["selection"], handoff)
    require(prepared["recipe"] == RECIPE and prepared["ultralytics_version"] == ULTRALYTICS_VERSION,
            "Training recipe changed; use the same frozen code/config for all methods")
    require(prepared["class_names"] == load_classes(ROOT / "configs/m31/scope_bdd10.json"), "Class mapping changed")
    require(set(prepared["train_ids"]) == set(prepared["selection"]["labeled_ids"]) and
            set(prepared["calib_ids"]) == {k for k, r in handoff["rows"].items() if r["split"] == "calib"},
            "Prepared train/calib membership changed")
    expected = {f"{kind}/{role}/{key}.{ext}" for role, ids in
                (("train", prepared["train_ids"]), ("calib", prepared["calib_ids"]))
                for key in ids for kind, ext in (("images", "jpg"), ("labels", "txt"))}
    require(len(prepared["files"]) == len(expected) and {f["path"] for f in prepared["files"]} == expected,
            "Prepared dataset file inventory changed")
    for item in prepared["files"]:
        require(digest(safe_child(prepared_dir, item["path"])) == item["sha256"], "Prepared file hash mismatch")
    require(weights.is_file() and weights.name == "yolo11s.pt", "Provide local official COCO yolo11s.pt; no fallback/download")
    require(prepared["selection"].get("base_weights_sha256", digest(weights)) == digest(weights),
            "COCO initialization differs from the earlier shared round")
    require(device.isdigit(), "Use a single CUDA device index (e.g. 0); CPU is not an experiment run")
    require(not output.exists(), "Run output exists; never overwrite checkpoint history")
    info = {"schema_version": "m31.p2.train_run.v1", "status": "preflight_passed_not_run",
            "prepared_sha256": digest(prepared_dir / "prepared.json"),
            "selection": prepared["selection"], "weights_sha256": digest(weights),
            "recipe": {**RECIPE, "seed": prepared["selection"]["seed"]},
            "device": device, "ultralytics_version": ULTRALYTICS_VERSION,
            "gpu_checked": False, "runtime_version_checked": False,
            "checkpoint_rule": "last.pt after fixed 20 epochs; restart from same COCO weights every round",
            "validation": "calib only, never locked Test; not final research metrics", "test_gt_read": False}
    if not execute:
        return info
    require(version("ultralytics") == ULTRALYTICS_VERSION, "Install requirements/p2-train.txt for the frozen version")
    import torch
    require(torch.cuda.is_available() and int(device) < torch.cuda.device_count(), "Requested CUDA GPU unavailable")
    info.update(gpu_checked=True, runtime_version_checked=True)
    from ultralytics import YOLO
    model = YOLO(str(weights))
    require(model.task == "detect" and len(model.names) == 80 and model.model.yaml.get("scale") == "s" and
            "yolo11" in Path(model.model.yaml.get("yaml_file", "")).stem.lower(),
            "Expected YOLO11s COCO detection initialization (80 classes)")
    output.mkdir(parents=True)
    # Resolve local file lists at execution time so prepared exports can move to Colab/Kaggle.
    for role in ("train", "calib"):
        paths = [(prepared_dir / f"images/{role}/{key}.jpg").as_posix() for key in prepared[role + "_ids"]]
        (output / (role + ".txt")).write_text("\n".join(paths) + "\n", encoding="utf-8", newline="\n")
    data = {"path": output.as_posix(), "train": "train.txt", "val": "calib.txt", "names": prepared["class_names"]}
    # JSON is valid YAML; no executable YAML tags and no dataset auto-download keys.
    write_json(output / "data.yaml", data)
    info["status"] = "running"
    write_json(output / "run.json", info)
    started = time.perf_counter()
    try:
        model.train(data=str(output / "data.yaml"), project=str(output), name="yolo", exist_ok=False,
                    device=device, seed=prepared["selection"]["seed"], **RECIPE)
        last = output / "yolo/weights/last.pt"
        require(last.is_file(), "Training finished without last.pt")
        info.update(status="completed", checkpoint="yolo/weights/last.pt", checkpoint_sha256=digest(last))
    except Exception as exc:
        info.update(status="failed", error=str(exc))
        raise
    finally:
        info["train_seconds"] = time.perf_counter() - started
        write_json(output / "run.json", info)
    return info
