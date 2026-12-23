"""Analysis of one file of a project whose modules import each other."""

from __future__ import annotations

import ast
import contextlib
import importlib
import importlib.machinery
import importlib.util
import os
import random
import sys
import types
from pathlib import Path

from rltest.core.executor import Executor
from rltest.core.mutation import generate_mutants
from rltest.core.source_map import SourceMap
from rltest.domain.models import SuiteResult
from rltest.sandbox.session import USER_MUTANTS, AnalysisSession, Job
from rltest.sandbox.suite import SuiteRunner, prepare_test_code


class ProjectLoader:
    """Import hook: the tested module runs from given code, all others from disk.

    The whole project is imported again on every call, so that no module keeps a
    reference to an earlier version (mutant) of the tested module.
    """

    def __init__(self, module_name: str, path: Path) -> None:
        self._name = module_name
        self._path = path
        self._folder = os.path.normcase(os.getcwd()) + os.sep
        self._code: types.CodeType | None = None
        sys.meta_path.insert(0, self)

    def __call__(self, code: types.CodeType) -> types.ModuleType:
        self._code = code
        self._forget_project()
        return importlib.import_module(self._name)

    def _forget_project(self) -> None:
        for name, module in list(sys.modules.items()):
            if name == self._name or self._is_local(module):
                del sys.modules[name]
        importlib.invalidate_caches()

    def _is_local(self, module: types.ModuleType) -> bool:
        with contextlib.suppress(Exception):  # some modules have unusual attributes
            places = [getattr(module, "__file__", None), *getattr(module, "__path__", [])]
            return any(
                os.path.normcase(os.path.abspath(place)).startswith(self._folder)
                for place in places
                if place
            )
        return False

    def find_spec(self, name: str, _path=None, _target=None):
        if name != self._name:
            return None
        spec = importlib.machinery.ModuleSpec(name, self, origin=str(self._path))
        spec.has_location = True
        if self._path.name == "__init__.py":
            spec.submodule_search_locations = [str(self._path.parent)]
        return spec

    def create_module(self, _spec) -> None:
        return None

    def exec_module(self, module: types.ModuleType) -> None:
        exec(self._code, module.__dict__)  # runs inside the sandbox process only


class ProjectSuiteRunner(SuiteRunner):
    """Runs the project's own test files or one generated file."""

    _extra_options = ("--continue-on-collection-errors",)

    def _test_files(self, tests: str | list[str]) -> list[str]:
        return tests if isinstance(tests, list) else super()._test_files(tests)

    def _import_program(self, code: types.CodeType, _tests) -> None:
        self._load(code)


class ProjectSession(AnalysisSession):
    """Writes the project to the working folder and analyses one of its files."""

    _max_targets = 40
    _reload_after_tests = True  # the test run imports the project again

    def __init__(self, job: Job) -> None:
        super().__init__(job)
        self._write_files()
        folder = Path.cwd()
        sys.path.insert(0, str(folder / job.root))
        self._guarded = str(folder) + os.sep
        self._loader = ProjectLoader(job.module_name, folder / job.code_path)

    def _write_files(self) -> None:
        for name, text in self._job.files.items():
            path = Path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            if name in self._job.test_paths:
                with contextlib.suppress(SyntaxError, ValueError):  # pytest reports it
                    text = prepare_test_code(text, "", prefix="")
            path.write_text(text, encoding="utf-8")

    def _new_executor(self, source_map: SourceMap, tree: ast.Module | None = None) -> Executor:
        return Executor(
            source_map, self._filename, self._job.step_limit, tree, self._loader, self._guarded
        )

    def _suite_runner(self, source_map: SourceMap) -> SuiteRunner:
        job = self._job
        return ProjectSuiteRunner(
            source_map,
            self._filename,
            job.module_name,
            job.step_limit,
            self._loader,
            self._guarded,
        )

    def _has_user_tests(self) -> bool:
        return bool(self._job.test_paths)

    def _evaluate_user_suite(self, source_map: SourceMap) -> SuiteResult:
        job = self._job
        runner = self._suite_runner(source_map)
        suite = runner.run(job.test_paths)
        compiled = sum(_compiles(job.files[path]) for path in job.test_paths)
        suite.compilation_rate = 100.0 * compiled / len(job.test_paths)
        if suite.test_count and suite.passed == suite.test_count and not suite.errors:
            limit = min(USER_MUTANTS, job.max_mutants)
            mutants = generate_mutants(job.source, limit, random.Random(job.seed))
            suite.mutants = len(mutants)
            suite.killed = sum(runner.kills(job.test_paths, m.tree) for m in mutants)
        return suite


def _compiles(source: str) -> bool:
    try:
        ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    return True
