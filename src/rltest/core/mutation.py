"""Mutation operators working on the abstract syntax tree."""

from __future__ import annotations

import ast
import copy
import random
import re
from collections.abc import Iterator
from dataclasses import dataclass

from rltest.core.source_map import first_line, is_docstring

_BINARY = {
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.Div: ast.Mult,
    ast.FloorDiv: ast.Mult, ast.Mod: ast.Mult, ast.Pow: ast.Mult,
}  # fmt: skip
_COMPARE = {
    ast.Lt: (ast.LtE, ast.GtE), ast.LtE: (ast.Lt, ast.Gt), ast.Gt: (ast.GtE, ast.LtE),
    ast.GtE: (ast.Gt, ast.Lt), ast.Eq: (ast.NotEq,), ast.NotEq: (ast.Eq,),
    ast.In: (ast.NotIn,), ast.NotIn: (ast.In,), ast.Is: (ast.IsNot,), ast.IsNot: (ast.Is,),
}  # fmt: skip


@dataclass(frozen=True)
class Mutant:
    line: int
    description: str
    tree: ast.Module


def _variants(node: ast.AST) -> Iterator[tuple[str, dict]]:
    """Yield (description, attribute changes) for every mutation of ``node``."""
    if isinstance(node, (ast.BinOp, ast.AugAssign)) and type(node.op) in _BINARY:
        new = _BINARY[type(node.op)]
        yield f"{type(node.op).__name__} -> {new.__name__}", {"op": new()}
    elif isinstance(node, ast.Compare):
        for new in _COMPARE.get(type(node.ops[0]), ()):
            label = f"{type(node.ops[0]).__name__} -> {new.__name__}"
            yield label, {"ops": [new(), *node.ops[1:]]}
    elif isinstance(node, ast.BoolOp):
        new = ast.Or if isinstance(node.op, ast.And) else ast.And
        yield f"{type(node.op).__name__} -> {new.__name__}", {"op": new()}
    elif isinstance(node, ast.Constant):
        yield from _constant_variants(node)
    elif isinstance(node, ast.Return) and not (
        node.value is None or (isinstance(node.value, ast.Constant) and node.value.value is None)
    ):
        yield "return value -> None", {"value": ast.Constant(value=None)}
    elif isinstance(node, (ast.If, ast.While)):
        yield "negate condition", {"test": ast.UnaryOp(op=ast.Not(), operand=node.test)}


def _constant_variants(node: ast.Constant) -> Iterator[tuple[str, dict]]:
    if isinstance(node.value, bool):
        yield f"{node.value} -> {not node.value}", {"value": not node.value}
    elif isinstance(node.value, (int, float)):
        yield f"{node.value} -> {node.value + 1}", {"value": node.value + 1}
    elif isinstance(node.value, str):
        yield f"{node.value!r} -> mutated text", {"value": f"XX{node.value}"}


def _is_main_guard(node: ast.AST) -> bool:
    return isinstance(node, ast.If) and "__name__" in ast.dump(node.test)


def _mutable_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Depth-first walk that skips docstrings, annotations and main guards."""
    if is_docstring(node) or _is_main_guard(node):
        return
    if hasattr(node, "lineno"):
        yield node
    for name, value in ast.iter_fields(node):
        if name in {"annotation", "returns", "format_spec"}:
            continue
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, ast.AST):
                yield from _mutable_nodes(child)


@dataclass(frozen=True)
class SourceMutant:
    """Mutant as text; lines above the mutated expression keep their numbers."""

    line: int
    description: str
    source: str
    function: str
    function_line: int


def generate_source_mutants(source: str, limit: int, rng: random.Random) -> list[SourceMutant]:
    """Mutants inside function bodies, for code that another Python version runs."""
    sites = [
        (function, node, label, changes)
        for function in _outer_functions(ast.parse(source))
        for statement in function.body
        for node in _mutable_nodes(statement)
        for label, changes in _variants(node)
    ]
    chosen = sorted(rng.sample(range(len(sites)), min(limit, len(sites))))
    return [
        SourceMutant(
            node.lineno,
            label,
            _replace_text(source, node, changes),
            function.name,
            first_line(function),
        )
        for function, node, label, changes in (sites[i] for i in chosen)
    ]


def _outer_functions(node: ast.AST) -> Iterator[ast.FunctionDef]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef):
            yield child
        elif isinstance(child, ast.stmt):
            yield from _outer_functions(child)


def _replace_text(source: str, node: ast.AST, changes: dict) -> str:
    if "test" in changes:
        old, new = node.test, changes["test"]
    else:
        old, new = node, copy.copy(node)
        for attribute, value in changes.items():
            setattr(new, attribute, value)
    text = ast.unparse(new)
    if isinstance(old, ast.expr):
        text = f"({text})"
    lines = [line.encode() for line in re.split(r"(?<=\n)", source)]
    before = b"".join(lines[: old.lineno - 1]) + lines[old.lineno - 1][: old.col_offset]
    after = lines[old.end_lineno - 1][old.end_col_offset :] + b"".join(lines[old.end_lineno :])
    return (before + text.encode() + after).decode()


def generate_mutants(source: str, limit: int, rng: random.Random) -> list[Mutant]:
    """Create up to ``limit`` first-order mutants, sampled without replacement."""
    tree = ast.parse(source)
    sites = [
        (index, label, changes, node.lineno)
        for index, node in enumerate(_mutable_nodes(tree))
        for label, changes in _variants(node)
    ]
    chosen = sorted(rng.sample(range(len(sites)), min(limit, len(sites))))
    mutants = []
    for index, label, changes, line in (sites[i] for i in chosen):
        clone = copy.deepcopy(tree)
        target = next(n for i, n in enumerate(_mutable_nodes(clone)) if i == index)
        for attribute, value in changes.items():
            setattr(target, attribute, copy.deepcopy(value))
        mutants.append(Mutant(line, label, ast.fix_missing_locations(clone)))
    return mutants
