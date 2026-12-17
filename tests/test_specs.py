"""Experiment specification models: validation and pre-registration hashing."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from experiments.codegen import spec_hash
from experiments.specs import (
    EnvVariant,
    ExperimentSpecModel,
    TrainingSpec,
    build_demo_variants,
)

VARIANT = EnvVariant(
    label="v1",
    config={
        "grid_size": 6,
        "obstacle_density": 0.12,
        "observation_noise": 0.0,
        "reward_sparsity": "sparse",
    },
)


def _spec(**overrides) -> ExperimentSpecModel:
    data: dict = dict(
        name="spec",
        algorithms=["random", "ppo"],
        env_variants=[VARIANT],
        seeds=[1, 2],
    )
    data.update(overrides)
    return ExperimentSpecModel(**data)


def test_valid_spec_and_run_count():
    spec = _spec()
    assert spec.run_count() == 2 * 1 * 2
    assert spec.training == TrainingSpec()
    assert spec.version == "1.0"


def test_env_variant_requires_grid_size():
    with pytest.raises(ValidationError, match="grid_size"):
        EnvVariant(label="x", config={"reward_sparsity": "sparse"})


def test_env_variant_reward_sparsity_enum():
    with pytest.raises(ValidationError, match="reward_sparsity"):
        EnvVariant(label="x", config={"grid_size": 5, "reward_sparsity": "dense"})


def test_unknown_algorithm_rejected():
    with pytest.raises(ValidationError, match="unknown algorithms"):
        _spec(algorithms=["nope"])


def test_duplicate_algorithm_rejected():
    with pytest.raises(ValidationError, match="duplicate algorithms"):
        _spec(algorithms=["ppo", "ppo"])


def test_duplicate_seeds_rejected():
    with pytest.raises(ValidationError, match="seeds must be unique"):
        _spec(seeds=[1, 1])


def test_empty_seeds_rejected():
    with pytest.raises(ValidationError):
        _spec(seeds=[])


def test_training_bounds():
    with pytest.raises(ValidationError):
        TrainingSpec(episodes=0)
    with pytest.raises(ValidationError):
        TrainingSpec(episodes=5001)
    with pytest.raises(ValidationError):
        TrainingSpec(rollout_steps=8)


def test_build_demo_variants_defaults():
    variants = build_demo_variants()
    assert len(variants) == 2 * 2 * 2
    assert len({v.label for v in variants}) == len(variants)
    sample = variants[0]
    assert sample.config["grid_size"] in (6, 10)
    assert sample.factors["complexity"] == sample.config["grid_size"]


def test_build_demo_variants_custom():
    variants = build_demo_variants(complexities=(4,), noises=(0.1,), sparsities=("shaped",))
    assert len(variants) == 1
    assert variants[0].label == "n4-noise0.1-shaped"


def test_spec_hash_changes_with_content():
    a = _spec().model_dump()
    b = _spec(seeds=[1, 2, 3]).model_dump()
    assert spec_hash(a) == spec_hash(a)
    assert spec_hash(a) != spec_hash(b)
    # a stored hash never feeds back into the digest
    a["spec_hash"] = "deadbeef"
    assert spec_hash(a) == spec_hash(_spec().model_dump())
