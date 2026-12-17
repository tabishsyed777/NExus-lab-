"""Experiment specification models.

A specification is registered *before* execution (pre-registration) and hashed;
results are always tied back to the registered spec hash.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from experiments.algorithms import ALGORITHM_REGISTRY


class EnvVariant(BaseModel):
    label: str
    factors: dict[str, Any] = Field(default_factory=dict)
    config: dict[str, Any]

    @field_validator("config")
    @classmethod
    def _validate_config(cls, value: dict[str, Any]) -> dict[str, Any]:
        if "grid_size" not in value:
            raise ValueError("env config requires grid_size")
        if value.get("reward_sparsity", "sparse") not in ("sparse", "shaped"):
            raise ValueError("reward_sparsity must be 'sparse' or 'shaped'")
        return value


class TrainingSpec(BaseModel):
    episodes: int = Field(default=120, ge=1, le=5000)
    eval_episodes: int = Field(default=20, ge=1, le=200)
    rollout_steps: int = Field(default=256, ge=32, le=4096)


class ExperimentSpecModel(BaseModel):
    name: str
    research_question: str = ""
    hypothesis_id: str | None = None
    algorithms: list[str]
    env_variants: list[EnvVariant]
    seeds: list[int] = Field(min_length=1)
    training: TrainingSpec = Field(default_factory=TrainingSpec)
    notes: str = ""
    version: str = "1.0"

    @field_validator("algorithms")
    @classmethod
    def _known_algorithms(cls, value: list[str]) -> list[str]:
        unknown = [a for a in value if a not in ALGORITHM_REGISTRY]
        if unknown:
            raise ValueError(f"unknown algorithms: {unknown}")
        if len(set(value)) != len(value):
            raise ValueError("duplicate algorithms in spec")
        return value

    @field_validator("seeds")
    @classmethod
    def _unique_seeds(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("seeds must be unique")
        return value

    def run_count(self) -> int:
        return len(self.algorithms) * len(self.env_variants) * len(self.seeds)


def build_demo_variants(
    complexities: tuple[int, ...] = (6, 10),
    noises: tuple[float, ...] = (0.0, 0.15),
    sparsities: tuple[str, ...] = ("sparse", "shaped"),
) -> list[EnvVariant]:
    variants = []
    for size in complexities:
        for noise in noises:
            for sparsity in sparsities:
                variants.append(
                    EnvVariant(
                        label=f"n{size}-noise{noise}-{sparsity}",
                        factors={
                            "complexity": size,
                            "observation_noise": noise,
                            "reward_sparsity": sparsity,
                        },
                        config={
                            "grid_size": size,
                            "obstacle_density": 0.12,
                            "observation_noise": noise,
                            "reward_sparsity": sparsity,
                        },
                    )
                )
    return variants
