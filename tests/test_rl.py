"""Tests of the learning components."""

from __future__ import annotations

import ast
import random

from gymnasium.utils.env_checker import check_env

from rltest.core.executor import Executor
from rltest.core.inputs import mine_examples
from rltest.core.signatures import find_targets
from rltest.core.source_map import SourceMap
from rltest.core.stub import Stub
from rltest.domain.models import Policy, Problem
from rltest.rl.actions import Action
from rltest.rl.agent import QLearningAgent
from rltest.rl.environment import TestGenerationEnv
from rltest.services.analysis import AnalysisService, ModelStore
from rltest.services.training import TrainingService, compare_policies, merge_updates


def make_env(source: str) -> TestGenerationEnv:
    source_map = SourceMap(source)
    target = find_targets(source_map.tree)[0]
    goals = source_map.goals_in(target.start, target.end)
    executor = Executor(source_map, "x.py", 1000)
    return TestGenerationEnv(executor, target, goals, source_map.tree, random.Random(0), 50)


def test_environment_follows_gymnasium_api(grade_source):
    check_env(make_env(grade_source), skip_render_check=True)


def test_new_coverage_is_rewarded(grade_source):
    env = make_env(grade_source)
    env.reset(seed=1)
    _, reward, *_ = env.step(0)
    assert reward > 0


def test_q_update_follows_bellman_equation():
    agent = QLearningAgent(random.Random(0), alpha=0.5, gamma=0.9, epsilon=0)
    agent.learn([0], 2, 1.0, [1], terminated=False)
    assert agent.table["0"][2] == 0.5
    agent.learn([1], 0, 0.0, [0], terminated=False)
    assert agent.table["1"][0] == 0.5 * 0.9 * 0.5
    assert agent.act([0]) == 2


def test_merge_averages_only_changed_rows():
    base = {"a": [0.0] * len(Action), "b": [1.0] * len(Action)}
    merged = merge_updates(
        base, [{"a": [2.0] * len(Action)}, {"a": [4.0] * len(Action)}, {"a": [0.0] * len(Action)}]
    )
    assert merged == {"a": [3.0] * len(Action), "b": [1.0] * len(Action)}


def test_training_fills_the_table_and_can_be_stored(grade_source, tmp_path):
    problems = [Problem("grade", "X", grade_source)]
    records = []
    model = TrainingService(workers=1).train(problems, 2, 20, progress=records.append)
    assert len(records) == 2 and records[0]["epsilon"] > records[1]["epsilon"]
    assert any(any(values) for values in model["q_table"].values())
    store = ModelStore(tmp_path / "models" / "q.json")
    assert store.load()["history"] == []
    store.save(model)
    assert store.load() == model


def test_policies_are_compared_with_equal_budget(grade_source):
    curves = compare_policies(
        [Problem("grade", "X", grade_source)], AnalysisService(q_table={}), 15, range(2)
    )
    assert set(curves) == {policy.value for policy in Policy}
    assert all(len(curve) == 15 for curve in curves.values())


def test_docstring_examples_are_mined():
    source = 'def f(a, b):\n    """\n    >>> f(1, [2])\n    3\n    >>> f(x, 1)\n    """\n'
    assert mine_examples(ast.parse(source), "f", 2) == [[1, [2]]]


def test_stub_is_reproducible_from_its_text():
    stub = Stub(2)
    stub.name.first = 3
    assert eval(repr(stub), {"Stub": Stub}) == stub
    assert len(list(stub)) == len(stub) == 2
    assert stub.anything(1)[0].other


def test_class_methods_and_constructor_goals():
    source = (
        "class A:\n    def __init__(self, n):\n        self.n = n\n\n"
        "    def get(self):\n        return self.n\n\n"
        "    @classmethod\n    def make(cls, n):\n        return cls(n).n\n\n"
        "    @staticmethod\n    def double(n):\n        return n * 2\n"
    )
    result = AnalysisService(q_table={}).analyze(Problem("x", "", source))
    assert result.generated.coverage.line_rate == 100
    assert {test.target for test in result.tests} >= {"A.make", "A.double"}
    assert result.generated.passed == result.generated.test_count
