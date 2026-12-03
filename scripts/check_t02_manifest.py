"""Validate the on-disk M31 R2.1 T-02 deliverables."""

import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

DEVELOPMENT = {"MetaTrain": 1000, "Tune": 400, "Calib": 300, "Test": 300}
EXPECTED = {**DEVELOPMENT, "Pilot": 30}
DEFAULT_ROOT = Path(__file__).resolve().parents[1]


def read_jsonl(path):
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_rows(development, pilot, tune):
    require(Counter(row["split"] for row in development) == DEVELOPMENT, "Development split counts differ")
    require(len(pilot) == EXPECTED["Pilot"] and all(row["split"] == "Pilot" for row in pilot),
            "Pilot must contain 30 independent rows")
    rows = development + pilot
    by_id = {row["image_id"]: row for row in rows}
    require(len(by_id) == len(rows), "Duplicate image ID")
    pairwise = []
    for left, right in combinations(EXPECTED, 2):
        result = {"left": left, "right": right}
        for field in ("scene_id", "image_sha256"):
            lvalues = {row[field] for row in rows if row["split"] == left}
            rvalues = {row[field] for row in rows if row["split"] == right}
            overlap = len(lvalues & rvalues)
            require(overlap == 0, f"Duplicate {field} across {left} and {right}")
            result[field + "_overlap"] = overlap
        pairwise.append(result)
    require(len({row["image_sha256"] for row in rows}) == len(rows), "Duplicate image SHA-256 inside a split")
    require(len({row["scene_id"] for row in rows}) == len(rows), "Duplicate scene ID inside a split")
    strict_tune = {row["image_id"]: row for row in development if row["benchmark_tune"]}
    require(len(tune) == 200 and len(strict_tune) == 200, "Expected exactly 200 Tune benchmark rows")
    require(all(row["split"] == "Tune" and strict_tune.get(row["image_id"]) == row for row in tune),
            "Benchmark rows must match the flagged Tune rows")
    require(len({row["image_id"] for row in tune}) == 200, "Duplicate Tune benchmark image")
    require(sum(bool(row["benchmark_smoke"]) for row in tune) == 20, "Expected 20 smoke rows")
    require(all(not row["benchmark_smoke"] or row["benchmark_tune"] for row in rows),
            "Smoke set must be a subset of Tune200")
    require(not any(row["benchmark_tune"] or row["benchmark_smoke"] for row in pilot),
            "Pilot rows were included in the benchmark")
    return {
        "development_images": len(development), "pilot_images": len(pilot),
        "split_counts": EXPECTED, "tune_benchmark_images": len(tune), "tune_smoke_images": 20,
        "pairs_checked": len(pairwise), "pairwise_overlap": pairwise,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    root = args.root
    pilot_path = root / "data/pilot_manifest.jsonl"
    if not pilot_path.is_file():
        pilot_path = root / "pilot_manifest.jsonl"
    results = check_rows(
        read_jsonl(root / "data/manifest.jsonl"),
        read_jsonl(pilot_path),
        read_jsonl(root / "data/tune200_manifest.jsonl"),
    )
    registry = json.loads((root / "data/split_registry.json").read_text(encoding="utf-8"))
    require(registry["status"] == "exploratory" and registry["detector_provenance"]["status"] == "unverified",
            "This project's R2.1 sample has unverified checkpoint provenance")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print("PASS: Split structure and clip/hash separation. Checkpoint provenance unverified.")


if __name__ == "__main__":
    main()
