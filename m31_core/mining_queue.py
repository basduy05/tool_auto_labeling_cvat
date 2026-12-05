"""Value-per-Cost Active Data Mining Queue (Slide 13, 19, 20).

Ranks candidate images/clips under a finite annotation budget using:
    P(x) = [a * U(x) + b * N(x) + c * R(x)] / C(x)
with mandatory production guardrails from the Data Mining deck:
  - Near-duplicate suppression (never waste budget on duplicate frames)
  - Temporal spacing (minimum frame gap within the same video/session)
  - Slice quota cap (prevent one slice from monopolizing the batch)
  - Exploration budget (reserve 15-20% budget for diverse exploration)
  - Full provenance manifest (sample, session, model, reason_code, label_version, split)
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Sequence, Tuple


def estimate_annotation_cost_units(
    *,
    n_boxes: int = 0,
    expected_edit_burden: Optional[float] = None,
    is_crowded: bool = False,
    is_night_or_blur: bool = False,
) -> float:
    """Estimate relative annotation cost C(x) (in effort-minutes proxy, >= 0.25).

    Reuses M31 R2 expected_edit_burden when available; falls back cleanly to a domain-agnostic
    box-density & visual-difficulty cost proxy so non-BDD10 datasets work seamlessly.
    """
    if expected_edit_burden is not None and float(expected_edit_burden) >= 0.0:
        base = 0.5 + 0.18 * float(expected_edit_burden)
    else:
        base = 0.5 + 0.14 * max(0, int(n_boxes))
        if n_boxes == 0:
            base = 0.9  # Inspecting empty frame still costs human verification time
    mult = 1.0 + (0.20 if is_crowded else 0.0) + (0.15 if is_night_or_blur else 0.0)
    return round(max(0.25, base * mult), 3)


def build_mining_queue(
    candidates: Sequence[Dict[str, Any]],
    *,
    budget_cost: Optional[float] = None,
    budget_count: Optional[int] = None,
    weights: Tuple[float, float, float] = (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),
    exploration_pct: float = 0.15,
    temporal_spacing: int = 2,
    max_slice_share: float = 0.50,
    seed: int = 42,
    model_version: str = "m31_v2_committee",
    label_version: str = "L0_unverified",
    target_split: str = "train",
) -> Dict[str, Any]:
    """Select an optimal annotation/QA batch under finite cost budget with guardrails.

    Each candidate expects:
      {
        'image_id': str,
        'file_name': str,
        'session_id': str,
        'frame': int (optional),
        'uncertainty_u': float [0..1],
        'novelty_n': float [0..1],
        'relevance_r': float [0..1],
        'cost_c': float (>0),
        'is_duplicate': bool,
        'primary_slice': str,
        'weak_tags': list[str],
      }
    """
    a, b, c = [float(x) for x in weights]
    w_sum = a + b + c
    if w_sum <= 0:
        a, b, c = 1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0
    else:
        a, b, c = a / w_sum, b / w_sum, c / w_sum

    scored: List[Dict[str, Any]] = []
    skipped_duplicates: List[str] = []
    for cand in candidates:
        iid = str(cand["image_id"])
        if cand.get("is_duplicate"):
            skipped_duplicates.append(iid)
            continue
        u = max(0.0, min(1.0, float(cand.get("uncertainty_u", 0.0))))
        nv = max(0.0, min(1.0, float(cand.get("novelty_n", 0.5))))
        rl = max(0.0, min(1.0, float(cand.get("relevance_r", 0.2))))
        cost = max(0.25, float(cand.get("cost_c", 1.0)))
        value = a * u + b * nv + c * rl
        p_score = value / cost
        scored.append(
            {
                **cand,
                "image_id": iid,
                "uncertainty_u": round(u, 4),
                "novelty_n": round(nv, 4),
                "relevance_r": round(rl, 4),
                "cost_c": round(cost, 3),
                "value_score": round(value, 4),
                "priority_p": round(p_score, 4),
            }
        )

    scored.sort(key=lambda x: (-x["priority_p"], -x["value_score"], x["image_id"]))

    total_pool_cost = sum(x["cost_c"] for x in scored)
    if budget_cost is None and budget_count is None:
        budget_cost = max(1.0, round(0.30 * total_pool_cost, 3))

    eff_budget_cost = float(budget_cost) if budget_cost is not None else float("inf")
    eff_budget_count = int(budget_count) if budget_count is not None else len(scored)

    exp_frac = max(0.0, min(0.50, float(exploration_pct)))
    exploit_cost_cap = eff_budget_cost * (1.0 - exp_frac) if budget_cost is not None else float("inf")
    exploit_count_cap = max(1, int(round(eff_budget_count * (1.0 - exp_frac)))) if budget_count is not None else len(scored)

    selected: List[Dict[str, Any]] = []
    selected_ids = set()
    used_cost = 0.0
    slice_counts: Dict[str, int] = {}
    session_frames: Dict[str, List[int]] = {}
    skipped_spacing = 0
    skipped_quota = 0

    def _violates_spacing(item: Dict[str, Any]) -> bool:
        if temporal_spacing <= 0 or item.get("frame") is None:
            return False
        sess = str(item.get("session_id") or "")
        fnum = int(item["frame"])
        return any(abs(fnum - prev) < temporal_spacing for prev in session_frames.get(sess, []))

    def _violates_quota(item: Dict[str, Any]) -> bool:
        if max_slice_share >= 1.0 or len(selected) < 3:
            return False
        ps = str(item.get("primary_slice") or "default")
        cur = slice_counts.get(ps, 0)
        return (cur + 1) / float(len(selected) + 1) > max_slice_share

    def _add_item(item: Dict[str, Any], selection_kind: str) -> None:
        nonlocal used_cost
        ps = str(item.get("primary_slice") or "default")
        weak = item.get("weak_tags") or []
        reason = (
            f"explore:{ps}"
            if selection_kind == "exploration"
            else (f"weak:{weak[0]}" if weak else f"high_U_N:{ps}")
        )
        row = {
            "rank": len(selected) + 1,
            "sample": item["image_id"],
            "file_name": item.get("file_name") or item["image_id"],
            "session": str(item.get("session_id") or "default"),
            "frame": item.get("frame"),
            "model": model_version,
            "reason": reason,
            "selection_kind": selection_kind,
            "label_version": label_version,
            "split": target_split,
            "U": item["uncertainty_u"],
            "N": item["novelty_n"],
            "R": item["relevance_r"],
            "C": item["cost_c"],
            "P": item["priority_p"],
            "primary_slice": ps,
        }
        selected.append(row)
        selected_ids.add(item["image_id"])
        used_cost += item["cost_c"]
        slice_counts[ps] = slice_counts.get(ps, 0) + 1
        if item.get("frame") is not None:
            session_frames.setdefault(row["session"], []).append(int(item["frame"]))

    # Phase 1: Exploitation (top P(x) subject to spacing & slice quota)
    for item in scored:
        if len(selected) >= exploit_count_cap or (used_cost + item["cost_c"]) > exploit_cost_cap + 1e-9:
            continue
        if _violates_spacing(item):
            skipped_spacing += 1
            continue
        if _violates_quota(item):
            skipped_quota += 1
            continue
        _add_item(item, "exploitation")

    # Phase 2: Exploration reserve (diverse deterministic sample from remaining pool — Slide 19)
    remaining = [it for it in scored if it["image_id"] not in selected_ids]
    rng = random.Random(seed)
    rng.shuffle(remaining)
    # Prefer higher novelty inside exploration pool so exploration adds coverage
    remaining.sort(key=lambda x: (-x["novelty_n"], rng.random()))
    exp_added = 0
    for item in remaining:
        if len(selected) >= eff_budget_count or (used_cost + item["cost_c"]) > eff_budget_cost + 1e-9:
            continue
        if _violates_spacing(item):
            continue
        _add_item(item, "exploration")
        exp_added += 1
    # If strict spacing blocked all exploration candidates while budget remains, relax spacing for exploration only
    if exp_added == 0 and exp_frac > 0.0:
        for item in remaining:
            if item["image_id"] in selected_ids:
                continue
            if len(selected) >= eff_budget_count or (used_cost + item["cost_c"]) > eff_budget_cost + 1e-9:
                continue
            _add_item(item, "exploration")
            exp_added += 1
            break

    # Fallback fill if strict quota/spacing left budget heavily under-utilized
    if not selected and scored:
        _add_item(scored[0], "exploitation")

    return {
        "schema_version": "m31.v2.mining_queue.v1",
        "weights": {"a_uncertainty": round(a, 3), "b_novelty": round(b, 3), "c_relevance": round(c, 3)},
        "budget": {
            "budget_cost_limit": None if budget_cost is None else round(float(budget_cost), 3),
            "budget_count_limit": budget_count,
            "used_cost": round(used_cost, 3),
            "exploration_pct_target": round(exp_frac * 100.0, 1),
        },
        "summary": {
            "pool_total": len(candidates),
            "duplicates_suppressed": len(skipped_duplicates),
            "eligible_unique": len(scored),
            "selected_total": len(selected),
            "selected_exploitation": sum(1 for r in selected if r["selection_kind"] == "exploitation"),
            "selected_exploration": sum(1 for r in selected if r["selection_kind"] == "exploration"),
            "skipped_temporal_spacing": skipped_spacing,
            "skipped_slice_quota": skipped_quota,
            "slice_distribution": slice_counts,
        },
        "selected_batch": selected,
        "ranked_pool_preview": [
            {
                "sample": it["image_id"],
                "file_name": it.get("file_name") or it["image_id"],
                "U": it["uncertainty_u"],
                "N": it["novelty_n"],
                "R": it["relevance_r"],
                "C": it["cost_c"],
                "P": it["priority_p"],
                "primary_slice": it.get("primary_slice"),
                "selected": it["image_id"] in selected_ids,
            }
            for it in scored[:100]
        ],
    }
