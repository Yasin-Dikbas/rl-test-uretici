"""Action space of the agent: how the next test input is produced."""

from __future__ import annotations

import random
from collections.abc import Callable
from enum import IntEnum

from rltest.core.inputs import InputGenerator
from rltest.core.signatures import TypeSpec


class Action(IntEnum):
    RANDOM = 0
    BOUNDARY = 1
    CONSTANT = 2
    EMPTY = 3
    LARGE = 4
    WRONG_TYPE = 5
    MUTATE_SEED = 6
    CROSSOVER = 7
    CHANGE_TYPE = 8
    STUB = 9
    EXAMPLE = 10
    FRONTIER = 11


class ArgumentBuilder:
    """Strategy table: one method per action that cannot be built value by value."""

    def __init__(
        self,
        specs: tuple[TypeSpec, ...],
        inputs: InputGenerator,
        examples: list[list],
        rng: random.Random,
    ) -> None:
        self._specs = specs
        self._inputs = inputs
        self._examples = examples
        self._rng = rng
        self._simple: dict[Action, Callable] = {
            Action.RANDOM: inputs.random,
            Action.BOUNDARY: inputs.boundary,
            Action.CONSTANT: inputs.constant,
            Action.EMPTY: inputs.empty,
            Action.LARGE: inputs.large,
        }

    def build(self, action: Action, seeds: list[list], frontier: list[list]) -> list:
        """Create one argument list.

        ``seeds`` reached new code before; ``frontier`` inputs evaluate a condition
        of which only one outcome has been seen.
        """
        if not self._specs:
            return []
        if action in self._simple:
            return [self._simple[action](spec) for spec in self._specs]
        if action is Action.WRONG_TYPE:
            return self._replace_one(self._fresh(), lambda _: self._inputs.wrong_type())
        if action is Action.STUB:
            return self._with_stubs()
        if action is Action.EXAMPLE and self._examples:
            return list(self._rng.choice(self._examples))
        if action is Action.FRONTIER:
            return self._mutate(frontier or seeds)
        if action is Action.CHANGE_TYPE:
            base = self._rng.choice(seeds) if seeds else self._fresh()
            return self._replace_one(base, self._inputs.other_type)
        if action is Action.CROSSOVER and seeds:
            return [self._rng.choice(seeds)[i] for i in range(len(self._specs))]
        return self._mutate(seeds)

    def _fresh(self) -> list:
        return [self._inputs.random(spec) for spec in self._specs]

    def _replace_one(self, base: list, change: Callable) -> list:
        args = list(base)
        index = self._rng.randrange(len(args))
        args[index] = change(args[index])
        return args

    def _mutate(self, candidates: list[list]) -> list:
        if not candidates:
            return self._fresh()
        args = list(self._rng.choice(candidates))
        index = self._rng.randrange(len(args))
        for _ in range(self._rng.choice((1, 1, 2, 3))):
            args[index] = self._inputs.mutate(args[index], self._specs[index])
        return args

    def _with_stubs(self) -> list:
        """Objects for parameters of unknown type, ordinary values for the others."""
        args = [
            self._inputs.stub() if spec.kind == "any" else self._inputs.random(spec)
            for spec in self._specs
        ]
        if not any(spec.kind == "any" for spec in self._specs):
            return self._replace_one(args, lambda _: self._inputs.stub())
        return args
