"""Use case: test whole datasets and export the results."""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd

from rltest.config import Settings
from rltest.core.metrics import estimate_quality
from rltest.domain.models import AnalysisResult, Policy, Problem, Status
from rltest.services.analysis import AnalysisService

ProgressCallback = Callable[[int, int, str], None]

COLUMNS = {
    "task_id": "Görev",
    "status": "Durum",
    "line_coverage": "Satır Coverage (%)",
    "branch_coverage": "Dal Coverage (%)",
    "tests": "Test Sayısı",
    "mutation_score": "Mutation Score (%)",
    "execution_ms": "Test Süresi (ms)",
    "compilation_rate": "Compilation Rate (%)",
    "passed": "Geçen Test",
    "optimal_tests": "Optimum Test Tahmini",
    "estimated_defects": "Tahmini Hata",
    "message": "Açıklama",
}


def to_row(problem: Problem, result: AnalysisResult) -> dict:
    """Flatten one result; failed programs have no coverage values."""
    row: dict = {"task_id": problem.task_id, "status": result.status.value}
    if result.status is Status.SYNTAX_ERROR:
        row["compilation_rate"] = 0.0
    if result.status is Status.OK:
        suite = result.generated
        row |= {
            "line_coverage": suite.coverage.line_rate,
            "branch_coverage": suite.coverage.branch_rate,
            "tests": suite.test_count,
            "mutation_score": suite.mutation_score,
            "execution_ms": suite.execution_ms,
            "compilation_rate": suite.compilation_rate,
            "passed": suite.passed,
        } | estimate_quality(problem.source)
    return row | {"message": result.message}


def summarize(rows: pd.DataFrame, dataset: str) -> dict:
    """Aggregate one dataset; averages use successfully analysed programs."""
    analysed = rows[rows["status"] == Status.OK.value]
    compilable = (rows["status"] != Status.SYNTAX_ERROR.value).mean() * 100
    tests = int(analysed["tests"].sum())
    return {
        "Veri Seti": dataset,
        "Program": len(rows),
        "Başarılı Analiz": len(analysed),
        "Satır Coverage (%)": round(analysed["line_coverage"].mean(), 2),
        "Dal Coverage (%)": round(analysed["branch_coverage"].mean(), 2),
        "Mutation Score (%)": round(analysed["mutation_score"].mean(), 2),
        "Toplam Test": tests,
        "Ort. Test": round(analysed["tests"].mean(), 2),
        "Ort. Test Süresi (ms)": round(analysed["execution_ms"].mean(), 2),
        "Compilation Rate (%)": round(rows["compilation_rate"].mean(), 2),
        "Derlenen Program (%)": round(compilable, 2),
        "Geçen Test (%)": round(100 * analysed["passed"].sum() / tests, 2) if tests else 0.0,
    }


class BatchService:
    """Runs many sandboxes in parallel and collects one table per dataset."""

    def __init__(self, analysis: AnalysisService | None = None, workers: int | None = None) -> None:
        self._analysis = analysis or AnalysisService()
        self._workers = workers

    def _worker_count(self, problems: list[Problem]) -> int:
        """Containers need more memory than plain processes."""
        if self._workers:
            return self._workers
        if any(p.container for p in problems):
            return Settings().container_workers
        return max(1, (os.cpu_count() or 2) // 2)

    def run(
        self,
        problems: list[Problem],
        policy: Policy = Policy.Q_LEARNING,
        progress: ProgressCallback | None = None,
        **options,
    ) -> pd.DataFrame:
        """Analyse every problem; dataset order is kept in the result."""
        rows: dict[int, dict] = {}
        with ThreadPoolExecutor(self._worker_count(problems)) as pool:
            # Reference tests are not given to the generator in batch mode.
            futures = {
                pool.submit(
                    self._analysis.analyze,
                    replace(p, test_code=""),
                    policy,
                    **options,
                ): index
                for index, p in enumerate(problems)
            }
            for done, future in enumerate(as_completed(futures), 1):
                index = futures[future]
                rows[index] = to_row(problems[index], future.result())
                if progress:
                    progress(done, len(problems), problems[index].task_id)
        columns = list(COLUMNS)
        return pd.DataFrame([rows[i] for i in sorted(rows)]).reindex(columns=columns)


def save_report(
    tables: dict[str, pd.DataFrame], folder: Path | None = None, name: str = ""
) -> Path:
    """Write a workbook with a summary sheet and one sheet per dataset."""
    folder = folder or Settings().report_dir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name or f'batch_{datetime.now():%Y%m%d_%H%M%S}'}.xlsx"
    summary = pd.DataFrame([summarize(table, dataset) for dataset, table in tables.items()])
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="Ozet", index=False)
        for dataset, table in tables.items():
            table.rename(columns=COLUMNS).to_excel(writer, sheet_name=dataset[:31], index=False)
        for sheet in writer.sheets.values():
            sheet.freeze_panes = "A2"
            for cells in sheet.columns:
                width = max(len(str(cell.value or "")) for cell in cells)
                sheet.column_dimensions[cells[0].column_letter].width = min(width + 2, 60)
    return path
