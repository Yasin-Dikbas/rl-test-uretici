"""Shared fixtures."""

from __future__ import annotations

import pytest

from rltest.sandbox.runner import SandboxRunner
from rltest.sandbox.session import Job

GRADE = '''def grade(score: int) -> str:
    """Return a letter grade."""
    if score > 100 or score < 0:
        return "invalid"
    if score >= 50:
        return "pass"
    return "fail"
'''


@pytest.fixture
def grade_source() -> str:
    return GRADE


@pytest.fixture
def analyze():
    """Run a job in a real sandbox process."""

    def run(source: str, timeout: float = 30, **options):
        return SandboxRunner(timeout).run(Job(source=source, **options))

    return run
