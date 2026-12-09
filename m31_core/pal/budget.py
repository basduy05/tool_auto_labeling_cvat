"""PAL class budget (arXiv 2605.10349 §3.2.1).

r_c = 1 - 0.5 * (n_c,l / N_l + n_c,u / N_u)      rarity of class c, in [0, 1]
b_c = min(cap_c, b * r_c / sum_k r_k)            images reserved for class c

n are *detection* counts from S1 (labeled images and unlabeled pool), as in the plan §2.2.
Implementation choices (plan §2.9):
* cap_c = number of unlabeled pool images that contain class c (a class cannot get more
  images than it can supply; this is <= n_c,u, so it is never looser than the paper cap).
* b_c are integers: largest-remainder rounding, then the budget cut by caps is redistributed
  to classes that still have room, proportionally to r_c, until sum(b_c) == min(b, sum cap_c).
"""

from __future__ import annotations

from typing import Dict, Iterable, Mapping, Sequence


def count_detections(records: Iterable[Mapping], classes: Sequence[str]) -> Dict[str, int]:
    counts = {c: 0 for c in classes}
    for rec in records:
        for box in rec.get("boxes", []):
            if box["class_name"] in counts:
                counts[box["class_name"]] += 1
    return counts


def count_images_with_class(records: Iterable[Mapping], classes: Sequence[str]) -> Dict[str, int]:
    counts = {c: 0 for c in classes}
    for rec in records:
        for cls in {b["class_name"] for b in rec.get("boxes", [])}:
            if cls in counts:
                counts[cls] += 1
    return counts


def class_rarity(n_labeled: Mapping[str, int], n_unlabeled: Mapping[str, int]) -> Dict[str, float]:
    """r_c. An empty side (N = 0) contributes share 0 for every class."""
    total_l = float(sum(n_labeled.values()))
    total_u = float(sum(n_unlabeled.values()))
    rarity = {}
    for cls in n_unlabeled:
        share_l = n_labeled.get(cls, 0) / total_l if total_l > 0 else 0.0
        share_u = n_unlabeled[cls] / total_u if total_u > 0 else 0.0
        rarity[cls] = 1.0 - 0.5 * (share_l + share_u)
    return rarity


def _largest_remainder(weights: Mapping[str, float], total: int) -> Dict[str, int]:
    wsum = sum(weights.values())
    if total <= 0 or wsum <= 0:
        return {c: 0 for c in weights}
    raw = {c: total * w / wsum for c, w in weights.items()}
    out = {c: int(v) for c, v in raw.items()}
    rest = total - sum(out.values())
    # tie-break deterministic: larger remainder, then larger weight, then class name
    order = sorted(raw, key=lambda c: (-(raw[c] - out[c]), -weights[c], c))
    for c in order[:rest]:
        out[c] += 1
    return out


def allocate_budget(rarity: Mapping[str, float], budget: int, caps: Mapping[str, int]) -> Dict[str, int]:
    """Integer b_c with sum == min(budget, sum caps); classes with cap 0 get 0."""
    alloc = {c: 0 for c in rarity}
    remaining = min(int(budget), sum(max(0, caps.get(c, 0)) for c in rarity))
    open_classes = {c for c in rarity if caps.get(c, 0) > 0 and rarity[c] > 0}
    while remaining > 0 and open_classes:
        share = _largest_remainder({c: rarity[c] for c in open_classes}, remaining)
        progressed = 0
        for c in sorted(open_classes):
            room = caps[c] - alloc[c]
            add = min(room, share[c])
            alloc[c] += add
            progressed += add
            if alloc[c] >= caps[c]:
                open_classes.discard(c)
        remaining -= progressed
        if progressed == 0:  # every share rounded to 0 -> give 1 to the rarest open class
            c = max(open_classes, key=lambda k: (rarity[k], k))
            alloc[c] += 1
            remaining -= 1
            if alloc[c] >= caps[c]:
                open_classes.discard(c)
    return alloc


def compute_budget(labeled_records, pool_records, classes: Sequence[str], budget: int) -> Dict[str, Dict]:
    """Convenience: returns {"rarity", "n_labeled", "n_unlabeled", "caps", "b_c"} for the report."""
    n_l = count_detections(labeled_records, classes)
    n_u = count_detections(pool_records, classes)
    caps = count_images_with_class(pool_records, classes)
    rarity = class_rarity(n_l, n_u)
    return {"rarity": rarity, "n_labeled": n_l, "n_unlabeled": n_u, "caps": caps,
            "b_c": allocate_budget(rarity, budget, caps)}
