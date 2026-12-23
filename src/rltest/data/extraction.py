"""Extracts self-contained, side-effect free functions from repository files.

TestGenEval files belong to large projects (Django, SymPy, ...) that normally need
one Docker image per project. Functions that only depend on the safe part of the
standard library can be executed without those images, so only these are kept.
"""

from __future__ import annotations

import ast
import builtins

SAFE_MODULES = {
    "__future__", "bisect", "calendar", "cmath", "collections", "copy", "dataclasses", "datetime",
    "decimal", "enum", "fractions", "functools", "heapq", "html", "itertools", "keyword", "math",
    "numbers", "operator", "re", "statistics", "string", "textwrap", "typing", "unicodedata",
}  # fmt: skip
FORBIDDEN_NAMES = {
    "open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "breakpoint",
    "exit", "quit", "input", "delattr", "setattr", "memoryview",
}  # fmt: skip
_MODULE_NAMES = {"__name__", "__file__", "__doc__"}
MAX_LINES = 150


def _bound_names(node: ast.stmt) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {(alias.asname or alias.name).partition(".")[0] for alias in node.names}
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)}
    return set()


def _is_safe_import(node: ast.stmt) -> bool:
    if isinstance(node, ast.Import):
        return all(alias.name in SAFE_MODULES for alias in node.names)
    return not node.level and node.module in SAFE_MODULES


def _used_names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def _local_names(node: ast.AST) -> set[str]:
    names = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            names.add(child.id)
        elif isinstance(child, ast.arg):
            names.add(child.arg)
        elif (
            isinstance(child, ast.ExceptHandler)
            and child.name
            or isinstance(child, (ast.FunctionDef, ast.ClassDef))
        ):
            names.add(child.name or "")
        elif isinstance(child, (ast.Import, ast.ImportFrom)) and _is_safe_import(child):
            names |= _bound_names(child)
    return names


def _has_branch(node: ast.AST) -> bool:
    return any(isinstance(n, (ast.If, ast.For, ast.While, ast.Try)) for n in ast.walk(node))


class FunctionExtractor:
    """Collects a function together with every module-level name it needs."""

    def __init__(self, source: str) -> None:
        self._body = ast.parse(source).body
        self._definitions: dict[str, int] = {}
        for index, node in enumerate(self._body):
            for name in _bound_names(node):
                self._definitions[name] = index

    def extract(self) -> list[tuple[str, str]]:
        """Return (function name, runnable source) pairs."""
        found = []
        for node in self._body:
            if not isinstance(node, ast.FunctionDef) or node.decorator_list:
                continue
            if node.name.startswith("test") or not node.args.args or not _has_branch(node):
                continue
            source = self._closure(node)
            if source and source.count("\n") < MAX_LINES:
                found.append((node.name, source))
        return found

    def _closure(self, function: ast.FunctionDef) -> str | None:
        needed: set[int] = set()
        queue: list[ast.stmt] = [function]
        while queue:
            node = queue.pop()
            index = self._body.index(node)
            if index in needed:
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)) and not _is_safe_import(node):
                return None
            if not self._is_self_contained(node):
                return None
            needed.add(index)
            dependencies = _used_names(node) - _local_names(node) - _MODULE_NAMES
            for name in dependencies:
                if name in FORBIDDEN_NAMES:
                    return None
                if name in self._definitions:
                    queue.append(self._body[self._definitions[name]])
                elif not hasattr(builtins, name):
                    return None
        return "\n\n".join(ast.unparse(self._body[i]) for i in sorted(needed)) + "\n"

    @staticmethod
    def _is_self_contained(node: ast.stmt) -> bool:
        nested = (n for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom)))
        return all(_is_safe_import(n) for n in nested)
