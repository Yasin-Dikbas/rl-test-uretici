"""Tests of the dataset layer and the batch module."""

from __future__ import annotations

import openpyxl
import pytest

from rltest.data.extraction import FunctionExtractor
from rltest.data.repositories import (
    DATASET_ROLES,
    SMALL_67,
    TESTGENEVAL,
    TESTGENEVAL_LITE,
    create_repository,
)
from rltest.domain.models import Problem
from rltest.services.batch import BatchService, save_report, summarize


@pytest.mark.parametrize("name", DATASET_ROLES)
def test_datasets_are_available_offline(name):
    problems = create_repository(name).load()
    assert len(problems) >= 67
    assert all(p.source for p in problems)


def test_training_and_experiment_data_do_not_overlap():
    lite = create_repository(TESTGENEVAL_LITE).load()
    full = create_repository(TESTGENEVAL).load()
    assert not {p.source for p in lite} & {p.source for p in full}


def test_every_small_program_compiles_after_corrections():
    problems = create_repository(SMALL_67).load()
    assert len(problems) == 67
    for problem in problems:
        compile(problem.source, problem.task_id, "exec")


def test_unknown_dataset_is_rejected():
    with pytest.raises(ValueError, match="Unknown dataset"):
        create_repository("nope")


def test_extractor_keeps_dependencies_and_rejects_unsafe_code():
    source = (
        "import os\nimport re\nLIMIT = 3\n"
        "def safe(x):\n    if x > LIMIT:\n        return re.escape('a')\n"
        "def unsafe(x):\n    if x:\n        os.remove(x)\n"
    )
    functions = dict(FunctionExtractor(source).extract())
    assert set(functions) == {"safe"}
    assert "LIMIT = 3" in functions["safe"] and "import os" not in functions["safe"]


def test_batch_reports_failures_and_successes(tmp_path, grade_source):
    problems = [Problem("good", "X", grade_source), Problem("bad", "X", "def f(:\n")]
    seen = []
    table = BatchService().run(problems, progress=lambda done, total, task: seen.append(done))
    summary = summarize(table, "X")
    assert seen == [1, 2]
    assert summary["Başarılı Analiz"] == 1 and summary["Compilation Rate (%)"] == 50
    workbook = openpyxl.load_workbook(save_report({"X": table}, tmp_path))
    assert workbook.sheetnames == ["Ozet", "X"]
