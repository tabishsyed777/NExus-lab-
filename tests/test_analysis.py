"""Statistical analysis of experiment batch results."""

from __future__ import annotations

import pytest

from experiments.analysis import PRIMARY_METRIC, analyze_results


def _run(
    algorithm: str,
    success: float,
    *,
    variant: str = "v1",
    seed: int = 0,
    noise: float = 0.0,
    grid: int = 6,
    status: str = "completed",
    curve: bool = True,
) -> dict:
    metrics = {}
    if status == "completed":
        metrics = {
            "eval_success_rate": success,
            "eval_mean_reward": success,
            "sample_efficiency_episode": None if success == 0 else 10,
            "rolling_success_curve": (
                [{"episode": 20, "success_rate": success}, {"episode": 21, "success_rate": success}]
                if curve
                else []
            ),
        }
    return {
        "algorithm": algorithm,
        "variant": variant,
        "seed": seed,
        "status": status,
        "factors": {},
        "env_config": {"grid_size": grid, "observation_noise": noise},
        "metrics": metrics,
    }


def _results() -> dict:
    runs = []
    for i, value in enumerate([0.0, 0.05, 0.1, 0.0, 0.05]):
        runs.append(_run("random", value, seed=i, noise=0.0))
    for i, value in enumerate([0.8, 0.9, 0.6, 0.5, 0.55]):
        runs.append(_run("ppo", value, seed=i, noise=0.0 if i < 2 else 0.2, grid=6 if i < 3 else 10))
    runs.append(_run("ppo", 0.0, seed=99, status="failed"))
    return {"runs": runs}


def test_empty_results_do_not_crash():
    analysis = analyze_results({})
    assert analysis["n_runs_total"] == 0
    assert analysis["n_completed"] == 0
    assert analysis["cells"] == []
    assert analysis["comparisons_vs_random"] == {}
    assert analysis["limitations"]


def test_counts_and_cells():
    analysis = analyze_results(_results())
    assert analysis["primary_metric"] == PRIMARY_METRIC
    assert analysis["n_runs_total"] == 11
    assert analysis["n_completed"] == 10
    assert analysis["n_failed"] == 1
    cells = {(c["algorithm"], c["variant"]): c for c in analysis["cells"]}
    assert set(cells) == {("random", "v1"), ("ppo", "v1")}
    ppo = cells[("ppo", "v1")]
    assert ppo["n"] == 5
    assert ppo["success_rate"]["mean"] == pytest.approx(0.67)
    assert len(ppo["success_ci95"]) == 2
    assert ppo["sample_efficiency_median"] == 10


def test_pooled_and_comparisons():
    analysis = analyze_results(_results())
    pooled = analysis["pooled"]
    assert pooled["ppo"]["n"] == 5
    assert pooled["random"]["mean"] == pytest.approx(0.04)
    comparison = analysis["comparisons_vs_random"]["ppo"]
    assert comparison["cliffs_delta"] == 1.0
    assert comparison["mann_whitney"]["p_value"] is not None
    assert analysis["holm_adjusted_p"]["ppo"] == pytest.approx(
        min(1.0, comparison["mann_whitney"]["p_value"]), rel=1e-3
    )  # a single comparison: m = 1


def test_claims_are_generated_and_supported():
    analysis = analyze_results(_results())
    claims = {c["id"]: c for c in analysis["claims"]}
    ppo_claim = claims["claim-ppo-vs-random"]
    assert ppo_claim["supported"] is True
    assert ppo_claim["label"] == "INFERRED"
    assert ppo_claim["statistics"]["holm_adjusted_p"] < 0.05
    noise_claim = claims.get("claim-ppo-noise-degradation")
    assert noise_claim is not None
    assert noise_claim["supported"] is True


def test_factor_effects():
    analysis = analyze_results(_results())
    degradation = analysis["noise_degradation"]["ppo"]
    assert degradation["noise_low"] == 0.0
    assert degradation["noise_high"] == 0.2
    assert degradation["delta"] > 0
    assert set(analysis["complexity_effect"]["ppo"]) == {"6", "10"}


def test_learning_curves():
    analysis = analyze_results(_results())
    curves = analysis["learning_curves"]["ppo"]
    assert len(curves) == 2  # min_len is 2, grid capped by min_len
    assert {"episode", "success_rate"} == set(curves[0])


def test_learning_curves_skipped_when_too_short():
    results = {"runs": [_run("random", 0.5, curve=False)]}
    analysis = analyze_results(results)
    assert analysis["learning_curves"] == {}


def test_limitations_mention_failed_runs():
    analysis = analyze_results(_results())
    assert any("failed" in item for item in analysis["limitations"])
    assert len(analysis["limitations"]) >= 7


def test_no_supported_claim_reports_unverified():
    runs = [
        _run("random", v, seed=i)
        for i, v in enumerate([0.5, 0.4, 0.6, 0.5])
    ] + [
        _run("ppo", v, seed=i)
        for i, v in enumerate([0.45, 0.55, 0.5, 0.4])
    ]
    analysis = analyze_results({"runs": runs})
    ppo_claim = next(c for c in analysis["claims"] if c["id"] == "claim-ppo-vs-random")
    assert ppo_claim["supported"] is None
    assert ppo_claim["label"] == "UNVERIFIED"
