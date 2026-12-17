"""Replication: target selection, spec construction, classification, end-to-end."""

from __future__ import annotations

from experiments.analysis import analyze_results
from experiments.replication import (
    build_replication_spec,
    classify_replication,
    replicate,
    select_replication_target,
)
from experiments.specs import EnvVariant, ExperimentSpecModel


def _spec() -> ExperimentSpecModel:
    return ExperimentSpecModel(
        name="original",
        algorithms=["random", "ppo"],
        env_variants=[
            EnvVariant(
                label="v1",
                config={
                    "grid_size": 4,
                    "obstacle_density": 0.0,
                    "observation_noise": 0.0,
                    "reward_sparsity": "sparse",
                },
            )
        ],
        seeds=[1, 2],
    )


def _run(algorithm: str, success: float, seed: int) -> dict:
    return {
        "algorithm": algorithm,
        "variant": "v1",
        "seed": seed,
        "status": "completed",
        "factors": {},
        "env_config": {"grid_size": 4, "observation_noise": 0.0},
        "metrics": {
            "eval_success_rate": success,
            "eval_mean_reward": success,
            "sample_efficiency_episode": 10,
            "rolling_success_curve": [
                {"episode": 20, "success_rate": success},
                {"episode": 21, "success_rate": success},
            ],
        },
    }


def _batch(ppo_values: list[float], random_values: list[float]) -> dict:
    runs = [_run("random", v, i) for i, v in enumerate(random_values)]
    runs += [_run("ppo", v, 100 + i) for i, v in enumerate(ppo_values)]
    return {"runs": runs}


def _original_analysis() -> dict:
    return analyze_results(_batch([0.7, 0.8, 0.75, 0.9, 0.85], [0.1, 0.0, 0.2, 0.1, 0.0]))


def _analysis(delta: float, n_completed: int = 10) -> dict:
    return {
        "comparisons_vs_random": {"ppo": {"cliffs_delta": delta}},
        "n_completed": n_completed,
    }


def test_select_target_picks_strongest_supported_claim():
    analysis = {
        "claims": [
            {"id": "claim-a", "supported": True, "statistics": {"cliffs_delta": 0.4}},
            {"id": "claim-b", "supported": True, "statistics": {"cliffs_delta": -0.9}},
            {"id": "claim-c", "supported": None, "statistics": {"cliffs_delta": 1.0}},
        ]
    }
    target = select_replication_target(analysis)
    assert target is not None and target["id"] == "claim-b"
    assert select_replication_target({"claims": []}) is None


def test_build_replication_spec():
    original = _spec()
    claim = {"id": "claim-ppo-vs-random", "supported": True, "statistics": {"cliffs_delta": 0.5}}
    rep = build_replication_spec(original, claim, [101, 103])
    assert rep.name == "replication: claim-ppo-vs-random"
    assert rep.seeds == [101, 103]
    assert rep.algorithms == ["ppo", "random"]
    assert rep.env_variants == original.env_variants
    assert "Independent replication" in rep.notes


def test_classify_successfully_replicated():
    classification, detail = classify_replication(_analysis(0.5), _analysis(0.3), "ppo")
    assert classification == "successfully_replicated"
    assert detail["magnitude_ratio"] == 0.6


def test_classify_partially_replicated():
    classification, detail = classify_replication(_analysis(0.5), _analysis(0.2), "ppo")
    assert classification == "partially_replicated"
    assert detail["magnitude_ratio"] == 0.4


def test_classify_opposite_direction():
    classification, detail = classify_replication(_analysis(0.5), _analysis(-0.2), "ppo")
    assert classification == "not_replicated"
    assert detail["reason"] == "opposite direction"


def test_classify_indistinguishable_from_zero():
    classification, detail = classify_replication(_analysis(0.5), _analysis(0.05), "ppo")
    assert classification == "not_replicated"
    assert "indistinguishable" in detail["reason"]


def test_classify_insufficient_evidence():
    assert classify_replication(_analysis(0.5), {}, "ppo")[0] == "insufficient_evidence"
    assert (
        classify_replication(_analysis(0.5), _analysis(0.4, n_completed=2), "ppo")[0]
        == "insufficient_evidence"
    )


def test_replicate_end_to_end_with_stub_executor():
    original_spec = _spec()
    original_analysis = _original_analysis()
    assert original_analysis["comparisons_vs_random"]["ppo"]["cliffs_delta"] > 0

    executed: list[dict] = []

    def stub_executor(spec_dict: dict) -> dict:
        executed.append(spec_dict)
        return _batch([0.8, 0.75, 0.85, 0.7, 0.9], [0.1, 0.2, 0.0, 0.1, 0.15])

    outcome = replicate(original_spec, original_analysis, [101, 103], stub_executor)
    assert executed and executed[0]["name"].startswith("replication:")
    claim = outcome["claim"]
    assert claim is not None and claim["id"] == "claim-ppo-vs-random"
    assert outcome["classification"] == "successfully_replicated"
    rep_analysis = outcome["replication_analysis"]
    assert rep_analysis is not None and rep_analysis["n_completed"] == 10


def test_replicate_without_supported_claim():
    outcome = replicate(_spec(), {"claims": []}, [101], lambda spec: {})
    assert outcome["claim"] is None
    assert outcome["classification"] == "insufficient_evidence"
    assert "no supported claim" in outcome["detail"]["reason"]
