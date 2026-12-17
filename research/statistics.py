"""Statistical analysis utilities.

Small samples are treated honestly: tests are reported with their assumptions,
per-cell results are descriptive, and multiple comparisons are Holm-corrected.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy import stats as sps


def describe(values: Sequence[float]) -> dict[str, Any]:
    arr = np.asarray([v for v in values if v is not None and not math.isnan(v)], dtype=float)
    if arr.size == 0:
        return {"n": 0}
    q25, q50, q75 = np.percentile(arr, [25, 50, 75])
    return {
        "n": int(arr.size),
        "mean": round(float(arr.mean()), 6),
        "std": round(float(arr.std(ddof=1)) if arr.size > 1 else 0.0, 6),
        "median": round(float(q50), 6),
        "min": round(float(arr.min()), 6),
        "max": round(float(arr.max()), 6),
        "q25": round(float(q25), 6),
        "q75": round(float(q75), 6),
    }


def bootstrap_ci(
    values: Sequence[float], n_boot: int = 2000, alpha: float = 0.05, seed: int = 0
) -> tuple[float, float]:
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return (math.nan, math.nan)
    if arr.size == 1:
        return (float(arr[0]), float(arr[0]))
    rng = np.random.default_rng(seed)
    means = rng.choice(arr, size=(n_boot, arr.size), replace=True).mean(axis=1)
    lo, hi = np.percentile(means, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return (round(float(lo), 6), round(float(hi), 6))


def cohens_d(a: Sequence[float], b: Sequence[float]) -> float:
    a_arr, b_arr = np.asarray(a, float), np.asarray(b, float)
    if a_arr.size < 2 or b_arr.size < 2:
        return math.nan
    pooled = math.sqrt(
        ((a_arr.size - 1) * a_arr.var(ddof=1) + (b_arr.size - 1) * b_arr.var(ddof=1))
        / (a_arr.size + b_arr.size - 2)
    )
    if pooled == 0:
        return 0.0
    return round(float((a_arr.mean() - b_arr.mean()) / pooled), 4)


def cliffs_delta(a: Sequence[float], b: Sequence[float]) -> float:
    """Probability-of-superiority effect size in [-1, 1]."""
    a_arr, b_arr = np.asarray(a, float), np.asarray(b, float)
    if a_arr.size == 0 or b_arr.size == 0:
        return math.nan
    gt = sum(1 for x in a_arr for y in b_arr if x > y)
    lt = sum(1 for x in a_arr for y in b_arr if x < y)
    return round((gt - lt) / (a_arr.size * b_arr.size), 4)


def welch_ttest(a: Sequence[float], b: Sequence[float]) -> dict[str, Any]:
    a_arr, b_arr = np.asarray(a, float), np.asarray(b, float)
    if a_arr.size < 2 or b_arr.size < 2:
        return {"test": "welch_t", "p_value": None, "note": "insufficient n"}
    res = sps.ttest_ind(a_arr, b_arr, equal_var=False)
    return {
        "test": "welch_t",
        "statistic": round(float(res.statistic), 4),
        "p_value": round(float(res.pvalue), 6),
    }


def mann_whitney(a: Sequence[float], b: Sequence[float]) -> dict[str, Any]:
    a_arr, b_arr = np.asarray(a, float), np.asarray(b, float)
    if a_arr.size < 3 or b_arr.size < 3:
        return {"test": "mann_whitney_u", "p_value": None, "note": "insufficient n"}
    res = sps.mannwhitneyu(a_arr, b_arr, alternative="two-sided")
    return {
        "test": "mann_whitney_u",
        "statistic": round(float(res.statistic), 4),
        "p_value": round(float(res.pvalue), 6),
    }


def holm_correction(p_values: dict[str, float | None]) -> dict[str, float | None]:
    """Holm-Bonferroni step-down adjustment. None values are passed through."""
    items = [(k, v) for k, v in p_values.items() if v is not None]
    if not items:
        return dict(p_values)
    items.sort(key=lambda kv: kv[1])
    m = len(items)
    adjusted: dict[str, float | None] = dict(p_values)
    running_max = 0.0
    for rank, (key, p) in enumerate(items):
        adj = min(1.0, (m - rank) * p)
        running_max = max(running_max, adj)
        adjusted[key] = round(running_max, 6)
    return adjusted


def outliers_iqr(values: Sequence[float]) -> list[int]:
    arr = np.asarray(values, float)
    if arr.size < 4:
        return []
    q1, q3 = np.percentile(arr, [25, 75])
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [int(i) for i, v in enumerate(arr) if v < lo or v > hi]


def compare_groups(treatment: Sequence[float], control: Sequence[float]) -> dict[str, Any]:
    """Full comparison report; both parametric and non-parametric tests."""
    return {
        "treatment": describe(treatment),
        "control": describe(control),
        "welch_t": welch_ttest(treatment, control),
        "mann_whitney": mann_whitney(treatment, control),
        "cohens_d": cohens_d(treatment, control),
        "cliffs_delta": cliffs_delta(treatment, control),
        "ci95_treatment": bootstrap_ci(treatment),
        "ci95_control": bootstrap_ci(control),
    }
