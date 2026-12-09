"""Build grouped, anti-leakage PAL v2.23 dataset splits (Steps 0.3, 0.4, 0.5).

Outputs:
  - <out-dir>/groups.json            : Video + dHash near-duplicate grouping report
  - <out-dir>/split_manifest.jsonl   : S3 manifest (m31.pal.split.v1)
  - <out-dir>/test.lock.json         : SHA-256 lockfile for the Test split
  - <gt-out-dir>/<image_id>.json     : Normalized GT files (m31.pal.ground_truth.v1)
  - <leakage-report>                 : Leakage gate report (must have passed=true)
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
import random
import re
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from m31_core.embedding_mining import (  # noqa: E402
    compute_dhash64,
    extract_image_embedding,
    hamming_distance64,
    infer_session_group,
)
from tools.validate_pal_contract import (  # noqa: E402
    check_boxes,
    check_schema,
    child_path,
    digest as sha256_file,
)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
BDD_PREFIX_RE = re.compile(r"^([0-9a-fA-F]{8})-")


class UnionFind:
    """Disjoint-set union for merging video groups, exact hashes, and dHash near-duplicates."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def write_json_lf(path: Path, payload: Any) -> str:
    """Write UTF-8 (no BOM) JSON with LF endings and return its SHA-256 hex digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    raw = text.encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def write_jsonl_lf(path: Path, rows: Sequence[Dict[str, Any]]) -> str:
    """Write UTF-8 (no BOM) JSONL with LF endings and return its SHA-256 hex digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        for row in rows
    ]
    raw = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def load_bdd10_scope(scope_path: Path) -> Tuple[set[str], Dict[str, str]]:
    """Load canonical BDD10 target classes and GT aliases from scope_bdd10.json."""
    data = json.loads(scope_path.read_text(encoding="utf-8"))
    target_classes = set(data["target_classes"])
    aliases = {str(k).strip().lower(): str(v).strip() for k, v in data.get("gt_aliases", {}).items()}
    for cls in target_classes:
        aliases.setdefault(cls.lower(), cls)
    return target_classes, aliases


def load_bdd_label_index(label_path: Path) -> Dict[str, Any]:
    """Index BDD100K labels by image_id (supports per-image dir or single combined JSON file)."""
    if label_path.is_file():
        raw = json.loads(label_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError(f"Expected list of frames in combined BDD JSON: {label_path}")
        index: Dict[str, Any] = {}
        for item in raw:
            name = str(item.get("name") or "")
            if not name:
                continue
            image_id = Path(name).stem
            index[image_id] = item
        return index

    if label_path.is_dir():
        index_dir: Dict[str, Path] = {}
        with os.scandir(label_path) as it:
            for entry in it:
                if entry.name.endswith(".json") and entry.is_file():
                    index_dir[entry.name[:-5]] = Path(entry.path)
        return index_dir

    raise FileNotFoundError(f"Label path does not exist: {label_path}")


def read_label_record(entry: Any) -> Dict[str, Any]:
    if isinstance(entry, Path):
        return json.loads(entry.read_text(encoding="utf-8"))
    if isinstance(entry, dict):
        return entry
    raise TypeError(f"Unsupported label entry type: {type(entry)}")


def extract_bdd_session_prefix(name_or_id: str) -> Optional[str]:
    """Extract 8-hex BDD100K session prefix (e.g. 'b1ceb32e' from 'b1ceb32e-51852abe.jpg')."""
    stem = Path(str(name_or_id)).stem
    m = BDD_PREFIX_RE.match(stem)
    return m.group(1).lower() if m else None


def extract_video_group(image_path: Path, label_rec: Dict[str, Any]) -> Tuple[str, str]:
    """Return (group_key, source): BDD 8-hex prefix -> videoName (if != image_id) -> infer_session_group."""
    stem = image_path.stem
    prefix = extract_bdd_session_prefix(stem)
    if prefix is not None:
        return prefix, "bdd_session_prefix"

    video_name = label_rec.get("videoName") or label_rec.get("video_name")
    if isinstance(video_name, str) and video_name.strip() and video_name.strip() != stem:
        return video_name.strip(), "videoName"

    return infer_session_group(image_path.name), "infer_session_group"


def extract_bdd10_gt_boxes(
    image_id: str,
    label_rec: Dict[str, Any],
    width: int,
    height: int,
    target_classes: set[str],
    gt_aliases: Dict[str, str],
) -> Tuple[List[Dict[str, Any]], int]:
    """Convert raw BDD100K 2018/2020 annotations into m31.pal.ground_truth.v1 boxes."""
    if isinstance(label_rec.get("labels"), list):
        raw_objects = label_rec["labels"]
    elif isinstance(label_rec.get("frames"), list) and label_rec["frames"]:
        raw_objects = label_rec["frames"][0].get("objects") or []
    else:
        raw_objects = []

    boxes: List[Dict[str, Any]] = []
    dropped_invalid = 0
    for idx, obj in enumerate(raw_objects):
        box2d = obj.get("box2d")
        if not isinstance(box2d, dict):
            continue
        raw_cat = str(obj.get("category") or "").strip().lower()
        canonical = gt_aliases.get(raw_cat)
        if canonical is None or canonical not in target_classes:
            continue

        try:
            x1 = float(box2d["x1"])
            y1 = float(box2d["y1"])
            x2 = float(box2d["x2"])
            y2 = float(box2d["y2"])
        except (KeyError, TypeError, ValueError):
            dropped_invalid += 1
            continue

        if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
            dropped_invalid += 1
            continue

        x1 = max(0.0, min(float(width), x1))
        y1 = max(0.0, min(float(height), y1))
        x2 = max(0.0, min(float(width), x2))
        y2 = max(0.0, min(float(height), y2))
        if x2 <= x1 or y2 <= y1:
            dropped_invalid += 1
            continue

        box_entry: Dict[str, Any] = {
            "gt_id": f"{image_id}_gt_{len(boxes):04d}",
            "xyxy": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
            "class_name": canonical,
        }
        attrs = obj.get("attributes")
        if isinstance(attrs, dict) and attrs:
            box_entry["attributes"] = attrs
        if "ignore" in obj and isinstance(obj["ignore"], bool):
            box_entry["ignore"] = obj["ignore"]
        boxes.append(box_entry)

    return boxes, dropped_invalid


def _process_one_image(
    source_split: str,
    img_path: Path,
    label_entry: Any,
    data_root_resolved: Path,
) -> Optional[Dict[str, Any]]:
    image_id = img_path.stem
    img_resolved = img_path.resolve()
    if not img_resolved.is_relative_to(data_root_resolved):
        raise ValueError(f"Image {img_resolved} is outside --data-root {data_root_resolved}")

    img_bgr = cv2.imread(str(img_resolved), cv2.IMREAD_COLOR)
    if img_bgr is None:
        return None
    height, width = int(img_bgr.shape[0]), int(img_bgr.shape[1])
    label_rec = read_label_record(label_entry)
    base_group, group_src = extract_video_group(img_resolved, label_rec)
    dhash_val = compute_dhash64(img_bgr)
    emb_vec, emb_backend = extract_image_embedding(img_bgr, backend="fast_descriptor")

    return {
        "image_id": image_id,
        "source_split": source_split,
        "image_abs_path": img_resolved,
        "image_rel_path": img_resolved.relative_to(data_root_resolved).as_posix(),
        "sha256": sha256_file(img_resolved),
        "image_width": width,
        "image_height": height,
        "base_group": base_group,
        "base_group_source": group_src,
        "dhash": dhash_val,
        "embedding": emb_vec,
        "embedding_backend": emb_backend,
        "label_rec": label_rec,
    }


def scan_source_split(
    source_split: str,
    images_dir: Path,
    labels_path: Path,
    data_root: Path,
    max_scan: Optional[int] = None,
    seed: int = 31,
    workers: int = 8,
) -> List[Dict[str, Any]]:
    """Scan images paired with BDD labels and compute SHA-256, dimensions, dHash, and fast descriptor."""
    if not images_dir.is_dir():
        raise FileNotFoundError(f"Images directory not found: {images_dir}")
    label_index = load_bdd_label_index(labels_path)
    data_root_resolved = data_root.resolve()

    paired: List[Tuple[Path, Any]] = []
    with os.scandir(images_dir) as it:
        entries = sorted(
            (e for e in it if e.is_file() and os.path.splitext(e.name)[1].lower() in IMAGE_EXTS),
            key=lambda e: e.name,
        )
    for entry in entries:
        image_id = os.path.splitext(entry.name)[0]
        if image_id in label_index:
            paired.append((Path(entry.path), label_index[image_id]))

    # Deterministic seeded group pre-sampling when max_scan < total paired
    if max_scan is not None and max_scan > 0 and len(paired) > max_scan:
        pre_groups: Dict[str, List[Tuple[Path, Any]]] = defaultdict(list)
        for pair in paired:
            pre_key = extract_bdd_session_prefix(pair[0].name) or infer_session_group(pair[0].name)
            pre_groups[pre_key].append(pair)
        rng = random.Random(seed + (101 if source_split == "val" else 0))
        gkeys = sorted(pre_groups.keys())
        rng.shuffle(gkeys)
        chosen: List[Tuple[Path, Any]] = []
        for gk in gkeys:
            chosen.extend(pre_groups[gk])
            if len(chosen) >= max_scan:
                break
        paired = chosen

    print(f"[{source_split}] Scanning {len(paired)} paired images (workers={workers})...", flush=True)
    records: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [
            pool.submit(_process_one_image, source_split, img_p, lbl_e, data_root_resolved)
            for img_p, lbl_e in paired
        ]
        for idx, fut in enumerate(futures, 1):
            rec = fut.result()
            if rec is not None:
                records.append(rec)
            if idx % 2000 == 0 or idx == len(futures):
                print(f"[{source_split}] Scanned {idx}/{len(futures)} images", flush=True)
    return records


def build_near_duplicate_groups(
    items: Sequence[Dict[str, Any]],
    *,
    dhash_thresh: int = 6,
) -> Tuple[List[str], Dict[str, Any]]:
    """Group items by video group, exact SHA-256, and dHash Hamming <= dhash_thresh.

    Uses 8-byte pigeonhole bucketing (exact for Hamming <= 6 because at least 2 of 8 bytes match).
    """
    n = len(items)
    uf = UnionFind(n)

    # 1. Merge by base video group
    by_base_group: Dict[str, int] = {}
    for idx, it in enumerate(items):
        key = it["base_group"]
        if key in by_base_group:
            uf.union(by_base_group[key], idx)
        else:
            by_base_group[key] = idx

    # 2. Merge by exact image SHA-256
    by_sha: Dict[str, int] = {}
    exact_dup_pairs = 0
    for idx, it in enumerate(items):
        h = it["sha256"]
        if h in by_sha:
            uf.union(by_sha[h], idx)
            exact_dup_pairs += 1
        else:
            by_sha[h] = idx

    # 3. Merge by dHash Hamming <= dhash_thresh
    dhash_merge_pairs = 0
    if dhash_thresh >= 0 and n >= 2:
        if dhash_thresh <= 7:
            # Pigeonhole principle: 8 bands of 8 bits -> Hamming <= 7 guarantees >= 1 identical band
            buckets: List[Dict[int, List[int]]] = [defaultdict(list) for _ in range(8)]
            for idx, it in enumerate(items):
                dh = int(it["dhash"])
                for band in range(8):
                    chunk = (dh >> (band * 8)) & 0xFF
                    buckets[band][chunk].append(idx)

            checked: set[Tuple[int, int]] = set()
            for band in range(8):
                for members in buckets[band].values():
                    if len(members) < 2:
                        continue
                    for i_pos in range(len(members)):
                        a = members[i_pos]
                        dh_a = int(items[a]["dhash"])
                        for j_pos in range(i_pos + 1, len(members)):
                            b = members[j_pos]
                            pair = (a, b) if a < b else (b, a)
                            if pair in checked:
                                continue
                            checked.add(pair)
                            if hamming_distance64(dh_a, int(items[b]["dhash"])) <= dhash_thresh:
                                if uf.find(a) != uf.find(b):
                                    dhash_merge_pairs += 1
                                uf.union(a, b)
        else:
            for a in range(n):
                dh_a = int(items[a]["dhash"])
                for b in range(a + 1, n):
                    if hamming_distance64(dh_a, int(items[b]["dhash"])) <= dhash_thresh:
                        if uf.find(a) != uf.find(b):
                            dhash_merge_pairs += 1
                        uf.union(a, b)

    # Assign stable deterministic group IDs
    root_members: Dict[int, List[int]] = defaultdict(list)
    for idx in range(n):
        root_members[uf.find(idx)].append(idx)

    group_ids = [""] * n
    group_map: Dict[str, Dict[str, Any]] = {}
    for members in root_members.values():
        sorted_ids = sorted(items[m]["image_id"] for m in members)
        base_names = sorted({items[m]["base_group"] for m in members})
        source_splits = sorted({items[m]["source_split"] for m in members})
        gid = f"grp_{hashlib.sha256('|'.join(sorted_ids).encode('utf-8')).hexdigest()[:12]}"
        for m in members:
            group_ids[m] = gid
        group_map[gid] = {
            "size": len(members),
            "source_splits": source_splits,
            "base_groups": base_names,
            "image_ids": sorted_ids,
        }

    summary = {
        "schema_version": "m31.v223.groups.v1",
        "dhash_hamming_thresh": dhash_thresh,
        "n_images_scanned": n,
        "n_groups": len(group_map),
        "exact_sha256_duplicate_pairs": exact_dup_pairs,
        "dhash_near_duplicate_merges": dhash_merge_pairs,
        "groups": group_map,
    }
    return group_ids, summary


def sample_groups_to_target(
    group_items: Dict[str, List[Dict[str, Any]]],
    target_count: int,
    rng: random.Random,
    split_name: str,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Deterministically sample whole groups to hit target_count images exactly (never overshoot)."""
    available_gids = sorted(group_items.keys())
    rng.shuffle(available_gids)

    selected_items: List[Dict[str, Any]] = []
    used_gids: List[str] = []
    used_set: set[str] = set()
    for gid in available_gids:
        members = group_items[gid]
        if len(selected_items) + len(members) <= target_count:
            selected_items.extend(members)
            used_gids.append(gid)
            used_set.add(gid)
            if len(selected_items) == target_count:
                break

    # If still short, try remaining groups (largest fitting first) without ever overshooting
    if len(selected_items) < target_count:
        remaining = [g for g in available_gids if g not in used_set]
        remaining.sort(key=lambda g: len(group_items[g]), reverse=True)
        for gid in remaining:
            members = group_items[gid]
            if len(selected_items) + len(members) <= target_count:
                selected_items.extend(members)
                used_gids.append(gid)
                used_set.add(gid)
                if len(selected_items) == target_count:
                    break

    if len(selected_items) != target_count:
        raise ValueError(
            f"Cannot fit exact target for split '{split_name}' using whole groups: "
            f"requested {target_count}, fitted {len(selected_items)} "
            f"(total available {sum(len(v) for v in group_items.values())})"
        )
    return selected_items, used_gids


def run_leakage_gate(
    selected: Sequence[Dict[str, Any]],
    *,
    cosine_thresh: float = 0.93,
    dhash_thresh: int = 6,
) -> Dict[str, Any]:
    """Strict all-pairs cross-split anti-leakage verification (group, base_group, dHash, cosine)."""
    n_total = len(selected)

    # 1. Group leakage (merged group_id)
    group_splits: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
    base_group_splits: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
    sha_splits: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))

    for it in selected:
        sp = str(it.get("split") or "").strip().lower()
        iid = str(it["image_id"])
        group_splits[str(it["group_id"])][sp].append(iid)
        base_group_splits[str(it["base_group"])][sp].append(iid)
        sha_splits[str(it["sha256"])][sp].append(iid)

    group_leaks = [
        {"session_id": gid, "splits": sorted(sp_map.keys()), "sample_counts": {k: len(v) for k, v in sp_map.items()}}
        for gid, sp_map in sorted(group_splits.items())
        if len(sp_map) > 1
    ]
    base_group_leaks = [
        {"base_group": bg, "splits": sorted(sp_map.keys()), "sample_counts": {k: len(v) for k, v in sp_map.items()}}
        for bg, sp_map in sorted(base_group_splits.items())
        if len(sp_map) > 1
    ]
    sha_leaks = [
        {"sha256": h, "splits": sorted(sp_map.keys()), "sample_counts": {k: len(v) for k, v in sp_map.items()}}
        for h, sp_map in sorted(sha_splits.items())
        if len(sp_map) > 1
    ]

    # 2. Verify coverage: every single record must have valid dHash and finite embedding
    valid_dhash_count = sum(1 for it in selected if it.get("dhash") is not None)
    valid_emb_count = sum(
        1
        for it in selected
        if it.get("embedding") is not None and np.all(np.isfinite(np.asarray(it["embedding"], dtype=np.float32)))
    )
    backends = sorted({str(it.get("embedding_backend") or "unknown") for it in selected})
    embedding_backend = backends[0] if len(backends) == 1 else ",".join(backends)

    coverage_ok = (valid_dhash_count == n_total) and (valid_emb_count == n_total) and (n_total > 0)

    # 3. Exact vectorized all-pairs cross-split dHash + cosine verification
    cross_dups: List[Dict[str, Any]] = []
    if coverage_ok:
        by_split: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for it in selected:
            by_split[str(it["split"]).strip().lower()].append(it)

        split_names = sorted(by_split.keys())
        chunk_size = 512
        lut = np.array([bin(k).count("1") for k in range(256)], dtype=np.uint8)

        for i_sp in range(len(split_names)):
            for j_sp in range(i_sp + 1, len(split_names)):
                sp_a, sp_b = split_names[i_sp], split_names[j_sp]
                list_a, list_b = by_split[sp_a], by_split[sp_b]
                if not list_a or not list_b:
                    continue

                emb_a = np.vstack([np.asarray(x["embedding"], dtype=np.float32) for x in list_a])
                emb_a /= np.maximum(np.linalg.norm(emb_a, axis=1, keepdims=True), 1e-8)
                emb_b = np.vstack([np.asarray(x["embedding"], dtype=np.float32) for x in list_b])
                emb_b /= np.maximum(np.linalg.norm(emb_b, axis=1, keepdims=True), 1e-8)

                dh_a = np.array([int(x["dhash"]) for x in list_a], dtype=np.uint64)
                dh_b = np.array([int(x["dhash"]) for x in list_b], dtype=np.uint64)

                for start in range(0, len(list_a), chunk_size):
                    end = min(start + chunk_size, len(list_a))
                    sim_block = emb_a[start:end] @ emb_b.T
                    xor_block = np.bitwise_xor(dh_a[start:end, None], dh_b[None, :])
                    ham_block = lut[xor_block.view(np.uint8)].reshape(end - start, len(list_b), 8).sum(axis=2)

                    hit_rows, hit_cols = np.where((sim_block >= cosine_thresh) | (ham_block <= dhash_thresh))
                    for r_idx, c_idx in zip(hit_rows.tolist(), hit_cols.tolist()):
                        a_item = list_a[start + r_idx]
                        b_item = list_b[c_idx]
                        cross_dups.append(
                            {
                                "image_a": a_item["image_id"],
                                "split_a": sp_a,
                                "image_b": b_item["image_id"],
                                "split_b": sp_b,
                                "cosine_similarity": round(float(sim_block[r_idx, c_idx]), 4),
                                "dhash_hamming": int(ham_block[r_idx, c_idx]),
                            }
                        )

    near_dup_passed = coverage_ok and (len(cross_dups) == 0)
    passed = (
        coverage_ok
        and (len(group_leaks) == 0)
        and (len(base_group_leaks) == 0)
        and (len(sha_leaks) == 0)
        and (len(cross_dups) == 0)
    )
    return {
        "schema_version": "m31.v2.split_leakage_check.v1",
        "passed": passed,
        "n_records_checked": n_total,
        "n_sessions": len(group_splits),
        "group_leakage_count": len(group_leaks),
        "base_group_leakage_count": len(base_group_leaks),
        "sha256_leakage_count": len(sha_leaks),
        "cross_split_duplicate_count": len(cross_dups),
        "embedding_backend": embedding_backend,
        "near_duplicate_check": {
            "passed": near_dup_passed,
            "dhash_images_checked": valid_dhash_count,
            "embedding_images_checked": valid_emb_count,
            "dhash_hamming_threshold": dhash_thresh,
            "cosine_threshold": cosine_thresh,
            "embedding_backend": embedding_backend,
        },
        "group_leaks": group_leaks[:50],
        "base_group_leaks": base_group_leaks[:50],
        "cross_split_duplicates": cross_dups[:50],
    }


def filter_groups_against_reference_cosine(
    candidate_groups: Dict[str, List[Dict[str, Any]]],
    ref_items: Sequence[Dict[str, Any]],
    *,
    cosine_thresh: float = 0.93,
) -> Tuple[Dict[str, List[Dict[str, Any]]], List[str]]:
    """Exclude any candidate group containing an image with cosine >= cosine_thresh against ref_items."""
    if not candidate_groups or not ref_items:
        return candidate_groups, []

    ref_mat = np.vstack([np.asarray(x["embedding"], dtype=np.float32) for x in ref_items])
    ref_mat /= np.maximum(np.linalg.norm(ref_mat, axis=1, keepdims=True), 1e-8)

    cand_list: List[Tuple[str, Dict[str, Any]]] = []
    for gid, members in candidate_groups.items():
        for m in members:
            cand_list.append((gid, m))

    cand_mat = np.vstack([np.asarray(m["embedding"], dtype=np.float32) for _, m in cand_list])
    cand_mat /= np.maximum(np.linalg.norm(cand_mat, axis=1, keepdims=True), 1e-8)

    bad_gids: set[str] = set()
    chunk_size = 512
    for start in range(0, len(cand_list), chunk_size):
        end = min(start + chunk_size, len(cand_list))
        sims = cand_mat[start:end] @ ref_mat.T
        max_sims = sims.max(axis=1)
        for offset, val in enumerate(max_sims.tolist()):
            if val >= cosine_thresh:
                bad_gids.add(cand_list[start + offset][0])

    filtered = {g: m for g, m in candidate_groups.items() if g not in bad_gids}
    return filtered, sorted(bad_gids)


def _decode_and_extract_from_bytes(
    source_split: str,
    image_id: str,
    image_rel_path: str,
    img_bytes: bytes,
    label_bytes: bytes,
) -> Optional[Dict[str, Any]]:
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        return None
    height, width = int(img_bgr.shape[0]), int(img_bgr.shape[1])
    label_rec = json.loads(label_bytes.decode("utf-8"))
    base_group, group_src = extract_video_group(Path(image_rel_path), label_rec)
    dhash_val = compute_dhash64(img_bgr)
    emb_vec, emb_backend = extract_image_embedding(img_bgr, backend="fast_descriptor")

    return {
        "image_id": image_id,
        "source_split": source_split,
        "image_rel_path": image_rel_path,
        "sha256": hashlib.sha256(img_bytes).hexdigest(),
        "image_width": width,
        "image_height": height,
        "base_group": base_group,
        "base_group_source": group_src,
        "dhash": dhash_val,
        "embedding": emb_vec,
        "embedding_backend": emb_backend,
        "label_rec": label_rec,
    }


def scan_source_split_from_zips(
    source_split: str,
    images_zip_path: Path,
    labels_zip_path: Path,
    max_scan: Optional[int] = None,
    seed: int = 31,
    workers: int = 8,
) -> List[Dict[str, Any]]:
    """Fast sequential ZIP-backed scanner for BDD100K (avoids slow 70k-file directory scans on HDDs)."""
    img_prefix = f"100k/{source_split}/"
    lbl_prefix = f"100k/{source_split}/"

    with zipfile.ZipFile(images_zip_path, "r") as zimg, zipfile.ZipFile(labels_zip_path, "r") as zlbl:
        lbl_map: Dict[str, zipfile.ZipInfo] = {}
        for zi in zlbl.infolist():
            if zi.filename.startswith(lbl_prefix) and zi.filename.endswith(".json") and not zi.is_dir():
                stem = Path(zi.filename).stem
                lbl_map[stem] = zi

        paired: List[Tuple[str, zipfile.ZipInfo, zipfile.ZipInfo]] = []
        for zi in zimg.infolist():
            if zi.filename.startswith(img_prefix) and not zi.is_dir():
                ext = Path(zi.filename).suffix.lower()
                if ext in IMAGE_EXTS:
                    stem = Path(zi.filename).stem
                    if stem in lbl_map:
                        paired.append((stem, zi, lbl_map[stem]))

        paired.sort(key=lambda x: x[0])

        if max_scan is not None and max_scan > 0 and len(paired) > max_scan:
            pre_groups: Dict[str, List[Tuple[str, zipfile.ZipInfo, zipfile.ZipInfo]]] = defaultdict(list)
            for item in paired:
                fname = Path(item[1].filename).name
                pre_key = extract_bdd_session_prefix(fname) or infer_session_group(fname)
                pre_groups[pre_key].append(item)
            rng = random.Random(seed + (101 if source_split == "val" else 0))
            gkeys = sorted(pre_groups.keys())
            rng.shuffle(gkeys)
            chosen: List[Tuple[str, zipfile.ZipInfo, zipfile.ZipInfo]] = []
            for gk in gkeys:
                chosen.extend(pre_groups[gk])
                if len(chosen) >= max_scan:
                    break
            paired = chosen

        # Sort by ZIP header_offset so HDD reads sequentially instead of random seeks
        paired.sort(key=lambda x: x[1].header_offset)
        print(f"[{source_split}] Scanning {len(paired)} paired images from ZIPs (workers={workers})...", flush=True)

        records: List[Dict[str, Any]] = []
        batch_size = 256
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for start in range(0, len(paired), batch_size):
                batch = paired[start : start + batch_size]
                futures = []
                for stem, img_zi, lbl_zi in batch:
                    img_bytes = zimg.read(img_zi)
                    lbl_bytes = zlbl.read(lbl_zi)
                    rel_path = f"images/{img_zi.filename}"
                    futures.append(
                        pool.submit(_decode_and_extract_from_bytes, source_split, stem, rel_path, img_bytes, lbl_bytes)
                    )
                for fut in futures:
                    rec = fut.result()
                    if rec is not None:
                        records.append(rec)
                done = min(start + batch_size, len(paired))
                if done % 2048 == 0 or done == len(paired):
                    print(f"[{source_split}] Scanned {done}/{len(paired)} images", flush=True)

    return records


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build grouped PAL v2.23 split (S3), normalized GT, test.lock.json, and leakage report."
    )
    parser.add_argument("--data-root", type=Path, required=True, help="Root directory for relative image/GT paths.")
    parser.add_argument("--train-images", type=Path, default=None, help="BDD100K train images directory.")
    parser.add_argument("--train-labels", type=Path, default=None, help="BDD100K train labels dir or JSON file.")
    parser.add_argument("--val-images", type=Path, default=None, help="BDD100K val images directory.")
    parser.add_argument("--val-labels", type=Path, default=None, help="BDD100K val labels dir or JSON file.")
    parser.add_argument("--images-zip", type=Path, default=None, help="Optional BDD100K images ZIP (e.g. bdd100k_images_100k.zip) for fast scanning.")
    parser.add_argument("--labels-zip", type=Path, default=None, help="Optional BDD100K labels ZIP (e.g. bdd100k_labels.zip) for fast scanning.")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "v223", help="Output dir for S3/groups/lock.")
    parser.add_argument("--gt-out-dir", type=Path, default=None, help="Output dir for normalized GT (must be inside --data-root).")
    parser.add_argument("--leakage-report", type=Path, default=REPO_ROOT / "reports" / "m31_v223" / "leakage.json")
    parser.add_argument("--scope-config", type=Path, default=REPO_ROOT / "configs" / "m31" / "scope_bdd10.json")
    parser.add_argument("--pool-size", type=int, default=10000, help="Target pool size from BDD train (Q6: 10000; Q7 fallback: 5000).")
    parser.add_argument("--init-labeled", type=int, default=250, help="Number of round-1 labeled pool images (default: 250).")
    parser.add_argument("--calib-size", type=int, default=500, help="Target calib size from BDD val.")
    parser.add_argument("--test-size", type=int, default=1000, help="Target test size from BDD val.")
    parser.add_argument("--seed", type=int, default=31, help="Deterministic random seed.")
    parser.add_argument("--dhash-thresh", type=int, default=6, help="dHash Hamming threshold for near-duplicate grouping & leakage.")
    parser.add_argument("--cosine-thresh", type=float, default=0.93, help="Cosine similarity threshold for cross-split leakage check.")
    parser.add_argument("--max-scan-train", type=int, default=None, help="Optional cap on train images scanned (seeded group pre-sample).")
    parser.add_argument("--max-scan-val", type=int, default=None, help="Optional cap on val images scanned (seeded group pre-sample).")
    parser.add_argument("--workers", type=int, default=8, help="Thread workers for parallel image scanning.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    data_root = args.data_root.resolve()
    train_images = (args.train_images or (data_root / "images" / "100k" / "train")).resolve()
    train_labels = (args.train_labels or (data_root / "labels" / "100k" / "train")).resolve()
    val_images = (args.val_images or (data_root / "images" / "100k" / "val")).resolve()
    val_labels = (args.val_labels or (data_root / "labels" / "100k" / "val")).resolve()
    gt_out_dir = (args.gt_out_dir or (data_root / "pal_v223_gt")).resolve()

    if not gt_out_dir.is_relative_to(data_root):
        raise ValueError(f"--gt-out-dir ({gt_out_dir}) must be inside --data-root ({data_root}) for POSIX relative paths.")
    if args.init_labeled < 0 or args.init_labeled > args.pool_size:
        raise ValueError("--init-labeled must be between 0 and --pool-size.")

    target_classes, gt_aliases = load_bdd10_scope(args.scope_config)

    if args.images_zip and args.labels_zip:
        train_items = scan_source_split_from_zips(
            "train", args.images_zip.resolve(), args.labels_zip.resolve(),
            max_scan=args.max_scan_train, seed=args.seed, workers=args.workers,
        )
        val_items = scan_source_split_from_zips(
            "val", args.images_zip.resolve(), args.labels_zip.resolve(),
            max_scan=args.max_scan_val, seed=args.seed, workers=args.workers,
        )
    else:
        train_items = scan_source_split(
            "train", train_images, train_labels, data_root,
            max_scan=args.max_scan_train, seed=args.seed, workers=args.workers,
        )
        val_items = scan_source_split(
            "val", val_images, val_labels, data_root,
            max_scan=args.max_scan_val, seed=args.seed, workers=args.workers,
        )
    all_items = train_items + val_items
    if not all_items:
        raise RuntimeError("No paired image+label records found in train/val paths.")

    # Step 0.3: Video grouping + exact SHA-256 + dHash near-duplicate grouping
    group_ids, groups_summary = build_near_duplicate_groups(all_items, dhash_thresh=args.dhash_thresh)
    for it, gid in zip(all_items, group_ids):
        it["group_id"] = gid

    # Partition groups strictly by source split; exclude groups spanning both train and val
    train_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    val_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mixed_groups: List[str] = []

    by_gid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for it in all_items:
        by_gid[it["group_id"]].append(it)

    for gid, members in by_gid.items():
        splits = {m["source_split"] for m in members}
        if splits == {"train"}:
            train_groups[gid] = members
        elif splits == {"val"}:
            val_groups[gid] = members
        else:
            mixed_groups.append(gid)

    groups_summary["excluded_cross_source_groups"] = sorted(mixed_groups)
    groups_summary["n_train_only_groups"] = len(train_groups)
    groups_summary["n_val_only_groups"] = len(val_groups)

    # Step 0.4: Grouped split into Test (val), Calib (val), Pool (train)
    # Filter candidate groups by cosine similarity against already-locked splits so cross-split leakage = 0
    rng = random.Random(args.seed)
    test_items, test_gids = sample_groups_to_target(val_groups, args.test_size, rng, "test")
    test_gid_set = set(test_gids)
    remaining_val_groups = {g: m for g, m in val_groups.items() if g not in test_gid_set}
    remaining_val_groups, excl_calib_cos = filter_groups_against_reference_cosine(
        remaining_val_groups, test_items, cosine_thresh=args.cosine_thresh
    )

    calib_items, _ = sample_groups_to_target(remaining_val_groups, args.calib_size, rng, "calib")
    filtered_train_groups, excl_pool_cos = filter_groups_against_reference_cosine(
        train_groups, test_items + calib_items, cosine_thresh=args.cosine_thresh
    )
    pool_items, _ = sample_groups_to_target(filtered_train_groups, args.pool_size, rng, "pool")

    groups_summary["excluded_calib_cosine_groups"] = excl_calib_cos
    groups_summary["excluded_pool_cosine_groups"] = excl_pool_cos

    for it in test_items:
        it["split"] = "test"
        it["labeled_round"] = None
    for it in calib_items:
        it["split"] = "calib"
        it["labeled_round"] = None
    for it in pool_items:
        it["split"] = "pool"
        it["labeled_round"] = None

    # Mark round-1 initial labeled pool images deterministically
    pool_sorted = sorted(pool_items, key=lambda x: x["image_id"])
    init_indices = set(rng.sample(range(len(pool_sorted)), k=args.init_labeled))
    for idx, it in enumerate(pool_sorted):
        if idx in init_indices:
            it["labeled_round"] = 1

    selected = sorted(pool_items + calib_items + test_items, key=lambda x: (x["split"], x["image_id"]))

    # Step 0.5: Leakage gate BEFORE finalizing outputs (fail hard if leakage detected)
    leakage_report = run_leakage_gate(
        selected,
        cosine_thresh=args.cosine_thresh,
        dhash_thresh=args.dhash_thresh,
    )
    leakage_report["seed"] = args.seed
    leakage_report["dhash_hamming_thresh"] = args.dhash_thresh
    leakage_report["cosine_thresh"] = args.cosine_thresh

    if not leakage_report["passed"]:
        leakage_report["split_manifest_sha256"] = None
        write_json_lf(args.leakage_report, leakage_report)
        print(
            f"ERROR: Leakage gate FAILED (group_leaks={leakage_report['group_leakage_count']}, "
            f"base_group_leaks={leakage_report['base_group_leakage_count']}, "
            f"cross_split_dups={leakage_report['cross_split_duplicate_count']}). "
            f"See {args.leakage_report}",
            file=sys.stderr,
        )
        return 1

    # Write normalized GT files and build S3 split_manifest.jsonl
    gt_out_dir.mkdir(parents=True, exist_ok=True)
    s3_rows: List[Dict[str, Any]] = []
    total_dropped_boxes = 0

    for it in selected:
        boxes, dropped = extract_bdd10_gt_boxes(
            it["image_id"],
            it["label_rec"],
            it["image_width"],
            it["image_height"],
            target_classes,
            gt_aliases,
        )
        total_dropped_boxes += dropped
        gt_payload = {
            "schema_version": "m31.pal.ground_truth.v1",
            "image_id": it["image_id"],
            "is_fixture": False,
            "image_width": it["image_width"],
            "image_height": it["image_height"],
            "boxes": boxes,
        }
        check_schema(gt_payload, "ground_truth", f"GT/{it['image_id']}")
        check_boxes(gt_payload["boxes"], gt_payload["image_width"], gt_payload["image_height"], "gt_id", f"GT/{it['image_id']}")

        gt_file = gt_out_dir / f"{it['image_id']}.json"
        gt_sha = write_json_lf(gt_file, gt_payload)
        gt_rel_path = gt_file.resolve().relative_to(data_root).as_posix()

        # Verify POSIX relative paths resolve under data_root
        if not args.images_zip:
            child_path(data_root, it["image_rel_path"])
        child_path(data_root, gt_rel_path)

        s3_row = {
            "schema_version": "m31.pal.split.v1",
            "image_id": it["image_id"],
            "is_fixture": False,
            "group_id": it["group_id"],
            "split": it["split"],
            "image_path": it["image_rel_path"],
            "gt_path": gt_rel_path,
            "sha256": it["sha256"],
            "gt_sha256": gt_sha,
            "image_width": it["image_width"],
            "image_height": it["image_height"],
            "labeled_round": it["labeled_round"],
            "extensions": {
                "source_split": it["source_split"],
                "base_group": it["base_group"],
                "base_group_source": it["base_group_source"],
                "dhash64": f"{int(it['dhash']):016x}",
            },
        }
        check_schema(s3_row, "s3_split", f"S3/{it['image_id']}")
        s3_rows.append(s3_row)

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    groups_summary["dropped_invalid_gt_boxes"] = total_dropped_boxes
    write_json_lf(out_dir / "groups.json", groups_summary)
    manifest_sha = write_jsonl_lf(out_dir / "split_manifest.jsonl", s3_rows)

    # Record split_manifest_sha256 in leakage.json after writing S3
    leakage_report["split_manifest_sha256"] = manifest_sha
    write_json_lf(args.leakage_report, leakage_report)

    # Lock Test split with SHA-256 (including P2-required test_count and test_ids_sha256)
    test_rows = sorted([r for r in s3_rows if r["split"] == "test"], key=lambda r: r["image_id"])
    test_ids_sorted = [r["image_id"] for r in test_rows]
    test_ids_bytes = ("\n".join(test_ids_sorted) + ("\n" if test_ids_sorted else "")).encode("utf-8")
    test_ids_sha256 = hashlib.sha256(test_ids_bytes).hexdigest()

    test_lock_entries = [
        {
            "image_id": r["image_id"],
            "group_id": r["group_id"],
            "sha256": r["sha256"],
            "gt_sha256": r["gt_sha256"],
        }
        for r in test_rows
    ]
    test_lock_canonical = json.dumps(test_lock_entries, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    test_lock_payload = {
        "schema_version": "m31.v223.test_lock.v1",
        "locked_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "test_count": len(test_rows),
        "n_test_images": len(test_rows),
        "split_manifest_sha256": manifest_sha,
        "test_ids_sha256": test_ids_sha256,
        "test_set_sha256": hashlib.sha256(test_lock_canonical).hexdigest(),
        "entries": test_lock_entries,
    }
    write_json_lf(out_dir / "test.lock.json", test_lock_payload)

    print(
        f"OK: split_manifest.jsonl written ({len(pool_items)} pool [{args.init_labeled} round-1], "
        f"{len(calib_items)} calib, {len(test_items)} test). "
        f"Leakage gate passed=True ({args.leakage_report})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
