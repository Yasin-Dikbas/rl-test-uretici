"""Newline-delimited JSON messages over TCP."""

from __future__ import annotations

import contextlib
import json
import socket
import threading
from collections.abc import Iterator

DEFAULT_PORT = 5050
MAX_MESSAGE = 8192


class Connection:
    """Thread-safe message channel on top of a socket."""

    def __init__(self, sock: socket.socket) -> None:
        self._socket = sock
        self._lock = threading.Lock()

    def send(self, kind: str, **data) -> None:
        line = json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n"
        with self._lock:
            self._socket.sendall(line.encode("utf-8"))

    def messages(self) -> Iterator[dict]:
        """Yield messages until the peer disconnects; bad lines are skipped."""
        with self._socket.makefile("rb") as stream:
            while line := stream.readline(MAX_MESSAGE):
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and isinstance(message.get("type"), str):
                    yield message

    def alive(self) -> bool:
        """Check whether the peer is still connected without consuming data."""
        self._socket.setblocking(False)
        try:
            return self._socket.recv(1, socket.MSG_PEEK) != b""
        except BlockingIOError:
            return True
        except OSError:
            return False
        finally:
            self._socket.setblocking(True)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._socket.shutdown(socket.SHUT_RDWR)
        self._socket.close()
