"""Statistics helpers for ACE: Spearman (scipy), group bootstrap, Wilson interval, weak-class rule."""
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np
from scipy import stats as sps

SEED = 31


def spearman(x: Sequence[float], y: Sequence[float]) -> Dict[str, Any]:
    x = np.asarray(x, dtype=np.float64); y = np.asarray(y, dtype=np.float64)
    n = int(len(x))
    if n < 3 or np.all(x == x[0]) or np.all(y == y[0]):
        return {"rho": None, "p": None, "n": n}
    res = sps.spearmanr(x, y)
    return {"rho": float(res.statistic), "p": float(res.pvalue), "n": n}


def group_bootstrap_spearman(x, y, groups, n_boot: int = 2000, seed: int = SEED) -> Dict[str, Any]:
    """95% CI of Spearman rho, resampling whole groups (S3 group_id) with replacement."""
    x = np.asarray(x, dtype=np.float64); y = np.asarray(y, dtype=np.float64)
    groups = np.asarray(groups)
    uniq = np.unique(groups)
    idx_by_g = {g: np.flatnonzero(groups == g) for g in uniq}
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([idx_by_g[g] for g in pick])
        xs, ys = x[idx], y[idx]
        if np.all(xs == xs[0]) or np.all(ys == ys[0]):
            continue
        vals.append(sps.spearmanr(xs, ys).statistic)
    if not vals:
        return {"ci95": None, "n_boot": 0, "n_groups": int(len(uniq))}
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return {"ci95": [float(lo), float(hi)], "n_boot": len(vals), "n_groups": int(len(uniq)), "seed": seed}


def one_per_group(groups: Sequence[str], seed: int = SEED) -> np.ndarray:
    groups = np.asarray(groups)
    rng = np.random.default_rng(seed)
    keep = [int(rng.choice(np.flatnonzero(groups == g))) for g in np.unique(groups)]
    return np.asarray(sorted(keep))


def group_bootstrap_mean(values, groups, n_boot: int = 1000, seed: int = SEED) -> Optional[List[float]]:
    v = np.asarray(values, dtype=np.float64); groups = np.asarray(groups)
    uniq = np.unique(groups)
    if not len(uniq):
        return None
    idx_by_g = {g: np.flatnonzero(groups == g) for g in uniq}
    rng = np.random.default_rng(seed)
    means = [v[np.concatenate([idx_by_g[g] for g in rng.choice(uniq, size=len(uniq), replace=True)])].mean()
             for _ in range(n_boot)]
    lo, hi = np.percentile(means, [2.5, 97.5])
    return [float(lo), float(hi)]


def wilson(k: int, n: int, z: float = 1.96) -> Optional[List[float]]:
    if n <= 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [max(0.0, centre - half), min(1.0, centre + half)]


def brier(p: Sequence[float], y: Sequence[int]) -> Optional[float]:
    p = np.asarray(p, dtype=np.float64); y = np.asarray(y, dtype=np.float64)
    return float(np.mean((p - y) ** 2)) if len(p) else None


def reliability(p: Sequence[float], y: Sequence[int], bins: int = 10) -> Dict[str, Any]:
    p = np.asarray(p, dtype=np.float64); y = np.asarray(y, dtype=np.float64)
    edges = np.linspace(0, 1, bins + 1)
    rows, ece = [], 0.0
    for b in range(bins):
        m = (p >= edges[b]) & ((p < edges[b + 1]) if b < bins - 1 else (p <= edges[b + 1]))
        if m.any():
            mp, my = float(p[m].mean()), float(y[m].mean())
            ece += m.mean() * abs(mp - my)
            rows.append({"bin": [float(edges[b]), float(edges[b + 1])], "n": int(m.sum()),
                         "mean_p": mp, "tp_rate": my})
    return {"bins": rows, "ece": float(ece) if len(p) else None}


def weak_status(counts: Mapping[str, Mapping[str, int]], rule: Mapping[str, Any], labelled: bool) -> Dict[str, Dict[str, Any]]:
    """counts: {class: {"k": events, "n": denominator}} for ONE weakness kind.

    insufficient_evidence if n < n_min. Among classes with enough samples, flagged when
      rate >= ratio * median  AND  rate - median >= min_abs_diff
      AND (labelled only) Wilson lower bound > pooled rate of this kind.
    """
    n_min = rule["n_min_labelled"] if labelled else rule["n_min_pool"]
    flag = "confirmed_weak" if labelled else "suspected_weak"
    enough = {c: v for c, v in counts.items() if v["n"] >= n_min}
    rates = {c: v["k"] / v["n"] for c, v in enough.items()}
    median = float(np.median(list(rates.values()))) if rates else None
    k_all = sum(v["k"] for v in enough.values()); n_all = sum(v["n"] for v in enough.values())
    pooled = k_all / n_all if n_all else None
    out = {}
    for c, v in sorted(counts.items()):
        row = {"k": int(v["k"]), "n": int(v["n"]), "rate": (v["k"] / v["n"]) if v["n"] else None,
               "median_rate": median, "pooled_rate": pooled}
        if v["n"] < n_min:
            row.update(status="insufficient_evidence", reason=f"n={v['n']} < n_min={n_min}")
        else:
            r = rates[c]
            conds = {"ratio": median is not None and r >= rule["ratio_to_median"] * median,
                     "abs_diff": median is not None and (r - median) >= rule["min_abs_diff"]}
            if labelled:
                ci = wilson(v["k"], v["n"])
                row["wilson95"] = ci
                conds["wilson_above_pooled"] = ci is not None and pooled is not None and ci[0] > pooled
            row["conditions"] = conds
            if all(conds.values()):
                row.update(status=flag, reason=(f"rate {r:.3f} >= {rule['ratio_to_median']}x median {median:.3f}"
                                                f" and +{r - median:.3f}"
                                                + (f"; Wilson lower {row['wilson95'][0]:.3f} > pooled {pooled:.3f}"
                                                   if labelled else "")))
            else:
                row.update(status="not_flagged", reason="not all conditions met: " +
                           ", ".join(k for k, ok in conds.items() if not ok))
        out[c] = row
    return out
