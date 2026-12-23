"""Complete analysis of one program; runs inside the sandbox process."""

from __future__ import annotations

import ast
import random
import time
from collections import Counter
from dataclasses import dataclass, field

from rltest.core.executor import Execution, Executor
from rltest.core.mutation import Mutant, generate_mutants
from rltest.core.renderer import render_file, render_test
from rltest.core.signatures import Target, find_targets
from rltest.core.source_map import SourceMap
from rltest.domain.models import AnalysisResult, GeneratedTest, Policy, Status, SuiteResult
from rltest.rl.actions import Action
from rltest.rl.agent import create_agent
from rltest.rl.environment import TestGenerationEnv
from rltest.sandbox.suite import SuiteRunner, prepare_test_code

_POOL_LIMIT = 60
USER_MUTANTS = 20


@dataclass
class Job:
    """Serializable description of the work handed to the sandbox."""

    source: str
    module_name: str = "program"
    entry_point: str = ""
    test_code: str = ""
    policy: str = Policy.Q_LEARNING.value
    q_table: dict[str, list[float]] | None = None
    epsilon: float = 0.15
    learn: bool = True
    budget: int = 80
    max_mutants: int = 30
    step_limit: int = 20_000
    seed: int = 42
    coverage_only: bool = False
    container: dict[str, str] | None = None
    container_name: str = ""
    files: dict[str, str] = field(default_factory=dict)  # only for projects
    code_path: str = ""
    test_paths: list[str] = field(default_factory=list)
    root: str = ""


@dataclass
class Case:
    """One executed call that may become a test."""

    target: Target
    args: list
    execution: Execution


@dataclass
class Episodes:
    """What the agent produced for all targets of a program."""

    cases: list[Case] = field(default_factory=list)
    pool: list[Case] = field(default_factory=list)
    curve: list[float] = field(default_factory=list)
    actions: Counter = field(default_factory=Counter)
    reward: float = 0.0


class AnalysisSession:
    """Orchestrates RL generation, mutation analysis and suite execution."""

    _max_targets = 12
    _reload_after_tests = False

    def __init__(self, job: Job) -> None:
        self._job = job
        self._rng = random.Random(job.seed)
        self._filename = f"{job.module_name}.py"

    def run(self) -> AnalysisResult:
        start = time.perf_counter()
        job = self._job
        try:
            source_map = SourceMap(job.source)
        except (SyntaxError, ValueError) as error:
            return AnalysisResult(Status.SYNTAX_ERROR, f"{type(error).__name__}: {error}")
        try:
            executor = self._load(source_map)
        except BaseException as error:  # reported to the user
            return AnalysisResult(Status.LOAD_ERROR, f"{type(error).__name__}: {error}")

        result = AnalysisResult(Status.OK)
        if self._has_user_tests():
            result.user = self._evaluate_user_suite(source_map)
            if self._reload_after_tests:
                executor = self._load(source_map)
        targets = find_targets(source_map.tree, job.entry_point)[: self._max_targets]
        if targets:
            self._generate_tests(result, source_map, executor, targets)
        else:
            result.status = Status.NO_TARGET
            result.message = "No callable function or method was found."
        result.elapsed_seconds = round(time.perf_counter() - start, 3)
        return result

    def _load(self, source_map: SourceMap):
        return self._new_executor(source_map)

    def _new_executor(self, source_map: SourceMap, tree: ast.Module | None = None) -> Executor:
        return Executor(source_map, self._filename, self._job.step_limit, tree)

    def _suite_runner(self, source_map: SourceMap) -> SuiteRunner:
        job = self._job
        return SuiteRunner(source_map, self._filename, job.module_name, job.step_limit)

    def _has_user_tests(self) -> bool:
        return bool(self._job.test_code.strip())

    def _generate_tests(self, result, source_map, executor, targets) -> None:
        job = self._job
        agent = create_agent(Policy(job.policy), self._rng, job.q_table, job.epsilon)
        episodes = self._play(source_map, executor, targets, agent)
        result.coverage_curve = episodes.curve
        result.action_counts = dict(episodes.actions)
        result.total_reward = round(episodes.reward, 3)
        result.q_table = getattr(agent, "table", None)
        if not job.coverage_only:
            self._finish_suite(result, source_map, episodes)

    def _play(self, source_map, executor, targets, agent) -> Episodes:
        """Play one episode per target and record the program-wide coverage."""
        episodes = Episodes()
        all_goals = source_map.statements | source_map.branches
        covered = set(executor.import_goals & all_goals)
        for target in targets:
            constructor = source_map.goals_in(*target.ctor_lines)
            goals = source_map.goals_in(target.start, target.end) | (constructor - covered)
            env = TestGenerationEnv(
                executor, target, goals, source_map.tree, self._rng, self._job.budget
            )
            state, _ = env.reset()
            done = False
            while not done:
                action = agent.act(state)
                next_state, reward, terminated, truncated, _ = env.step(action)
                if self._job.learn:
                    agent.learn(state, action, reward, next_state, terminated)
                state, done = next_state, terminated or truncated
                episodes.actions[Action(action).name] += 1
                episodes.reward += reward
                if env.accepted:
                    covered |= env.accepted[-1][1].goals & all_goals
                episodes.curve.append(round(100.0 * len(covered) / len(all_goals), 2))
            episodes.cases += [Case(target, args, e) for args, e in env.accepted]
            episodes.pool += [Case(target, args, e) for args, e in env.pool[:_POOL_LIMIT]]
        return episodes

    def _finish_suite(
        self, result: AnalysisResult, source_map: SourceMap, episodes: Episodes
    ) -> None:
        job = self._job
        mutants = generate_mutants(job.source, job.max_mutants, random.Random(job.seed))
        cases = list(episodes.cases)
        killed = self._kill_mutants(source_map, mutants, cases, episodes.pool)
        tests = [
            render_test(i, c.target, c.args, c.execution.outcome) for i, c in enumerate(cases, 1)
        ]
        compiled = [test for test in tests if compiles(test)]
        test_file = render_file(job.module_name, compiled)
        runner = self._suite_runner(source_map)
        suite = runner.run(test_file) if compiled else SuiteResult()
        suite.compilation_rate = 100.0 * len(compiled) / len(tests) if tests else 0.0
        suite.mutants, suite.killed = len(mutants), killed
        result.generated, result.tests, result.test_file = suite, compiled, test_file

    def _kill_mutants(
        self, source_map: SourceMap, mutants: list[Mutant], cases: list[Case], pool: list[Case]
    ) -> int:
        """Count killed mutants; pool inputs that kill survivors join ``cases``."""
        killed = 0
        for mutant in mutants:
            try:
                executor = self._new_executor(source_map, mutant.tree)
            except BaseException:  # the mutant cannot even be imported
                killed += 1
                continue
            if any(_differs(executor, case) for case in cases):
                killed += 1
                continue
            extra = next((case for case in pool if _differs(executor, case)), None)
            if extra:
                cases.append(extra)
                killed += 1
        return killed

    def _evaluate_user_suite(self, source_map: SourceMap) -> SuiteResult:
        job = self._job
        try:
            test_code = prepare_test_code(job.test_code, job.entry_point)
        except (SyntaxError, ValueError) as error:
            suite = SuiteResult(errors=[f"Test code does not compile: {error}"])
            suite.coverage.total_lines = len(source_map.statements)
            suite.coverage.missed_lines = sorted(source_map.statements)
            return suite
        runner = self._suite_runner(source_map)
        suite = runner.run(test_code)
        if suite.test_count and suite.passed == suite.test_count and not job.coverage_only:
            limit = min(USER_MUTANTS, job.max_mutants)
            mutants = generate_mutants(job.source, limit, random.Random(job.seed))
            suite.mutants = len(mutants)
            suite.killed = sum(runner.kills(test_code, m.tree) for m in mutants)
        return suite


def _differs(executor: Executor, case: Case) -> bool:
    return executor.call(case.target, case.args).outcome != case.execution.outcome


def compiles(test: GeneratedTest) -> bool:
    try:
        compile(test.code, test.name, "exec")
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return False
    return True
