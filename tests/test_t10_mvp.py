"""T-10 MVP regression tests: HTTPS image_base64 proxy mode, BDD10 alias guard, and XML roundtrip."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from fastapi.testclient import TestClient

import server
from detector_adapter import BDD10_VERIFIED_SHA256, canonicalize_class_name
from m31_core.exporter import verify_cvat_xml_roundtrip

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_IMAGE = next((ROOT / "data" / "raw" / "bdd100k" / "images" / "100k" / "val").glob("*.jpg"))


def test_bdd10_verified_aliases_only_apply_to_verified_bdd10_scope():
    canon, mapped = canonicalize_class_name("person", scope_id="bdd10", weights_sha256=BDD10_VERIFIED_SHA256)
    assert (canon, mapped) == ("pedestrian", True)
    canon_bike, mapped_bike = canonicalize_class_name("bike", scope_id="bdd10", weights_sha256=BDD10_VERIFIED_SHA256)
    assert (canon_bike, mapped_bike) == ("bicycle", True)
    canon_motor, mapped_motor = canonicalize_class_name("motor", scope_id="bdd10", weights_sha256=BDD10_VERIFIED_SHA256)
    assert (canon_motor, mapped_motor) == ("motorcycle", True)

    # COCO fallback or unverified hash must NEVER silently map COCO 'person' -> 'pedestrian'
    assert canonicalize_class_name("person", scope_id="coco7_bdd10_fallback", weights_sha256=BDD10_VERIFIED_SHA256) == ("person", False)
    assert canonicalize_class_name("person", scope_id="bdd10", weights_sha256="0" * 64) == ("person", False)


def test_m31_audit_json_image_base64_proxy_and_gt_guard():
    client = TestClient(server.app)
    img_b64 = base64.b64encode(SAMPLE_IMAGE.read_bytes()).decode("ascii")
    payload = {
        "image_base64": f"data:image/jpeg;base64,{img_b64}",
        "image_id": SAMPLE_IMAGE.stem,
        "model_name": "weights/bdd10_best.pt",
        "scope_id": "bdd10",
        "export_xml": True,
        "baseline": "B1",
        "image_metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
    }
    resp = client.post("/m31/audit", json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["model_identity"]["weights_sha256"] == BDD10_VERIFIED_SHA256
    assert data["prediction"]["image_id"] == SAMPLE_IMAGE.stem
    assert data["m31_audit"]["schema_version"] == "m31.core_output.v1"
    assert "cvat_xml" in data
    # Verify XML parses cleanly and matches filtered M31 preview boxes
    decisions = {d["box_id"]: d for d in data["m31_audit"]["box_decisions"]}
    filtered_pred = {
        **data["prediction"],
        "boxes": [] if data["m31_audit"]["route"] == "Manual" else [
            b for b in data["prediction"]["boxes"]
            if decisions.get(b["box_id"], {}).get("action") != "drop_candidate"
        ],
    }
    rt = verify_cvat_xml_roundtrip([filtered_pred], data["cvat_xml"])
    assert rt["passed"], rt

    # Strict GT rejection even on HTTPS proxy JSON payload
    bad_payload = {**payload, "ground_truth": []}
    bad_resp = client.post("/m31/audit", json=bad_payload)
    assert bad_resp.status_code == 400
