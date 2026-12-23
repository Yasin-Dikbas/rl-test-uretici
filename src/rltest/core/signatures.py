"""Finds callable targets in a program and works out their parameter types."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from rltest.core.source_map import first_line


@dataclass(frozen=True)
class TypeSpec:
    """Simplified type: ``kind`` plus element types."""

    kind: str
    args: tuple[TypeSpec, ...] = ()


ANY = TypeSpec("any")
NONE = TypeSpec("none")

_KINDS = {
    "int": "int", "float": "float", "str": "str", "bool": "bool", "bytes": "bytes",
    "complex": "float", "number": "float", "decimal": "float", "text": "str", "anystr": "str",
    "list": "list", "sequence": "list", "iterable": "list", "collection": "list",
    "mutablesequence": "list", "iterator": "list", "tuple": "tuple", "set": "set",
    "frozenset": "set", "abstractset": "set", "dict": "dict", "mapping": "dict",
    "mutablemapping": "dict", "defaultdict": "dict", "none": "none", "any": "any",
    "object": "any",
}  # fmt: skip
_STR_METHODS = {
    "split", "lower", "upper", "strip", "lstrip", "rstrip", "startswith", "endswith", "replace",
    "join", "isdigit", "isalpha", "encode", "splitlines", "partition", "rpartition", "format",
    "title", "capitalize", "find", "rfind", "rsplit", "isalnum", "isspace", "swapcase", "ljust",
}  # fmt: skip
_LIST_METHODS = {"append", "sort", "extend", "insert", "reverse"}
_DICT_METHODS = {"items", "keys", "values", "get", "update", "setdefault"}
_METHOD_KINDS = ((_STR_METHODS, "str"), (_LIST_METHODS, "list"), (_DICT_METHODS, "dict"))
_NUMERIC_NAMES = {"n", "i", "j", "k", "x", "y", "m", "num", "number", "count", "size", "length"}
_STRING_NAMES = {"s", "text", "string", "name", "value", "line", "path", "msg", "word", "sql"}


@dataclass(frozen=True)
class Target:
    """A function or method that tests can call."""

    name: str
    params: tuple[TypeSpec, ...]
    start: int
    end: int
    owner: str = ""
    ctor_params: tuple[TypeSpec, ...] = field(default=())
    ctor_lines: tuple[int, int] = (0, 0)
    on_class: bool = False  # class and static methods need no instance

    @property
    def specs(self) -> tuple[TypeSpec, ...]:
        return self.ctor_params + self.params

    @property
    def qualified_name(self) -> str:
        return f"{self.owner}.{self.name}" if self.owner else self.name


def parse_annotation(node: ast.expr | None) -> TypeSpec:
    """Convert an annotation expression to a :class:`TypeSpec`."""
    if node is None:
        return ANY
    if isinstance(node, ast.Constant):
        return _parse_constant(node)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _union([parse_annotation(node.left), parse_annotation(node.right)])
    if isinstance(node, ast.Subscript):
        return _parse_generic(node)
    return TypeSpec(_KINDS.get(_last_name(node).lower(), "any"))


def _last_name(node: ast.expr) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _parse_constant(node: ast.Constant) -> TypeSpec:
    if node.value is None:
        return NONE
    if not isinstance(node.value, str):
        return ANY
    try:
        return parse_annotation(ast.parse(node.value, mode="eval").body)
    except SyntaxError:
        return ANY


def _parse_generic(node: ast.Subscript) -> TypeSpec:
    base = _last_name(node.value)
    items = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
    concrete = [i for i in items if not (isinstance(i, ast.Constant) and i.value is Ellipsis)]
    args = [parse_annotation(i) for i in concrete]
    if base == "Optional":
        return _union([*args, NONE])
    if base == "Union":
        return _union(args)
    kind = _KINDS.get(base.lower(), "any")
    variadic = len(concrete) < len(items)
    return TypeSpec("list" if kind == "tuple" and variadic else kind, tuple(args))


def _union(options: list[TypeSpec]) -> TypeSpec:
    flat: list[TypeSpec] = []
    for option in options:
        for item in option.args if option.kind == "union" else (option,):
            if item not in flat:
                flat.append(item)
    return flat[0] if len(flat) == 1 else TypeSpec("union", tuple(flat))


class _UsageVoter(ast.NodeVisitor):
    """Guesses the type of an unannotated parameter from how it is used."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._votes: dict[str, int] = {}

    def infer(self, function: ast.FunctionDef) -> TypeSpec:
        self.visit(function)
        lowered = self._name.lower()
        if lowered in _STRING_NAMES or lowered.endswith(("name", "str", "string", "text")):
            self._vote("str")
        elif lowered in _NUMERIC_NAMES:
            self._vote("int")
        return TypeSpec(max(self._votes, key=self._votes.get)) if self._votes else ANY

    def _vote(self, kind: str, weight: int = 1) -> None:
        self._votes[kind] = self._votes.get(kind, 0) + weight

    def _is_param(self, node: ast.AST) -> bool:
        return isinstance(node, ast.Name) and node.id == self._name

    def visit_Attribute(self, node: ast.Attribute) -> None:  # noqa: N802
        if self._is_param(node.value):
            for methods, kind in _METHOD_KINDS:
                if node.attr in methods:
                    self._vote(kind, 3)
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:  # noqa: N802
        self._vote_operands([node.left, *node.comparators])
        self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> None:  # noqa: N802
        formatting = isinstance(node.op, ast.Mod) and not _is_number(node.right)
        if not (formatting and self._is_param(node.left)):
            self._vote_operands([node.left, node.right])
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:  # noqa: N802
        if self._is_param(node.iter):
            self._vote("list")
        self.generic_visit(node)

    visit_comprehension = visit_For

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        if any(self._is_param(a) for a in node.args):
            self._vote_call(node.func)
        self.generic_visit(node)

    def _vote_operands(self, operands: list[ast.expr]) -> None:
        if not any(self._is_param(o) for o in operands):
            return
        for operand in operands:
            if _is_number(operand):
                self._vote("int", 2)
            elif isinstance(operand, ast.Constant) and isinstance(operand.value, str):
                self._vote("str", 2)

    def _vote_call(self, func: ast.expr) -> None:
        if isinstance(func, ast.Name):
            if func.id in {"range", "abs", "round", "divmod", "chr", "pow"}:
                self._vote("int", 2)
            elif func.id in {"len", "sorted", "sum", "enumerate", "reversed", "max", "min"}:
                self._vote("list")
        elif isinstance(func, ast.Attribute):
            module = getattr(func.value, "id", "")
            if module == "re" or func.attr in {"match", "search", "sub", "findall", "fullmatch"}:
                self._vote("str", 2)
            elif module == "math":
                self._vote("float", 2)


def _is_number(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) in (int, float)


def _param_specs(function: ast.FunctionDef, skip_first: bool) -> tuple[TypeSpec, ...]:
    """Positional parameters; ``*args`` expands to two values."""
    positional = [*function.args.posonlyargs, *function.args.args]
    specs = []
    for arg in positional[1:] if skip_first else positional:
        spec = parse_annotation(arg.annotation)
        specs.append(_UsageVoter(arg.arg).infer(function) if spec == ANY else spec)
    if function.args.vararg:
        specs += [parse_annotation(function.args.vararg.annotation)] * 2
    return tuple(specs)


def _is_callable_positionally(function: ast.FunctionDef) -> bool:
    return all(default is not None for default in function.args.kw_defaults)


def _class_targets(cls: ast.ClassDef) -> list[Target]:
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    init = methods.get("__init__")
    ctor = _param_specs(init, skip_first=True) if init else ()
    lines = (first_line(init), init.end_lineno) if init else (0, 0)
    targets = []
    for name, node in methods.items():
        decorators = [_last_name(d) for d in node.decorator_list]
        if name.startswith("_") or not _is_callable_positionally(node):
            continue
        span = (first_line(node), node.end_lineno)
        if decorators in (["classmethod"], ["staticmethod"]):
            specs = _param_specs(node, skip_first=decorators == ["classmethod"])
            targets.append(Target(name, specs, *span, cls.name, on_class=True))
        elif not decorators and node.args.args:
            specs = _param_specs(node, skip_first=True)
            targets.append(Target(name, specs, *span, cls.name, ctor, lines))
    return targets


def find_targets(tree: ast.Module, entry_point: str = "") -> list[Target]:
    """List testable functions and methods, the entry point first."""
    targets: list[Target] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and _is_callable_positionally(node):
            specs = _param_specs(node, skip_first=False)
            targets.append(Target(node.name, specs, first_line(node), node.end_lineno))
        elif isinstance(node, ast.ClassDef):
            targets += _class_targets(node)
    return sorted(targets, key=lambda t: t.name != entry_point)
