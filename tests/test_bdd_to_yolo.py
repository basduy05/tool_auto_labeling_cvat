"""Offline BDD preparation checks; synthetic ZIPs never use real BDD annotations."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import uuid
from zipfile import ZipFile

from PIL import Image
import pytest

from tools.bdd_to_yolo import convert, convert_document, load_classes, ROOT, yolo_text

CLASSES = load_classes(ROOT / "configs/m31/scope_bdd10.json")


@pytest.fixture
def workspace():
    base = ROOT / "scratch"
    base.mkdir(exist_ok=True)
    folder = base / ("p2-converter-test-" + uuid.uuid4().hex)
    folder.mkdir()
    try:
        yield folder
    finally:
        assert folder.resolve().parent == base.resolve()
        shutil.rmtree(folder)


def document(image_id, objects):
    return {"name": image_id, "attributes": {"timeofday": "night"},
            "frames": [{"timestamp": 10000, "objects": objects}]}


def box(category, xyxy=(10, 5, 90, 45), **attrs):
    return {"id": 7, "category": category, "attributes": attrs,
            "box2d": dict(zip(("x1", "y1", "x2", "y2"), xyxy))}


def make_archives(folder, docs):
    image_bytes = BytesIO()
    Image.new("RGB", (100, 50), (10, 20, 30)).save(image_bytes, format="JPEG")
    images, labels = folder / "images.zip", folder / "labels.zip"
    with ZipFile(images, "w") as iz, ZipFile(labels, "w") as lz:
        for (split, image_id), doc in docs.items():
            iz.writestr(f"100k/{split}/{image_id}.jpg", image_bytes.getvalue())
            lz.writestr(f"100k/{split}/{image_id}.json", json.dumps(doc))
    return images, labels


def test_saved_yolo_preserves_pixel_geometry_and_explicit_2018_aliases():
    objects = [box("person", (0, 0, 100, 50), occluded=True, truncated=True),
               box("bike"), box("motor"), box("rider"), box("train"),
               {"category": "lane/single white", "poly2d": []},
               {"category": "area/drivable", "poly2d": []}]
    converted, ignored = convert_document(document("frame", objects), "frame", 100, 50, CLASSES)
    assert [b["class_id"] for b in converted] == [0, 7, 6, 1, 5]
    assert converted[0]["attributes"] == {"occluded": True, "truncated": True}
    assert sum(ignored.values()) == 2
    for line, expected in zip(yolo_text(converted).splitlines(), objects):
        _, cx, cy, width, height = map(float, line.split())
        reconstructed = ((cx-width/2)*100, (cy-height/2)*50,
                         (cx+width/2)*100, (cy+height/2)*50)
        assert reconstructed == pytest.approx(tuple(expected["box2d"].values()), abs=1e-7)


@pytest.mark.parametrize("obj", [box("car", (-1, 0, 100, 50)),
                                box("car", (0, 0, 101, 50)),
                                box("car", (10, 10, 10, 20)),
                                box("car", (0, 0, float("nan"), 50)),
                                box("car", (False, 0, 100, 50)),
                                box("unknown_vehicle"),
                                box("car", ignore=True)])
def test_invalid_or_unsupported_boxes_fail_instead_of_changing_gt(obj):
    with pytest.raises(ValueError):
        convert_document(document("frame", [obj]), "frame", 100, 50, CLASSES)


def test_conversion_keeps_negative_images_provenance_and_input_bytes(workspace):
    docs = {("train", "b"): document("b", []),
            ("train", "a"): document("a", [box("person")]),
            ("val", "c"): document("c", [box("car")])}
    images, labels = make_archives(workspace, docs)
    original = [p.read_bytes() for p in (images, labels)]
    output = workspace / "prepared"
    report = convert(images, labels, output, limit=0)
    assert report["status"] == "passed"
    assert (report["converted_images"], report["boxes"], report["empty_images"]) == (2, 1, 1)
    assert report["label_release"] == "BDD100K 2018"
    assert report["official_al_split"] is False and report["training_run"] is False
    assert (output / "labels/train/b.txt").read_bytes() == b""
    assert (output / "images/train/b.jpg").is_file()
    assert not (output / "images/val").exists()
    assert (output / "review.html").is_file() and (output / "contact_sheet.jpg").is_file()
    rows = [json.loads(line) for line in (output / "source_manifest.jsonl").read_text().splitlines()]
    assert [r["image_id"] for r in rows] == ["a", "b"]
    assert rows[0]["attributes"]["timeofday"] == "night"
    assert rows[0]["boxes"][0]["source_category"] == "person"
    for path in output.rglob("*.txt"):
        assert b"\r" not in path.read_bytes()
    assert [p.read_bytes() for p in (images, labels)] == original
    before = (output / "labels/train/a.txt").read_bytes()
    with pytest.raises(ValueError, match="never overwritten"):
        convert(images, labels, output)
    assert (output / "labels/train/a.txt").read_bytes() == before


def test_explicit_ids_cannot_cross_source_split_or_repeat(workspace):
    docs = {("train", "a"): document("a", []), ("val", "b"): document("b", [])}
    images, labels = make_archives(workspace, docs)
    ids = workspace / "ids.txt"
    for text in ("b\n", "a\na\n"):
        ids.write_text(text)
        with pytest.raises(ValueError):
            convert(images, labels, workspace / "rejected", ids_file=ids)
        assert not (workspace / "rejected").exists()
    ids.write_text("a\n")
    assert convert(images, labels, workspace / "accepted", ids_file=ids,
                   preview_count=0)["converted_images"] == 1


def test_bad_identity_leaves_failed_report_without_a_label(workspace):
    images, labels = make_archives(workspace, {("train", "a"): document("wrong", [box("car")])})
    output = workspace / "failed"
    with pytest.raises(ValueError, match="identity mismatch"):
        convert(images, labels, output)
    report = json.loads((output / "conversion_report.json").read_text())
    assert report["status"] == "failed" and report["converted_images"] == 0
    assert not (output / "labels/train/a.txt").exists()


def test_explicit_selection_cannot_be_silently_truncated(workspace):
    images, labels = make_archives(workspace, {("train", "a"): document("a", []),
                                               ("train", "b"): document("b", [])})
    ids = workspace / "ids.txt"
    ids.write_text("a\nb\n")
    with pytest.raises(ValueError, match="exceeds --limit"):
        convert(images, labels, workspace / "rejected", ids_file=ids, limit=1)
    assert not (workspace / "rejected").exists()
    assert convert(images, labels, workspace / "accepted", ids_file=ids,
                   limit=0, preview_count=0)["converted_images"] == 2


def test_multiple_frames_and_unsupported_source_test_are_rejected(workspace):
    doc = document("a", [])
    doc["frames"] *= 2
    with pytest.raises(ValueError, match="one keyframe"):
        convert_document(doc, "a", 100, 50, CLASSES)
    with pytest.raises(ValueError, match="Only train/val"):
        convert("unused.zip", "unused.zip", workspace / "test", split="test")


def test_kaggle_expanded_sources_keep_same_labels_as_zip(workspace):
    images, labels = make_archives(workspace, {("train", "a"): document("a", [box("person")]),
                                               ("val", "b"): document("b", [])})
    for source, folder in ((images, "expanded_images"), (labels, "expanded_labels")):
        with ZipFile(source) as z:
            z.extractall(workspace / folder)
    a = convert(images, labels, workspace / "zip_output", preview_count=0)
    b = convert(workspace / "expanded_images/100k", workspace / "expanded_labels",
                workspace / "dir_output", preview_count=0)
    assert a["boxes"] == b["boxes"] == 1
    assert (workspace / "zip_output/labels/train/a.txt").read_bytes() == (workspace / "dir_output/labels/train/a.txt").read_bytes()
    assert b["sources"][0]["kind"] == "directory"
