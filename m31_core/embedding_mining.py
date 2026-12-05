"""CPU-Friendly Embedding Extraction, Near-Duplicate Removal, Novelty & Split Anti-Leakage (Slide 2, 4, 12, 17).

Default mode runs zero-download on CPU (~2 ms/image) using:
  1) 64-bit Perceptual dHash (instant near-exact duplicate detection)
  2) Multi-scale HSV/Lab spatial color + Sobel gradient orientation descriptor (L2-normalized)
Optional plug-in backends:
  - 'mobilenet': torchvision MobileNetV3-Small feature extractor (when cached/available)
  - 'clip' / 'dinov2': HuggingFace transformers vision encoders (opt-in)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


def compute_dhash64(img_bgr: np.ndarray) -> int:
    """Compute 64-bit difference hash (dHash) for ultra-fast near-duplicate detection."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = small[:, 1:] > small[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def hamming_distance64(a: int, b: int) -> int:
    return int((int(a) ^ int(b)).bit_count())


def _fast_visual_descriptor(img_bgr: np.ndarray) -> np.ndarray:
    """Zero-download 192-d L2-normalized spatial color + gradient orientation descriptor (~2 ms CPU)."""
    resized = cv2.resize(img_bgr, (128, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy) + 1e-6
    ang = (np.arctan2(gy, gx) + np.pi) / (2.0 * np.pi)  # [0, 1]

    feats: List[np.ndarray] = []
    # 2x2 spatial grid -> 4 regions x (24 color bins + 16 gradient bins + 8 luma bins) = 192 dims
    h_mid, w_mid = 48, 64
    regions = [
        (slice(0, h_mid), slice(0, w_mid)),
        (slice(0, h_mid), slice(w_mid, 128)),
        (slice(h_mid, 96), slice(0, w_mid)),
        (slice(h_mid, 96), slice(w_mid, 128)),
    ]
    for ys, xs in regions:
        h_hist = np.histogram(hsv[ys, xs, 0], bins=12, range=(0, 180))[0].astype(np.float32)
        s_hist = np.histogram(hsv[ys, xs, 1], bins=6, range=(0, 256))[0].astype(np.float32)
        v_hist = np.histogram(hsv[ys, xs, 2], bins=6, range=(0, 256))[0].astype(np.float32)
        # Orientation weighted by gradient magnitude (HOG-like)
        o_hist = np.histogram(ang[ys, xs], bins=16, range=(0.0, 1.0), weights=mag[ys, xs])[0].astype(np.float32)
        l_hist = np.histogram(gray[ys, xs], bins=8, range=(0.0, 1.0))[0].astype(np.float32)
        for vec in (h_hist, s_hist, v_hist, o_hist, l_hist):
            nrm = float(np.linalg.norm(vec))
            feats.append(vec / nrm if nrm > 1e-8 else vec)

    out = np.concatenate(feats, axis=0).astype(np.float32)
    norm = float(np.linalg.norm(out))
    return out / norm if norm > 1e-8 else out


_OPTIONAL_EMBEDDER_CACHE: Dict[str, Any] = {}


def extract_image_embedding(
    img_bgr: np.ndarray,
    *,
    backend: str = "fast_descriptor",
) -> Tuple[np.ndarray, str]:
    """Extract L2-normalized embedding using selected backend with graceful CPU fallback."""
    choice = str(backend or "fast_descriptor").strip().lower()
    if choice in ("mobilenet", "mobilenetv3"):
        try:
            import torch
            import torchvision.models as tvm

            if "mobilenet" not in _OPTIONAL_EMBEDDER_CACHE:
                weights = tvm.MobileNet_V3_Small_Weights.DEFAULT
                model = tvm.mobilenet_v3_small(weights=weights)
                model.classifier = torch.nn.Identity()
                model.eval()
                _OPTIONAL_EMBEDDER_CACHE["mobilenet"] = (model, weights.transforms())
            model, tfm = _OPTIONAL_EMBEDDER_CACHE["mobilenet"]
            from PIL import Image

            pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
            x = tfm(pil).unsqueeze(0)
            with torch.no_grad():
                emb = model(x).squeeze(0).cpu().numpy().astype(np.float32)
            nrm = float(np.linalg.norm(emb))
            return (emb / nrm if nrm > 1e-8 else emb), "mobilenet_v3_small"
        except Exception:
            return _fast_visual_descriptor(img_bgr), "fast_descriptor_fallback"

    if choice in ("clip", "dinov2"):
        try:
            import torch
            from PIL import Image
            from transformers import AutoImageProcessor, AutoModel

            model_id = "openai/clip-vit-base-patch32" if choice == "clip" else "facebook/dinov2-small"
            if choice not in _OPTIONAL_EMBEDDER_CACHE:
                proc = AutoImageProcessor.from_pretrained(model_id, local_files_only=True)
                mdl = AutoModel.from_pretrained(model_id, local_files_only=True)
                mdl.eval()
                _OPTIONAL_EMBEDDER_CACHE[choice] = (proc, mdl)
            proc, mdl = _OPTIONAL_EMBEDDER_CACHE[choice]
            pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
            inputs = proc(images=pil, return_tensors="pt")
            with torch.no_grad():
                if hasattr(mdl, "get_image_features"):
                    feat = mdl.get_image_features(**inputs)
                else:
                    feat = mdl(**inputs).last_hidden_state[:, 0, :]
            emb = feat.squeeze(0).cpu().numpy().astype(np.float32)
            nrm = float(np.linalg.norm(emb))
            return (emb / nrm if nrm > 1e-8 else emb), choice
        except Exception:
            return _fast_visual_descriptor(img_bgr), "fast_descriptor_fallback"

    return _fast_visual_descriptor(img_bgr), "fast_descriptor"


def _pca_2d(matrix: np.ndarray) -> np.ndarray:
    """Fast deterministic 2D projection via SVD/PCA for Concept Map plotting (Slide 4 & 12)."""
    n = matrix.shape[0]
    if n == 0:
        return np.zeros((0, 2), dtype=np.float32)
    if n == 1:
        return np.zeros((1, 2), dtype=np.float32)
    centered = matrix - matrix.mean(axis=0, keepdims=True)
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    comps = vt[:2] if vt.shape[0] >= 2 else np.vstack([vt, np.zeros((2 - vt.shape[0], vt.shape[1]), dtype=vt.dtype)])
    proj = centered @ comps.T
    # Normalize to [-1, 1] for clean UI scatter rendering
    max_abs = float(np.max(np.abs(proj)))
    if max_abs > 1e-8:
        proj = proj / max_abs
    return proj.astype(np.float32)


def deduplicate_and_score_novelty(
    items: Sequence[Dict[str, Any]],
    *,
    cosine_thresh: float = 0.95,
    dhash_hamming_thresh: int = 4,
    reference_embeddings: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Cluster near-duplicate frames, keep diverse medoids, and compute Novelty N(x) in [0, 1].

    Each item expects: {'image_id': str, 'embedding': np.ndarray, 'dhash': int (optional)}.
    """
    n = len(items)
    if n == 0:
        return {
            "n_total": 0,
            "n_unique": 0,
            "n_duplicates": 0,
            "duplicate_rate": 0.0,
            "clusters": [],
            "per_image": {},
        }

    embs = np.vstack([np.asarray(it["embedding"], dtype=np.float32) for it in items])
    norms = np.linalg.norm(embs, axis=1, keepdims=True)
    embs = embs / np.maximum(norms, 1e-8)
    sim_matrix = embs @ embs.T
    dhashes = [it.get("dhash") for it in items]

    # Connected-component / greedy medoid clustering for near-duplicates
    visited = [False] * n
    clusters: List[Dict[str, Any]] = []
    cluster_id_of = [-1] * n
    is_dup = [False] * n
    dup_of: List[Optional[str]] = [None] * n

    for i in range(n):
        if visited[i]:
            continue
        members = [i]
        visited[i] = True
        for j in range(i + 1, n):
            if visited[j]:
                continue
            cos_sim = float(sim_matrix[i, j])
            hash_close = (
                dhashes[i] is not None
                and dhashes[j] is not None
                and hamming_distance64(dhashes[i], dhashes[j]) <= dhash_hamming_thresh
            )
            if cos_sim >= cosine_thresh or hash_close:
                visited[j] = True
                members.append(j)

        # Pick medoid (member with highest average similarity to cluster)
        if len(members) == 1:
            rep = members[0]
        else:
            sub = sim_matrix[np.ix_(members, members)]
            rep = members[int(np.argmax(sub.mean(axis=1)))]

        cid = len(clusters)
        rep_id = str(items[rep]["image_id"])
        for m in members:
            cluster_id_of[m] = cid
            if m != rep:
                is_dup[m] = True
                dup_of[m] = rep_id
        clusters.append(
            {
                "cluster_id": cid,
                "representative_id": rep_id,
                "size": len(members),
                "member_ids": [str(items[m]["image_id"]) for m in members],
            }
        )

    # Novelty N(x):
    # - If reference_embeddings provided (already-labeled train set): min cosine distance to reference set.
    # - Otherwise: 1 - max similarity to OTHER unique clusters (measures how isolated/rare this scene is!).
    proj_2d = _pca_2d(embs)
    novelty_scores = np.zeros(n, dtype=np.float32)

    if reference_embeddings is not None and len(reference_embeddings) > 0:
        ref = np.asarray(reference_embeddings, dtype=np.float32)
        ref = ref / np.maximum(np.linalg.norm(ref, axis=1, keepdims=True), 1e-8)
        ref_sim = embs @ ref.T
        max_ref_sim = np.max(ref_sim, axis=1)
        novelty_scores = np.clip(1.0 - max_ref_sim, 0.0, 1.0)
    else:
        for i in range(n):
            if is_dup[i]:
                novelty_scores[i] = 0.0
                continue
            # Max similarity to any non-cluster neighbor
            other_sims = [float(sim_matrix[i, j]) for j in range(n) if cluster_id_of[j] != cluster_id_of[i]]
            if not other_sims:
                novelty_scores[i] = 0.5
            else:
                # Top-3 nearest neighbors mean distance gives robust density-based novelty
                top_k = sorted(other_sims, reverse=True)[:3]
                raw_dist = max(0.0, 1.0 - float(np.mean(top_k)))
                novelty_scores[i] = raw_dist
        # Rescale non-duplicate novelty cleanly to [0.1, 1.0] if there is spread
        uniq_vals = [float(novelty_scores[i]) for i in range(n) if not is_dup[i]]
        if len(uniq_vals) >= 2:
            lo, hi = min(uniq_vals), max(uniq_vals)
            if hi - lo > 1e-6:
                for i in range(n):
                    if not is_dup[i]:
                        novelty_scores[i] = 0.1 + 0.9 * ((novelty_scores[i] - lo) / (hi - lo))

    per_image: Dict[str, Dict[str, Any]] = {}
    for i, it in enumerate(items):
        iid = str(it["image_id"])
        per_image[iid] = {
            "cluster_id": cluster_id_of[i],
            "is_duplicate": bool(is_dup[i]),
            "duplicate_of": dup_of[i],
            "novelty_n": round(float(novelty_scores[i]), 4),
            "x_2d": round(float(proj_2d[i, 0]), 4),
            "y_2d": round(float(proj_2d[i, 1]), 4),
        }

    n_dups = sum(1 for x in is_dup if x)
    return {
        "n_total": n,
        "n_unique": n - n_dups,
        "n_duplicates": n_dups,
        "duplicate_rate": round(n_dups / float(n), 4),
        "clusters": sorted(clusters, key=lambda c: -c["size"]),
        "per_image": per_image,
    }


def infer_session_group(file_name: str, explicit_session: Optional[str] = None) -> str:
    """Infer recording session / clip group key for grouped split enforcement (Slide 17)."""
    if explicit_session and str(explicit_session).strip():
        return str(explicit_session).strip()
    stem = Path(str(file_name or "unknown")).stem
    # Strip trailing frame index patterns like _frame_0012, _00045, -0123
    cleaned = re.sub(r"(?:[_-](?:frame|f|img))?[_-]?\d{3,}$", "", stem, flags=re.IGNORECASE)
    if cleaned and len(cleaned) >= 3:
        return cleaned
    # BDD100K style: <video_prefix>-<suffix>
    if "-" in stem:
        return stem.split("-", 1)[0]
    return stem


def check_grouped_split_leakage(
    records: Sequence[Dict[str, Any]],
    *,
    cosine_thresh: float = 0.93,
    dhash_hamming_thresh: int = 4,
) -> Dict[str, Any]:
    """Verify Slide 17 Anti-Leakage rules: (1) no shared session/clip across splits, (2) no cross-split near-duplicates."""
    session_splits: Dict[str, Dict[str, List[str]]] = {}
    for r in records:
        sp = str(r.get("split") or "unassigned").strip().lower()
        sess = infer_session_group(str(r.get("file_name") or r.get("image_id") or ""), r.get("session_id"))
        session_splits.setdefault(sess, {}).setdefault(sp, []).append(str(r.get("image_id")))

    group_leaks: List[Dict[str, Any]] = []
    for sess, sp_map in session_splits.items():
        if len(sp_map) > 1:
            group_leaks.append(
                {
                    "session_id": sess,
                    "splits": sorted(sp_map.keys()),
                    "sample_counts": {k: len(v) for k, v in sp_map.items()},
                }
            )

    # Cross-split near-duplicate check when embeddings or dhashes are present
    with_emb = [r for r in records if r.get("embedding") is not None or r.get("dhash") is not None]
    cross_split_dups: List[Dict[str, Any]] = []
    if len(with_emb) >= 2:
        has_all_embs = all(r.get("embedding") is not None for r in with_emb)
        sim_mat = None
        if has_all_embs:
            mat = np.vstack([np.asarray(r["embedding"], dtype=np.float32) for r in with_emb])
            mat = mat / np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-8)
            sim_mat = mat @ mat.T

        for i in range(len(with_emb)):
            sp_i = str(with_emb[i].get("split") or "").strip().lower()
            for j in range(i + 1, len(with_emb)):
                sp_j = str(with_emb[j].get("split") or "").strip().lower()
                if sp_i == sp_j:
                    continue
                cos_val = float(sim_mat[i, j]) if sim_mat is not None else 0.0
                dh_i, dh_j = with_emb[i].get("dhash"), with_emb[j].get("dhash")
                h_dist = hamming_distance64(dh_i, dh_j) if (dh_i is not None and dh_j is not None) else 999
                if cos_val >= cosine_thresh or h_dist <= dhash_hamming_thresh:
                    cross_split_dups.append(
                        {
                            "image_a": str(with_emb[i].get("image_id")),
                            "split_a": sp_i,
                            "image_b": str(with_emb[j].get("image_id")),
                            "split_b": sp_j,
                            "cosine_similarity": round(cos_val, 4),
                            "dhash_hamming": h_dist if h_dist < 999 else None,
                        }
                    )

    passed = len(group_leaks) == 0 and len(cross_split_dups) == 0
    return {
        "schema_version": "m31.v2.split_leakage_check.v1",
        "passed": passed,
        "n_records_checked": len(records),
        "n_sessions": len(session_splits),
        "group_leakage_count": len(group_leaks),
        "cross_split_duplicate_count": len(cross_split_dups),
        "group_leaks": group_leaks[:50],
        "cross_split_duplicates": cross_split_dups[:50],
    }
