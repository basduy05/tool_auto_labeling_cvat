"""Unit tests for M31 safe ZIP ingestion, pre-label parsers, and CVAT smart splitters."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from detector_adapter import BDD10_VERIFIED_SHA256
from m31_core.batch_audit import render_executive_html_report, render_qa_queue_csv, run_batch_m31_audit
from m31_core.cvat_bridge import build_split_xml_zip, plan_cvat_split
from m31_core.zip_ingest import DEFAULT_MISSING_CONFIDENCE, extract_zip_safely, ingest_dataset_zip


def _make_jpg_bytes(width: int = 320, height: int = 240, color: tuple[int, int, int] = (40, 80, 120)) -> bytes:
    buf = io.BytesIO()
    arr = np.full((height, width, 3), color, dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG")
    return buf.getvalue()


def test_extract_zip_blocks_path_traversal(tmp_path: Path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../escape.txt", "bad")
    with pytest.raises(ValueError, match="Unsafe ZIP entry"):
        extract_zip_safely(buf.getvalue(), tmp_path)


def test_ingest_cvat_xml_corrupt_and_duplicate_detection(tmp_path: Path):
    img_a = _make_jpg_bytes(320, 240, (20, 40, 60))
    xml = """<?xml version="1.0" encoding="utf-8"?>
<annotations>
  <version>1.1</version>
  <image id="0" name="a.jpg" width="320" height="240">
    <box label="car" occluded="0" xtl="10.0" ytl="20.0" xbr="120.0" ybr="100.0" z_order="0"/>
  </image>
  <image id="1" name="dup_a.jpg" width="320" height="240">
    <box label="pedestrian" occluded="0" xtl="30.0" ytl="40.0" xbr="60.0" ybr="120.0" z_order="0">
      <attribute name="confidence">0.91</attribute>
    </box>
  </image>
</annotations>"""

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("images/a.jpg", img_a)
        zf.writestr("images/dup_a.jpg", img_a)  # duplicate sha256
        zf.writestr("images/broken.jpg", b"not-a-valid-jpeg")
        zf.writestr("annotations.xml", xml)

    res = ingest_dataset_zip(
        zbuf.getvalue(),
        tmp_path,
        scope_id="bdd10",
        prelabel_mode="auto",
        default_metadata={"weather": "clear", "scene": "city street", "timeofday": "daytime"},
    )
    assert res.detected_format == "cvat_xml_1_1"
    assert len(res.corrupt_images) == 1
    assert len(res.duplicate_hashes) == 1
    assert "a" in res.confidence_missing_images
    assert res.predictions_by_image["a"]["boxes"][0]["confidence"] == pytest.approx(DEFAULT_MISSING_CONFIDENCE)
    assert res.predictions_by_image["dup_a"]["boxes"][0]["confidence"] == pytest.approx(0.91)


def test_ingest_yolo_txt_and_split_strategies(tmp_path: Path, r2_unit_runtime):
    img1 = _make_jpg_bytes(200, 100, (10, 20, 30))
    img2 = _make_jpg_bytes(200, 100, (90, 110, 130))
    img3 = _make_jpg_bytes(200, 100, (150, 170, 190))

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("images/f1.jpg", img1)
        zf.writestr("images/f2.jpg", img2)
        zf.writestr("images/f3.jpg", img3)
        zf.writestr("classes.txt", "pedestrian\ncar\n")
        zf.writestr("labels/f1.txt", "1 0.5 0.5 0.4 0.4 0.92\n1 0.2 0.2 0.1 0.1 0.04\n")
        zf.writestr("labels/f2.txt", "0 0.5 0.5 0.2 0.3 0.88\n")
        # f3.txt intentionally absent -> zero-box image

    res = ingest_dataset_zip(
        zbuf.getvalue(),
        tmp_path,
        scope_id="bdd10",
        prelabel_mode="existing",
        default_metadata={"weather": "clear", "scene": "city street", "timeofday": "daytime"},
    )
    assert res.detected_format == "yolo_txt"
    items_in = [
        {
            "image_id": im.image_id,
            "file_name": im.file_name,
            "rel_path": im.rel_path,
            "abs_path": im.abs_path,
            "prediction": res.predictions_by_image[im.image_id],
            "metadata": im.metadata,
        }
        for im in res.images
        if not im.corrupt
    ]
    bundle = run_batch_m31_audit(items_in, baseline="r2", qa_budget_pct=50.0, extra_warnings=res.warnings)
    assert bundle["summary"]["n_images"] == 3
    assert bundle["summary"]["zero_box_images"] == 1
    assert len(bundle["qa_queue"]) == 2
    assert "M31 Executive Pre-label Audit Report" in render_executive_html_report("Demo", bundle)
    assert "risk_score" in render_qa_queue_csv(bundle["qa_queue"])

    plan_route = plan_cvat_split(bundle["items"], strategy="by_route", hybrid_filter=True, dataset_name="Tst")
    assert plan_route["total_images"] == 3

    plan_bal = plan_cvat_split(bundle["items"], strategy="load_balanced_effort", num_jobs=2, dataset_name="Bal")
    assert plan_bal["total_images"] == 3
    assert plan_bal["n_buckets"] == 2

    plan_fix = plan_cvat_split(bundle["items"], strategy="fixed_size", segment_size=2, dataset_name="Fix")
    assert [b["n_images"] for b in plan_fix["buckets"]] == [2, 1]

    xml_zip = build_split_xml_zip(bundle["items"], plan_route, bundle["qa_queue"])
    with zipfile.ZipFile(io.BytesIO(xml_zip), "r") as zf_out:
        names = zf_out.namelist()
        assert "split_manifest.json" in names
        assert "qa_queue.csv" in names
        assert any(n.endswith("_cvat_1_1.xml") for n in names)
