"""End-to-end tests that drive the real user interface."""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

from rltest.config import Settings


@pytest.fixture
def app() -> AppTest:
    return AppTest.from_file("../app.py", default_timeout=90).run()


def metric(app: AppTest, label: str) -> str:
    return next(m.value for m in app.metric if m.label == label)


def test_dataset_program_is_analysed(app):
    app.button(key="run").click().run()
    assert not app.exception
    assert metric(app, "Test sayısı") != "0"


def test_pasted_code_is_analysed(app, grade_source):
    app.radio(key="origin").set_value("Kod yapıştır").run()
    assert app.info
    app.text_area(key="code_text").set_value(grade_source).run()
    app.button(key="run").click().run()
    assert not app.exception
    assert metric(app, "Cover Rate (satır)") == "%100.0"


@pytest.mark.parametrize("code", ["def f(:", "\x00", "x = 1", "import nope\ndef f(a): pass"])
def test_invalid_code_shows_message_instead_of_crash(app, code):
    app.radio(key="origin").set_value("Kod yapıştır").run()
    app.text_area(key="code_text").set_value(code).run()
    if not app.error:
        app.button(key="run").click().run()
    assert not app.exception and app.error


def test_control_flow_graph_is_available(app):
    app.radio(key="graph_kind").set_value("Kontrol akış grafı").run()
    assert not app.exception


@pytest.mark.parametrize("page", ["batch_page", "model_page"])
def test_other_pages_open(page):
    script = f"from rltest.ui import pages\npages.{page}()"
    app = AppTest.from_string(script, default_timeout=60).run()
    assert not app.exception


def test_batch_can_be_started(tmp_path, monkeypatch):
    monkeypatch.setattr(Settings(), "report_dir", tmp_path)
    app = AppTest.from_string(
        "from rltest.ui import pages\npages.batch_page()", default_timeout=120
    ).run()
    app.number_input(key="batch_limit").set_value(2).run()
    app.button(key="batch_run").click().run()
    assert not app.exception
    assert app.subheader[0].value == "Veri seti özeti"
    assert list(tmp_path.glob("batch_*.xlsx"))
