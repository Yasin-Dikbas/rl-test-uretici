"""Gymnasium environment in which an episode builds tests for one function."""

from __future__ import annotations

import ast
import copy
import random
from enum import IntEnum

import gymnasium as gym
import numpy as np

from rltest.core.executor import Execution, Executor, Outcome
from rltest.core.inputs import Constants, InputGenerator, mine_examples
from rltest.core.signatures import Target
from rltest.rl.actions import Action, ArgumentBuilder

_NUMERIC, _TEXT, _CONTAINER, _OTHER = range(4)
_KIND_CLASS = {
    "int": _NUMERIC, "float": _NUMERIC, "bool": _NUMERIC, "str": _TEXT, "bytes": _TEXT,
    "list": _CONTAINER, "tuple": _CONTAINER, "set": _CONTAINER, "dict": _CONTAINER,
}  # fmt: skip
STEP_PENALTY = -0.1
DUPLICATE_PENALTY = -0.3
LIMIT_PENALTY = -0.5
DISCOVERY_REWARD = 1.0
PROGRESS_REWARD = 4.0
COMPLETION_REWARD = 2.0


class Feedback(IntEnum):
    """What the previous call taught the agent."""

    NONE = 0
    PROGRESS = 1
    NO_PROGRESS = 2
    TYPE_PROBLEM = 3
    OTHER_ERROR = 4


class TestGenerationEnv(gym.Env):
    """State: coverage, stagnation, parameter kind, last feedback, constants, examples.

    Action: an input-generation strategy (:class:`Action`).
    Reward: newly reached lines/branches minus the cost of one more execution.
    """

    __test__ = False  # not a pytest class
    metadata = {"render_modes": []}

    def __init__(
        self,
        executor: Executor,
        target: Target,
        goals: set,
        tree: ast.Module,
        rng: random.Random,
        budget: int,
    ) -> None:
        self.action_space = gym.spaces.Discrete(len(Action))
        self.observation_space = gym.spaces.MultiDiscrete([3, 4, 4, len(Feedback), 2, 2])
        self._executor = executor
        self._target = target
        self._goals = goals
        self._rng = rng
        constants = Constants.mine(tree)
        examples = [] if target.owner else mine_examples(tree, target.name, len(target.specs))
        inputs = InputGenerator(rng, constants)
        self._builder = ArgumentBuilder(target.specs, inputs, examples, rng)
        self._flags = (int(bool(constants)), int(bool(examples)))
        self._budget = budget if target.specs else 1
        self._kind = self._parameter_class(target)
        self._clear()

    def _clear(self) -> None:
        self.covered: set = set()
        self.accepted: list[tuple[list, Execution]] = []
        self.pool: list[tuple[list, Execution]] = []
        self._frontier: dict[tuple, list] = {}
        self._seen: set[str] = set()
        self._feedback = Feedback.NONE
        self._steps = 0
        self._idle = 0

    @staticmethod
    def _parameter_class(target: Target) -> int:
        classes = [_KIND_CLASS.get(s.kind, _OTHER) for s in target.specs]
        return max(sorted(set(classes)), key=classes.count) if classes else _OTHER

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        super().reset(seed=seed)
        if seed is not None:
            self._rng.seed(seed)
        self._clear()
        self.covered = set(self._executor.import_goals & self._goals)
        return self._observe(), {}

    @property
    def coverage(self) -> float:
        return len(self.covered) / len(self._goals) if self._goals else 1.0

    def step(self, action: int):
        self._steps += 1
        seeds = [args for args, _ in self.accepted]
        args = self._builder.build(Action(action), seeds, self._open_branches())
        reward = self._evaluate(copy.deepcopy(args))
        terminated = len(self.covered) == len(self._goals)
        if terminated:
            reward += COMPLETION_REWARD
        truncated = not terminated and self._steps >= self._budget
        return self._observe(), reward, terminated, truncated, {"coverage": self.coverage}

    def _open_branches(self) -> list[list]:
        """Inputs that evaluated a condition whose other outcome is still missing."""
        missing = self._goals - self.covered
        return [args for branch, args in self._frontier.items() if branch in missing]

    def _evaluate(self, args: list) -> float:
        """Run the call and return the reward without the completion bonus."""
        key = repr(args)
        self._idle += 1
        if key in self._seen:
            self._feedback = Feedback.NO_PROGRESS
            return DUPLICATE_PENALTY
        self._seen.add(key)
        execution = self._executor.call(self._target, args)
        self._feedback = self._classify(execution.outcome)
        if execution.outcome.kind == "limit":
            return LIMIT_PENALTY
        new = (execution.goals & self._goals) - self.covered
        if new and self._executor.call(self._target, args).outcome != execution.outcome:
            return STEP_PENALTY  # non-deterministic, unusable as a regression test
        self.pool.append((args, execution))
        for goal in execution.goals & self._goals:
            if isinstance(goal, tuple):
                self._frontier[goal[0], not goal[1]] = args
        if not new:
            return STEP_PENALTY
        remaining = len(self._goals) - len(self.covered)
        self.covered |= new
        self.accepted.append((args, execution))
        self._feedback = Feedback.PROGRESS
        self._idle = 0
        return STEP_PENALTY + DISCOVERY_REWARD + PROGRESS_REWARD * len(new) / remaining

    @staticmethod
    def _classify(outcome: Outcome) -> Feedback:
        if outcome.kind == "return":
            return Feedback.NO_PROGRESS
        typed = outcome.value in ("TypeError", "AttributeError")
        return Feedback.TYPE_PROBLEM if typed else Feedback.OTHER_ERROR

    def _observe(self) -> np.ndarray:
        level = min(2, int(self.coverage * 3))
        stagnation = sum(self._idle >= limit for limit in (2, 6, 16))
        state = [level, stagnation, self._kind, self._feedback, *self._flags]
        return np.array(state, dtype=np.int64)
