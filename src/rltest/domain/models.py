"""Plain data objects exchanged between the layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Policy(StrEnum):
    """Strategy used to pick the next test-generation action."""

    Q_LEARNING = "q_learning"
    UNIFORM = "uniform"
    RANDOM_INPUT = "random_input"


class Status(StrEnum):
    OK = "ok"
    SYNTAX_ERROR = "syntax_error"
    LOAD_ERROR = "load_error"
    NO_TARGET = "no_target"
    TIMEOUT = "timeout"
    CRASH = "crash"
    NO_DOCKER = "no_docker"
    NO_IMAGE = "no_image"


@dataclass(frozen=True)
class Problem:
    """One program under test, optionally with reference tests."""

    task_id: str
    dataset: str
    source: str
    entry_point: str = ""
    test_code: str = ""
    container: dict[str, str] | None = None  # image, commit and code_file


@dataclass
class CoverageSummary:
    total_lines: int = 0
    covered_lines: list[int] = field(default_factory=list)
    missed_lines: list[int] = field(default_factory=list)
    total_branches: int = 0
    covered_branches: int = 0

    @property
    def line_rate(self) -> float:
        return 100.0 * len(self.covered_lines) / self.total_lines if self.total_lines else 100.0

    @property
    def branch_rate(self) -> float:
        return 100.0 * self.covered_branches / self.total_branches if self.total_branches else 100.0


@dataclass
class SuiteResult:
    """Quality figures of one test suite (user supplied or generated)."""

    coverage: CoverageSummary = field(default_factory=CoverageSummary)
    test_count: int = 0
    passed: int = 0
    compilation_rate: float = 0.0
    execution_ms: float = 0.0
    mutants: int = 0
    killed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def mutation_score(self) -> float | None:
        return 100.0 * self.killed / self.mutants if self.mutants else None


@dataclass
class GeneratedTest:
    name: str
    target: str
    call: str
    expected: str
    code: str


@dataclass
class AnalysisResult:
    """Everything the sandbox reports back for a single program."""

    status: Status
    message: str = ""
    generated: SuiteResult = field(default_factory=SuiteResult)
    user: SuiteResult | None = None
    tests: list[GeneratedTest] = field(default_factory=list)
    test_file: str = ""
    coverage_curve: list[float] = field(default_factory=list)
    action_counts: dict[str, int] = field(default_factory=dict)
    total_reward: float = 0.0
    q_table: dict[str, list[float]] | None = None
    elapsed_seconds: float = 0.0
