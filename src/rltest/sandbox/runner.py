"""Starts the sandbox process so that user code can never crash the application."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import uuid
from dataclasses import asdict
from pathlib import Path

from rltest.config import PROJECT_ROOT, Settings
from rltest.domain.models import (
    AnalysisResult,
    CoverageSummary,
    GeneratedTest,
    Status,
    SuiteResult,
)
from rltest.sandbox.container import remove_container
from rltest.sandbox.session import Job


def _suite_from_dict(data: dict | None) -> SuiteResult | None:
    if data is None:
        return None
    return SuiteResult(**{**data, "coverage": CoverageSummary(**data["coverage"])})


def result_from_dict(data: dict) -> AnalysisResult:
    """Rebuild the typed result from the JSON sent by the worker."""
    typed = {
        "status": Status(data["status"]),
        "generated": _suite_from_dict(data["generated"]),
        "user": _suite_from_dict(data["user"]),
        "tests": [GeneratedTest(**test) for test in data["tests"]],
    }
    return AnalysisResult(**{**data, **typed})


class SandboxRunner:
    """Executes a :class:`Job` in a separate, time-limited Python process."""

    def __init__(self, timeout: float | None = None) -> None:
        self._timeout = timeout

    def run(self, job: Job) -> AnalysisResult:
        settings = Settings()
        if not job.container:
            limit = settings.project_timeout_seconds if job.files else settings.timeout_seconds
            return self._run(job, self._timeout or limit)
        job.container_name = f"rltest-{uuid.uuid4().hex[:12]}"
        try:
            return self._run(job, self._timeout or settings.container_timeout_seconds)
        finally:
            remove_container(job.container_name)

    def _run(self, job: Job, timeout: float) -> AnalysisResult:
        with tempfile.TemporaryDirectory(prefix="rltest_", ignore_cleanup_errors=True) as folder:
            job_path, result_path = Path(folder, "job.json"), Path(folder, "result.json")
            job_path.write_text(json.dumps(asdict(job)), encoding="utf-8")
            work_dir = Path(folder, "work")
            work_dir.mkdir()
            module = "rltest.sandbox.worker"
            try:
                process = subprocess.run(
                    [sys.executable, "-m", module, str(job_path), str(result_path)],
                    cwd=work_dir,
                    env=self._environment(),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return AnalysisResult(Status.TIMEOUT, f"Stopped after {timeout:.0f} seconds.")
            if not result_path.exists():
                details = process.stderr.decode("utf-8", "replace").strip()[-500:]
                return AnalysisResult(Status.CRASH, details or f"Exit code {process.returncode}")
            return result_from_dict(json.loads(result_path.read_text(encoding="utf-8")))

    @staticmethod
    def _environment() -> dict[str, str]:
        return {
            **os.environ,
            "PYTHONPATH": str(PROJECT_ROOT / "src"),
            "PYTHONHASHSEED": "0",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        }
