"""Pygame window: ``python -m maze_mouse.app``."""

from __future__ import annotations

import os
import random

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

from maze_mouse.agent import MouseAgent  # noqa: E402
from maze_mouse.maze import Maze  # noqa: E402

SIZES = (11, 15, 21)
BOARD = 630
PANEL = 300
SPEEDS = (1, 5, 50, 500)
BACKGROUND, WALL, FLOOR = (248, 250, 252), (51, 65, 85), (255, 255, 255)
INK, ACCENT, PATH = (30, 41, 59), (37, 99, 235), (34, 197, 94)
FUR, PINK, CHEESE, CHEESE_EDGE = (100, 116, 139), (244, 164, 180), (250, 204, 21), (161, 98, 7)
HELP = (
    "Boşluk: başlat / duraklat",
    "Yukarı / Aşağı: hız",
    "T: 300 bölüm hızlı eğit",
    "G: öğrenilen yolu göster",
    "N: yeni labirent",
    "B: labirent boyutu",
    "R: öğrenmeyi sıfırla",
    "Esc: çıkış",
)


class MazeApp:
    """Shows the mouse while it learns."""

    def __init__(self, seed: int | None = None) -> None:
        pygame.init()
        pygame.display.set_caption("Labirent ve Fare (Q-Learning)")
        self.screen = pygame.display.set_mode((BOARD + PANEL, BOARD))
        self._font = pygame.font.SysFont("segoeui", 17)
        self._title = pygame.font.SysFont("segoeui", 22, bold=True)
        self._rng = random.Random(seed)
        self._size_index = 0
        self.speed = 0
        self.running = False
        self._commands = {
            pygame.K_SPACE: self._toggle,
            pygame.K_UP: lambda: self._change_speed(1),
            pygame.K_DOWN: lambda: self._change_speed(-1),
            pygame.K_t: self._fast_train,
            pygame.K_g: self._show_path,
            pygame.K_n: self.new_maze,
            pygame.K_b: self._next_size,
            pygame.K_r: self.reset_learning,
        }
        self.new_maze()

    def new_maze(self) -> None:
        self.maze = Maze.generate(SIZES[self._size_index], self._rng)
        self.shortest = self.maze.shortest_path_length()
        self.reset_learning()

    def reset_learning(self) -> None:
        self.agent = MouseAgent(self.maze, self._rng)
        self.path: list = []

    def _toggle(self) -> None:
        self.running = not self.running
        self.path = []

    def _change_speed(self, change: int) -> None:
        self.speed = min(max(self.speed + change, 0), len(SPEEDS) - 1)

    def _fast_train(self) -> None:
        self.agent.train(300)
        self._show_path()

    def _show_path(self) -> None:
        self.running = False
        self.path = self.agent.greedy_path()

    def _next_size(self) -> None:
        self._size_index = (self._size_index + 1) % len(SIZES)
        self.new_maze()

    def handle_key(self, key: int) -> bool:
        """Return False when the application should close."""
        if key == pygame.K_ESCAPE:
            return False
        if key in self._commands:
            self._commands[key]()
        return True

    def update(self) -> None:
        if self.running:
            for _ in range(SPEEDS[self.speed]):
                self.agent.learn_step()

    def draw(self) -> None:
        self.screen.fill(BACKGROUND)
        cell = BOARD // self.maze.size
        for row in range(self.maze.size):
            for column in range(self.maze.size):
                area = (column * cell, row * cell, cell, cell)
                pygame.draw.rect(self.screen, self._cell_color(row, column), area)
        if len(self.path) > 1:
            points = [self._center(c, cell) for c in self.path]
            pygame.draw.lines(self.screen, PATH, False, points, max(3, cell // 6))
        self._draw_cheese(*self._center(self.maze.goal, cell), cell // 3)
        self._draw_mouse(*self._center(self.agent.cell, cell), cell // 3)
        self._draw_panel()
        pygame.display.flip()

    @staticmethod
    def _center(position: tuple[int, int], cell: int) -> tuple[int, int]:
        return position[1] * cell + cell // 2, position[0] * cell + cell // 2

    def _cell_color(self, row: int, column: int) -> tuple[int, ...]:
        """Cells become bluer as their learned value grows."""
        if (row, column) in self.maze.walls:
            return WALL
        values = self.agent.q.get((row, column), [0.0])
        level = min(max(max(values) / 100, 0.0), 1.0) * 0.45
        return tuple(int(f - (f - a) * level) for f, a in zip(FLOOR, ACCENT, strict=True))

    def _draw_cheese(self, x: int, y: int, r: int) -> None:
        points = [(x - r, y + r), (x + r, y + r), (x + r, y - r // 2)]
        pygame.draw.polygon(self.screen, CHEESE, points)
        pygame.draw.polygon(self.screen, CHEESE_EDGE, points, 2)

    def _draw_mouse(self, x: int, y: int, r: int) -> None:
        pygame.draw.line(self.screen, PINK, (x, y), (x - r - r // 2, y + r // 2), 3)
        for side in (-1, 1):
            pygame.draw.circle(self.screen, PINK, (x + side * r // 2, y - r // 2), r // 2)
        pygame.draw.circle(self.screen, FUR, (x, y), int(r * 0.8))
        for side in (-1, 1):
            pygame.draw.circle(self.screen, INK, (x + side * r // 3, y - r // 8), max(2, r // 7))

    def _learned_text(self) -> str:
        if not self.path:
            return "-"
        reached = self.path[-1] == self.maze.goal
        return f"{len(self.path) - 1} adım" if reached else "henüz yok"

    def _draw_panel(self) -> None:
        agent = self.agent
        lines = (
            f"Durum: {'öğreniyor' if self.running else 'duraklatıldı'}",
            f"Bölüm: {agent.episode}",
            f"Adım: {agent.steps}",
            f"Son bölüm: {agent.history[-1] if agent.history else '-'} adım",
            f"Keşif oranı: {agent.epsilon:.2f}",
            f"Hız: {SPEEDS[self.speed]}x",
            f"En kısa yol: {self.shortest} adım",
            f"Öğrenilen yol: {self._learned_text()}",
            "",
            *HELP,
        )
        x, y = BOARD + 20, 20
        self.screen.blit(self._title.render("Labirent ve Fare", True, ACCENT), (x, y))
        for line in lines:
            y += 30
            self.screen.blit(self._font.render(line, True, INK), (x, y + 10))

    def run(self) -> None:
        clock = pygame.time.Clock()
        active = True
        while active:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    active = False
                elif event.type == pygame.KEYDOWN:
                    active = self.handle_key(event.key) and active
            self.update()
            self.draw()
            clock.tick(30)
        pygame.quit()


if __name__ == "__main__":
    MazeApp().run()
