"""Tests of the sandbox: results, robustness and user supplied suites."""

from __future__ import annotations

import pytest

from rltest.domain.models import Status


def test_agent_reaches_full_coverage(analyze, grade_source):
    result = analyze(grade_source)
    suite = result.generated
    assert result.status is Status.OK
    assert suite.coverage.line_rate == 100 and suite.coverage.branch_rate == 100
    assert suite.passed == suite.test_count > 0
    assert suite.compilation_rate == 100
    assert suite.mutation_score > 50


def test_same_seed_gives_same_tests(analyze, grade_source):
    first, second = (analyze(grade_source, seed=7) for _ in range(2))
    assert first.test_file == second.test_file


def test_user_suite_is_measured(analyze, grade_source):
    tests = "from my_grade import grade\n\ndef test_pass():\n    assert grade(70) == 'pass'\n"
    user = analyze(grade_source, test_code=tests).user
    assert (user.test_count, user.passed) == (1, 1)
    assert user.coverage.missed_lines == [4, 7]
    assert user.mutation_score is not None


@pytest.mark.parametrize(
    "tests",
    [
        "assert grade(70) == 'pass'\n",
        "import unittest\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        self.assertEqual(grade(70), 'pass')\n",
        "import pytest\n@pytest.mark.parametrize('s', [70])\n"
        "def test_a(s):\n    assert grade(s) == 'pass'\n",
    ],
)
def test_supported_test_styles(analyze, grade_source, tests):
    user = analyze(grade_source, test_code=tests).user
    assert (user.test_count, user.passed) == (1, 1), user.errors


def test_failing_user_test_is_reported(analyze, grade_source):
    user = analyze(grade_source, test_code="def test_a():\n    assert grade(1) == 'x'\n").user
    assert user.passed == 0 and user.errors


def test_endless_loop_in_one_test_does_not_disable_tracing(analyze):
    source = "def f(n):\n    while n:\n        n += 1\n    return 'done'\n"
    tests = "def test_a():\n    f(1)\n\ndef test_b():\n    assert f(0) == 'done'\n"
    user = analyze(source, test_code=tests).user
    assert (user.test_count, user.passed) == (2, 1)
    assert user.coverage.missed_lines == []


def test_broken_user_test_does_not_stop_generation(analyze, grade_source):
    result = analyze(grade_source, test_code="def test_a(:\n")
    assert result.status is Status.OK and result.user.errors


@pytest.mark.parametrize(
    ("source", "status"),
    [
        ("def f(:\n", Status.SYNTAX_ERROR),
        ("import no_such_module\n", Status.LOAD_ERROR),
        ("raise SystemExit\n", Status.LOAD_ERROR),
        ("while True:\n    pass\n", Status.LOAD_ERROR),
        ("x = 1\n", Status.NO_TARGET),
        ("import os\n\ndef f(n: int):\n    os._exit(3)\n", Status.CRASH),
    ],
)
def test_bad_programs_are_reported(analyze, source, status):
    assert analyze(source).status is status


def test_blocking_native_call_hits_timeout(analyze):
    result = analyze("import time\n\ndef f(n: int):\n    time.sleep(60)\n", timeout=4)
    assert result.status is Status.TIMEOUT


@pytest.mark.parametrize(
    "source",
    [
        "def f(n: int):\n    while n > 0:\n        n += 1\n    return n\n",
        "def f(n: int):\n    return f(n)\n",
        "def f(a: int, b: int):\n    while b:\n        a, b = b, a % b\n    return a\n",
        "def f(n: int):\n    return 10 ** 5000\n",
        "def f():\n    name = input('?')\n    print(name)\n",
        "import random\n\ndef f(n: int):\n    return random.random()\n",
        "def f(items: list[int]):\n    items.append(1)\n",
        "def f(n: int):\n    yield n\n",
        "class Stack:\n    def __init__(self):\n        self.items = []\n"
        "    def push(self, x: int):\n        self.items.append(x)\n        return self.items\n",
        "def ç(değer: str):\n    return değer + 'ğüş€'\n",
    ],
)
def test_difficult_programs_are_survived(analyze, source):
    result = analyze(source)
    assert result.status is Status.OK
    assert result.generated.passed == result.generated.test_count
