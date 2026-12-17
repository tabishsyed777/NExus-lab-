"""Replication of selected findings with fresh seeds.

Classification criteria (documented and applied mechanically):

- successfully_replicated: same effect direction, replication effect at least
  50% of the original magnitude, and both effects non-trivial (|delta| >= 0.1
  in Cliff's delta terms or success-rate difference >= 0.05).
- partially_replicated: same direction but replication effect below 50% of the
  original magnitude.
- not_replicated: opposite direction, or replication effect indistinguishable
  from zero while the original was substantial.
- insufficient_evidence: missing/failed data, fewer than 2 runs per group, or
  original claim not testable.
"""

from __future__ import annotations

from typing import Any

from experiments.analysis import PRIMARY_METRIC, analyze_results
from experiments.specs import ExperimentSpecModel


def select_replication_target(analysis: dict[str, Any]) -> dict[str, Any] | None:
    """Pick the supported claim with the largest absolute Cliff's delta."""
    best: dict[str, Any] | None = None
    best_magnitude = 0.0
    for claim in analysis.get("claims", []):
        if not claim.get("supported"):
            continue
        stats = claim.get("statistics", {})
        delta = abs(stats.get("cliffs_delta") or 0.0)
        if delta > best_magnitude:
            best, best_magnitude = claim, delta
    return best


def build_replication_spec(
    original_spec: ExperimentSpecModel, claim: dict[str, Any], fresh_seeds: list[int]
) -> ExperimentSpecModel:
    """Re-run only the algorithms involved in the claim, all variants, fresh seeds."""
    algorithm = claim["id"].split("-")[1] if claim["id"].count("-") >= 2 else "ppo"
    involved = [a for a in (algorithm, "random") if a in original_spec.algorithms]
    if len(involved) < 2:
        involved = original_spec.algorithms
    data = original_spec.model_dump()
    data.update(
        {
            "name": f"replication: {claim['id']}",
            "hypothesis_id": original_spec.hypothesis_id,
            "algorithms": involved,
            "seeds": fresh_seeds,
            "notes": f"Independent replication of claim {claim['id']} with fresh seeds.",
        }
    )
    return ExperimentSpecModel.model_validate(data)


def _effect_for_algorithm(analysis: dict[str, Any], algorithm: str) -> float | None:
    comparison = analysis.get("comparisons_vs_random", {}).get(algorithm)
    if not comparison:
        return None
    return comparison.get("cliffs_delta")


def classify_replication(
    original_analysis: dict[str, Any], replication_analysis: dict[str, Any], algorithm: str
) -> tuple[str, dict[str, Any]]:
    original = _effect_for_algorithm(original_analysis, algorithm)
    replicated = _effect_for_algorithm(replication_analysis, algorithm)
    detail = {
        "algorithm": algorithm,
        "primary_metric": PRIMARY_METRIC,
        "original_cliffs_delta": original,
        "replication_cliffs_delta": replicated,
        "criteria": "direction + magnitude ratio >= 0.5 + both non-trivial",
    }
    if original is None or replicated is None:
        return "insufficient_evidence", detail
    if replication_analysis.get("n_completed", 0) < 4:
        return "insufficient_evidence", detail

    detail["magnitude_ratio"] = (
        round(replicated / original, 4) if original not in (0, None) else None
    )
    if original * replicated < 0:
        detail["reason"] = "opposite direction"
        return "not_replicated", detail
    if abs(replicated) < 0.1 <= abs(original):
        detail["reason"] = "replication effect indistinguishable from zero"
        return "not_replicated", detail
    ratio = replicated / original if original else 0
    if ratio >= 0.5 and abs(replicated) >= 0.1:
        detail["reason"] = "same direction with >= 50% of original magnitude"
        return "successfully_replicated", detail
    if ratio > 0:
        detail["reason"] = "same direction but attenuated (< 50% magnitude)"
        return "partially_replicated", detail
    return "not_replicated", detail


def replicate(
    original_spec: ExperimentSpecModel,
    original_analysis: dict[str, Any],
    fresh_seeds: list[int],
    executor: Any,
) -> dict[str, Any]:
    """Execute a replication spec through ``executor(spec_dict) -> results``."""
    claim = select_replication_target(original_analysis)
    if claim is None:
        return {
            "claim": None,
            "classification": "insufficient_evidence",
            "detail": {"reason": "no supported claim to replicate"},
        }
    rep_spec = build_replication_spec(original_spec, claim, fresh_seeds)
    results = executor(rep_spec.model_dump())
    rep_analysis = analyze_results(results)
    algorithm = claim["id"].split("-")[1]
    classification, detail = classify_replication(original_analysis, rep_analysis, algorithm)
    return {
        "claim": claim,
        "replication_spec": rep_spec.model_dump(),
        "replication_results": results,
        "replication_analysis": rep_analysis,
        "classification": classification,
        "detail": detail,
    }
