"""Loads a program and runs single calls while measuring coverage."""

from __future__ import annotations

import ast
import builtins
import contextlib
import copy
import io
import itertools
import re
import types
from collections.abc import Callable
from dataclasses import dataclass

from rltest.core.signatures import Target
from rltest.core.source_map import SourceMap
from rltest.core.tracer import IMPORT_SECONDS, CoverageTracer, StepLimitExceeded

FAKE_INPUT = "1"
Loader = Callable[[types.CodeType], types.ModuleType]
_MAX_TEXT = 20_000
_ADDRESS = re.compile(r" at 0x[0-9A-Fa-f]+")


@dataclass(frozen=True)
class Outcome:
    """Observable behaviour of one call, used as regression oracle."""

    kind: str  # "return", "raise" or "limit"
    value: str = ""
    literal: bool = False
    stdout: str = ""
    changed_args: str = ""


@dataclass(frozen=True)
class Execution:
    outcome: Outcome
    goals: frozenset


def load_module(code: types.CodeType) -> types.ModuleType:
    module = types.ModuleType("program")
    module.__file__ = code.co_filename
    exec(code, module.__dict__)  # runs inside the sandbox process only
    return module


def _is_literal(value) -> bool:
    try:
        restored = ast.literal_eval(repr(value))
        return type(restored) is type(value) and bool(restored == value)
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return False


class Executor:
    """Executes calls against one (possibly mutated) version of a program."""

    def __init__(
        self,
        source_map: SourceMap,
        filename: str,
        step_limit: int,
        tree: ast.Module | None = None,
        load: Loader = load_module,
        guarded: str = "",
    ) -> None:
        self.tracer = CoverageTracer(source_map, filename, step_limit, guarded)
        self.tracer.restart_limits(IMPORT_SECONDS)
        code = compile(tree or source_map.tree, filename, "exec")
        with _quiet(), self.tracer:
            self.module = load(code)
        self.import_goals = frozenset(self.tracer.goals)

    def call(self, target: Target, args: list) -> Execution:
        self.tracer.reset()
        arguments = copy.deepcopy(args)
        before = repr(arguments)
        with _quiet() as output:
            try:
                with self.tracer:
                    result = self._invoke(target, arguments)
                    if isinstance(result, types.GeneratorType):
                        result = list(itertools.islice(result, 100))
            except (StepLimitExceeded, MemoryError):
                outcome = Outcome("limit")
            except BaseException as error:  # any failure is a valid observation
                outcome = Outcome("raise", type(error).__name__, stdout=output.getvalue())
            else:
                outcome = self._describe(result, output.getvalue(), arguments, before)
        return Execution(outcome, frozenset(self.tracer.goals))

    def _invoke(self, target: Target, arguments: list):
        if not target.owner:
            return getattr(self.module, target.name)(*arguments)
        if target.on_class:
            return getattr(getattr(self.module, target.owner), target.name)(*arguments)
        split = len(target.ctor_params)
        instance = getattr(self.module, target.owner)(*arguments[:split])
        return getattr(instance, target.name)(*arguments[split:])

    @staticmethod
    def _describe(result, stdout: str, arguments: list, before: str) -> Outcome:
        try:
            after, text = repr(arguments), repr(result)
        except Exception:  # e.g. integers beyond the printable size
            return Outcome("limit")
        if len(text) + len(after) + len(stdout) > _MAX_TEXT:
            return Outcome("limit")
        changed = after if after != before else ""
        literal = _is_literal(result)
        return Outcome("return", _ADDRESS.sub("", text), literal, stdout, changed)


@contextlib.contextmanager
def _quiet():
    """Capture output and replace ``input`` so programs never block."""
    original = builtins.input
    builtins.input = lambda *_args: FAKE_INPUT
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            yield buffer
    finally:
        builtins.input = original
