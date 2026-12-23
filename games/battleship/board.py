"""Rules of the game, independent of network and user interface."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import StrEnum

SIZE = 10
FLEET = {"Amiral": 5, "Kruvazör": 4, "Muhrip": 3, "Denizaltı": 3, "Hücumbot": 2}

Cell = tuple[int, int]


class Shot(StrEnum):
    MISS = "miss"
    HIT = "hit"
    SUNK = "sunk"


class InvalidMoveError(ValueError):
    """The requested placement or shot breaks a rule."""


@dataclass
class Ship:
    name: str
    cells: frozenset[Cell]
    hits: set[Cell] = field(default_factory=set)

    @property
    def sunk(self) -> bool:
        return self.hits == self.cells


def ship_cells(name: str, row: int, column: int, horizontal: bool) -> list[Cell]:
    offsets = range(FLEET[name])
    return [(row, column + i) if horizontal else (row + i, column) for i in offsets]


class Board:
    """One player's sea."""

    def __init__(self) -> None:
        self.ships: list[Ship] = []
        self.shots: set[Cell] = set()

    def place(self, name: str, row: int, column: int, horizontal: bool) -> Ship:
        if name not in FLEET:
            raise InvalidMoveError("Bilinmeyen gemi.")
        if any(ship.name == name for ship in self.ships):
            raise InvalidMoveError("Bu gemi zaten yerleştirildi.")
        cells = frozenset(ship_cells(name, row, column, horizontal))
        if not all(0 <= r < SIZE and 0 <= c < SIZE for r, c in cells):
            raise InvalidMoveError("Gemi tahtanın dışına taşıyor.")
        if any(cells & ship.cells for ship in self.ships):
            raise InvalidMoveError("Gemiler üst üste gelemez.")
        ship = Ship(name, cells)
        self.ships.append(ship)
        return ship

    def place_randomly(self, rng: random.Random | None = None) -> None:
        """Replace the current fleet with a random legal one."""
        rng = rng or random.Random()
        self.ships.clear()
        while not self.ready:
            name = list(FLEET)[len(self.ships)]
            try:
                self.place(name, rng.randrange(SIZE), rng.randrange(SIZE), rng.random() < 0.5)
            except InvalidMoveError:
                continue

    def receive(self, row: int, column: int) -> tuple[Shot, Ship | None]:
        """Apply an enemy shot; the ship is returned only when it sinks."""
        if not (0 <= row < SIZE and 0 <= column < SIZE):
            raise InvalidMoveError("Atış tahtanın dışında.")
        if (row, column) in self.shots:
            raise InvalidMoveError("Bu kareye zaten atış yapıldı.")
        self.shots.add((row, column))
        for ship in self.ships:
            if (row, column) in ship.cells:
                ship.hits.add((row, column))
                return (Shot.SUNK, ship) if ship.sunk else (Shot.HIT, None)
        return Shot.MISS, None

    @property
    def ready(self) -> bool:
        return len(self.ships) == len(FLEET)

    @property
    def defeated(self) -> bool:
        return self.ready and all(ship.sunk for ship in self.ships)
