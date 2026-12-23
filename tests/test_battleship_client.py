"""Drives two real game windows over a local connection."""

from __future__ import annotations

import gc
import threading
import time
import weakref
from types import SimpleNamespace

import pytest
from battleship.board import SIZE
from battleship.client import CELL, MARGIN, BattleshipClient
from battleship.server import GameServer


def click_at(row: int, column: int) -> SimpleNamespace:
    return SimpleNamespace(x=MARGIN + column * CELL + 5, y=MARGIN + row * CELL + 5)


def pump(windows: list[BattleshipClient], condition) -> None:
    """Process window events until the condition holds."""
    deadline = time.time() + 5
    while not condition():
        assert time.time() < deadline, "The expected state was not reached."
        for window in windows:
            window.update()
        time.sleep(0.005)


@pytest.fixture(scope="module")
def shared_windows():
    """Windows are reused: opening many Tk interpreters in one process is unreliable."""
    server = GameServer("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pair = [BattleshipClient(), BattleshipClient()]
    yield server, pair
    server.close()
    references = [weakref.ref(window) for window in pair]
    while pair:
        pair.pop()._quit()
    # Tk objects must be freed in the main thread, not later by another test's thread.
    gc.collect()
    assert not any(reference() for reference in references)


@pytest.fixture
def windows(shared_windows):
    server, pair = shared_windows
    for window in pair:
        window._go_offline("")
        window._port.set(str(server.port))
    return pair


def test_connection_failure_is_explained(windows):
    windows[0]._port.set("abc")
    windows[0]._connect()
    assert "bağlanılamadı" in windows[0]._status.get()


def test_ships_are_placed_with_the_mouse(windows):
    window = windows[0]
    for row in range(5):
        window._preview(click_at(row, 0))
        window._place(click_at(row, 0))
    assert window._board.ready
    window._reset_fleet()
    window._rotate_and_preview(click_at(0, 0))
    window._place(click_at(8, 0))
    assert "taşıyor" in window._status.get()


def test_complete_game_rematch_and_disconnect(windows):
    first, second = windows
    for window in windows:
        window._connect()
    pump(windows, lambda: all(w._phase == "placing" for w in windows))
    for window in windows:
        window._randomize()
        window._send_fleet()
    pump(windows, lambda: all(w._phase == "playing" for w in windows))

    cells = [(row, column) for row in range(SIZE) for column in range(SIZE)]
    remaining = {id(w): list(cells) for w in windows}
    while all(w._phase == "playing" for w in windows):  # one window hears of the end first
        pump(windows, lambda: first._my_turn != second._my_turn)
        shooter = first if first._my_turn else second
        shooter._fire(click_at(*remaining[id(shooter)].pop()))
        pump(windows, lambda s=shooter: not s._my_turn or s._phase == "over")
    pump(windows, lambda: all(w._phase == "over" for w in windows))
    assert {w._status.get() for w in windows} == {"Kazandın!", "Kaybettin."}

    for window in windows:
        window._ask_rematch()
    pump(windows, lambda: all(w._phase == "placing" for w in windows))
    second._connection.close()
    pump(windows, lambda: first._phase == "offline")
    assert "ayrıldı" in first._status.get() or "kesildi" in first._status.get()
