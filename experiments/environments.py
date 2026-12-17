"""Lightweight deterministic navigation environments (Gymnasium API).

A grid navigation task whose difficulty is controlled by three experimental
factors: environment complexity (grid size + obstacles), observation noise and
reward sparsity. Everything is seeded and reproducible on CPU.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

ACTIONS = {0: (-1, 0), 1: (1, 0), 2: (0, -1), 3: (0, 1)}  # up, down, left, right
ACTION_NAMES = {0: "up", 1: "down", 2: "left", 3: "right"}


class GridNavEnv(gym.Env):
    """Navigate from a random start cell to a fixed goal avoiding obstacles."""

    metadata = {"render_modes": []}

    def __init__(
        self,
        grid_size: int = 6,
        obstacle_density: float = 0.12,
        observation_noise: float = 0.0,
        reward_sparsity: str = "sparse",
        max_steps: int | None = None,
        seed: int | None = None,
    ) -> None:
        super().__init__()
        if grid_size < 3:
            raise ValueError("grid_size must be >= 3")
        if not 0 <= obstacle_density <= 0.4:
            raise ValueError("obstacle_density must be in [0, 0.4]")
        if not 0 <= observation_noise <= 0.5:
            raise ValueError("observation_noise must be in [0, 0.5]")
        if reward_sparsity not in ("sparse", "shaped"):
            raise ValueError("reward_sparsity must be 'sparse' or 'shaped'")

        self.grid_size = grid_size
        self.obstacle_density = obstacle_density
        self.observation_noise = observation_noise
        self.reward_sparsity = reward_sparsity
        self.max_steps = max_steps or 8 * grid_size

        self.observation_space = spaces.Box(low=0.0, high=1.0, shape=(4,), dtype=np.float32)
        self.action_space = spaces.Discrete(4)

        self._layout_rng = np.random.default_rng(seed if seed is not None else 0)
        self._obstacles: set[tuple[int, int]] = set()
        self._goal: tuple[int, int] = (grid_size - 1, grid_size - 1)
        self._agent: tuple[int, int] = (0, 0)
        self._steps = 0
        self._episode_rng = np.random.default_rng(0)
        self._generate_layout()

    # -- layout -------------------------------------------------------------
    def _generate_layout(self) -> None:
        n = self.grid_size
        for _attempt in range(200):
            self._obstacles = set()
            for r in range(n):
                for c in range(n):
                    if self._layout_rng.random() < self.obstacle_density:
                        self._obstacles.add((r, c))
            self._goal = (n - 1, n - 1)
            self._obstacles.discard(self._goal)
            self._obstacles.discard((0, 0))
            # require a reachable path from the canonical start
            if self._path_exists((0, 0), self._goal):
                return
        self._obstacles = set()  # fall back to an open grid

    def _path_exists(self, start: tuple[int, int], goal: tuple[int, int]) -> bool:
        seen = {start}
        queue: deque[tuple[int, int]] = deque([start])
        while queue:
            cell = queue.popleft()
            if cell == goal:
                return True
            for dr, dc in ACTIONS.values():
                nxt = (cell[0] + dr, cell[1] + dc)
                if self._walkable(nxt) and nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return False

    def _walkable(self, cell: tuple[int, int]) -> bool:
        r, c = cell
        return 0 <= r < self.grid_size and 0 <= c < self.grid_size and cell not in self._obstacles

    def shortest_path_length(self) -> int | None:
        start = self._agent
        seen = {start: 0}
        queue: deque[tuple[int, int]] = deque([start])
        while queue:
            cell = queue.popleft()
            if cell == self._goal:
                return seen[cell]
            for dr, dc in ACTIONS.values():
                nxt = (cell[0] + dr, cell[1] + dc)
                if self._walkable(nxt) and nxt not in seen:
                    seen[nxt] = seen[cell] + 1
                    queue.append(nxt)
        return None

    # -- observation --------------------------------------------------------
    def _obs(self) -> np.ndarray:
        n = self.grid_size - 1
        base = np.array(
            [self._agent[0] / n, self._agent[1] / n, self._goal[0] / n, self._goal[1] / n],
            dtype=np.float64,
        )
        if self.observation_noise > 0:
            base = base + self._episode_rng.normal(0.0, self.observation_noise, size=4)
        return np.clip(base, 0.0, 1.0).astype(np.float32)

    # -- gym API ------------------------------------------------------------
    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[np.ndarray, dict[str, Any]]:
        super().reset(seed=seed)
        self._episode_rng = np.random.default_rng(seed if seed is not None else 0)
        free = [
            (r, c)
            for r in range(self.grid_size)
            for c in range(self.grid_size)
            if self._walkable((r, c)) and (r, c) != self._goal
        ]
        self._agent = free[int(self._episode_rng.integers(0, len(free)))]
        self._steps = 0
        return self._obs(), {"goal": self._goal, "agent": self._agent}

    def step(self, action: int) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        if not self.action_space.contains(action):
            raise ValueError(f"invalid action: {action}")
        self._steps += 1
        dr, dc = ACTIONS[int(action)]
        candidate = (self._agent[0] + dr, self._agent[1] + dc)
        if self._walkable(candidate):
            self._agent = candidate

        terminated = self._agent == self._goal
        truncated = self._steps >= self.max_steps and not terminated

        if self.reward_sparsity == "sparse":
            reward = 1.0 if terminated else 0.0
        else:
            # potential-based shaping (policy-invariant)
            gamma = 0.99
            n = self.grid_size - 1

            def phi(cell: tuple[int, int]) -> float:
                return -abs(cell[0] - self._goal[0]) / n - abs(cell[1] - self._goal[1]) / n

            reward = gamma * phi(self._agent) - phi(candidate) + (1.0 if terminated else 0.0)

        info = {
            "success": bool(terminated),
            "steps": self._steps,
            "distance": self.shortest_path_length(),
        }
        return self._obs(), float(reward), bool(terminated), bool(truncated), info


def make_env(config: dict[str, Any], seed: int) -> GridNavEnv:
    return GridNavEnv(
        grid_size=int(config.get("grid_size", 6)),
        obstacle_density=float(config.get("obstacle_density", 0.12)),
        observation_noise=float(config.get("observation_noise", 0.0)),
        reward_sparsity=str(config.get("reward_sparsity", "sparse")),
        max_steps=config.get("max_steps"),
        seed=seed,
    )
