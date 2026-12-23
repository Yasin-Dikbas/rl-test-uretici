"""Use case: analyse one program with the trained agent."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from rltest.config import Settings
from rltest.core.source_map import SourceMap
from rltest.data.project import Project
from rltest.domain.models import AnalysisResult, CoverageSummary, Policy, Problem, SuiteResult
from rltest.sandbox.runner import SandboxRunner
from rltest.sandbox.session import Job


class ModelStore:
    """Persists the Q-table together with information about its training."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or Settings().model_path

    def load(self) -> dict:
        if not self._path.exists():
            return {"q_table": {}, "history": []}
        return json.loads(self._path.read_text(encoding="utf-8"))

    def save(self, model: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(model, indent=1), encoding="utf-8")


def module_name_from(file_name: str) -> str:
    """Turn an uploaded file name into a valid module name."""
    name = re.sub(r"\W", "_", Path(file_name).stem)
    return name if name.isidentifier() else "program"


class AnalysisService:
    """Facade used by the user interface and the batch module."""

    def __init__(
        self, runner: SandboxRunner | None = None, q_table: dict[str, list[float]] | None = None
    ) -> None:
        self._runner = runner or SandboxRunner()
        self._q_table = ModelStore().load()["q_table"] if q_table is None else q_table

    def analyze(
        self,
        problem: Problem,
        policy: Policy = Policy.Q_LEARNING,
        module_name: str = "program",
        **options,
    ) -> AnalysisResult:
        """Run the sandbox; ``options`` override :class:`Job` defaults."""
        job = Job(
            source=problem.source,
            module_name=module_name,
            entry_point=problem.entry_point,
            test_code=problem.test_code,
            container=problem.container,
            **self._job_options(policy, options),
        )
        return self._runner.run(job)

    def analyze_project(
        self,
        project: Project,
        policy: Policy = Policy.Q_LEARNING,
        progress: Callable[[int, int, str], None] | None = None,
        **options,
    ) -> dict[str, AnalysisResult]:
        """Analyse every code file of a project; the files can import each other."""
        jobs = {
            path: Job(
                source=project.files[path],
                module_name=project.module_name(path),
                files=project.files,
                code_path=path,
                test_paths=list(project.test_paths),
                root=project.root,
                **self._job_options(policy, options),
            )
            for path in project.code_paths
        }
        results: dict[str, AnalysisResult] = {}
        workers = min(Settings().project_workers, max(1, (os.cpu_count() or 2) // 2))
        with ThreadPoolExecutor(workers) as pool:
            futures = {pool.submit(self._runner.run, job): path for path, job in jobs.items()}
            for done, future in enumerate(as_completed(futures), 1):
                results[futures[future]] = future.result()
                if progress:
                    progress(done, len(jobs), futures[future])
        return {path: results[path] for path in project.code_paths}

    def _job_options(self, policy: Policy, options: dict) -> dict:
        settings = Settings()
        defaults = {
            "budget": settings.budget,
            "max_mutants": settings.max_mutants,
            "step_limit": settings.step_limit,
            "seed": settings.seed,
            "policy": policy.value,
            "q_table": self._q_table if policy is Policy.Q_LEARNING else None,
        }
        return {**defaults, **options}


def unmeasured(source: str) -> SuiteResult:
    """Result of a file that could not run: every statement counts as missed."""
    try:
        source_map = SourceMap(source)
    except (SyntaxError, ValueError):
        return SuiteResult()
    lines = sorted(source_map.statements)
    return SuiteResult(CoverageSummary(len(lines), [], lines, len(source_map.branches), 0))


def merge_suites(suites: list[SuiteResult], same_tests: bool) -> SuiteResult:
    """Total of a project; ``same_tests`` when one suite was measured for every file."""
    coverages = [suite.coverage for suite in suites]
    tests = [suite.test_count for suite in suites]
    total = max if same_tests else sum
    weights = tests if any(tests) else [1] * len(suites)
    rates = (w * s.compilation_rate for w, s in zip(weights, suites, strict=True))
    return SuiteResult(
        coverage=CoverageSummary(
            sum(c.total_lines for c in coverages),
            [line for c in coverages for line in c.covered_lines],
            [line for c in coverages for line in c.missed_lines],
            sum(c.total_branches for c in coverages),
            sum(c.covered_branches for c in coverages),
        ),
        test_count=total(tests),
        passed=total(suite.passed for suite in suites),
        compilation_rate=sum(rates) / sum(weights),
        execution_ms=total(suite.execution_ms for suite in suites),
        mutants=sum(suite.mutants for suite in suites),
        killed=sum(suite.killed for suite in suites),
        errors=list(dict.fromkeys(error for suite in suites for error in suite.errors)),
    )
