"""PAL selection + S2 builder (arXiv 2605.10349 §3.2.3, plan §2.4 / §2.9, contract §4).

Per class c (processed by r_c descending, so rarer classes claim shared images first):
  1. candidates = top 2*b_c unlabeled-pool images containing c, ranked by the max LIUS of
     their class-c boxes (LIUS_c(I));
  2. Score(I) = alpha*LIUS_c(I) + gamma*RCSP(I) + beta*(CWIE(I) + RCDI(I))   (min-max inside set);
  3. keep the top b_c images not already taken by another class.
Budget left unused (images shared / candidates exhausted) is back-filled from all remaining
candidates by Score, then by image difficulty; reason ``PAL_BUDGET_BACKFILL``.

S2 rules honoured here (validated by tools/validate_pal_contract.py):
* every S1 image gets exactly one S2 row; boxes keep S1 box_id order;
* difficulty = max box LIUS; quality_score / expected_fp via lius.quality_fields;
* pal_score / relevance / priority_level only for images in a candidate set, with
  selection_context_id + priority_policy_id; novelty only with reference_set_id;
* decision ["review","train"] only for selected, unlabeled pool images (priority high);
* effort_proxy / effort_level stay null until P5 locks a Calib policy;
* no GT, no B_full in S1/S2 (or extensions).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from m31_core.pal import budget as B
from m31_core.pal import guide as G
from m31_core.pal import lius as L

S2_SCHEMA = "m31.pal.assessment.v1"
PRIORITY_POLICY_ID = "pal_rank_v1:high=selected,medium=candidate"

REASON_SELECTED = "PAL_SELECTED"
REASON_CANDIDATE = "PAL_CANDIDATE_NOT_SELECTED"
REASON_BACKFILL = "PAL_BUDGET_BACKFILL"
REASON_NO_EMBEDDING = "PAL_RCSP_NO_EMBEDDING"
REASON_NOT_SCORABLE = "PAL_PRE_NMS_UNAVAILABLE"
REASON_NO_BOXES = "NO_DETECTIONS"
REASON_EFFORT_NOT_LOCKED = "EFFORT_POLICY_NOT_LOCKED"
REASON_LABELED = "ALREADY_LABELED_OR_NOT_POOL"


@dataclass
class PalConfig:
    budget: int = 250
    alpha: float = 0.9    # LIUS
    beta: float = 0.04    # CWIE and RCDI each
    gamma: float = 0.02   # RCSP
    candidate_factor: int = 2
    classes: Sequence[str] = L.BDD10_CLASSES

    def as_dict(self) -> Dict[str, Any]:
        return {"budget": self.budget, "alpha": self.alpha, "beta": self.beta, "gamma": self.gamma,
                "candidate_factor": self.candidate_factor, "classes": list(self.classes)}


@dataclass
class SelectionResult:
    selected: List[str]
    per_class: Dict[str, List[str]]
    image_info: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    budget_report: Dict[str, Any] = field(default_factory=dict)
    selection_context_id: str = ""
    backfilled: List[str] = field(default_factory=list)


def _sha12(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


def select(pool_records: Sequence[Mapping], labeled_records: Sequence[Mapping],
           box_scores: Mapping[str, Sequence[Mapping]], vectors: Optional[Mapping[str, np.ndarray]],
           cfg: PalConfig, context_seed: Mapping[str, Any]) -> SelectionResult:
    """Run class budget + GUIDE + ranking on the unlabeled pool. Deterministic."""
    pool = {r["image_id"]: r for r in pool_records if r["image_id"] in box_scores}
    bud = B.compute_budget(labeled_records, list(pool.values()), cfg.classes, cfg.budget)
    rarity, b_c = bud["rarity"], bud["b_c"]
    info: Dict[str, Dict[str, Any]] = {}
    taken: List[str] = []
    taken_set = set()
    per_class: Dict[str, List[str]] = {}
    leftovers: List[tuple] = []

    for cls in sorted(cfg.classes, key=lambda c: (-rarity.get(c, 0.0), c)):
        if b_c.get(cls, 0) <= 0:
            continue
        lius_c = {}
        for img, boxes in box_scores.items():
            if img not in pool:
                continue
            vals = [b["lius"] for b in boxes if b["class_name"] == cls and b["lius"] is not None]
            if vals:
                lius_c[img] = max(vals)
        ranked = sorted(lius_c, key=lambda i: (-lius_c[i], i))[: cfg.candidate_factor * b_c[cls]]
        cw = G.minmax_zero({i: G.cwie(pool[i], rarity) for i in ranked})
        rd = G.minmax_zero({i: G.rcdi(pool[i], rarity) for i in ranked})
        sp = G.rcsp(ranked, vectors)
        scores = {}
        for i in ranked:
            rcsp_i = sp[i] if sp[i] is not None else 0.0
            scores[i] = cfg.alpha * lius_c[i] + cfg.gamma * rcsp_i + cfg.beta * (cw[i] + rd[i])
            prev = info.get(i)
            if prev is None or scores[i] > prev["pal_score"]:
                info[i] = {"pal_score": float(scores[i]), "relevance": rd[i], "cwie": cw[i],
                           "rcsp": sp[i], "lius_class": float(lius_c[i]), "class": cls,
                           "rank": ranked.index(i) + 1}
            info[i].setdefault("candidate_classes", [])
            info[i]["candidate_classes"] = sorted(set(info[i]["candidate_classes"]) | {cls})
        chosen = []
        for i in sorted(ranked, key=lambda k: (-scores[k], k)):
            if len(chosen) >= b_c[cls]:
                leftovers.append((scores[i], i))
                continue
            if i in taken_set:
                continue
            chosen.append(i)
            taken_set.add(i)
            taken.append(i)
        per_class[cls] = chosen

    target = min(cfg.budget, len(pool))
    backfilled: List[str] = []
    for _, i in sorted(leftovers, key=lambda t: (-t[0], t[1])):
        if len(taken) >= target:
            break
        if i not in taken_set:
            taken.append(i); taken_set.add(i); backfilled.append(i)
    if len(taken) < target:  # images outside every candidate set, by difficulty
        rest = []
        for i in pool:
            if i in taken_set:
                continue
            vals = [b["lius"] for b in box_scores.get(i, []) if b["lius"] is not None]
            rest.append((max(vals) if vals else -1.0, i))
        for lius_max, i in sorted(rest, key=lambda t: (-t[0], t[1]))[: target - len(taken)]:
            taken.append(i); taken_set.add(i); backfilled.append(i)
            info.setdefault(i, {"pal_score": float(cfg.alpha * max(lius_max, 0.0)), "relevance": None,
                                "cwie": None, "rcsp": None, "lius_class": None, "class": None,
                                "rank": None, "candidate_classes": []})

    ctx = {"seed": dict(context_seed), "config": cfg.as_dict(), "b_c": b_c,
           "candidates": {i: info[i]["candidate_classes"] for i in sorted(info)}}
    return SelectionResult(selected=taken, per_class=per_class, image_info=info,
                           budget_report={k: bud[k] for k in ("rarity", "n_labeled", "n_unlabeled", "caps", "b_c")},
                           selection_context_id=f"pal_ctx_v1:{_sha12(ctx)}", backfilled=backfilled)


def build_s2_rows(all_records: Sequence[Mapping], split_rows: Sequence[Mapping],
                  box_scores: Mapping[str, Sequence[Mapping]], model: L.CLCModel,
                  sel: SelectionResult, vectors: Optional[Mapping[str, np.ndarray]],
                  labeled_ids: Sequence[str], manifest: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """One S2 row per S1 record, in S1 order."""
    split = {r["image_id"]: r for r in split_rows}
    labeled_ids = sorted(labeled_ids)
    ref_ids = [i for i in labeled_ids if vectors is not None and i in vectors]
    reference = np.stack([vectors[i] for i in ref_ids]) if ref_ids else None
    reference_set_id = f"labeled_r{manifest['round_id']}:{_sha12(ref_ids)}" if ref_ids else None
    selected = set(sel.selected)
    backfilled = set(sel.backfilled)
    rows = []
    for rec in all_records:
        img = rec["image_id"]
        scored = box_scores.get(img)
        if scored is None and not rec.get("boxes"):
            scored = []  # nothing to score: completed with zero boxes
        reasons: List[str] = []
        if rec.get("is_fixture"):
            reasons.append("SYNTHETIC_FIXTURE")
        if scored is None:  # cannot score this image with the run's feature mode
            boxes = [{"box_id": b["box_id"], "p_tp": None, "lius": None} for b in rec.get("boxes", [])]
            status = "unavailable" if boxes else "ok"
            reasons.append(REASON_NOT_SCORABLE)
        else:
            boxes = [{"box_id": b["box_id"], "p_tp": b["p_tp"], "lius": b["lius"]} for b in scored]
            status = "ok"
            for b in scored:
                reasons.extend(b["reasons"])
        if not rec.get("boxes"):
            reasons.append(REASON_NO_BOXES)
        complete = scored is not None
        q = L.quality_fields(boxes) if complete else {"quality_score": None, "expected_fp": None}
        difficulty = max((b["lius"] for b in boxes), default=None) if complete else None

        own_ref = reference
        if reference is not None and img in ref_ids:  # do not compare a labeled image with itself
            keep = [k for k, rid in enumerate(ref_ids) if rid != img]
            own_ref = reference[keep] if keep else None
        nov = G.novelty(vectors.get(img) if vectors is not None else None, own_ref)
        if status == "unavailable":
            nov = None  # contract: unavailable -> every score null
        if vectors is not None and img not in vectors:
            reasons.append(REASON_NO_EMBEDDING)

        info = sel.image_info.get(img)
        pal_score = relevance = priority = None
        decision = ["review"]
        unlabeled_pool = split.get(img, {}).get("split") == "pool" and split.get(img, {}).get("labeled_round") is None
        if info is not None and unlabeled_pool:
            pal_score, relevance = info["pal_score"], info["relevance"]
            if img in selected:
                priority = "high"
                decision = ["review", "train"]
                reasons.append(REASON_SELECTED)
                if img in backfilled:
                    reasons.append(REASON_BACKFILL)
            else:
                priority = "medium"
                reasons.append(REASON_CANDIDATE)
            if info["rcsp"] is None:
                reasons.append(REASON_NO_EMBEDDING)
        elif not unlabeled_pool:
            reasons.append(REASON_LABELED)
        if "train" in decision and priority != "high":
            decision = ["review"]  # contract: train only with priority high
        reasons.append(REASON_EFFORT_NOT_LOCKED)
        any_scored = any(b["p_tp"] is not None for b in boxes)
        rows.append({
            "schema_version": S2_SCHEMA,
            "image_id": img,
            "is_fixture": bool(rec.get("is_fixture")),
            "run_id": rec["run_id"],
            "round_id": rec["round_id"],
            "detector_id": rec["detector_id"],
            "estimator_id": model.estimator_id,
            "score_definition_id": L.SCORE_DEFINITION_ID,
            "assessment_status": status,
            "calibration_status": "uncalibrated" if (any_scored or complete) else "unavailable",
            "calibration_id": None,
            "selection_context_id": sel.selection_context_id if pal_score is not None else None,
            "reference_set_id": reference_set_id if nov is not None else None,
            "priority_policy_id": PRIORITY_POLICY_ID if priority is not None else None,
            "effort_policy_id": None,
            "effort_validation_id": None,
            "difficulty": difficulty,
            "novelty": nov,
            "relevance": relevance,
            "pal_score": pal_score,
            "priority_level": priority,
            "quality_score": q["quality_score"],
            "expected_fp": q["expected_fp"],
            "effort_proxy": None,
            "effort_level": None,
            "decision": decision,
            "reasons": sorted(set(reasons)),
            "boxes": boxes,
            "extensions": {"pal": {k: info[k] for k in ("lius_class", "cwie", "rcsp", "class", "rank",
                                                         "candidate_classes")} if info else {}},
        })
    return rows
