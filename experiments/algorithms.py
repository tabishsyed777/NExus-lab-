"""Algorithms for the RL demonstration.

Baselines: random policy, goal-directed heuristic policy.
Learners: PPO (actor-critic, clipped objective) and DQN (replay buffer, target
network) implemented with small CPU MLPs in PyTorch.

All algorithms receive the same episode budget and are evaluated with the same
fixed evaluation seeds, so comparisons are controlled.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import torch
import torch.nn as nn

from experiments.environments import make_env

torch.set_num_threads(1)

ALGORITHM_REGISTRY: dict[str, dict[str, Any]] = {
    "random": {"display": "Random policy", "family": "baseline", "learns": False},
    "heuristic": {"display": "Goal-directed heuristic", "family": "baseline", "learns": False},
    "ppo": {"display": "PPO", "family": "policy_gradient", "learns": True},
    "dqn": {"display": "DQN", "family": "value_based", "learns": True},
}

EVAL_SEED_BASE = 10_000
SUCCESS_THRESHOLD = 0.6
ROLLING_WINDOW = 20


@dataclass
class TrainingConfig:
    episodes: int = 120
    eval_episodes: int = 20
    seed: int = 0
    rollout_steps: int = 256


@dataclass
class TrainingResult:
    algorithm: str
    train_returns: list[float] = field(default_factory=list)
    train_successes: list[int] = field(default_factory=list)
    eval_returns: list[float] = field(default_factory=list)
    eval_successes: list[int] = field(default_factory=list)
    rolling_success_curve: list[dict[str, float]] = field(default_factory=list)
    sample_efficiency_episode: int | None = None
    episodes: int = 0


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------
def evaluate_policy(
    act: Any, env_config: dict[str, Any], layout_seed: int, episodes: int
) -> tuple[list[float], list[int]]:
    returns: list[float] = []
    successes: list[int] = []
    env = make_env(env_config, seed=layout_seed)
    for i in range(episodes):
        obs, _ = env.reset(seed=EVAL_SEED_BASE + i)
        total, done = 0.0, False
        info: dict[str, Any] = {}
        while not done:
            obs, reward, terminated, truncated, info = env.step(act(obs))
            total += reward
            done = terminated or truncated
        returns.append(round(total, 4))
        successes.append(1 if info.get("success") else 0)
    return returns, successes


def _rolling_success(successes: list[int], window: int = ROLLING_WINDOW) -> list[dict[str, float]]:
    curve = []
    for i in range(window, len(successes) + 1):
        curve.append(
            {"episode": i, "success_rate": round(float(np.mean(successes[i - window : i])), 4)}
        )
    return curve


def _sample_efficiency(curve: list[dict[str, float]], threshold: float = SUCCESS_THRESHOLD) -> int | None:
    for point in curve:
        if point["success_rate"] >= threshold:
            return int(point["episode"])
    return None


def _finish(result: TrainingResult) -> TrainingResult:
    result.rolling_success_curve = _rolling_success(result.train_successes)
    result.sample_efficiency_episode = _sample_efficiency(result.rolling_success_curve)
    result.episodes = len(result.train_successes)
    return result


# ---------------------------------------------------------------------------
# baselines
# ---------------------------------------------------------------------------
def run_random(env_config: dict[str, Any], cfg: TrainingConfig) -> TrainingResult:
    result = TrainingResult(algorithm="random")
    rng = np.random.default_rng(cfg.seed)
    env = make_env(env_config, seed=cfg.seed)
    for ep in range(cfg.episodes):
        obs, _ = env.reset(seed=cfg.seed * 7919 + ep)
        total, done = 0.0, False
        info: dict[str, Any] = {}
        while not done:
            obs, reward, terminated, truncated, info = env.step(int(rng.integers(0, 4)))
            total += reward
            done = terminated or truncated
        result.train_returns.append(round(total, 4))
        result.train_successes.append(1 if info.get("success") else 0)
    act = lambda obs: int(rng.integers(0, 4))  # noqa: E731
    result.eval_returns, result.eval_successes = evaluate_policy(
        act, env_config, cfg.seed, cfg.eval_episodes
    )
    return _finish(result)


def run_heuristic(env_config: dict[str, Any], cfg: TrainingConfig) -> TrainingResult:
    def act(obs: np.ndarray) -> int:
        agent_r, agent_c, goal_r, goal_c = (float(v) for v in obs)
        if abs(goal_r - agent_r) >= abs(goal_c - agent_c):
            return 1 if goal_r > agent_r else 0  # down / up
        return 3 if goal_c > agent_c else 2  # right / left

    result = TrainingResult(algorithm="heuristic")
    env = make_env(env_config, seed=cfg.seed)
    for ep in range(cfg.episodes):
        obs, _ = env.reset(seed=cfg.seed * 7919 + ep)
        total, done = 0.0, False
        info: dict[str, Any] = {}
        while not done:
            obs, reward, terminated, truncated, info = env.step(act(obs))
            total += reward
            done = terminated or truncated
        result.train_returns.append(round(total, 4))
        result.train_successes.append(1 if info.get("success") else 0)
    result.eval_returns, result.eval_successes = evaluate_policy(
        act, env_config, cfg.seed, cfg.eval_episodes
    )
    return _finish(result)


# ---------------------------------------------------------------------------
# networks
# ---------------------------------------------------------------------------
class MLP(nn.Module):
    def __init__(self, in_dim: int, out_dim: int, hidden: int = 32) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.Tanh(),
            nn.Linear(hidden, hidden),
            nn.Tanh(),
            nn.Linear(hidden, out_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class ActorCritic(nn.Module):
    def __init__(self, obs_dim: int = 4, n_actions: int = 4, hidden: int = 32) -> None:
        super().__init__()
        self.trunk = nn.Sequential(
            nn.Linear(obs_dim, hidden), nn.Tanh(), nn.Linear(hidden, hidden), nn.Tanh()
        )
        self.policy_head = nn.Linear(hidden, n_actions)
        self.value_head = nn.Linear(hidden, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = self.trunk(x)
        return self.policy_head(h), self.value_head(h).squeeze(-1)


# ---------------------------------------------------------------------------
# PPO
# ---------------------------------------------------------------------------
class PPOAgent:
    def __init__(
        self,
        seed: int = 0,
        lr: float = 3e-3,
        gamma: float = 0.99,
        lam: float = 0.95,
        clip: float = 0.2,
        epochs: int = 4,
        minibatch: int = 64,
        entropy_coef: float = 0.01,
    ) -> None:
        torch.manual_seed(seed)
        self.net = ActorCritic()
        self.optimizer = torch.optim.Adam(self.net.parameters(), lr=lr)
        self.gamma, self.lam, self.clip = gamma, lam, clip
        self.epochs, self.minibatch, self.entropy_coef = epochs, minibatch, entropy_coef

    def act(self, obs: np.ndarray, deterministic: bool = False) -> tuple[int, float, float]:
        with torch.no_grad():
            logits, value = self.net(torch.as_tensor(obs, dtype=torch.float32).unsqueeze(0))
            dist = torch.distributions.Categorical(logits=logits)
            action = int(torch.argmax(logits, dim=-1)) if deterministic else int(dist.sample())
            return action, float(dist.log_prob(torch.tensor(action))), float(value)

    def update(
        self,
        obs: list[np.ndarray],
        actions: list[int],
        logprobs: list[float],
        rewards: list[float],
        dones: list[bool],
        values: list[float],
    ) -> None:
        # GAE over the rollout, resetting at episode boundaries
        advantages: list[float] = []
        last_adv = 0.0
        next_value = 0.0
        for t in reversed(range(len(rewards))):
            if dones[t]:
                last_adv = 0.0
                next_value = 0.0
            delta = rewards[t] + self.gamma * next_value - values[t]
            last_adv = delta + self.gamma * self.lam * last_adv
            advantages.append(last_adv)
            next_value = values[t]
        advantages.reverse()
        returns = [a + v for a, v in zip(advantages, values, strict=True)]

        obs_t = torch.as_tensor(np.array(obs), dtype=torch.float32)
        act_t = torch.as_tensor(actions)
        old_logp_t = torch.as_tensor(logprobs, dtype=torch.float32)
        adv_t = torch.as_tensor(advantages, dtype=torch.float32)
        ret_t = torch.as_tensor(returns, dtype=torch.float32)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-8)

        n = len(obs)
        for _epoch in range(self.epochs):
            perm = torch.randperm(n)
            for start in range(0, n, self.minibatch):
                idx = perm[start : start + self.minibatch]
                logits, value = self.net(obs_t[idx])
                dist = torch.distributions.Categorical(logits=logits)
                new_logp = dist.log_prob(act_t[idx])
                ratio = torch.exp(new_logp - old_logp_t[idx])
                clip_adv = torch.clamp(ratio, 1 - self.clip, 1 + self.clip) * adv_t[idx]
                policy_loss = -torch.min(ratio * adv_t[idx], clip_adv).mean()
                value_loss = nn.functional.mse_loss(value, ret_t[idx])
                entropy = dist.entropy().mean()
                loss = policy_loss + 0.5 * value_loss - self.entropy_coef * entropy
                self.optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(self.net.parameters(), 0.5)
                self.optimizer.step()


def run_ppo(env_config: dict[str, Any], cfg: TrainingConfig) -> TrainingResult:
    result = TrainingResult(algorithm="ppo")
    agent = PPOAgent(seed=cfg.seed)
    env = make_env(env_config, seed=cfg.seed)
    obs_buf: list[np.ndarray] = []
    actions: list[int] = []
    logprobs: list[float] = []
    rewards: list[float] = []
    dones: list[bool] = []
    values: list[float] = []

    for ep in range(cfg.episodes):
        obs, _ = env.reset(seed=cfg.seed * 7919 + ep)
        total, done = 0.0, False
        info: dict[str, Any] = {}
        while not done:
            action, logp, value = agent.act(obs)
            next_obs, reward, terminated, truncated, info = env.step(action)
            obs_buf.append(obs)
            actions.append(action)
            logprobs.append(logp)
            rewards.append(reward)
            dones.append(terminated or truncated)
            values.append(value)
            total += reward
            obs = next_obs
            done = terminated or truncated
            if len(obs_buf) >= cfg.rollout_steps:
                agent.update(obs_buf, actions, logprobs, rewards, dones, values)
                obs_buf, actions, logprobs, rewards, dones, values = [], [], [], [], [], []
        result.train_returns.append(round(total, 4))
        result.train_successes.append(1 if info.get("success") else 0)
    if obs_buf:
        agent.update(obs_buf, actions, logprobs, rewards, dones, values)
    result.eval_returns, result.eval_successes = evaluate_policy(
        lambda o: agent.act(o, deterministic=True)[0], env_config, cfg.seed, cfg.eval_episodes
    )
    return _finish(result)


# ---------------------------------------------------------------------------
# DQN
# ---------------------------------------------------------------------------
class ReplayBuffer:
    def __init__(self, capacity: int = 5000, seed: int = 0) -> None:
        self.buffer: deque[tuple] = deque(maxlen=capacity)
        self.rng = random.Random(seed)

    def push(self, *transition: Any) -> None:
        self.buffer.append(transition)

    def sample(self, batch_size: int) -> list[tuple]:
        return self.rng.sample(list(self.buffer), batch_size)

    def __len__(self) -> int:
        return len(self.buffer)


class DQNAgent:
    def __init__(
        self,
        seed: int = 0,
        lr: float = 1e-3,
        gamma: float = 0.99,
        batch_size: int = 32,
        warmup: int = 200,
        target_sync: int = 100,
        epsilon_start: float = 1.0,
        epsilon_end: float = 0.05,
    ) -> None:
        torch.manual_seed(seed)
        self.q = MLP(4, 4)
        self.target = MLP(4, 4)
        self.target.load_state_dict(self.q.state_dict())
        self.optimizer = torch.optim.Adam(self.q.parameters(), lr=lr)
        self.loss_fn = nn.MSELoss()
        self.gamma = gamma
        self.batch_size = batch_size
        self.warmup = warmup
        self.target_sync = target_sync
        self.replay = ReplayBuffer(seed=seed)
        self.epsilon_start, self.epsilon_end = epsilon_start, epsilon_end
        self.steps = 0
        self.rng = np.random.default_rng(seed)

    def epsilon(self, decay_steps: int) -> float:
        frac = min(1.0, self.steps / max(1, decay_steps))
        return self.epsilon_start + frac * (self.epsilon_end - self.epsilon_start)

    def act(self, obs: np.ndarray, epsilon: float = 0.0) -> int:
        if self.rng.random() < epsilon:
            return int(self.rng.integers(0, 4))
        with torch.no_grad():
            q = self.q(torch.as_tensor(obs, dtype=torch.float32).unsqueeze(0))
        return int(torch.argmax(q, dim=-1))

    def learn(self) -> None:
        if len(self.replay) < max(self.batch_size, self.warmup):
            return
        batch = self.replay.sample(self.batch_size)
        s, a, r, s2, d = zip(*batch, strict=True)
        s_t = torch.as_tensor(np.array(s), dtype=torch.float32)
        a_t = torch.as_tensor(a).unsqueeze(1)
        r_t = torch.as_tensor(r, dtype=torch.float32).unsqueeze(1)
        s2_t = torch.as_tensor(np.array(s2), dtype=torch.float32)
        d_t = torch.as_tensor(d, dtype=torch.float32).unsqueeze(1)
        q_sa = self.q(s_t).gather(1, a_t)
        with torch.no_grad():
            target = r_t + self.gamma * (1 - d_t) * self.target(s2_t).max(dim=1, keepdim=True).values
        loss = self.loss_fn(q_sa, target)
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()
        if self.steps % self.target_sync == 0:
            self.target.load_state_dict(self.q.state_dict())


def run_dqn(env_config: dict[str, Any], cfg: TrainingConfig) -> TrainingResult:
    result = TrainingResult(algorithm="dqn")
    agent = DQNAgent(seed=cfg.seed)
    env = make_env(env_config, seed=cfg.seed)
    total_steps = max(1, cfg.episodes * env.max_steps)
    decay_steps = int(total_steps * 0.6)
    for ep in range(cfg.episodes):
        obs, _ = env.reset(seed=cfg.seed * 7919 + ep)
        total, done = 0.0, False
        info: dict[str, Any] = {}
        while not done:
            epsilon = agent.epsilon(decay_steps)
            action = agent.act(obs, epsilon)
            next_obs, reward, terminated, truncated, info = env.step(action)
            agent.replay.push(obs, action, reward, next_obs, float(terminated or truncated))
            agent.steps += 1
            agent.learn()
            obs = next_obs
            total += reward
            done = terminated or truncated
        result.train_returns.append(round(total, 4))
        result.train_successes.append(1 if info.get("success") else 0)
    result.eval_returns, result.eval_successes = evaluate_policy(
        lambda o: agent.act(o, epsilon=0.0), env_config, cfg.seed, cfg.eval_episodes
    )
    return _finish(result)


_RUNNERS = {
    "random": run_random,
    "heuristic": run_heuristic,
    "ppo": run_ppo,
    "dqn": run_dqn,
}


def run_algorithm(name: str, env_config: dict[str, Any], cfg: TrainingConfig) -> TrainingResult:
    if name not in _RUNNERS:
        raise ValueError(f"unknown algorithm: {name}")
    if name not in ALGORITHM_REGISTRY:
        raise ValueError(f"algorithm not registered: {name}")
    return _RUNNERS[name](env_config, cfg)


def algorithms_metadata() -> dict[str, dict[str, Any]]:
    return {k: dict(v) for k, v in ALGORITHM_REGISTRY.items()}
