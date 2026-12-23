"""Tests of the two companion games."""

from __future__ import annotations

import os
import random
import socket
import threading

import pytest

os.environ["SDL_VIDEODRIVER"] = "dummy"

import pygame  # noqa: E402
from battleship.board import FLEET, SIZE, Board, InvalidMoveError, Shot  # noqa: E402
from battleship.protocol import Connection  # noqa: E402
from battleship.server import GameServer  # noqa: E402
from maze_mouse.agent import MouseAgent  # noqa: E402
from maze_mouse.app import MazeApp  # noqa: E402
from maze_mouse.maze import Maze, Move  # noqa: E402


def test_ship_is_sunk_after_all_cells_are_hit():
    board = Board()
    board.place("Hücumbot", 0, 0, True)
    assert board.receive(5, 5)[0] is Shot.MISS
    assert board.receive(0, 0)[0] is Shot.HIT
    result, ship = board.receive(0, 1)
    assert result is Shot.SUNK and ship.name == "Hücumbot"


@pytest.mark.parametrize(
    ("row", "column", "horizontal"), [(0, 8, True), (9, 0, False), (-1, 0, True)]
)
def test_ship_must_stay_on_board(row, column, horizontal):
    with pytest.raises(InvalidMoveError):
        Board().place("Muhrip", row, column, horizontal)


def test_overlap_and_repeated_shot_are_rejected():
    board = Board()
    board.place("Amiral", 0, 0, True)
    with pytest.raises(InvalidMoveError):
        board.place("Muhrip", 0, 4, False)
    board.receive(0, 0)
    with pytest.raises(InvalidMoveError):
        board.receive(0, 0)


def test_random_fleet_is_complete():
    board = Board()
    board.place_randomly(random.Random(3))
    assert board.ready
    assert len({c for s in board.ships for c in s.cells}) == sum(FLEET.values())


class Player:
    """Minimal scripted client."""

    def __init__(self, port: int) -> None:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.connection = Connection(sock)
        self._messages = self.connection.messages()

    def wait(self, kind: str) -> dict:
        return next(m for m in self._messages if m["type"] == kind)

    def send_fleet(self) -> None:
        ships = [
            {"name": name, "row": row, "column": 0, "horizontal": True}
            for row, name in enumerate(FLEET)
        ]
        self.connection.send("fleet", ships=ships)

    def fire(self, row: int, column: int) -> str:
        self.connection.send("fire", row=row, column=column)
        return self.wait("shot")["result"]


@pytest.fixture
def server():
    game_server = GameServer("127.0.0.1", 0)
    threading.Thread(target=game_server.serve_forever, daemon=True).start()
    yield game_server
    game_server.close()


@pytest.fixture
def players(server):
    """Two connected players ordered by their player number."""
    pair = [Player(server.port), Player(server.port)]
    pair.sort(key=lambda p: p.wait("joined")["player"])
    yield pair
    for player in pair:
        player.connection.close()


def test_full_network_game_and_rematch(players):
    first, second = players
    for player in players:
        player.send_fleet()
    first.wait("turn")
    fleet_cells = [(row, c) for row, size in enumerate(FLEET.values()) for c in range(size)]
    water = [(row, column) for row in range(5, SIZE) for column in range(SIZE)]
    for index, cell in enumerate(fleet_cells):
        assert first.fire(*cell) in (Shot.HIT, Shot.SUNK)
        if index < len(fleet_cells) - 1:
            second.wait("shot")
            assert second.fire(*water[index]) == Shot.MISS
            first.wait("shot")
    assert first.wait("game_over")["winner"] == 0
    for player in players:
        player.connection.send("rematch")
    assert first.wait("new_game")


def test_server_rejects_cheating_and_garbage(players):
    first, second = players
    first.connection.send("fire", row=0, column=0)
    assert "başlamadı" in first.wait("error")["text"]
    first.connection.send("fleet", ships=[])
    assert "Bütün gemiler" in first.wait("error")["text"]
    for kind in ("fleet", "unknown"):
        first.connection.send(kind)
        assert first.wait("error")["text"] == "Geçersiz mesaj."
    for player in players:
        player.send_fleet()
    second.wait("turn")
    second.connection.send("fire", row=0, column=0)
    assert "Sıra rakipte" in second.wait("error")["text"]


def test_opponent_disconnect_is_reported(players):
    players[0].connection.close()
    assert players[1].wait("opponent_left")


def test_player_who_left_the_queue_is_not_matched(server):
    Player(server.port).connection.close()
    pair = [Player(server.port), Player(server.port)]
    assert {p.wait("joined")["player"] for p in pair} == {0, 1}


@pytest.mark.parametrize("seed", range(5))
def test_mouse_learns_the_shortest_path(seed):
    rng = random.Random(seed)
    maze = Maze.generate(11, rng)
    agent = MouseAgent(maze, rng)
    agent.train(400)
    path = agent.greedy_path()
    assert path[-1] == maze.goal
    assert len(path) - 1 == maze.shortest_path_length()


def test_walls_block_and_are_punished():
    maze = Maze.generate(5, random.Random(0))
    assert maze.step((1, 1), Move.UP) == ((1, 1), -5.0, False)


@pytest.mark.parametrize("size", [4, 3])
def test_invalid_maze_size(size):
    with pytest.raises(ValueError, match="odd number"):
        Maze.generate(size, random.Random(0))


def test_maze_window_survives_every_key():
    app = MazeApp(seed=1)
    for key in ["SPACE", "UP", "UP", "DOWN", "t", "g", "n", "b", "b", "b", "r", "SPACE"]:
        assert app.handle_key(getattr(pygame, f"K_{key}"))
        app.update()
        app.draw()
    assert not app.handle_key(pygame.K_ESCAPE)
