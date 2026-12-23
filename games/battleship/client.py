"""Tkinter client: ``python -m battleship.client``."""

from __future__ import annotations

import contextlib
import queue
import socket
import threading
import tkinter as tk
from tkinter import ttk

from battleship.board import FLEET, SIZE, Board, InvalidMoveError, ship_cells
from battleship.protocol import DEFAULT_PORT, Connection

CELL = 34
MARGIN = 24
COLORS = {
    "water": "#dbeafe",
    "ship": "#475569",
    "miss": "#94a3b8",
    "hit": "#f97316",
    "sunk": "#b91c1c",
    "preview": "#86efac",
    "grid": "#93c5fd",
}
LEGEND = "Gri: ıska    Turuncu: isabet    Kırmızı: batan gemi"
PLACING_PHASES = ("offline", "waiting", "placing")


def _receive(connection: Connection, inbox: queue.Queue[dict]) -> None:
    """Network thread; it must not hold references to Tk objects."""
    with contextlib.suppress(OSError, ValueError):
        for message in connection.messages():
            inbox.put(message)
    inbox.put({"type": "disconnected"})


class SeaCanvas(tk.Canvas):
    """Draws one 10x10 sea."""

    def __init__(self, parent: tk.Misc) -> None:
        side = MARGIN + SIZE * CELL + 2
        super().__init__(parent, width=side, height=side, highlightthickness=0)
        self._cells: dict[tuple[int, int], int] = {}
        for i in range(SIZE):
            middle = MARGIN + i * CELL + CELL // 2
            self.create_text(middle, MARGIN // 2, text="ABCDEFGHIJ"[i])
            self.create_text(MARGIN // 2, middle, text=str(i + 1))
        for row in range(SIZE):
            for column in range(SIZE):
                x, y = MARGIN + column * CELL, MARGIN + row * CELL
                self._cells[row, column] = self.create_rectangle(
                    x, y, x + CELL, y + CELL, fill=COLORS["water"], outline=COLORS["grid"]
                )

    def paint(self, cells, color: str) -> None:
        for cell in cells:
            if tuple(cell) in self._cells:
                self.itemconfigure(self._cells[tuple(cell)], fill=COLORS[color])

    def clear(self) -> None:
        self.paint(self._cells, "water")

    @staticmethod
    def locate(event: tk.Event) -> tuple[int, int] | None:
        row, column = (event.y - MARGIN) // CELL, (event.x - MARGIN) // CELL
        return (row, column) if 0 <= row < SIZE and 0 <= column < SIZE else None


class BattleshipClient(tk.Tk):
    """Main window: connect, place the fleet, then shoot."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Amiral Battı")
        self.resizable(False, False)
        self._inbox: queue.Queue[dict] = queue.Queue()
        self._connection: Connection | None = None
        self._player = 0
        self._phase = "offline"
        self._my_turn = False
        self._horizontal = True
        self._board = Board()
        self._buttons: dict[str, ttk.Button] = {}
        self._status = tk.StringVar()
        self._host = tk.StringVar(value="127.0.0.1")
        self._port = tk.StringVar(value=str(DEFAULT_PORT))
        self._build_header()
        self._build_seas()
        self._build_buttons()
        self._reset_fleet()
        self.protocol("WM_DELETE_WINDOW", self._quit)
        self.after(50, self._poll)

    def _build_header(self) -> None:
        header = ttk.Frame(self, padding=10)
        header.grid(sticky="ew")
        ttk.Label(header, text="Sunucu").pack(side="left")
        ttk.Entry(header, textvariable=self._host, width=16).pack(side="left", padx=4)
        ttk.Label(header, text="Port").pack(side="left")
        ttk.Entry(header, textvariable=self._port, width=6).pack(side="left", padx=4)
        self._buttons["connect"] = ttk.Button(header, text="Bağlan", command=self._connect)
        self._buttons["connect"].pack(side="left", padx=4)
        ttk.Label(self, textvariable=self._status, font=("Segoe UI", 12, "bold")).grid(pady=4)

    def _build_seas(self) -> None:
        seas = ttk.Frame(self, padding=10)
        seas.grid()
        ttk.Label(seas, text="Benim denizim").grid(row=0, column=0)
        ttk.Label(seas, text="Rakip denizi").grid(row=0, column=1)
        self._own, self._enemy = SeaCanvas(seas), SeaCanvas(seas)
        self._own.grid(row=1, column=0, padx=8)
        self._enemy.grid(row=1, column=1, padx=8)
        self._own.bind("<Motion>", self._preview)
        self._own.bind("<Button-1>", self._place)
        self._own.bind("<Button-3>", self._rotate_and_preview)
        self._enemy.bind("<Button-1>", self._fire)
        ttk.Label(seas, text=LEGEND).grid(row=2, column=0, columnspan=2, pady=(8, 0))

    def _build_buttons(self) -> None:
        footer = ttk.Frame(self, padding=10)
        footer.grid()
        for key, text, command in (
            ("rotate", "Döndür (sağ tık)", self._rotate),
            ("random", "Rastgele yerleştir", self._randomize),
            ("clear", "Temizle", self._reset_fleet),
            ("ready", "Hazırım", self._send_fleet),
            ("rematch", "Tekrar oyna", self._ask_rematch),
        ):
            self._buttons[key] = ttk.Button(footer, text=text, command=command)
            self._buttons[key].pack(side="left", padx=4)

    # Fleet placement

    @property
    def _placing(self) -> bool:
        return self._phase in PLACING_PHASES

    def _next_ship(self) -> str | None:
        placed = {ship.name for ship in self._board.ships}
        return next((name for name in FLEET if name not in placed), None)

    def _reset_fleet(self) -> None:
        self._board = Board()
        self._refresh()

    def _rotate(self) -> None:
        self._horizontal = not self._horizontal

    def _rotate_and_preview(self, event: tk.Event) -> None:
        self._rotate()
        self._preview(event)

    def _preview(self, event: tk.Event) -> None:
        ship, cell = self._next_ship(), SeaCanvas.locate(event)
        if not ship or not self._placing:
            return
        self._draw_fleet()
        if cell:
            taken = {c for s in self._board.ships for c in s.cells}
            cells = ship_cells(ship, *cell, self._horizontal)
            self._own.paint([c for c in cells if c not in taken], "preview")

    def _place(self, event: tk.Event) -> None:
        ship, cell = self._next_ship(), SeaCanvas.locate(event)
        if not ship or not cell or not self._placing:
            return
        try:
            self._board.place(ship, *cell, self._horizontal)
        except InvalidMoveError as error:
            self._status.set(str(error))
            return
        self._refresh()

    def _randomize(self) -> None:
        self._board.place_randomly()
        self._refresh()

    def _draw_fleet(self) -> None:
        self._own.clear()
        for ship in self._board.ships:
            self._own.paint(ship.cells, "ship")

    def _placing_hint(self) -> str:
        ship = self._next_ship()
        if ship:
            return f"Sıradaki gemi: {ship} ({FLEET[ship]} kare)"
        return {
            "offline": "Filo hazır. Sunucuya bağlan.",
            "waiting": "Filo hazır. Rakip bekleniyor.",
            "placing": "Filo hazır. Hazırım düğmesine bas.",
        }[self._phase]

    def _refresh(self) -> None:
        """Enable only the controls that make sense in the current phase."""
        if self._placing:
            self._draw_fleet()
            self._status.set(self._placing_hint())
        enabled = {
            "connect": self._phase == "offline",
            "rotate": self._placing,
            "random": self._placing,
            "clear": self._placing,
            "ready": self._phase == "placing" and self._next_ship() is None,
            "rematch": self._phase == "over",
        }
        for key, active in enabled.items():
            self._buttons[key].state(["!disabled" if active else "disabled"])

    # Network

    def _connect(self) -> None:
        try:
            address = (self._host.get().strip(), int(self._port.get()))
            sock = socket.create_connection(address, timeout=3)
        except (OSError, ValueError, OverflowError):
            self._status.set("Sunucuya bağlanılamadı. Adresi ve sunucuyu kontrol et.")
            return
        sock.settimeout(None)
        self._connection = Connection(sock)
        self._phase = "waiting"
        self._refresh()
        arguments = (self._connection, self._inbox)
        threading.Thread(target=_receive, args=arguments, daemon=True).start()

    def _send(self, kind: str, **data) -> None:
        try:
            self._connection.send(kind, **data)
        except OSError:
            self._inbox.put({"type": "disconnected"})

    def _send_fleet(self) -> None:
        ships = []
        for ship in self._board.ships:
            (row, column), last = min(ship.cells), max(ship.cells)
            horizontal = row == last[0]
            ships.append(
                {"name": ship.name, "row": row, "column": column, "horizontal": horizontal}
            )
        self._phase = "ready"
        self._refresh()
        self._status.set("Rakibin yerleştirmesi bekleniyor.")
        self._send("fleet", ships=ships)

    def _fire(self, event: tk.Event) -> None:
        cell = SeaCanvas.locate(event)
        if cell and self._phase == "playing" and self._my_turn:
            self._send("fire", row=cell[0], column=cell[1])

    def _ask_rematch(self) -> None:
        self._buttons["rematch"].state(["disabled"])
        self._status.set("Rakibin onayı bekleniyor.")
        self._send("rematch")

    # Incoming messages

    def _poll(self) -> None:
        while not self._inbox.empty():
            message = self._inbox.get()
            handler = getattr(self, f"_on_{message['type']}", None)
            if handler:
                handler(message)
        self.after(50, self._poll)

    def _on_joined(self, message: dict) -> None:
        self._player = message["player"]
        self._phase = "placing"
        self._refresh()

    def _on_turn(self, message: dict) -> None:
        self._phase = "playing"
        self._my_turn = message["player"] == self._player
        self._refresh()
        self._status.set("Sıra sende, ateş et." if self._my_turn else "Sıra rakipte.")

    def _on_shot(self, message: dict) -> None:
        sea = self._enemy if message["player"] == self._player else self._own
        sea.paint([(message["row"], message["column"])], message["result"])
        sea.paint(message["cells"], "sunk")

    def _on_game_over(self, message: dict) -> None:
        self._phase = "over"
        self._refresh()
        self._status.set("Kazandın!" if message["winner"] == self._player else "Kaybettin.")

    def _on_new_game(self, _message: dict) -> None:
        self._phase = "placing"
        self._enemy.clear()
        self._reset_fleet()

    def _on_error(self, message: dict) -> None:
        self._status.set(message["text"])

    def _on_opponent_left(self, _message: dict) -> None:
        self._go_offline("Rakip oyundan ayrıldı. Yeniden bağlanabilirsin.")

    def _on_disconnected(self, _message: dict) -> None:
        if self._phase != "offline":
            self._go_offline("Sunucu bağlantısı kesildi.")

    def _go_offline(self, text: str) -> None:
        if self._connection:
            self._connection.close()
        self._connection = None
        self._phase = "offline"
        self._enemy.clear()
        self._reset_fleet()
        self._status.set(text)

    def _quit(self) -> None:
        if self._connection:
            self._connection.close()
        self.destroy()


if __name__ == "__main__":
    BattleshipClient().mainloop()
