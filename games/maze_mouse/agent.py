"""Q-learning mouse."""

from __future__ import annotations

import random
from collections import defaultdict

from maze_mouse.maze import Cell, Maze, Move

MIN_EPSILON = 0.02


class MouseAgent:
    """Learns action values for every cell by trial and error."""

    def __init__(
        self,
        maze: Maze,
        rng: random.Random,
        alpha: float = 0.3,
        gamma: float = 0.95,
        epsilon_decay: float = 0.985,
    ) -> None:
        self._maze = maze
        self._rng = rng
        self._alpha = alpha
        self._gamma = gamma
        self._decay = epsilon_decay
        self.epsilon = 1.0
        self.q: dict[Cell, list[float]] = defaultdict(lambda: [0.0] * len(Move))
        self.episode = 1
        self.history: list[int] = []
        self.cell = maze.start
        self.steps = 0

    @property
    def step_limit(self) -> int:
        return self._maze.size**2 * 4

    def best_move(self, cell: Cell) -> Move:
        values = self.q[cell]
        return Move(values.index(max(values)))

    def learn_step(self) -> None:
        """One epsilon-greedy move followed by a Bellman update."""
        if self._rng.random() < self.epsilon:
            move = Move(self._rng.randrange(len(Move)))
        else:
            move = self.best_move(self.cell)
        target, reward, finished = self._maze.step(self.cell, move)
        future = 0.0 if finished else self._gamma * max(self.q[target])
        self.q[self.cell][move] += self._alpha * (reward + future - self.q[self.cell][move])
        self.cell = target
        self.steps += 1
        if finished or self.steps >= self.step_limit:
            self._finish_episode()

    def _finish_episode(self) -> None:
        self.history.append(self.steps)
        self.episode += 1
        self.epsilon = max(MIN_EPSILON, self.epsilon * self._decay)
        self.cell = self._maze.start
        self.steps = 0

    def train(self, episodes: int) -> None:
        last = self.episode + episodes
        while self.episode < last:
            self.learn_step()

    def greedy_path(self) -> list[Cell]:
        """Path of the learned policy; stops when it starts to repeat itself."""
        cell = self._maze.start
        path = [cell]
        while cell != self._maze.goal:
            cell, _, _ = self._maze.step(cell, self.best_move(cell))
            if cell in path:
                break
            path.append(cell)
        return path
