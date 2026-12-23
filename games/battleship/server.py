"""Authoritative game server: ``python -m battleship.server [port]``.

The server keeps both boards, so a modified client cannot cheat.
"""

from __future__ import annotations

import contextlib
import socket
import sys
import threading

from battleship.board import Board, InvalidMoveError
from battleship.protocol import DEFAULT_PORT, Connection


class Match:
    """State of one game between two connected players."""

    def __init__(self, connections: list[Connection]) -> None:
        self._connections = connections
        self._boards = [Board(), Board()]
        self._rematch = [False, False]
        self._turn = 0
        self._starter = 0
        self._running = False
        self._lock = threading.Lock()
        self._finished = False

    def start(self) -> None:
        for player in range(2):
            threading.Thread(target=self._listen, args=(player,), daemon=True).start()

    def _listen(self, player: int) -> None:
        connection = self._connections[player]
        with contextlib.suppress(OSError):
            connection.send("joined", player=player)
            for message in connection.messages():
                with self._lock:
                    self._handle(player, message)
        self._leave(player)

    def _leave(self, player: int) -> None:
        with self._lock:
            if self._finished:
                return
            self._finished = True
        with contextlib.suppress(OSError):
            self._connections[1 - player].send("opponent_left")
        for connection in self._connections:
            connection.close()

    def _handle(self, player: int, message: dict) -> None:
        handlers = {"fleet": self._on_fleet, "fire": self._on_fire, "rematch": self._on_rematch}
        try:
            handlers[message["type"]](player, message)
        except InvalidMoveError as error:
            self._connections[player].send("error", text=str(error))
        except (KeyError, TypeError, ValueError):
            self._connections[player].send("error", text="Geçersiz mesaj.")

    def _on_fleet(self, player: int, message: dict) -> None:
        if self._boards[player].ready:
            raise InvalidMoveError("Filo zaten yerleştirildi.")
        board = Board()
        for ship in message["ships"]:
            row, column = int(ship["row"]), int(ship["column"])
            board.place(ship["name"], row, column, bool(ship["horizontal"]))
        if not board.ready:
            raise InvalidMoveError("Bütün gemiler yerleştirilmeli.")
        self._boards[player] = board
        if all(b.ready for b in self._boards):
            self._running = True
            self._turn = self._starter
            self._broadcast("turn", player=self._turn)

    def _on_fire(self, player: int, message: dict) -> None:
        if not self._running:
            raise InvalidMoveError("Oyun henüz başlamadı.")
        if player != self._turn:
            raise InvalidMoveError("Sıra rakipte.")
        row, column = int(message["row"]), int(message["column"])
        target = self._boards[1 - player]
        shot, ship = target.receive(row, column)
        cells = sorted(ship.cells) if ship else []
        self._broadcast(
            "shot", player=player, row=row, column=column, result=shot.value, cells=cells
        )
        if target.defeated:
            self._running = False
            self._broadcast("game_over", winner=player)
        else:
            self._turn = 1 - player
            self._broadcast("turn", player=self._turn)

    def _on_rematch(self, player: int, _message: dict) -> None:
        if self._running or not all(b.ready for b in self._boards):
            raise InvalidMoveError("Oyun henüz bitmedi.")
        self._rematch[player] = True
        if all(self._rematch):
            self._rematch = [False, False]
            self._boards = [Board(), Board()]
            self._starter = 1 - self._starter
            self._broadcast("new_game")

    def _broadcast(self, kind: str, **data) -> None:
        for connection in self._connections:
            connection.send(kind, **data)


class GameServer:
    """Accepts players and pairs them two by two."""

    def __init__(self, host: str = "0.0.0.0", port: int = DEFAULT_PORT) -> None:
        self._socket = socket.create_server((host, port))
        self.port = self._socket.getsockname()[1]

    def serve_forever(self) -> None:
        waiting: list[Connection] = []
        while True:
            try:
                client, _ = self._socket.accept()
            except OSError:
                return  # the server was closed
            # Players who closed their window while waiting are dropped.
            waiting = [c for c in waiting if c.alive()]
            waiting.append(Connection(client))
            if len(waiting) == 2:
                Match(waiting).start()
                waiting = []

    def close(self) -> None:
        self._socket.close()


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    server = GameServer(port=port)
    print(f"Sunucu {server.port} portunda bekliyor. Durdurmak için Ctrl+C.")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with contextlib.suppress(KeyboardInterrupt):
        while True:
            threading.Event().wait(1)
    server.close()


if __name__ == "__main__":
    main()
