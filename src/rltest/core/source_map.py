"""Static view of a program: executable statements, branches and constants."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

_SKIPPED = (ast.Global, ast.Nonlocal)
Branch = tuple[int, bool]


def is_docstring(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def iter_statements(tree: ast.AST):
    """Yield executable statements; docstrings and declarations are ignored."""
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(node, _SKIPPED) and not is_docstring(node):
            yield node


def first_line(node: ast.stmt) -> int:
    decorators = getattr(node, "decorator_list", None)
    return min(d.lineno for d in decorators) if decorators else node.lineno


@dataclass
class SourceMap:
    """Maps physical lines to statements and knows every branch outcome."""

    source: str
    tree: ast.Module = field(init=False)
    statements: set[int] = field(init=False, default_factory=set)
    owner: dict[int, int] = field(init=False, default_factory=dict)
    body_start: dict[int, int] = field(init=False, default_factory=dict)
    loops: set[int] = field(init=False, default_factory=set)
    branches: set[Branch] = field(init=False, default_factory=set)

    def __post_init__(self) -> None:
        self.tree = ast.parse(self.source)
        nodes = sorted(iter_statements(self.tree), key=lambda n: (first_line(n), n.col_offset))
        for node in nodes:
            start = first_line(node)
            self.statements.add(start)
            for line in range(start, self._header_end(node) + 1):
                self.owner[line] = start
        for node in nodes:
            self._register_branch(node)

    @staticmethod
    def _header_end(node: ast.stmt) -> int:
        body = getattr(node, "body", None) or getattr(node, "cases", None)
        if not body:
            return node.end_lineno or node.lineno
        first = body[0]
        start = first.pattern.lineno if isinstance(first, ast.match_case) else first_line(first)
        return max(node.lineno, start - 1)

    def _register_branch(self, node: ast.stmt) -> None:
        if not isinstance(node, (ast.If, ast.While, ast.For)):
            return
        line = first_line(node)
        body = next((n for n in node.body if not is_docstring(n)), node.body[0])
        target = first_line(body)
        if target == line:
            return  # one-line compound statements cannot be told apart by line events
        self.body_start[line] = target
        if isinstance(node, ast.For):
            self.loops.add(line)
        constant = isinstance(getattr(node, "test", None), ast.Constant)
        self.branches.add((line, True))
        if not constant:
            self.branches.add((line, False))

    def goals_in(self, start: int, end: int) -> set:
        """Coverage goals (lines and branches) inside a line range."""
        lines = {line for line in self.statements if start <= line <= end}
        return lines | {b for b in self.branches if start <= b[0] <= end}
