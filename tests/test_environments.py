"""Grid navigation environment: Gymnasium API, determinism, factors."""

from __future__ import annotations

import numpy as np
import pytest

from experiments.environments import ACTIONS, GridNavEnv, make_env


def _open_env(**kwargs) -> GridNavEnv:
    kwargs.setdefault("obstacle_density", 0.0)
    return GridNavEnv(**kwargs)


def test_invalid_parameters_rejected():
    with pytest.raises(ValueError):
        GridNavEnv(grid_size=2)
    with pytest.raises(ValueError):
        GridNavEnv(obstacle_density=0.5)
    with pytest.raises(ValueError):
        GridNavEnv(observation_noise=0.6)
    with pytest.raises(ValueError):
        GridNavEnv(reward_sparsity="dense")


def test_spaces_and_reset_contract():
    env = _open_env(grid_size=5, seed=1)
    assert env.action_space.contains(0)
    assert not env.action_space.contains(99)
    assert env.observation_space.shape == (4,)
    obs, info = env.reset(seed=7)
    assert obs.shape == (4,)
    assert obs.dtype == np.float32
    assert ((obs >= 0) & (obs <= 1)).all()
    assert set(info) == {"goal", "agent"}
    assert env.shortest_path_length() is not None


def test_step_contract():
    env = _open_env(grid_size=5, seed=2)
    env.reset(seed=3)
    obs, reward, terminated, truncated, info = env.step(0)
    assert obs.shape == (4,)
    assert isinstance(reward, float)
    assert isinstance(terminated, bool)
    assert isinstance(truncated, bool)
    assert set(info) == {"success", "steps", "distance"}
    with pytest.raises(ValueError):
        env.step(99)


def test_layout_is_deterministic_per_seed():
    a = GridNavEnv(grid_size=7, obstacle_density=0.2, seed=42)
    b = GridNavEnv(grid_size=7, obstacle_density=0.2, seed=42)
    c = GridNavEnv(grid_size=7, obstacle_density=0.2, seed=43)
    assert a._obstacles == b._obstacles
    assert a._goal == b._goal
    assert (a._obstacles, a._goal) != (c._obstacles, c._goal)


def test_layout_always_reachable():
    for seed in range(15):
        env = GridNavEnv(grid_size=6, obstacle_density=0.4, seed=seed)
        assert env._path_exists((0, 0), env._goal)
        assert (0, 0) not in env._obstacles
        assert env._goal not in env._obstacles


def test_reset_is_reproducible():
    env = _open_env(grid_size=6, seed=1)
    obs1, info1 = env.reset(seed=11)
    obs2, info2 = env.reset(seed=11)
    assert np.array_equal(obs1, obs2)
    assert info1 == info2


def test_termination_and_sparse_reward():
    env = _open_env(grid_size=5, reward_sparsity="sparse")
    env.reset(seed=0)
    env._agent = (env._goal[0], env._goal[1] - 1)
    obs, reward, terminated, truncated, info = env.step(3)  # right
    assert terminated is True
    assert truncated is False
    assert reward == 1.0
    assert info["success"] is True


def test_truncation_at_max_steps():
    env = _open_env(grid_size=5, max_steps=1)
    env.reset(seed=0)
    env._agent = (0, 0)
    _, reward, terminated, truncated, _ = env.step(0)
    if not terminated:
        assert truncated is True
        assert reward == 0.0


def test_shaped_reward_differs_from_sparse():
    sparse = _open_env(grid_size=6, reward_sparsity="sparse")
    shaped = _open_env(grid_size=6, reward_sparsity="shaped")
    sparse.reset(seed=3)
    shaped.reset(seed=3)
    _, sparse_reward, _, _, _ = sparse.step(1)
    _, shaped_reward, _, _, _ = shaped.step(1)
    assert sparse_reward == 0.0
    assert shaped_reward != 0.0


def test_observation_noise_changes_observations():
    clean = _open_env(grid_size=6, observation_noise=0.0)
    noisy = _open_env(grid_size=6, observation_noise=0.3)
    clean.reset(seed=5)
    noisy.reset(seed=5)
    assert not np.array_equal(clean._obs(), noisy._obs())


def test_make_env_passes_config():
    env = make_env(
        {
            "grid_size": 8,
            "obstacle_density": 0.1,
            "observation_noise": 0.2,
            "reward_sparsity": "shaped",
            "max_steps": 5,
        },
        seed=9,
    )
    assert env.grid_size == 8
    assert env.observation_noise == 0.2
    assert env.reward_sparsity == "shaped"
    assert env.max_steps == 5


def test_action_table_complete():
    assert set(ACTIONS) == {0, 1, 2, 3}
