"""Tabular Q-learning agent and the baselines it is compared with."""

from __future__ import annotations

import random

from rltest.domain.models import Policy
from rltest.rl.actions import Action


class QLearningAgent:
    """Epsilon-greedy Q-learning over the discrete environment state."""

    def __init__(
        self,
        rng: random.Random,
        table: dict[str, list[float]] | None = None,
        alpha: float = 0.05,
        gamma: float = 0.5,
        epsilon: float = 0.15,
    ) -> None:
        self._rng = rng
        self.table = table if table is not None else {}
        self._alpha = alpha
        self._gamma = gamma
        self._epsilon = epsilon

    def _values(self, state) -> list[float]:
        key = ",".join(str(int(v)) for v in state)
        return self.table.setdefault(key, [0.0] * len(Action))

    def act(self, state) -> int:
        if self._rng.random() < self._epsilon:
            return self._rng.randrange(len(Action))
        values = self._values(state)
        best = max(values)
        return self._rng.choice([i for i, v in enumerate(values) if v == best])

    def learn(self, state, action: int, reward: float, next_state, terminated: bool) -> None:
        """Q(s,a) += alpha * (r + gamma * max Q(s',.) - Q(s,a))"""
        future = 0.0 if terminated else self._gamma * max(self._values(next_state))
        values = self._values(state)
        values[action] += self._alpha * (reward + future - values[action])


class UniformAgent:
    """Picks any action with equal probability and never learns."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng

    def act(self, _state) -> int:
        return self._rng.randrange(len(Action))

    def learn(self, *_transition) -> None:
        """Baselines do not learn."""


class RandomInputAgent(UniformAgent):
    """Classic random testing: always draws random typed values."""

    def act(self, _state) -> int:
        return int(Action.RANDOM)


def create_agent(policy: Policy, rng: random.Random, table: dict | None, epsilon: float):
    """Factory for the available policies."""
    if policy is Policy.Q_LEARNING:
        return QLearningAgent(rng, table, epsilon=epsilon)
    return UniformAgent(rng) if policy is Policy.UNIFORM else RandomInputAgent(rng)
