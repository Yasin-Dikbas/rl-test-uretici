"""The project's tracer must agree with the reference tool coverage.py."""

from __future__ import annotations

import subprocess
import sys

import coverage
import pytest

from rltest.core.executor import Executor
from rltest.core.signatures import find_targets
from rltest.core.source_map import SourceMap
from rltest.data.repositories import HUMANEVAL, create_repository
from rltest.domain.models import Problem
from rltest.services.analysis import AnalysisService


def test_partial_coverage_marks_lines_and_branches(grade_source):
    source_map = SourceMap(grade_source)
    executor = Executor(source_map, "grade.py", 1000)
    target = find_targets(source_map.tree)[0]
    goals = executor.call(target, [70]).goals
    assert {3, 5, 6} <= goals
    assert 4 not in goals and 7 not in goals
    assert (3, False) in goals and (5, True) in goals
    assert (3, True) not in goals


def test_loop_branches():
    source = "def total(n):\n    s = 0\n    for i in range(n):\n        s += i\n    return s\n"
    source_map = SourceMap(source)
    executor = Executor(source_map, "total.py", 1000)
    target = find_targets(source_map.tree)[0]
    assert (3, True) not in executor.call(target, [0]).goals
    assert {(3, True), (3, False)} <= executor.call(target, [2]).goals


@pytest.mark.parametrize("index", [0, 1, 10, 32, 81, 129])
def test_line_rate_matches_coverage_py(index, tmp_path, monkeypatch):
    problem = create_repository(HUMANEVAL).load()[index]
    result = AnalysisService().analyze(
        Problem(problem.task_id, "", problem.source, problem.entry_point),
        module_name=f"sut_{index}",
        budget=5,
    )
    (tmp_path / f"sut_{index}.py").write_text(problem.source, encoding="utf-8")
    (tmp_path / "generated.py").write_text(result.test_file, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    subprocess.run(
        [sys.executable, "-m", "coverage", "run", "--branch", f"--include=sut_{index}.py",
         "-m", "pytest", "-q", "generated.py"],
        check=True, capture_output=True,
    )  # fmt: skip
    reference = coverage.Coverage(data_file=str(tmp_path / ".coverage"))
    reference.load()
    _, statements, _, missing, _ = reference.analysis2(str(tmp_path / f"sut_{index}.py"))
    summary = result.generated.coverage
    assert summary.missed_lines == missing
    assert summary.total_lines == len(statements)
