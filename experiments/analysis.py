"""Statistical analysis of experiment batch results.

Produces per-cell descriptives, pooled comparisons against the random baseline
with multiple-comparison correction, noise/complexity effects, learning curves,
mechanically derived claims and an explicit limitations list.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from research.statistics import (
    bootstrap_ci,
    compare_groups,
    describe,
    holm_correction,
)

PRIMARY_METRIC = "eval_success_rate"
SECONDARY_METRICS = ["eval_mean_reward", "sample_efficiency_episode"]


def _metric(run: dict[str, Any], name: str) -> float | None:
    value = (run.get("metrics") or {}).get(name)
    return None if value is None else float(value)


def analyze_results(results: dict[str, Any]) -> dict[str, Any]:
    runs = results.get("runs", [])
    completed = [r for r in runs if r.get("status") == "completed"]
    failed = [r for r in runs if r.get("status") != "completed"]

    # -- per-cell descriptives ---------------------------------------------
    cell_groups: dict[str, list[dict[str, Any]]] = {}
    for run in completed:
        cell_groups.setdefault(f"{run['algorithm']}|{run['variant']}", []).append(run)

    cells: list[dict[str, Any]] = []
    for key, group in sorted(cell_groups.items()):
        algorithm, variant = key.split("|", 1)
        success = [v for v in (_metric(r, PRIMARY_METRIC) for r in group) if v is not None]
        reward = [v for v in (_metric(r, "eval_mean_reward") for r in group) if v is not None]
        efficiency = [
            v for v in (_metric(r, "sample_efficiency_episode") for r in group) if v is not None
        ]
        cells.append(
            {
                "algorithm": algorithm,
                "variant": variant,
                "factors": group[0].get("factors", {}),
                "n": len(group),
                "success_rate": describe(success),
                "success_ci95": bootstrap_ci(success),
                "mean_reward": describe(reward),
                "sample_efficiency_median": float(np.median(efficiency)) if efficiency else None,
            }
        )

    # -- pooled comparisons against random ----------------------------------
    pooled: dict[str, list[float]] = {}
    for run in completed:
        value = _metric(run, PRIMARY_METRIC)
        if value is not None:
            pooled.setdefault(run["algorithm"], []).append(value)

    comparisons: dict[str, Any] = {}
    p_values: dict[str, float | None] = {}
    if "random" in pooled and len(pooled["random"]) >= 3:
        for algorithm in sorted(pooled):
            if algorithm == "random" or len(pooled[algorithm]) < 3:
                continue
            comparisons[algorithm] = compare_groups(pooled[algorithm], pooled["random"])
            p_values[algorithm] = comparisons[algorithm]["mann_whitney"].get("p_value")
    holm = holm_correction(p_values)

    # -- factor effects ------------------------------------------------------
    noise_levels = sorted(
        {
            float(r["env_config"].get("observation_noise", 0))
            for r in completed
            if r.get("env_config")
        }
    )
    complexity_levels = sorted(
        {int(r["env_config"].get("grid_size", 0)) for r in completed if r.get("env_config")}
    )

    noise_degradation: dict[str, Any] = {}
    complexity_effect: dict[str, Any] = {}
    for algorithm in sorted(pooled):
        algo_runs = [r for r in completed if r["algorithm"] == algorithm]
        if len(noise_levels) >= 2:
            low = [v for r in algo_runs if r["env_config"].get("observation_noise") == noise_levels[0] if (v := _metric(r, PRIMARY_METRIC)) is not None]
            high = [v for r in algo_runs if r["env_config"].get("observation_noise") == noise_levels[-1] if (v := _metric(r, PRIMARY_METRIC)) is not None]
            if low and high:
                noise_degradation[algorithm] = {
                    "noise_low": noise_levels[0],
                    "noise_high": noise_levels[-1],
                    "success_low": describe(low)["mean"],
                    "success_high": describe(high)["mean"],
                    "delta": round(float(np.mean(low) - np.mean(high)), 6),
                }
        complexity_effect[algorithm] = {}
        for size in complexity_levels:
            values = [v for r in algo_runs if r["env_config"].get("grid_size") == size if (v := _metric(r, PRIMARY_METRIC)) is not None]
            if values:
                complexity_effect[algorithm][str(size)] = describe(values)["mean"]

    # -- learning curves -----------------------------------------------------
    learning_curves: dict[str, list[dict[str, float]]] = {}
    for algorithm in sorted(pooled):
        curves = [
            r["metrics"]["rolling_success_curve"]
            for r in completed
            if r["algorithm"] == algorithm
            and r.get("metrics", {}).get("rolling_success_curve")
        ]
        if not curves:
            continue
        min_len = min(len(c) for c in curves)
        if min_len < 2:
            continue
        grid = np.linspace(0, min_len - 1, num=min(10, min_len), dtype=int)
        averaged = []
        for idx in grid:
            episode_mean = float(np.mean([c[idx]["episode"] for c in curves]))
            success_mean = float(np.mean([c[idx]["success_rate"] for c in curves]))
            averaged.append(
                {"episode": round(episode_mean, 1), "success_rate": round(success_mean, 4)}
            )
        learning_curves[algorithm] = averaged

    # -- machine-derived claims ---------------------------------------------
    claims: list[dict[str, Any]] = []
    for algorithm, comparison in comparisons.items():
        adj_p = holm.get(algorithm)
        delta = comparison["cliffs_delta"]
        d = comparison["cohens_d"]
        significant = adj_p is not None and adj_p < 0.05
        direction = "higher" if delta > 0 else "lower" if delta < 0 else "equal"
        if significant and delta is not None and delta != 0:
            claims.append(
                {
                    "id": f"claim-{algorithm}-vs-random",
                    "statement": (
                        f"{algorithm} showed {direction} evaluation success rate than the random "
                        f"baseline (pooled n={comparison['treatment']['n']} vs "
                        f"{comparison['control']['n']}; Holm-adjusted p={adj_p}; "
                        f"Cliff's delta={delta}; Cohen's d={d})."
                    ),
                    "label": "INFERRED",
                    "supported": delta > 0,
                    "statistics": {
                        "holm_adjusted_p": adj_p,
                        "cliffs_delta": delta,
                        "cohens_d": d,
                        "mann_whitney_p": comparison["mann_whitney"].get("p_value"),
                    },
                }
            )
        else:
            claims.append(
                {
                    "id": f"claim-{algorithm}-vs-random",
                    "statement": (
                        f"No statistically significant difference was detected between "
                        f"{algorithm} and the random baseline on evaluation success rate "
                        f"(Holm-adjusted p={adj_p}; Cliff's delta={delta})."
                    ),
                    "label": "UNVERIFIED",
                    "supported": None,
                    "statistics": {"holm_adjusted_p": adj_p, "cliffs_delta": delta},
                }
            )
    for algorithm, degradation in noise_degradation.items():
        if degradation["delta"] > 0.02:
            claims.append(
                {
                    "id": f"claim-{algorithm}-noise-degradation",
                    "statement": (
                        f"{algorithm} success rate decreased by "
                        f"{degradation['delta']:.3f} when observation noise increased from "
                        f"{degradation['noise_low']} to {degradation['noise_high']}."
                    ),
                    "label": "INFERRED",
                    "supported": True,
                    "statistics": degradation,
                }
            )

    # -- limitations ---------------------------------------------------------
    seeds_per_cell = sorted({len(g) for g in cell_groups.values()})
    limitations = [
        "Per-cell sample sizes are small (seeds per cell: "
        + ", ".join(str(s) for s in seeds_per_cell)
        + "); per-cell comparisons are descriptive and underpowered. Pooled comparisons are used for inference.",
        "Training episodes are identical across algorithms, but random/heuristic baselines do not learn; their budget is spent on interaction only.",
        "The heuristic baseline uses noisy goal coordinates, not an oracle map; it is a weak baseline by design.",
        "The environment layout is fixed per training seed; evaluation uses fixed evaluation seeds but one layout per seed.",
        "Only discrete action spaces and small CPU MLPs are covered; results do not generalize to continuous control or large-scale training.",
        "Reward sparsity and observation noise are manipulated independently; interaction effects are reported descriptively only.",
    ]
    if failed:
        limitations.append(
            f"{len(failed)} run(s) failed and were excluded from the analysis; they remain stored as evidence."
        )

    return {
        "primary_metric": PRIMARY_METRIC,
        "n_runs_total": len(runs),
        "n_completed": len(completed),
        "n_failed": len(failed),
        "cells": cells,
        "pooled": {algo: describe(vals) for algo, vals in pooled.items()},
        "comparisons_vs_random": comparisons,
        "holm_adjusted_p": holm,
        "noise_degradation": noise_degradation,
        "complexity_effect": complexity_effect,
        "learning_curves": learning_curves,
        "claims": claims,
        "limitations": limitations,
    }
