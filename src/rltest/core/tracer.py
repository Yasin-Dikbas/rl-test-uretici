"""Line and branch coverage tracer written on top of ``sys.settrace``."""

from __future__ import annotations

import sys
import time
from types import FrameType

from rltest.core.source_map import Branch, SourceMap

_CALL_SECONDS = 1.0
IMPORT_SECONDS = 30.0  # large libraries need several seconds


class StepLimitExceeded(BaseException):  # noqa: N818 - must not be caught by ``except Exception``
    """Raised inside the traced program when it runs for too many steps or too long."""


class CoverageTracer:
    """Context manager that records which lines and branches of one file run."""

    def __init__(
        self, source_map: SourceMap, filename: str, step_limit: int, guarded: str = ""
    ) -> None:
        self._map = source_map
        self._filename = filename
        self._step_limit = step_limit
        self._guarded = guarded  # other files below this folder only count as steps
        self._previous: dict[int, int | None] = {}
        self._outer = None
        self._deadline = 0.0
        self.restart_limits()
        self.lines: set[int] = set()
        self.branches: set[Branch] = set()

    def restart_limits(self, seconds: float = _CALL_SECONDS) -> None:
        self.steps = 0
        self._deadline = time.perf_counter() + seconds

    def reset(self) -> None:
        self.restart_limits()
        self.lines = set()
        self.branches = set()
        self._previous.clear()

    def __enter__(self) -> CoverageTracer:
        self._outer = sys.gettrace()
        self.resume()
        return self

    def resume(self) -> None:
        """Start tracing; Python stops it whenever the step limit is raised."""
        sys.settrace(self._trace_call)

    def __exit__(self, *_exc) -> None:
        sys.settrace(self._outer)

    @property
    def goals(self) -> set:
        return self.lines | self.branches

    def _trace_call(self, frame: FrameType, _event: str, _arg):
        if frame.f_code.co_filename != self._filename:
            guarded = self._guarded and frame.f_code.co_filename.startswith(self._guarded)
            return self._trace_steps if guarded else None
        self._previous[id(frame)] = None
        return self._trace_local

    def _count_step(self) -> None:
        self.steps += 1
        if self.steps > self._step_limit or time.perf_counter() > self._deadline:
            raise StepLimitExceeded

    def _trace_steps(self, _frame: FrameType, event: str, _arg):
        """Stops endless loops in the other modules of a project."""
        if event == "line":
            self._count_step()
        return self._trace_steps

    def _trace_local(self, frame: FrameType, event: str, arg):
        key = id(frame)
        if event == "line":
            self._count_step()
            self._on_line(key, frame.f_lineno)
        elif event == "exception":
            loop_finished = arg[0] is StopIteration and self._previous.get(key) in self._map.loops
            if not loop_finished:
                self._previous[key] = None
        elif event == "return":
            self._record_branch(self._previous.pop(key, None), None)
        return self._trace_local

    def _on_line(self, key: int, physical_line: int) -> None:
        line = self._map.owner.get(physical_line)
        if line is None:
            return
        previous = self._previous.get(key)
        if line != previous:
            self._record_branch(previous, line)
        self.lines.add(line)
        self._previous[key] = line

    def _record_branch(self, source: int | None, destination: int | None) -> None:
        if source in self._map.body_start:
            self.branches.add((source, destination == self._map.body_start[source]))
