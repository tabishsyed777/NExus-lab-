"""RL algorithms: registry, baselines, PPO/DQN smoke training, determinism."""

from __future__ import annotations

import numpy as np
import pytest
import torch

from experiments.algorithms import (
    ALGORITHM_REGISTRY,
    MLP,
    ActorCritic,
    DQNAgent,
    PPOAgent,
    TrainingConfig,
    algorithms_metadata,
    evaluate_policy,
    run_algorithm,
)

OPEN_ENV = {
    "grid_size": 4,
    "obstacle_density": 0.0,
    "observation_noise": 0.0,
    "reward_sparsity": "sparse",
}


def test_registry():
    assert set(ALGORITHM_REGISTRY) == {"random", "heuristic", "ppo", "dqn"}
    meta = algorithms_metadata()
    assert meta["ppo"]["learns"] is True
    assert meta["random"]["family"] == "baseline"
    # returned copy, not internal state
    meta["ppo"]["display"] = "hacked"
    assert ALGORITHM_REGISTRY["ppo"]["display"] == "PPO"


def test_unknown_algorithm():
    with pytest.raises(ValueError, match="unknown algorithm"):
        run_algorithm("nope", OPEN_ENV, TrainingConfig(episodes=1, eval_episodes=1))


def test_random_baseline_runs():
    cfg = TrainingConfig(episodes=25, eval_episodes=3, seed=5)
    result = run_algorithm("random", OPEN_ENV, cfg)
    assert result.algorithm == "random"
    assert len(result.train_returns) == 25
    assert len(result.train_successes) == 25
    assert len(result.eval_returns) == 3
    assert len(result.eval_successes) == 3
    assert result.episodes == 25
    assert result.rolling_success_curve
    assert set(result.rolling_success_curve[0]) == {"episode", "success_rate"}


def test_random_baseline_is_deterministic():
    cfg = TrainingConfig(episodes=5, eval_episodes=2, seed=3)
    first = run_algorithm("random", OPEN_ENV, cfg)
    second = run_algorithm("random", OPEN_ENV, cfg)
    assert first.train_returns == second.train_returns
    assert first.eval_successes == second.eval_successes


def test_heuristic_baseline_runs():
    result = run_algorithm("heuristic", OPEN_ENV, TrainingConfig(episodes=3, eval_episodes=2))
    assert len(result.train_returns) == 3
    assert all(s in (0, 1) for s in result.train_successes)


def test_evaluate_policy_contract():
    returns, successes = evaluate_policy(lambda obs: 3, OPEN_ENV, layout_seed=1, episodes=4)
    assert len(returns) == 4
    assert len(successes) == 4
    assert all(isinstance(r, float) for r in returns)
    assert all(s in (0, 1) for s in successes)


def test_ppo_smoke_and_determinism():
    cfg = TrainingConfig(episodes=2, eval_episodes=2, seed=1, rollout_steps=32)
    first = run_algorithm("ppo", OPEN_ENV, cfg)
    second = run_algorithm("ppo", OPEN_ENV, cfg)
    assert first.algorithm == "ppo"
    assert len(first.train_successes) == 2
    assert len(first.eval_returns) == 2
    assert first.eval_returns == second.eval_returns


def test_dqn_smoke():
    cfg = TrainingConfig(episodes=8, eval_episodes=2, seed=1, rollout_steps=32)
    result = run_algorithm("dqn", OPEN_ENV, cfg)
    assert result.algorithm == "dqn"
    assert len(result.train_returns) == 8
    assert len(result.eval_returns) == 2


def test_dqn_epsilon_schedule():
    agent = DQNAgent(seed=0)
    assert agent.epsilon(decay_steps=100) == pytest.approx(1.0)
    agent.steps = 50
    assert 0.05 < agent.epsilon(decay_steps=100) < 1.0
    agent.steps = 100
    assert agent.epsilon(decay_steps=100) == pytest.approx(0.05)
    agent.steps = 1000
    assert agent.epsilon(decay_steps=100) == pytest.approx(0.05)


def test_network_shapes():
    mlp = MLP(4, 4)
    assert mlp(torch.zeros(8, 4)).shape == (8, 4)
    actor_critic = ActorCritic()
    logits, value = actor_critic(torch.zeros(8, 4))
    assert logits.shape == (8, 4)
    assert value.shape == (8,)


def test_ppo_agent_act_shapes():
    agent = PPOAgent(seed=0)
    obs = np.zeros(4, dtype=np.float32)
    action, logp, value = agent.act(obs)
    assert 0 <= action < 4
    assert isinstance(logp, float)
    assert isinstance(value, float)
    assert agent.act(obs, deterministic=True)[0] == agent.act(obs, deterministic=True)[0]
