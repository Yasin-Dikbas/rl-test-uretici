"""Typed input generation: every public method is one test-data strategy."""

from __future__ import annotations

import ast
import contextlib
import random
import re
import string
from dataclasses import dataclass, field

from rltest.core.signatures import ANY, TypeSpec
from rltest.core.source_map import is_docstring
from rltest.core.stub import Stub

_ANY_KINDS = ("int", "str", "list", "float", "none", "dict")
_WRONG = (None, "abc", 3.5, [], -1, {})
_BOUNDS = {
    "int": (0, 1, -1, 2, 10, 100, 1000),
    "float": (0.0, 1.0, -1.0, 0.5, 100.0, 1e6),
    "str": ("", " ", "a", "A", "0", "aba", "Hello World", "a1 B2"),
}
_EMPTY = {
    "int": 0, "float": 0.0, "str": "", "bool": False, "bytes": b"", "none": None,
}  # fmt: skip
_STR, _INT = TypeSpec("str"), TypeSpec("int")
_PAIR = TypeSpec("tuple", (TypeSpec("list", (_INT,)), TypeSpec("list", (_INT,))))
_ALTERNATIVES = (
    _STR,
    _INT,
    TypeSpec("none"),
    TypeSpec("bool"),
    TypeSpec("list", (_INT,)),
    TypeSpec("list", (_STR,)),
    TypeSpec("list", (TypeSpec("tuple", (_INT, _INT)),)),
    TypeSpec("list", (TypeSpec("list", (_INT,)),)),
    TypeSpec("tuple", (_INT, _INT, _INT)),
    TypeSpec("dict", (_STR, _INT)),
    TypeSpec("dict", (_STR, _STR)),
    _PAIR,
)
_PUNCTUATION = " ()[]{}.,@-"


@dataclass
class Constants:
    """Literals mined from the program under test."""

    numbers: list[float] = field(default_factory=list)
    strings: list[str] = field(default_factory=list)

    @classmethod
    def mine(cls, tree: ast.Module) -> Constants:
        docstrings = {id(n.value) for n in ast.walk(tree) if is_docstring(n)}
        numbers: set = set()
        strings: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or id(node) in docstrings:
                continue
            if type(node.value) in (int, float) and abs(node.value) <= 100_000:
                numbers.add(node.value)
            elif isinstance(node.value, str) and 0 < len(node.value) <= 40:
                strings.add(node.value)
        return cls(sorted(numbers), sorted(strings))

    def __bool__(self) -> bool:
        return bool(self.numbers or self.strings)


def mine_examples(tree: ast.Module, name: str, arity: int) -> list[list]:
    """Literal arguments of ``>>> name(...)`` lines in any docstring of the program."""
    examples: list[list] = []
    for node in ast.walk(tree):
        if not is_docstring(node):
            continue
        for line in re.findall(r"^\s*>>> (.+)$", node.value.value, re.MULTILINE):
            examples += _literal_calls(line, name, arity)
    return examples


def _literal_calls(line: str, name: str, arity: int) -> list[list]:
    try:
        calls = [n for n in ast.walk(ast.parse(line)) if isinstance(n, ast.Call)]
    except SyntaxError:
        return []
    found = []
    for call in calls:
        called = getattr(call.func, "id", getattr(call.func, "attr", ""))
        if called == name and len(call.args) == arity and not call.keywords:
            with contextlib.suppress(ValueError, TypeError, SyntaxError):
                found.append([ast.literal_eval(argument) for argument in call.args])
    return found


class InputGenerator:
    """Creates literal argument values that fit a :class:`TypeSpec`."""

    def __init__(self, rng: random.Random, constants: Constants) -> None:
        self._rng = rng
        self._constants = constants

    def random(self, spec: TypeSpec):
        return self._build(spec, self._random_scalar, 0, (0, 5))

    def boundary(self, spec: TypeSpec):
        return self._build(spec, self._boundary_scalar, 0, (0, 2))

    def constant(self, spec: TypeSpec):
        return self._build(spec, self._constant_scalar, 0, (1, 4))

    def large(self, spec: TypeSpec):
        return self._build(spec, self._large_scalar, 0, (8, 16))

    def empty(self, spec: TypeSpec):
        spec = self._resolve(spec)
        if spec.kind == "tuple":
            return tuple(self.empty(a) for a in spec.args)
        containers = {"list": list, "dict": dict, "set": set}
        return containers[spec.kind]() if spec.kind in containers else _EMPTY[spec.kind]

    def wrong_type(self):
        value = self._rng.choice(_WRONG)
        return type(value)() if isinstance(value, (list, dict)) else value

    def other_type(self, value):
        """A plausible value whose type differs from ``value``."""
        options = [spec for spec in _ALTERNATIVES if spec.kind != type(value).__name__]
        return self.constant(self._rng.choice(options))

    def stub(self) -> Stub:
        return Stub(self._rng.choice((0, 1, 1, 2)))

    def mutate(self, value, spec: TypeSpec):
        """Small change to an existing value."""
        rng = self._rng
        if isinstance(value, bool):
            return not value
        if isinstance(value, int):
            return rng.choice((value + 1, value - 1, -value, value * 2, value // 2))
        if isinstance(value, float):
            return rng.choice((value + 1.0, value - 1.0, -value, value * 2, value / 2))
        if isinstance(value, str):
            return self._mutate_text(value)
        if isinstance(value, list):
            return self._mutate_list(value, spec)
        if isinstance(value, tuple) and value:
            index = rng.randrange(len(value))
            items = list(value)
            items[index] = self.mutate(items[index], ANY)
            return tuple(items)
        return self.random(spec)

    def _mutate_text(self, text: str) -> str:
        position = self._rng.randint(0, len(text))
        options = (
            text[:position] + self._token() + text[position:],
            text[:position] + text[position + 1 :],
            text + text[::-1],
            text.swapcase(),
            text + self._token(),
        )
        return self._rng.choice(options)

    def _mutate_list(self, items: list, spec: TypeSpec) -> list:
        rng = self._rng
        element = spec.args[0] if spec.kind == "list" and spec.args else ANY
        result = list(items)
        choice = rng.randrange(5)
        if choice == 0 or not result:
            return [*result, self.constant(element)]
        if choice == 1:
            result.pop(rng.randrange(len(result)))
        elif choice == 2:
            result.append(rng.choice(result))
        elif choice == 3:
            result.reverse()
        else:
            index = rng.randrange(len(result))
            result[index] = self.mutate(result[index], element)
        return result

    def _resolve(self, spec: TypeSpec) -> TypeSpec:
        while spec.kind in ("any", "union"):
            if spec.kind == "any":
                return TypeSpec(self._rng.choice(_ANY_KINDS))
            spec = self._rng.choice(spec.args)
        return spec

    def _build(self, spec: TypeSpec, scalar, depth: int, size: tuple[int, int]):
        spec = self._resolve(spec)
        if spec.kind == "none":
            return None
        if spec.kind == "bool":
            return self._rng.random() < 0.5
        if spec.kind == "bytes":
            return scalar("str").encode()
        if spec.kind in _BOUNDS:
            return scalar(spec.kind)
        return self._build_container(spec, scalar, depth, size if depth < 2 else (0, 2))

    def _build_container(self, spec: TypeSpec, scalar, depth: int, size: tuple[int, int]):
        if spec.kind == "tuple":
            members = spec.args or (TypeSpec("int"),) * 2
            return tuple(self._build(a, scalar, depth + 1, size) for a in members)
        count = self._rng.randint(*size)
        if spec.kind == "dict":
            key = spec.args[0] if spec.args else TypeSpec("str")
            value = spec.args[1] if len(spec.args) > 1 else TypeSpec("int")
            keys = [self._build(key, scalar, 2, size) for _ in range(count)]
            return {k: self._build(value, scalar, depth + 1, size) for k in keys if _hashable(k)}
        element = spec.args[0] if spec.args else TypeSpec("int")
        items = [self._build(element, scalar, depth + 1, size) for _ in range(count)]
        return {i for i in items if _hashable(i)} if spec.kind == "set" else items

    def _random_scalar(self, kind: str):
        rng = self._rng
        if kind == "int":
            return rng.randint(-100, 100)
        if kind == "float":
            return round(rng.uniform(-100, 100), 2)
        alphabet = string.ascii_letters + string.digits + _PUNCTUATION
        return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 10)))

    def _boundary_scalar(self, kind: str):
        return self._rng.choice(_BOUNDS[kind])

    def _constant_scalar(self, kind: str):
        rng = self._rng
        if not (self._constants.strings if kind == "str" else self._constants.numbers):
            return self._boundary_scalar(kind)
        if kind == "str":
            return "".join(self._token() for _ in range(rng.randint(1, 4)))
        base = rng.choice(self._constants.numbers) + rng.choice((-1, 0, 0, 1))
        return int(base) if kind == "int" else float(base)

    def _large_scalar(self, kind: str):
        rng = self._rng
        if kind == "int":
            return rng.randint(100, 5000)
        if kind == "float":
            return round(rng.uniform(100, 5000), 2)
        return "".join(self._token() for _ in range(rng.randint(5, 12)))

    def _token(self) -> str:
        if self._constants.strings and self._rng.random() < 0.6:
            return self._rng.choice(self._constants.strings)
        return self._rng.choice(string.ascii_letters + string.digits + _PUNCTUATION)


def _hashable(value) -> bool:
    try:
        hash(value)
    except TypeError:
        return False
    return True
