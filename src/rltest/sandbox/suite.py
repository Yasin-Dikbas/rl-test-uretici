"""Runs a pytest suite inside the sandbox with the project's own tracer."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import os
import sys
import textwrap
import types
from pathlib import Path

import pytest

from rltest.core.executor import Loader, load_module
from rltest.core.source_map import SourceMap
from rltest.core.tracer import IMPORT_SECONDS, CoverageTracer
from rltest.domain.models import CoverageSummary, SuiteResult

_TEST_MODULE = "test_suite_under_run"
_IMPORT_ALL = "from program import *\n"


class _Recorder:
    """Pytest plugin: counts results and resets the step limit per test."""

    def __init__(self, tracer: CoverageTracer) -> None:
        self._tracer = tracer
        self.collected = 0
        self.passed = 0
        self.duration = 0.0
        self.errors: list[str] = []

    def pytest_collection_modifyitems(self, items) -> None:
        self.collected = len(items)

    def pytest_collectreport(self, report) -> None:
        if report.failed:
            self.errors.append(str(report.longrepr)[-600:])

    def pytest_runtest_setup(self) -> None:
        self._tracer.restart_limits()
        self._tracer.resume()

    def pytest_runtest_logreport(self, report) -> None:
        if report.when == "call":
            self.duration += report.duration
        if report.when == "call" and report.passed:
            self.passed += 1
        elif report.failed:
            self.errors.append(f"{report.nodeid.split('::', 1)[-1]}: {str(report.longrepr)[-400:]}")


def prepare_test_code(test_code: str, entry_point: str, prefix: str = _IMPORT_ALL) -> str:
    """Make loose snippets (``check`` functions, plain asserts) collectable."""
    tree = ast.parse(test_code)
    names = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    if "from __future__" in test_code:
        prefix = ""
    if "check" in names and entry_point:
        return f"{prefix}{test_code}\n\ndef test_reference():\n    check({entry_point})\n"
    if any(isinstance(n, ast.ClassDef) for n in tree.body) or any(
        name.startswith("test") for name in names
    ):
        return prefix + test_code
    if not tree.body:
        return test_code
    return f"{prefix}\ndef test_script():\n{textwrap.indent(test_code, '    ')}\n"


def _missing_modules(test_code: str) -> set[str]:
    """Imports that are not installed; they are treated as the program itself."""
    names = set()
    for node in ast.walk(ast.parse(test_code)):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
    missing = set()
    for name in names:
        root = name.partition(".")[0]
        if root not in sys.modules and importlib.util.find_spec(root) is None:
            missing.add(name)
    return missing


def _alias(module: types.ModuleType, names: set[str]) -> None:
    """Register the loaded program under every name the tests may import."""
    for name in names:
        parts = name.split(".")
        for depth in range(1, len(parts)):
            parent = ".".join(parts[:depth])
            sys.modules.setdefault(parent, types.ModuleType(parent)).__path__ = []
        sys.modules[name] = module


class SuiteRunner:
    """Runs one test file against a program or one of its mutants."""

    _extra_options: tuple[str, ...] = ()

    def __init__(
        self,
        source_map: SourceMap,
        filename: str,
        module_name: str,
        step_limit: int,
        load: Loader = load_module,
        guarded: str = "",
    ) -> None:
        self._map = source_map
        self._filename = filename
        self._step_limit = step_limit
        self._load = load
        self._guarded = guarded
        self._names = {module_name, "program"}

    def _test_files(self, tests: str) -> list[str]:
        """Write the test code and return the files pytest has to run."""
        path = Path(f"{_TEST_MODULE}.py")
        path.write_text(tests, encoding="utf-8")
        sys.modules.pop(_TEST_MODULE, None)
        return [str(path)]

    def _import_program(self, code: types.CodeType, tests: str) -> None:
        self._names |= _missing_modules(tests)
        _alias(self._load(code), self._names)

    def run(self, tests, tree: ast.Module | None = None) -> SuiteResult:
        tracer = CoverageTracer(self._map, self._filename, self._step_limit, self._guarded)
        recorder = _Recorder(tracer)
        paths = self._test_files(tests)
        code = compile(tree or self._map.tree, self._filename, "exec")
        folder = os.getcwd()  # pytest must not scan the shared temp folder
        options = [
            "-q",
            "-p",
            "no:cacheprovider",
            "--rootdir",
            folder,
            "--confcutdir",
            folder,
            "-c",
            os.devnull,
            *self._extra_options,
        ]
        if tree:
            options.append("-x")
        silence = io.StringIO()
        with contextlib.redirect_stdout(silence), contextlib.redirect_stderr(silence), tracer:
            tracer.restart_limits(IMPORT_SECONDS)
            self._import_program(code, tests)
            tracer.restart_limits(IMPORT_SECONDS)  # pytest now imports the test files
            exit_code = pytest.main([*options, *paths], plugins=[recorder])
        if not recorder.collected and not recorder.errors:
            recorder.errors.append(f"pytest exit code {exit_code}: {silence.getvalue()[-1500:]}")
        return SuiteResult(
            coverage=summarize(self._map, tracer.lines, tracer.branches),
            test_count=recorder.collected,
            passed=recorder.passed,
            compilation_rate=100.0 if recorder.collected else 0.0,
            execution_ms=round(recorder.duration * 1000, 3),
            errors=recorder.errors[:10],
        )

    def kills(self, tests, tree: ast.Module) -> bool:
        """A mutant is killed when the suite no longer passes completely."""
        try:
            result = self.run(tests, tree)
        except BaseException:  # the mutant breaks at import time
            return True
        return bool(result.errors) or result.passed < result.test_count


def summarize(source_map: SourceMap, lines: set[int], branches: set) -> CoverageSummary:
    covered = source_map.statements & lines
    return CoverageSummary(
        total_lines=len(source_map.statements),
        covered_lines=sorted(covered),
        missed_lines=sorted(source_map.statements - covered),
        total_branches=len(source_map.branches),
        covered_branches=len(source_map.branches & branches),
    )
