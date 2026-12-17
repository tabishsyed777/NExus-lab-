"""Statistical utilities: descriptives, effect sizes, correction and outliers."""

from __future__ import annotations

import math

import pytest

from research.statistics import (
    bootstrap_ci,
    cliffs_delta,
    cohens_d,
    compare_groups,
    describe,
    holm_correction,
    mann_whitney,
    outliers_iqr,
    welch_ttest,
)


def test_describe_known_values():
    stats = describe([1, 2, 3, 4])
    assert stats["n"] == 4
    assert stats["mean"] == 2.5
    assert stats["median"] == 2.5
    assert stats["min"] == 1
    assert stats["max"] == 4
    assert stats["std"] == pytest.approx(1.290994, abs=1e-6)


def test_describe_filters_nan_and_handles_empty():
    assert describe([]) == {"n": 0}
    stats = describe([1.0, float("nan"), 3.0])
    assert stats["n"] == 2
    assert stats["mean"] == 2.0
    single = describe([5.0])
    assert single["std"] == 0.0


def test_bootstrap_ci_deterministic_and_brackets_mean():
    values = [0.2, 0.4, 0.5, 0.8, 0.9, 0.1]
    lo, hi = bootstrap_ci(values, seed=7)
    assert (lo, hi) == bootstrap_ci(values, seed=7)
    assert lo <= sum(values) / len(values) <= hi
    assert 0 <= lo <= hi <= 1


def test_bootstrap_ci_edge_cases():
    assert bootstrap_ci([]) == (math.nan, math.nan)
    assert bootstrap_ci([0.42]) == (0.42, 0.42)


def test_cohens_d():
    assert cohens_d([1.0], [2.0]) != cohens_d([1.0], [2.0])  # nan != nan
    assert math.isnan(cohens_d([1.0], [2.0]))
    assert cohens_d([1, 1, 1], [1, 1, 1]) == 0.0
    separated = cohens_d([10, 11, 12], [1, 2, 3])
    assert separated > 0
    assert cohens_d([1, 2, 3], [10, 11, 12]) == -separated


def test_cliffs_delta_ranges():
    assert cliffs_delta([3, 4, 5], [1, 2]) == 1.0
    assert cliffs_delta([1, 2], [3, 4, 5]) == -1.0
    assert cliffs_delta([1, 2], [1, 2]) == 0.0
    assert math.isnan(cliffs_delta([], [1]))


def test_welch_ttest():
    result = welch_ttest([1, 2, 3], [4, 5, 6])
    assert result["test"] == "welch_t"
    assert result["p_value"] is not None
    assert result["statistic"] < 0
    assert welch_ttest([1], [2, 3])["p_value"] is None


def test_mann_whitney():
    result = mann_whitney([1, 2, 3, 4], [5, 6, 7, 8])
    assert result["test"] == "mann_whitney_u"
    assert result["p_value"] is not None
    assert mann_whitney([1], [2])["p_value"] is None


def test_holm_correction_step_down():
    adjusted = holm_correction({"a": 0.01, "b": 0.04, "c": 0.03, "d": None})
    assert adjusted["a"] == 0.03
    assert adjusted["c"] == 0.06
    assert adjusted["b"] == 0.06  # monotone running max
    assert adjusted["d"] is None
    assert holm_correction({}) == {}
    assert holm_correction({"x": None}) == {"x": None}


def test_holm_never_exceeds_one():
    adjusted = holm_correction({"a": 0.9, "b": 0.95})
    assert all(v == 1.0 for v in adjusted.values())


def test_outliers_iqr():
    assert outliers_iqr([1, 2]) == []
    values = [1, 2, 3, 4, 5, 6, 7, 8, 100]
    assert outliers_iqr(values) == [8]


def test_compare_groups_report():
    report = compare_groups([1, 2, 3, 4], [2, 3, 4, 5])
    assert set(report) == {
        "treatment", "control", "welch_t", "mann_whitney",
        "cohens_d", "cliffs_delta", "ci95_treatment", "ci95_control",
    }
    assert report["treatment"]["n"] == 4
    assert len(report["ci95_treatment"]) == 2
