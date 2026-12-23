"""White box tests of the static analysis and generation core."""

from __future__ import annotations

import ast
import random

import pytest

from rltest.config import Settings
from rltest.core.call_graph import build_call_graph, build_control_flow_graph
from rltest.core.inputs import Constants, InputGenerator
from rltest.core.metrics import compute_metrics, estimate_quality
from rltest.core.mutation import generate_mutants
from rltest.core.signatures import TypeSpec, find_targets, parse_annotation


def spec_of(text: str) -> TypeSpec:
    return parse_annotation(ast.parse(text, mode="eval").body)


def test_settings_is_singleton_and_keeps_changes(monkeypatch):
    first = Settings()
    monkeypatch.setattr(first, "budget", 7)
    second = Settings()
    assert second is first
    assert second.budget == 7


def test_metrics_include_at_least_ten_values(grade_source):
    metrics = compute_metrics(grade_source)
    assert len(metrics) >= 10
    assert metrics["Çevrimsel Karmaşıklık (maks.)"] == 4


def test_optimal_tests_equal_cyclomatic_complexity(grade_source):
    assert estimate_quality(grade_source)["optimal_tests"] == 4


def test_call_graph_links_callers_and_callees():
    graph = build_call_graph("def a():\n    return len(b())\n\ndef b():\n    return []\n")
    assert set(graph.successors("a")) == {"b", "<builtin>.len"}


def test_control_flow_graph_contains_loop_back_edge():
    source = "def f(n):\n    while n:\n        n -= 1\n    return n\n"
    graph = build_control_flow_graph(source)
    assert graph.has_edge(3, 2) and graph.has_edge(2, 4)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("int", TypeSpec("int")),
        ("List[str]", TypeSpec("list", (TypeSpec("str"),))),
        ("Optional[int]", TypeSpec("union", (TypeSpec("int"), TypeSpec("none")))),
        ("int | str", TypeSpec("union", (TypeSpec("int"), TypeSpec("str")))),
        ("'float'", TypeSpec("float")),
        ("Tuple[int, ...]", TypeSpec("list", (TypeSpec("int"),))),
    ],
)
def test_parse_annotation(text, expected):
    assert spec_of(text) == expected


def test_unannotated_parameters_are_inferred_from_usage():
    source = "def f(a, b):\n    return a.split(',') if b > 3 else None\n"
    target = find_targets(ast.parse(source))[0]
    assert [p.kind for p in target.params] == ["str", "int"]


@pytest.mark.parametrize("strategy", ["random", "boundary", "constant", "large", "empty"])
@pytest.mark.parametrize("annotation", ["int", "float", "str", "bool", "dict[str, int]"])
def test_generated_values_match_type(strategy, annotation):
    generator = InputGenerator(random.Random(1), Constants([5], ["x"]))
    expected = {"dict[str, int]": dict}.get(annotation) or eval(annotation)
    for _ in range(30):
        assert type(getattr(generator, strategy)(spec_of(annotation))) is expected


def test_mutants_differ_from_source_and_skip_docstrings(grade_source):
    original = ast.dump(ast.parse(grade_source))
    mutants = generate_mutants(grade_source, 100, random.Random(0))
    assert len(mutants) > 10
    assert all(ast.dump(m.tree) != original for m in mutants)
    assert all(m.line != 2 for m in mutants)
