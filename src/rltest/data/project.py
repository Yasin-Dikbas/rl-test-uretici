"""Turns uploaded files (or a zip archive) into one project with code and tests."""

from __future__ import annotations

import ast
import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath

Upload = tuple[str, bytes]

MAX_FILES = 400
MAX_CODE_FILES = 60
MAX_FILE_BYTES = 1_000_000
_SKIPPED_FOLDERS = {"__pycache__", "__MACOSX", "venv", "env", "node_modules", "site-packages"}
_NOT_TESTED = {"setup.py", "conftest.py"}
_SRC_IMPORT = re.compile(r"^\s*(?:from|import)\s+src\b", re.MULTILINE)


class ProjectError(ValueError):
    """The upload cannot be used; the message is shown to the user."""


@dataclass(frozen=True)
class Project:
    """All files of the user's project, addressed by their relative paths."""

    files: dict[str, str]
    code_paths: tuple[str, ...]
    test_paths: tuple[str, ...] = ()
    root: str = ""  # "src/" when the packages live in a src folder

    def module_name(self, path: str) -> str:
        """``src/shop/cart.py`` -> ``shop.cart``"""
        name = path.removeprefix(self.root).removesuffix(".py").removesuffix("/__init__")
        return name.replace("/", ".")

    @property
    def is_single_file(self) -> bool:
        """One program with at most one test file needs no project handling."""
        return len(self.code_paths) == 1 and len(self.files) == 1 + len(self.test_paths) <= 2


def decode(data: bytes) -> str:
    """Read an uploaded file; Turkish Windows editors may not use UTF-8."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1254", errors="replace")


def is_test_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def build_project(code: Iterable[Upload], tests: Iterable[Upload] = ()) -> Project:
    """Collect every upload; tests inside an archive are recognised by their names."""
    files: dict[str, str] = {}
    for name, data in code:
        members = _read_archive(data) if name.lower().endswith(".zip") else {name: decode(data)}
        _add(files, members)
    uploaded_tests = {name: decode(data) for name, data in tests}
    _add(files, uploaded_tests)
    python_files = [path for path in sorted(files) if path.endswith(".py")]
    test_paths = tuple(p for p in python_files if p in uploaded_tests or is_test_file(p))
    code_paths = tuple(p for p in python_files if p not in test_paths and _is_tested(p, files[p]))
    if len(code_paths) > MAX_CODE_FILES:
        raise ProjectError(f"Proje en fazla {MAX_CODE_FILES} Python dosyası içerebilir.")
    in_src = any(path.startswith("src/") for path in code_paths)
    uses_src_name = any(_SRC_IMPORT.search(files[path]) for path in python_files)
    return Project(files, code_paths, test_paths, "src/" if in_src and not uses_src_name else "")


def _add(files: dict[str, str], members: dict[str, str]) -> None:
    for path, text in members.items():
        if files.get(path, text) != text:
            raise ProjectError(f"Aynı adlı iki farklı dosya yüklendi: {path}")
        files[path] = text


def _is_tested(path: str, source: str) -> bool:
    if PurePosixPath(path).name in _NOT_TESTED:
        return False
    try:
        return bool(ast.parse(source).body)
    except (SyntaxError, ValueError):
        return True  # reported as a file that does not compile


def _read_archive(data: bytes) -> dict[str, str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = [m for m in archive.infolist() if _is_wanted(m)]
            if len(members) > MAX_FILES:
                raise ProjectError(f"Arşiv en fazla {MAX_FILES} dosya içerebilir.")
            contents = {m.filename: archive.read(m) for m in members}
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ProjectError("Zip dosyası açılamadı. Bozuk veya parolalı olabilir.") from error
    return _without_common_folder(
        {path: decode(raw) for path, raw in contents.items() if _is_text(path, raw)}
    )


def _is_wanted(member: zipfile.ZipInfo) -> bool:
    parts = PurePosixPath(member.filename).parts
    unsafe = member.filename.startswith("/") or ".." in parts or ":" in member.filename
    hidden = any(part in _SKIPPED_FOLDERS or part.startswith(".") for part in parts)
    return not (member.is_dir() or unsafe or hidden or member.file_size > MAX_FILE_BYTES)


def _is_text(path: str, raw: bytes) -> bool:
    if path.endswith(".py"):
        return True
    try:
        return "\0" not in raw.decode("utf-8")
    except UnicodeDecodeError:
        return False


def _without_common_folder(files: dict[str, str]) -> dict[str, str]:
    """Archives often wrap the project in one folder that is not a package."""
    while files:
        folder = next(iter(files)).partition("/")[0] + "/"
        wrapped = all(path.startswith(folder) for path in files)
        if not wrapped or folder == "src/" or f"{folder}__init__.py" in files:
            break
        files = {path.removeprefix(folder): text for path, text in files.items()}
    return files
