"""Tests of the Docker back end; runs against one real TestGenEval image."""

from __future__ import annotations

import ast
import random
from dataclasses import replace

import pytest

from rltest.core.mutation import generate_source_mutants
from rltest.core.renderer import render_file
from rltest.data.repositories import TESTGENEVAL_DOCKER, TESTGENEVAL_LITE_DOCKER, create_repository
from rltest.domain.models import Status
from rltest.sandbox.container import ContainerError, docker, image_name, module_path
from rltest.sandbox.container_session import ContainerSession
from rltest.sandbox.session import Job

TASK = "django/utils/functional.py"


@pytest.fixture(scope="module")
def problem():
    found = next(
        p
        for p in create_repository(TESTGENEVAL_DOCKER).load()
        if p.container["code_file"] == TASK and p.container["image"].endswith(":3.0")
    )
    try:
        docker("image", "inspect", found.container["image"])
    except ContainerError:
        pytest.skip("Docker or the project image is not available")
    return found


def session(problem, name: str, **options) -> ContainerSession:
    job = Job(source=problem.source, container=problem.container, container_name=name, **options)
    return ContainerSession(job)


def test_datasets_are_complete():
    assert len(create_repository(TESTGENEVAL_DOCKER).load()) == 1210
    assert len(create_repository(TESTGENEVAL_LITE_DOCKER).load()) == 160


@pytest.mark.parametrize(
    ("path", "module"),
    [
        ("django/utils/functional.py", "django.utils.functional"),
        ("src/_pytest/mark/__init__.py", "_pytest.mark"),
        ("lib/matplotlib/axis.py", "matplotlib.axis"),
    ],
)
def test_module_path(path, module):
    assert module_path(path) == module


def test_image_name_depends_on_project():
    assert image_name("django/django", "4.0", "x").endswith("django_django-testbed:4.0")
    assert image_name("scikit-learn/scikit-learn", "0.2", "x-1").endswith("learn-instance:x-1")


def test_source_mutants_keep_function_position(grade_source):
    mutants = generate_source_mutants(grade_source, 50, random.Random(1))
    assert mutants
    for mutant in mutants:
        assert mutant.source != grade_source
        functions = {n.name: n.lineno for n in ast.parse(mutant.source).body if hasattr(n, "name")}
        assert functions[mutant.function] == mutant.function_line


def test_source_mutants_support_multiline_and_unicode():
    source = 'def f(a):\n    x = "ğü" + (\n        a\n    )\n    return x\n'
    for mutant in generate_source_mutants(source, 50, random.Random(1)):
        ast.parse(mutant.source)


def test_dotted_module_is_imported_by_name():
    assert "sut = importlib.import_module('a.b')" in render_file("a.b", [])


def test_repository_file_is_tested_in_its_container(problem):
    result = session(problem, "rltest-test-ok", budget=30, max_mutants=10).run()
    suite = result.generated
    assert result.status is Status.OK
    assert 0 < suite.passed <= suite.test_count
    assert suite.coverage.line_rate > 50
    assert suite.mutants > 0
    remaining = docker("ps", "-a", "--filter", "name=rltest-test-ok", "-q")
    assert remaining == ""


def test_worker_survives_dangerous_functions(problem):
    source = problem.source + (
        "\n\ndef stop(a):\n    import os\n    os._exit(3)\n\n\n"
        "def spin(a):\n    while True:\n        pass\n\n\ndef ok(a):\n    return 1\n"
    )
    result = session(replace(problem, source=source), "rltest-test-bad", budget=4).run()
    assert result.status is Status.OK
    assert any(test.target == "ok" for test in result.tests)


def test_missing_image_is_reported(problem):
    broken = replace(problem, container={**problem.container, "image": "rltest/does-not-exist"})
    result = session(broken, "rltest-test-missing").run()
    assert result.status is Status.LOAD_ERROR
    assert result.message
