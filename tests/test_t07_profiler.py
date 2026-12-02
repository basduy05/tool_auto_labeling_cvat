"""Unit tests for M31 T-07 CPU profiler and adapter smoke suite."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np

from tools.m31_t07 import profiler
from tools.m31_t07.profiler import ProfileConfig, profile_pipeline_phases
from tools.m31_t07.smoke_adapter import run_edge_case_smoke_suite


def _make_images(folder: Path, count: int) -> List[Dict[str, Any]]:
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for idx in range(count):
        img_path = folder / f"img_{idx:03d}.jpg"
        cv2.imwrite(str(img_path), np.zeros((64, 64, 3), dtype=np.uint8))
        items.append({"image_id": f"id_{idx:03d}", "image_path": str(img_path)})
    return items


def test_smoke_suite_all_five_edge_cases(tmp_path: Path) -> None:
    weights = tmp_path / "frozen.pt"
    weights.write_bytes(b"frozen-model-bytes")
    log_path = tmp_path / "smoke_log.txt"

    res = run_edge_case_smoke_suite(
        work_dir=tmp_path / "smoke_tmp",
        weights_path=weights,
        log_path=log_path,
    )
    assert res["all_pass"] is True
    assert set(res["cases"].keys()) == {
        "missing_weights",
        "resolved_mismatch",
        "zero_box",
        "corrupt_input",
        "confidence_0_100",
    }
    assert log_path.exists()
    assert "[PASS] confidence_0_100" in log_path.read_text(encoding="utf-8")


def test_profiler_100_images_resume_and_phase_split(tmp_path: Path) -> None:
    items = _make_images(tmp_path / "imgs", 100)
    out_dir = tmp_path / "out"

    def _stub_infer(img: np.ndarray, item: Dict[str, Any]) -> List[Dict[str, Any]]:
        if item["image_id"] == "id_000":
            return []  # Zero-box case
        return [{"label": "car", "bbox_xyxy": [5, 5, 40, 40], "confidence": 92.0}]

    # Pre-seed 10 completed images in resume_state to simulate interrupted run
    out_dir.mkdir(parents=True, exist_ok=True)
    state_file = out_dir / "resume_state.jsonl"
    state_file.write_text(
        "\n".join(json.dumps({"image_id": f"id_{i:03d}", "status": "ok"}) for i in range(10)) + "\n",
        encoding="utf-8",
    )

    res = profile_pipeline_phases(
        image_items=items,
        infer_fn=_stub_infer,
        output_dir=out_dir,
        config=ProfileConfig(run_tag="stub_cpu", device="cpu", batch_size=1, warmup_images=3, resume=True),
    )

    with open(res["perf_cpu_csv"], "r", encoding="utf-8") as cfh:
        rows = list(csv.DictReader(cfh))
    assert len(rows) == 2
    assert rows[0]["phase_mode"] == "cold_warmup"
    assert rows[1]["phase_mode"] == "warm_batch"
    assert rows[1]["resumed_skipped"] == "10"
    assert rows[1]["n_images"] == "90"
    assert rows[1]["gpu_name"] == "N/A"
    assert rows[1]["gpu_vram_mb"] == "N/A"

    # Every single one of the 100 image_ids must be accounted for in resume_state
    all_lines = [json.loads(line) for line in state_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    warm_ids = {r["image_id"] for r in all_lines if r.get("phase_mode", "warm_batch") == "warm_batch"}
    assert len(warm_ids) == 100


def test_profiler_never_fakes_0mb_when_psutil_missing(tmp_path: Path, monkeypatch: Any) -> None:
    items = _make_images(tmp_path / "imgs_nopsutil", 2)
    monkeypatch.setattr(profiler, "psutil", None)

    res = profile_pipeline_phases(
        image_items=items,
        infer_fn=lambda img, item: [],
        output_dir=tmp_path / "out_nopsutil",
        config=ProfileConfig(run_tag="no_psutil", warmup_images=0, resume=False),
    )
    warm = res["rows"][0]
    assert warm["rss_peak_mb"] == "unavailable"
    assert "psutil" in warm["ram_status"]
