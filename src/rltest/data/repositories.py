"""Data access layer: every dataset is read through the same interface."""

from __future__ import annotations

import gzip
import json
from abc import ABC, abstractmethod
from pathlib import Path

import openpyxl

from rltest.config import Settings
from rltest.domain.models import Problem

SMALL_67 = "67_Python_Code_Small"
TESTGENEVAL_LITE = "TestGenEvalLite"
TESTGENEVAL = "TestGenEval"
TESTGENEVAL_LITE_DOCKER = "TestGenEvalLite (Docker)"
TESTGENEVAL_DOCKER = "TestGenEval (Docker)"
HUMANEVAL = "HumanEval"

DATASET_ROLES = {
    TESTGENEVAL_LITE: "Geliştirme: RL eğitimi ve ödül ayarı",
    TESTGENEVAL: "Ana deney",
    HUMANEVAL: "Bağımsız dış test",
    SMALL_67: "Bağımsız dış test",
    TESTGENEVAL_LITE_DOCKER: "Geliştirme kümesinin dosyaları, Docker içinde",
    TESTGENEVAL_DOCKER: "Ana deneyin tamamı: 1210 dosya, Docker içinde",
}


class DatasetRepository(ABC):
    """Read-only access to a collection of problems."""

    def __init__(self, name: str, path: Path) -> None:
        self.name = name
        self._path = path

    @abstractmethod
    def load(self) -> list[Problem]:
        """Return all problems in a stable order."""


class JsonlRepository(DatasetRepository):
    """Problems stored as one JSON object per line."""

    def load(self) -> list[Problem]:
        opener = gzip.open if self._path.suffix == ".gz" else open
        with opener(self._path, "rt", encoding="utf-8") as stream:
            return [Problem(dataset=self.name, **json.loads(line)) for line in stream]


class ExcelRepository(DatasetRepository):
    """Problems stored in the first column of a worksheet.

    The worksheet stays as delivered; programs that cannot be compiled are replaced by
    the documented versions in the corrections file.
    """

    def __init__(self, name: str, path: Path, corrections_path: Path) -> None:
        super().__init__(name, path)
        self._corrections_path = corrections_path

    def load(self) -> list[Problem]:
        corrections = json.loads(self._corrections_path.read_text(encoding="utf-8"))
        sheet = openpyxl.load_workbook(self._path, read_only=True).active
        rows = [row[0] for row in sheet.iter_rows(max_col=1, values_only=True)]
        sources = {f"Small67/{number}": row for number, row in enumerate(rows, 1) if row}
        sources |= {task_id: item["source"] for task_id, item in corrections.items()}
        return [Problem(task_id, self.name, source) for task_id, source in sources.items()]


def create_repository(name: str) -> DatasetRepository:
    """Factory that hides the storage format of a dataset."""
    folder = Settings().data_dir
    if name == SMALL_67:
        workbook = folder / "67_Phython_Code_Small_DataSet.xlsx"
        return ExcelRepository(name, workbook, folder / "67_corrections.json")
    files = {
        TESTGENEVAL_LITE: "testgenevallite.jsonl",
        TESTGENEVAL: "testgeneval.jsonl",
        HUMANEVAL: "humaneval.jsonl",
        TESTGENEVAL_LITE_DOCKER: "testgenevallite_docker.jsonl.gz",
        TESTGENEVAL_DOCKER: "testgeneval_docker.jsonl.gz",
    }
    if name not in files:
        raise ValueError(f"Unknown dataset: {name}")
    return JsonlRepository(name, folder / files[name])
