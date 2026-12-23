"""Builds a function call graph from source code."""

from __future__ import annotations

import ast
import builtins

import networkx as nx

MODULE_NODE = "<module>"


class _CallVisitor(ast.NodeVisitor):
    def __init__(self, defined: set[str]) -> None:
        self.graph = nx.DiGraph()
        self._defined = defined
        self._scope = [MODULE_NODE]
        self._class = ""

    def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
        outer, self._class = self._class, node.name
        self.generic_visit(node)
        self._class = outer

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        name = f"{self._class}.{node.name}" if self._class else node.name
        self.graph.add_node(name, kind="function")
        self._scope.append(name)
        self.generic_visit(node)
        self._scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef  # noqa: N815

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        name, kind = self._resolve(node.func)
        if name:
            caller = self._scope[-1]
            if caller not in self.graph:
                self.graph.add_node(caller, kind="module")
            if name not in self.graph:
                self.graph.add_node(name, kind=kind)
            self.graph.add_edge(caller, name)
        self.generic_visit(node)

    def _resolve(self, func: ast.expr) -> tuple[str, str]:
        text = ast.unparse(func) if isinstance(func, (ast.Name, ast.Attribute)) else ""
        if text.startswith("self.") and self._class:
            text = f"{self._class}.{text[5:]}"
        if text in self._defined:
            return text, "function"
        if isinstance(func, ast.Name) and hasattr(builtins, text):
            return f"<builtin>.{text}", "builtin"
        if isinstance(func, ast.Attribute) and not isinstance(
            func.value, (ast.Name, ast.Attribute)
        ):
            return f"<method>.{func.attr}", "external"
        return text, "external"


def _defined_names(tree: ast.Module) -> set[str]:
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        names |= {f"{cls.name}.{m.name}" for m in cls.body if isinstance(m, ast.FunctionDef)}
    return names


def build_call_graph(source: str) -> nx.DiGraph:
    """Nodes are functions, edges are calls; ``kind`` classifies each node."""
    tree = ast.parse(source)
    visitor = _CallVisitor(_defined_names(tree))
    visitor.visit(tree)
    return visitor.graph


def build_control_flow_graph(source: str) -> nx.DiGraph:
    """Statement level graph: nodes are lines, edges are possible transitions."""
    graph = nx.DiGraph()
    lines = source.splitlines()

    def add(node: ast.stmt) -> int:
        label = lines[node.lineno - 1].strip()
        graph.add_node(node.lineno, label=f"{node.lineno}: {label[:40]}", indent=node.col_offset)
        return node.lineno

    def connect(sources: list[tuple[int, str]], target: int) -> None:
        for origin, label in sources:
            graph.add_edge(origin, target, label=label)

    def walk(body: list[ast.stmt], entry: list, loop: tuple[int, list] | None) -> list:
        pending = entry
        for node in body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue
            line = add(node)
            connect(pending, line)
            pending = _successors(node, line, loop, walk, connect)
        return pending

    walk(ast.parse(source).body, [], None)
    return graph


def _successors(node: ast.stmt, line: int, loop, walk, connect) -> list:
    """Return the dangling edges that lead to whatever follows ``node``."""
    if isinstance(node, (ast.Return, ast.Raise)):
        return []
    if isinstance(node, (ast.Break, ast.Continue)) and loop:
        loop[1].append((line, node.__class__.__name__.lower()))
        return []
    if isinstance(node, ast.If):
        then = walk(node.body, [(line, "True")], loop)
        return then + (walk(node.orelse, [(line, "False")], loop) or [])
    if isinstance(node, (ast.For, ast.While)):
        jumps: list = []
        tail = walk(node.body, [(line, "True")], (line, jumps))
        connect(tail + [j for j in jumps if j[1] == "continue"], line)
        breaks = [j for j in jumps if j[1] == "break"]
        return walk(node.orelse, [(line, "False")], loop) + breaks
    if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.With)):
        inner = walk(node.body, [(line, "")], None if not isinstance(node, ast.With) else loop)
        return inner if isinstance(node, ast.With) else [(line, "")]
    if isinstance(node, ast.Try):
        exits = walk(node.body, [(line, "")], loop)
        for handler in node.handlers:
            exits += walk(handler.body, [(line, "except")], loop)
        return walk(node.finalbody, exits, loop) if node.finalbody else exits
    return [(line, "")]
