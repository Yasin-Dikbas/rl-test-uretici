"""Analysis of one repository file whose code runs in a container."""

from __future__ import annotations

import random

from rltest.core.mutation import SourceMutant, generate_source_mutants
from rltest.core.renderer import render_file, render_test
from rltest.core.source_map import SourceMap
from rltest.domain.models import AnalysisResult, Status, SuiteResult
from rltest.sandbox.container import (
    Container,
    ContainerError,
    ContainerExecutor,
    ContainerSpec,
    DockerUnavailable,
    ImageMissing,
    module_path,
)
from rltest.sandbox.session import AnalysisSession, Case, Episodes, Job, compiles
from rltest.sandbox.suite import summarize

_TEST_SECONDS = 3


class ContainerSession(AnalysisSession):
    """Replaces the steps of the base class that execute the tested code."""

    _max_targets = 40

    def __init__(self, job: Job) -> None:
        super().__init__(job)
        self._spec = ContainerSpec(**job.container)
        self._container = Container(self._spec, job.container_name, job.source)
        self._executor: ContainerExecutor | None = None

    def run(self) -> AnalysisResult:
        try:
            with self._container:
                return super().run()
        except DockerUnavailable as error:
            return AnalysisResult(Status.NO_DOCKER, str(error))
        except ImageMissing as error:
            return AnalysisResult(Status.NO_IMAGE, str(error))
        except ContainerError as error:
            return AnalysisResult(Status.LOAD_ERROR, str(error))

    def _load(self, source_map: SourceMap) -> ContainerExecutor:
        """Import at the commit of the record, else at the version of the image."""
        problems = []
        for commit in (self._spec.commit, ""):
            try:
                self._container.check_out(commit)
                self._executor = ContainerExecutor(
                    self._container, source_map, self._job.step_limit
                )
                return self._executor
            except ContainerError as error:
                problems.append(error)
        raise problems[0]

    def _finish_suite(
        self, result: AnalysisResult, source_map: SourceMap, episodes: Episodes
    ) -> None:
        job, executor = self._job, self._executor
        executor.restart()  # tests must not depend on state left behind by the search
        episodes.cases = [case for case in episodes.cases if self._is_stable(case)]
        episodes.pool = [case for case in episodes.pool if self._is_stable(case)]
        mutants = generate_source_mutants(job.source, job.max_mutants, random.Random(job.seed))
        killed, valid = self._kill_source_mutants(source_map, mutants, episodes)
        tests = [
            render_test(i, c.target, c.args, c.execution.outcome)
            for i, c in enumerate(episodes.cases, 1)
        ]
        compiled = [test for test in tests if compiles(test)]
        test_file = render_file(module_path(self._spec.code_file), compiled)
        executor.restart()
        suite = self._run_suite(source_map, test_file, len(compiled))
        suite.compilation_rate = 100.0 * len(compiled) / len(tests) if tests else 0.0
        suite.mutants, suite.killed = valid, killed
        result.generated, result.tests, result.test_file = suite, compiled, test_file

    def _is_stable(self, case: Case) -> bool:
        return self._executor.call(case.target, case.args).outcome == case.execution.outcome

    def _kill_source_mutants(
        self, source_map: SourceMap, mutants: list[SourceMutant], episodes: Episodes
    ) -> tuple[int, int]:
        """Return (killed, valid); a mutant that no call reaches survives."""
        killed = valid = 0
        for mutant in mutants:
            line = source_map.owner.get(mutant.line)
            reaching = [c for c in episodes.cases if line in c.execution.goals]
            spare = [c for c in episodes.pool if line in c.execution.goals]
            if not reaching and not spare:
                valid += 1
                continue
            if not self._executor.mutate(mutant.source, mutant.function, mutant.function_line):
                continue
            valid += 1
            if any(not self._is_stable(case) for case in reaching):
                killed += 1
                continue
            extra = next((case for case in spare if not self._is_stable(case)), None)
            if extra:
                episodes.cases.append(extra)
                killed += 1
        self._executor.restore()
        return killed, valid

    def _run_suite(self, source_map: SourceMap, code: str, count: int) -> SuiteResult:
        reply = self._executor.run_suite(code, 30 + _TEST_SECONDS * count)
        if reply is None:
            goals = set(self._executor.import_goals)
            return SuiteResult(
                coverage=summarize(source_map, goals, goals),
                test_count=count,
                errors=["The container stopped while running the tests."],
            )
        branches = {tuple(branch) for branch in reply["branches"]}
        return SuiteResult(
            coverage=summarize(source_map, set(reply["lines"]), branches),
            test_count=reply["tests"],
            passed=reply["passed"],
            execution_ms=round(reply["seconds"] * 1000, 3),
            errors=reply["errors"],
        )
