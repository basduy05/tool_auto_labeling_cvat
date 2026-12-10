"""Synthetic offline tests of P2 handoff, acquisition and training boundaries; no real GPU run."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import uuid
from zipfile import ZipFile

from PIL import Image
import pytest

from tools.baselines.entropy_sampler import binary_entropy, sample_entropy
from tools.baselines.random_sampler import sample_random
from tools.bdd_to_yolo import ROOT, write_json
from tools.p2 import handoff as hmod, training
from tools.p2.package import package_code
from tools.p2 import p4_gt
from tools.pal_al_loop import initialize, select_next


@pytest.fixture
def workspace():
    root = ROOT / "scratch"
    root.mkdir(exist_ok=True)
    path = root / ("p2-al-test-" + uuid.uuid4().hex)
    path.mkdir()
    try:
        yield path
    finally:
        assert path.resolve().parent == root.resolve()
        shutil.rmtree(path)


def seal(root, rows):
    (root / "split_manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8", newline="\n")
    mh = hmod.digest(root / "split_manifest.jsonl")
    tests = sorted(r["image_id"] for r in rows if r["split"] == "test")
    write_json(root / "test.lock.json", {"split_manifest_sha256": mh, "test_count": len(tests),
                                         "test_ids_sha256": sha256(("\n".join(tests)+"\n").encode()).hexdigest()})
    write_json(root / "leakage.json", {"passed": True, "split_manifest_sha256": mh,
        "n_records_checked": len(rows), "group_leakage_count": 0, "cross_split_duplicate_count": 0,
        "near_duplicate_check": {"passed": True, "dhash_images_checked": len(rows),
                                  "embedding_images_checked": len(rows), "dhash_hamming_threshold": 6}})
    (root / "provenance.md").write_text("SYNTHETIC TEST ONLY, NOT A P4 APPROVAL", encoding="utf-8")


@pytest.fixture
def bundle(workspace, monkeypatch):
    # Smaller counts only inside tests, never an executable fixture/relaxed-gate CLI flag.
    monkeypatch.setattr(hmod, "POOL_SIZES", (300,))
    monkeypatch.setattr(hmod, "TEST_COUNT", 2)
    root = workspace / "handoff"
    root.mkdir()
    (root / "gt").mkdir()
    raw = BytesIO()
    Image.new("RGB", (100, 50), "black").save(raw, format="JPEG")
    rows = []
    images, labels = workspace / "images.zip", workspace / "labels.zip"
    with ZipFile(images, "w") as iz, ZipFile(labels, "w") as lz:
        for split, count in (("pool", 300), ("calib", 2), ("test", 2)):
            for i in range(count):
                key = f"{split}_{i:03d}"
                source = "train" if split == "pool" else "val"
                jpg = raw.getvalue() + key.encode()
                doc = {"name": key, "frames": [{"objects": [{"id": 1, "category": "car", "attributes": {},
                                            "box2d": {"x1": 10, "y1": 5, "x2": 90, "y2": 45}}]}]}
                gt = json.dumps(doc).encode()
                iz.writestr(f"100k/{source}/{key}.jpg", jpg)
                lz.writestr(f"100k/{source}/{key}.json", gt)
                if split != "test":
                    (root / "gt" / (key + ".json")).write_bytes(gt)
                rows.append({"schema_version": "m31.pal.split.v1", "image_id": key,
                    "is_fixture": False, "group_id": key, "split": split,
                    "image_path": f"images/100k/{source}/{key}.jpg", "gt_path": f"gt/{key}.json",
                    "sha256": sha256(jpg).hexdigest(), "gt_sha256": sha256(gt).hexdigest(),
                    "image_width": 100, "image_height": 50, "labeled_round": None, "extensions": {}})
    seal(root, rows)
    return root, rows, images, labels


def test_uniform_sampling_is_order_independent_and_excludes_labeled():
    ids = ["a", "b", "c", "d"]
    assert sample_random(ids, 2, 31, ["a"]) == sample_random(ids[::-1], 2, 31, ["a"])
    assert "a" not in sample_random(ids, 3, 31, ["a"])
    with pytest.raises(ValueError):
        sample_random(["a", "a"], 1, 31)
    with pytest.raises(ValueError):
        sample_random(ids, 4, 31, ["a"])


@pytest.mark.parametrize("mutation", ["fixture", "group", "hash", "lock", "near", "stale"])
def test_handoff_rejects_unacceptable_or_stale_evidence(bundle, mutation):
    root, rows, _, _ = bundle
    if mutation == "fixture":
        rows[0]["is_fixture"] = True
    elif mutation == "group":
        rows[-1]["group_id"] = rows[0]["group_id"]
    elif mutation == "hash":
        rows[-1]["sha256"] = rows[0]["sha256"]
    seal(root, rows)
    if mutation == "lock":
        write_json(root / "test.lock.json", {"split_manifest_sha256": "0"*64})
    if mutation in ("near", "stale"):
        report = json.loads((root / "leakage.json").read_text())
        if mutation == "near":
            report["near_duplicate_check"]["embedding_images_checked"] = 0
        else:
            report["split_manifest_sha256"] = "0"*64
        write_json(root / "leakage.json", report)
    with pytest.raises(ValueError):
        hmod.check_handoff(root)


def test_zip_import_is_isolated_and_rejects_traversal(bundle, workspace):
    root, _, _, _ = bundle
    archive = workspace / "p4.zip"
    with ZipFile(archive, "w") as z:
        for p in root.rglob("*"):
            if p.is_file():
                z.write(p, "P4/" + p.relative_to(root).as_posix())
        # An unchanged upstream snapshot may also contain S3/lock in its native subfolder.
        z.write(root / "split_manifest.jsonl", "P4/upstream/data/v223/split_manifest.jsonl")
    imported = hmod.import_handoff(archive, workspace / "imported")
    assert imported["status"] == "accepted_p4_evidence"
    with pytest.raises(ValueError, match="already exists"):
        hmod.import_handoff(archive, workspace / "imported")
    with ZipFile(archive, "a") as z:
        z.writestr("P4/../escape.json", "{}")
    with pytest.raises(ValueError, match="Unsafe"):
        hmod.import_handoff(archive, workspace / "unsafe")
    assert not (workspace / "escape.json").exists()


def test_folder_import_does_not_copy_a_merged_kaggle_image_dataset(bundle, workspace):
    root, _, _, _ = bundle
    (root / "100k/train").mkdir(parents=True)
    (root / "100k/train/unrelated.jpg").write_bytes(b"do not copy full BDD images")
    received = workspace / "received"
    assert hmod.import_handoff(root, received)["status"] == "accepted_p4_evidence"
    assert not (received / "100k").exists()
    assert (received / "gt/pool_000.json").is_file()


def test_initial_shared_state_and_p4_declared_initial_ids(bundle, workspace):
    root, rows, _, _ = bundle
    checked = hmod.check_handoff(root)
    a = initialize(checked, workspace / "initial_a")
    b = initialize(checked, workspace / "initial_b")
    assert a == b and len(a["selected_ids"]) == 250
    for row in rows:
        if row["image_id"] in a["selected_ids"]:
            row["labeled_round"] = 1
    seal(root, rows)
    supplied = initialize(hmod.check_handoff(root), workspace / "initial_from_p4", seed=99)
    assert set(supplied["selected_ids"]) == set(a["selected_ids"])
    assert supplied["initial_source"] == "p4_labeled_round_1"


def prediction(key, confidence, expected, weights="1"*64):
    return {"schema_version": "m31.pal.prediction.v1", "image_id": key,
            "is_fixture": False, "run_id": "model-r1", "round_id": 1, "detector_id": "yolo11s-bdd",
            "weights_sha256": weights, "image_sha256": expected["sha256"],
            "image_width": 100, "image_height": 50, "pre_nms_method": "unavailable",
            "boxes": [{"box_id": "b0", "xyxy": [10, 5, 90, 45], "class_name": "car",
                       "conf": confidence, "pre_nms_count": None}], "extensions": {}}


def test_entropy_uses_confidence_not_gt_and_checks_model_identity(bundle):
    root, _, _, _ = bundle
    expected = hmod.check_handoff(root)["rows"]
    ids = ["pool_000", "pool_001", "pool_002"]
    preds = [prediction(k, p, expected[k]) for k, p in zip(ids, (0.5, 0.99, 0.5))]
    selected, _ = sample_entropy(preds, ids, 2, expected_rows=expected,
                                 weights_sha256="1"*64, round_id=1)
    assert selected == ["pool_000", "pool_002"]
    assert binary_entropy(0) == binary_entropy(1) == 0
    bad = deepcopy(preds)
    bad[0]["weights_sha256"] = "2"*64
    with pytest.raises(ValueError):
        sample_entropy(bad, ids, 2, expected_rows=expected, weights_sha256="1"*64, round_id=1)
    bad = deepcopy(preds)
    bad[0]["extensions"]["gt"] = []
    with pytest.raises(ValueError):
        sample_entropy(bad, ids, 2, expected_rows=expected, weights_sha256="1"*64, round_id=1)
    with pytest.raises(ValueError, match="Missing"):
        sample_entropy(preds[:1], ids, 2, expected_rows=expected, weights_sha256="1"*64, round_id=1)


def test_preparation_never_opens_unselected_pool_or_test_gt(bundle, workspace, monkeypatch):
    root, _, images, labels = bundle
    checked = hmod.check_handoff(root)
    selection = initialize(checked, workspace / "initial")
    allowed = set(selection["labeled_ids"]) | {"calib_000", "calib_001"}
    original = Path.read_bytes
    def guarded(path):
        if path.parent.name == "gt":
            assert path.stem in allowed, "Opened GT outside selected pool/Calib"
        return original(path)
    monkeypatch.setattr(Path, "read_bytes", guarded)
    prepared = training.prepare_dataset(checked, workspace / "initial/selection.json", images, labels,
                                        workspace / "prepared")
    assert prepared["status"] == "prepared" and prepared["test_gt_read"] is False
    assert len(prepared["files"]) == 2*(250+2)
    assert not (workspace / "prepared/images/test").exists()
    weights = workspace / "yolo11s.pt"
    weights.write_bytes(b"synthetic preflight placeholder; not a checkpoint")
    result = training.train_round(checked, workspace / "prepared", weights, workspace / "run")
    assert result["status"] == "preflight_passed_not_run"
    assert not (workspace / "run").exists()
    path = workspace / "prepared" / prepared["files"][0]["path"]
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="file hash mismatch"):
        training.train_round(checked, workspace / "prepared", weights, workspace / "run")


def test_train_call_uses_fixed_recipe_and_only_calib_validation(bundle, workspace, monkeypatch):
    root, _, images, labels = bundle
    checked = hmod.check_handoff(root)
    initialize(checked, workspace / "initial")
    training.prepare_dataset(checked, workspace / "initial/selection.json", images, labels, workspace / "prepared")
    weights = workspace / "yolo11s.pt"
    weights.write_bytes(b"synthetic mocked checkpoint")
    monkeypatch.setattr(training, "version", lambda _: training.ULTRALYTICS_VERSION)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace(
        is_available=lambda: True, device_count=lambda: 1)))
    calls = []
    class FakeYOLO:
        task, names = "detect", list(range(80))
        model = SimpleNamespace(yaml={"scale": "s", "yaml_file": "yolo11s.yaml"})
        def __init__(self, *args):
            pass
        def train(self, **kwargs):
            calls.append(kwargs)
            dest = Path(kwargs["project"]) / kwargs["name"] / "weights/last.pt"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(b"synthetic mock trained weights")
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeYOLO))
    result = training.train_round(checked, workspace / "prepared", weights, workspace / "run", execute=True)
    assert result["status"] == "completed" and result["test_gt_read"] is False
    assert calls[0]["epochs"] == 20 and calls[0]["imgsz"] == 640 and calls[0]["resume"] is False
    data = json.loads((workspace / "run/data.yaml").read_text())
    assert data["val"] == "calib.txt" and "test" not in data
    assert "test_" not in (workspace / "run/calib.txt").read_text()


def test_select_rejects_insufficient_pool_and_incomplete_model(bundle, workspace):
    root, _, _, _ = bundle
    checked = hmod.check_handoff(root)
    previous = initialize(checked, workspace / "initial")
    (workspace / "last.pt").write_bytes(b"mock model")
    run = {"status": "completed", "selection": previous, "checkpoint": "last.pt",
           "checkpoint_sha256": hmod.digest(workspace / "last.pt"), "weights_sha256": "3"*64}
    write_json(workspace / "run.json", run)
    with pytest.raises(ValueError, match="Budget"):
        select_next(checked, workspace / "initial/selection.json", workspace / "run.json",
                    workspace / "next", method="random")
    run["status"] = "running"
    write_json(workspace / "run.json", run)
    with pytest.raises(ValueError, match="incomplete"):
        select_next(checked, workspace / "initial/selection.json", workspace / "run.json",
                    workspace / "next", method="random")


def test_next_round_for_random_entropy_and_original_pal_keeps_history(bundle, workspace, monkeypatch):
    root, rows, _, _ = bundle
    for i in range(300, 600):
        row = deepcopy(rows[0])
        row.update(image_id=f"pool_{i:03d}", group_id=f"pool_{i:03d}",
                   sha256=sha256(str(i).encode()).hexdigest())
        row["image_path"] = f"images/100k/train/pool_{i:03d}.jpg"
        row["gt_path"] = f"gt/pool_{i:03d}.json"
        rows.append(row)
    monkeypatch.setattr(hmod, "POOL_SIZES", (600,))
    seal(root, rows)
    checked = hmod.check_handoff(root)
    initial = initialize(checked, workspace / "initial")
    (workspace / "last.pt").write_bytes(b"mock model")
    source_hash = hmod.digest(workspace / "last.pt")
    run = {"status": "completed", "selection": initial, "checkpoint": "last.pt",
           "checkpoint_sha256": source_hash, "weights_sha256": "3"*64}
    write_json(workspace / "run.json", run)
    candidates = sorted(k for k, r in checked["rows"].items()
                        if r["split"] == "pool" and k not in initial["labeled_ids"])
    preds = [prediction(k, 0.5, checked["rows"][k], source_hash) for k in candidates]
    (workspace / "pool.jsonl").write_text("".join(json.dumps(r)+"\n" for r in preds), encoding="utf-8")
    proposal = {"selector": "pal-original", "weights_sha256": source_hash, "round_id": 1,
                "split_manifest_sha256": checked["split_manifest_sha256"],
                "selection_context_id": "synthetic-test-context", "selected_ids": candidates[:250]}
    write_json(workspace / "pal.json", proposal)
    for method in ("random", "entropy", "pal"):
        selected = select_next(checked, workspace / "initial/selection.json", workspace / "run.json",
             workspace / method, method=method, predictions=workspace / "pool.jsonl", pal_selection=workspace / "pal.json")
        assert selected["round_id"] == 2 and len(selected["labeled_ids"]) == 500
        assert not set(selected["selected_ids"]) & set(initial["labeled_ids"])
        assert selected["labeled_ids"][:250] == initial["labeled_ids"]
        assert selected["base_weights_sha256"] == "3"*64
    proposal["selected_ids"][0] = "test_000"
    write_json(workspace / "bad_pal.json", proposal)
    with pytest.raises(ValueError, match="distinct unlabeled pool"):
        select_next(checked, workspace / "initial/selection.json", workspace / "run.json",
             workspace / "bad_pal", method="pal", pal_selection=workspace / "bad_pal.json")


def test_portable_code_package_contains_no_real_data(workspace):
    result = package_code(workspace / "code.zip")
    assert result["status"] == "packaged_code_only"
    with ZipFile(workspace / "code.zip") as z:
        names = set(z.namelist())
        assert "tools/pal_al_loop.py" in names and "notebooks/P2_PAL_Colab.ipynb" in names
        assert "notebooks/P2_PAL_Kaggle.ipynb" in names
        assert not any(n.startswith(("data/local/", "weights/", "reports/", "extension/")) for n in names)
        assert not any(n.endswith((".jpg", ".png", ".pt", ".jsonl")) for n in names)
    with pytest.raises(ValueError, match="already exists"):
        package_code(workspace / "code.zip")


def test_prepare_accepts_kaggle_expanded_inputs(bundle, workspace):
    root, _, images, labels = bundle
    checked = hmod.check_handoff(root)
    initialize(checked, workspace / "initial")
    for source, folder in ((images, "expanded_images"), (labels, "expanded_labels")):
        with ZipFile(source) as z:
            z.extractall(workspace / folder)
    result = training.prepare_dataset(checked, workspace / "initial/selection.json",
        workspace / "expanded_images/100k", workspace / "expanded_labels/100k", workspace / "prepared")
    assert result["status"] == "prepared" and result["test_gt_read"] is False
    assert len(result["train_ids"]) == 250


def test_kaggle_notebook_discovers_expanded_inputs_and_waits_without_p4(workspace, monkeypatch, capsys):
    inputs, work = workspace / "input", workspace / "working"
    code = inputs / "datasets/owner/p2-code"
    code.mkdir(parents=True)
    archive = workspace / "kaggle-code.zip"
    package_code(archive)
    with ZipFile(archive) as z:
        z.extractall(code)
    data = inputs / "datasets/owner/bdd/100k"
    for split in ("train", "val"):
        (data / split).mkdir(parents=True)
    (data / "train/a.jpg").write_bytes(b"discovery test only")
    (data / "train/a.json").write_text("{}")
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: calls.append(args))
    nb = json.loads((ROOT / "notebooks/P2_PAL_Kaggle.ipynb").read_text(encoding="utf-8"))
    scope = {}
    for n in (1, 3, 4):
        source = "".join(nb["cells"][n]["source"])
        source = source.replace("Path('/kaggle/input')", f"Path({str(inputs)!r})")
        source = source.replace("Path('/kaggle/working')", f"Path({str(work)!r})")
        exec(compile(source, f"kaggle-cell-{n}", "exec"), scope)
    assert scope["PROJECT"] == code.resolve()
    assert scope["IMAGES"] == scope["LABELS"] == data.resolve()
    assert scope["P4_SOURCE"] is None and scope["TRAIN_NOW"] is False
    assert not scope["HANDOFF"].exists() and not scope["RUN"].exists()
    assert len(calls) == 2  # install/help intercepted, no prepare/train calls.
    assert "Đang chờ Hùng" in capsys.readouterr().out


def test_kaggle_notebook_cells_are_unexecuted_and_compile():
    nb = json.loads((ROOT / "notebooks/P2_PAL_Kaggle.ipynb").read_text(encoding="utf-8"))
    for n, cell in enumerate(nb["cells"]):
        if cell["cell_type"] == "code":
            assert cell["execution_count"] is None and cell["outputs"] == []
            compile("".join(cell["source"]), f"kaggle-cell-{n}", "exec")


def test_reviewed_p4_recovery_requires_exact_expected_bytes_and_logs_changes():
    scope = json.loads((ROOT / "configs/m31/scope_bdd10.json").read_text())
    document = {"name": "a", "frames": [{"objects": [
        {"id": 10, "category": "person", "box2d": {"x1": -1, "y1": 5, "x2": 90.123456, "y2": 45}},
        {"id": 11, "category": "car", "box2d": {"x1": 10, "y1": 10, "x2": 10, "y2": 20}}]}]}
    expected = {"schema_version": "m31.pal.ground_truth.v1", "image_id": "a", "is_fixture": False,
        "image_width": 100, "image_height": 50,
        "boxes": [{"gt_id": "a_gt_0000", "xyxy": [0.0, 5.0, 90.1235, 45.0], "class_name": "pedestrian"}]}
    raw = (json.dumps(expected, ensure_ascii=False, indent=2)+"\n").encode()
    row = {"image_id": "a", "image_width": 100, "image_height": 50, "gt_sha256": sha256(raw).hexdigest()}
    recovered, events = p4_gt.normalized_bytes(document, row, scope["target_classes"], scope["gt_aliases"])
    assert recovered == raw
    assert [e["event"] for e in events] == ["p4_clipped_to_image", "p4_dropped_degenerate"]
    row["gt_sha256"] = "0"*64
    with pytest.raises(ValueError, match="does not match frozen S3"):
        p4_gt.normalized_bytes(document, row, scope["target_classes"], scope["gt_aliases"])


def test_unknown_p4_policy_is_not_accepted(bundle):
    root, _, _, _ = bundle
    write_json(root / "normalization_policy.json", {"policy_id": "silently_fix_all_boxes"})
    with pytest.raises(ValueError, match="Unknown/stale"):
        hmod.check_handoff(root)


def test_prepare_recovers_only_hash_matched_gt_under_reviewed_policy(bundle, workspace, monkeypatch):
    root, rows, images, labels = bundle
    for row in rows:
        if row["split"] == "pool" and int(row["image_id"].split('_')[1]) < 250:
            row["labeled_round"] = 1
    expected = {"schema_version": "m31.pal.ground_truth.v1", "image_id": "pool_000", "is_fixture": False,
        "image_width": 100, "image_height": 50,
        "boxes": [{"gt_id": "pool_000_gt_0000", "xyxy": [10.0, 5.0, 90.0, 45.0], "class_name": "car"}]}
    rows[0]["gt_sha256"] = sha256((json.dumps(expected, ensure_ascii=False, indent=2)+"\n").encode()).hexdigest()
    (root / "gt/pool_000.json").unlink()
    seal(root, rows)
    builder = root / "reviewed_builder.py"
    builder.write_text("# synthetic test only, never executed\n")
    monkeypatch.setattr(p4_gt, "REVIEWED_BUILDER_SHA256", hmod.digest(builder))
    write_json(root / "normalization_policy.json", {"policy_id": p4_gt.POLICY_ID,
        "label_release": "BDD100K 2018", "split_manifest_sha256": hmod.digest(root / "split_manifest.jsonl"),
        "source_builder_sha256": hmod.digest(builder), "source_builder_path": "reviewed_builder.py"})
    checked = hmod.check_handoff(root)
    initialize(checked, workspace / "initial")
    result = training.prepare_dataset(checked, workspace / "initial/selection.json", images, labels, workspace / "prepared")
    assert result["status"] == "prepared"
    assert [r["image_id"] for r in result["gt_recovery_events"]] == ["pool_000"]
    assert result["test_gt_read"] is False


def test_kaggle_fingerprint_uses_ready_metadata_and_optional_p4_policy(workspace):
    import hashlib
    nb = json.loads((ROOT / "notebooks/P2_PAL_Kaggle.ipynb").read_text(encoding="utf-8"))
    scope = {"Path": Path, "ZipFile": ZipFile, "hashlib": hashlib, "WORK": workspace,
             "P4_SOURCE": None, "PREPARE_DATA": False, "TRAIN_NOW": False}
    exec(compile("".join(nb["cells"][4]["source"]), "kaggle-ready-fingerprint", "exec"), scope)
    folder = workspace / "ready"
    folder.mkdir()
    for name in hmod.FILES:
        (folder / name).write_text("synthetic metadata\n")
    (folder / "normalization_policy.json").write_text("policy A\n")
    archive = workspace / "ready.zip"
    with ZipFile(archive, "w") as z:
        for p in folder.iterdir():
            z.write(p, p.name)
        z.writestr("upstream/data/v223/split_manifest.jsonl", "original native copy\n")
    fingerprint = scope["handoff_fingerprint"]
    assert fingerprint(folder) == fingerprint(archive)
    (folder / "normalization_policy.json").write_text("policy B\n")
    assert fingerprint(folder) != fingerprint(archive)


def test_handoff_rejects_prefix_leak_even_if_group_ids_are_distinct(bundle):
    root, rows, _, _ = bundle
    rows[0]["image_id"] = "1234abcd-00000001"
    rows[-1]["image_id"] = "1234abcd-00000002"
    seal(root, rows)
    with pytest.raises(ValueError, match="BDD session prefix crosses splits"):
        hmod.check_handoff(root)


def test_handoff_rejects_corrupted_native_test_lock_entries(bundle):
    root, rows, _, _ = bundle
    entries = [{k: row[k] for k in ("image_id", "group_id", "sha256", "gt_sha256")}
               for row in sorted(rows, key=lambda r: r["image_id"]) if row["split"] == "test"]
    lock = json.loads((root / "test.lock.json").read_text())
    lock.update(entries=entries, test_set_sha256=sha256(json.dumps(entries, separators=(",", ":"),
                                                                    ensure_ascii=False).encode()).hexdigest())
    write_json(root / "test.lock.json", lock)
    assert hmod.check_handoff(root)["status"] == "accepted_p4_evidence"
    lock["entries"][0]["group_id"] = "tampered"
    write_json(root / "test.lock.json", lock)
    with pytest.raises(ValueError, match="Native Test lock"):
        hmod.check_handoff(root)
