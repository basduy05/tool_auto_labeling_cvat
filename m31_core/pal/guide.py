"""GUIDE image-level signals (arXiv 2605.10349 §3.2.2), computed inside one class candidate set.

CWIE(I) = sum_i r_{c_i} * H(conf_i)        class-weighted image entropy (H = binary entropy, nats;
                                            YOLO gives one sigmoid prob per box -> plan §2.9)
RCDI(I) = sum_{k in unique classes(I)} r_k  rarity-weighted class diversity
RCSP(I) = 1 for rank 1; 1 - max_{m < i} cos(e_i, e_m) for rank i (ranked by LIUS, descending)
Normalisation over the 2*b_c candidates: x / max(x) with X_min = 0 (all zeros -> 0).
"""

from __future__ import annotations

from typing import Dict, Mapping, Optional, Sequence

import numpy as np

from m31_core.pal.lius import binary_entropy


def cwie(record: Mapping, rarity: Mapping[str, float]) -> float:
    boxes = record.get("boxes", [])
    if not boxes:
        return 0.0
    h = binary_entropy([b["conf"] for b in boxes])
    w = np.array([rarity.get(b["class_name"], 0.0) for b in boxes])
    return float(np.sum(w * h))


def rcdi(record: Mapping, rarity: Mapping[str, float]) -> float:
    return float(sum(rarity.get(c, 0.0) for c in {b["class_name"] for b in record.get("boxes", [])}))


def minmax_zero(values: Mapping[str, float]) -> Dict[str, float]:
    top = max(values.values(), default=0.0)
    if top <= 0:
        return {k: 0.0 for k in values}
    return {k: float(v / top) for k, v in values.items()}


def rcsp(ranked_ids: Sequence[str], vectors: Optional[Mapping[str, np.ndarray]]) -> Dict[str, Optional[float]]:
    """Rank-conditioned similarity penalty. Missing embedding -> None for that image.

    Vectors are L2-normalised (S4 contract), so cosine = dot product. Clipped to [0, 1].
    """
    out: Dict[str, Optional[float]] = {}
    seen: list = []
    for img in ranked_ids:
        vec = None if vectors is None else vectors.get(img)
        if vec is None:
            out[img] = None
            continue
        if not seen:
            out[img] = 1.0
        else:
            sim = float(np.max(np.stack(seen) @ vec))
            out[img] = float(np.clip(1.0 - sim, 0.0, 1.0))
        seen.append(vec)
    return out


def novelty(image_vec: Optional[np.ndarray], reference: Optional[np.ndarray]) -> Optional[float]:
    """S2 novelty = 1 - max cosine to the labeled reference set, in [0, 2]."""
    if image_vec is None or reference is None or reference.shape[0] == 0:
        return None
    return float(np.clip(1.0 - np.max(reference @ image_vec), 0.0, 2.0))
