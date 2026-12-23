"""Tests of uploads that consist of several files."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from rltest.data.project import ProjectError, build_project
from rltest.domain.models import Status, SuiteResult
from rltest.sandbox import container
from rltest.services.analysis import AnalysisService, merge_suites, unmeasured

EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "ornek" / "magaza_projesi"


def zipped(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def example_files(prefix: str = "") -> dict[str, str]:
    return {
        prefix + path.relative_to(EXAMPLE).as_posix(): path.read_text(encoding="utf-8")
        for path in EXAMPLE.rglob("*.py")
    }


def analyze(files: dict[str, str], **options):
    project = build_project([("project.zip", zipped(files))])
    return AnalysisService().analyze_project(project, **options)


def test_archive_is_read_without_its_outer_folder():
    files = example_files("magaza-main/") | {"magaza-main/.git/x.py": "x = 1"}
    project = build_project([("project.zip", zipped(files))])
    assert project.code_paths == ("magaza/indirim.py", "magaza/sepet.py", "magaza/urun.py")
    assert project.test_paths == ("tests/test_sepet.py",)
    assert project.module_name("magaza/sepet.py") == "magaza.sepet"


def test_unsafe_paths_are_ignored():
    project = build_project([("p.zip", zipped({"../evil.py": "x = 1", "good.py": "x = 1"}))])
    assert list(project.files) == ["good.py"]


@pytest.mark.parametrize(
    "uploads",
    [
        [("broken.zip", b"no archive")],
        [("a.py", b"x = 1"), ("a.py", b"x = 2")],
        [(f"m{i}.py", b"x = 1") for i in range(61)],
    ],
)
def test_unusable_uploads_are_explained(uploads):
    with pytest.raises(ProjectError):
        build_project(uploads)


def test_project_files_import_each_other():
    results = analyze(example_files())
    assert {result.status for result in results.values()} == {Status.OK}
    basket = results["magaza/sepet.py"]
    assert basket.user.test_count == basket.user.passed == 2, basket.user.errors
    assert basket.user.coverage.missed_lines == [15, 16, 17]
    assert basket.user.mutation_score > 0
    for result in results.values():
        assert result.generated.coverage.line_rate == 100
        assert result.generated.passed == result.generated.test_count, result.generated.errors


def test_coverage_of_project_matches_coverage_py(tmp_path):
    results = analyze(example_files(), budget=10, max_mutants=5)
    for name, text in example_files().items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    run = [sys.executable, "-m", "coverage"]
    (tmp_path / "rc").write_text("[run]\nsource = magaza\n")
    for command in (["run", "--rcfile=rc", "-m", "pytest", "-q"], ["json", "-o", "out.json"]):
        subprocess.run([*run, *command], cwd=tmp_path, check=True, capture_output=True)
    files = json.loads((tmp_path / "out.json").read_text())["files"]
    reference = {Path(name).as_posix(): data["missing_lines"] for name, data in files.items()}
    for path, result in results.items():
        assert result.user.coverage.missed_lines == reference[path]


@pytest.mark.parametrize(
    "files",
    [
        {"src/shop/__init__.py": "",
         "src/shop/a.py": "from .b import g\ndef f(n: int): return g(n)\n",
         "src/shop/b.py": "def g(n): return n + 1\n"},
        {"src/a.py": "from src.b import g\ndef f(n: int): return g(n)\n",
         "src/b.py": "def g(n): return n + 1\n"},
        {"a.py": "import b\ndef f(n: int): return b.g(n)\n",
         "b.py": "import a\ndef g(n): return n + 1\n"},
        {"pkg/__init__.py": "from .b import g\ndef f(n: int): return g(n)\n",
         "pkg/b.py": "def g(n): return n + 1\n"},
        {"a.py": "from pathlib import Path\ndef f(n: int):\n"
                 "    return Path(__file__).with_name('d.txt').read_text()\n",
         "b.py": "def g(n): return n\n", "d.txt": "data"},
    ],
    ids=["relative", "src-name", "circular", "package-init", "data-file"],
)  # fmt: skip
def test_project_layouts(files):
    for path, result in analyze(files).items():
        assert result.status is Status.OK, (path, result.message)
        assert result.generated.coverage.line_rate == 100, path
        assert result.generated.passed == result.generated.test_count > 0


def test_broken_files_do_not_stop_the_project():
    files = {
        "bad.py": "def f(:\n",
        "missing.py": "import no_such_module\n",
        "loop.py": "def g(n):\n    while True:\n        n = 1\n",
        "good.py": "from loop import g\ndef f(n: int):\n    if n > 5:\n"
        "        g(n)\n    return n\n",
        "test_broken.py": "def test_a(:\n",
        "test_good.py": "from good import f\ndef test_f():\n    assert f(1) == 1\n",
    }
    results = analyze(files)
    assert results["bad.py"].status is Status.SYNTAX_ERROR
    assert results["missing.py"].status is Status.LOAD_ERROR
    good = results["good.py"]
    assert good.status is Status.OK
    assert good.generated.coverage.missed_lines == [4]  # calls that never end are no tests
    assert good.user.passed == 1 and good.user.compilation_rate == 50 and good.user.errors


def test_large_library_can_be_imported():
    files = {"a.py": "import pandas\nimport b\ndef f(n: int): return n\n", "b.py": "x = 1\n"}
    assert analyze(files)["a.py"].status is Status.OK


def test_totals_count_files_that_could_not_run():
    measured = SuiteResult(test_count=2, passed=2, compilation_rate=100.0)
    measured.coverage.total_lines, measured.coverage.covered_lines = 2, [1, 2]
    total = merge_suites([measured, unmeasured("x = 1\ny = 2\n")], same_tests=False)
    assert total.coverage.line_rate == 50
    assert (total.test_count, total.compilation_rate) == (2, 100)
    assert unmeasured("def f(:").coverage.total_lines == 0


def upload(files: dict[str, bytes], tests: dict[str, bytes] | None = None) -> AppTest:
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    app.radio(key="origin").set_value("Dosya yükle").run()
    app.file_uploader(key="code_file").set_value(
        [(name, data, "application/octet-stream") for name, data in files.items()]
    ).run()
    if tests:
        app.file_uploader(key="test_file").set_value(
            [(name, data, "text/x-python") for name, data in tests.items()]
        ).run()
    return app


def test_project_is_analysed_in_the_interface():
    app = upload({"magaza.zip": zipped(example_files())})
    app.button(key="run").click().run()
    assert not app.exception and not app.error
    titles = [element.value for element in app.subheader]
    assert titles[:2] == ["Proje toplamı: yüklenen testler",
                          "Proje toplamı: RL ajanının ürettiği testler"]  # fmt: skip
    app.selectbox(key="project_file").set_value("magaza/urun.py").run()
    assert not app.exception
    assert [element.value for element in app.header] == ["magaza/urun.py"]


def test_interface_explains_broken_project_file():
    app = upload({"bad.py": b"def f(:\n", "good.py": b"def f(n: int): return n\n"})
    assert app.error and not app.exception
    app.button(key="run").click().run()
    assert not app.exception
    app = upload({"broken.zip": b"x"})
    assert app.error and not app.exception


def fake_docker(monkeypatch, message: str) -> None:
    result = subprocess.CompletedProcess([], 1, b"", message.encode())
    monkeypatch.setattr(container.subprocess, "run", lambda *_a, **_k: result)


@pytest.mark.parametrize(
    ("message", "error"),
    [
        ("failed to connect to the docker API at npipe:////./pipe/x", container.DockerUnavailable),
        ("Cannot connect to the Docker daemon", container.DockerUnavailable),
        ("docker: Error response from daemon: No such image: a:b", container.ImageMissing),
        ("something else", container.ContainerError),
    ],
)
def test_docker_problems_are_distinguished(monkeypatch, message, error):
    fake_docker(monkeypatch, message)
    with pytest.raises(container.ContainerError) as caught:
        container.docker("info")
    assert caught.type is error
    assert not container.is_docker_running()


def test_batch_with_closed_docker_is_not_started(monkeypatch):
    fake_docker(monkeypatch, "Cannot connect to the Docker daemon")
    app = AppTest.from_string(
        "from rltest.ui import pages\npages.batch_page()", default_timeout=60
    ).run()
    app.multiselect(key="batch_datasets").set_value(["TestGenEvalLite (Docker)"]).run()
    app.button(key="batch_run").click().run()
    assert not app.exception and "Docker Desktop" in app.error[0].value
