"""Maze world: generation, movement and rewards."""

from __future__ import annotations

import random
from collections import deque
from enum import IntEnum

Cell = tuple[int, int]

GOAL_REWARD = 100.0
WALL_PENALTY = -5.0
STEP_PENALTY = -1.0


class Move(IntEnum):
    UP = 0
    DOWN = 1
    LEFT = 2
    RIGHT = 3


DELTAS = {Move.UP: (-1, 0), Move.DOWN: (1, 0), Move.LEFT: (0, -1), Move.RIGHT: (0, 1)}


class Maze:
    """Grid of walls with a mouse start cell and a cheese cell."""

    def __init__(self, walls: set[Cell], size: int, start: Cell, goal: Cell) -> None:
        self.walls = walls
        self.size = size
        self.start = start
        self.goal = goal

    @classmethod
    def generate(cls, size: int, rng: random.Random, extra_openings: float = 0.08) -> Maze:
        """Depth-first generation; a few extra openings create alternative routes."""
        if size < 5 or size % 2 == 0:
            raise ValueError("Maze size must be an odd number of at least 5.")
        walls = {(r, c) for r in range(size) for c in range(size)}
        walls.discard((1, 1))
        stack = [(1, 1)]
        while stack:
            row, column = stack[-1]
            options = [
                (dr, dc)
                for dr, dc in DELTAS.values()
                if 0 < row + 2 * dr < size
                and 0 < column + 2 * dc < size
                and (row + 2 * dr, column + 2 * dc) in walls
            ]
            if not options:
                stack.pop()
                continue
            dr, dc = rng.choice(options)
            walls -= {(row + dr, column + dc), (row + 2 * dr, column + 2 * dc)}
            stack.append((row + 2 * dr, column + 2 * dc))
        inner = [w for w in sorted(walls) if 0 < w[0] < size - 1 and 0 < w[1] < size - 1]
        walls -= set(rng.sample(inner, int(len(inner) * extra_openings)))
        return cls(walls, size, (1, 1), (size - 2, size - 2))

    def step(self, cell: Cell, move: Move) -> tuple[Cell, float, bool]:
        """Return (next cell, reward, finished)."""
        target = (cell[0] + DELTAS[move][0], cell[1] + DELTAS[move][1])
        if target in self.walls:
            return cell, WALL_PENALTY, False
        if target == self.goal:
            return target, GOAL_REWARD, True
        return target, STEP_PENALTY, False

    def shortest_path_length(self) -> int:
        """Breadth-first search; reference value for the learned policy."""
        distances = {self.start: 0}
        pending = deque([self.start])
        while pending:
            cell = pending.popleft()
            for dr, dc in DELTAS.values():
                neighbour = (cell[0] + dr, cell[1] + dc)
                if neighbour not in self.walls and neighbour not in distances:
                    distances[neighbour] = distances[cell] + 1
                    pending.append(neighbour)
        return distances[self.goal]
