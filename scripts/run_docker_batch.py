"""Tests the TestGenEval files whose project image is downloaded, in that Docker image.

Usage: python scripts/run_docker_batch.py
Results are stored one by one in ``reports/docker_sonuclar.jsonl``. The script can be
stopped and restarted, and it can run while ``pull_testbeds.py`` is still downloading.
"""

from __future__ import annotations

import json
import time

import pandas as pd

from rltest.config import Settings
from rltest.data.repositories import (
    TESTGENEVAL_DOCKER,
    TESTGENEVAL_LITE_DOCKER,
    create_repository,
)
from rltest.domain.models import Problem
from rltest.sandbox.container import docker
from rltest.services.batch import COLUMNS, BatchService, summarize

CHECKPOINT = "docker_sonuclar.jsonl"
WITHOUT_LITE = "TestGenEval (Docker, Lite hariç)"
_CHUNK = 20
_WAIT_SECONDS = 60


def load_rows() -> dict[str, dict]:
    path = Settings().report_dir / CHECKPOINT
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["task_id"]: row for row in rows}


def available(problems: list[Problem]) -> list[Problem]:
    images = set(docker("images", "--format", "{{.Repository}}:{{.Tag}}").split())
    return [p for p in problems if p.container["image"] in images]


def docker_tables() -> dict[str, pd.DataFrame]:
    """Finished results for Lite, the whole set and the set without Lite files."""
    rows = load_rows()
    lite = create_repository(TESTGENEVAL_LITE_DOCKER).load()
    full = create_repository(TESTGENEVAL_DOCKER).load()
    lite_files = {_file_key(p) for p in lite}
    unseen = [p for p in full if _file_key(p) not in lite_files]
    selections = {TESTGENEVAL_LITE_DOCKER: lite, TESTGENEVAL_DOCKER: full, WITHOUT_LITE: unseen}
    return {
        name: pd.DataFrame([rows[p.task_id] for p in problems if p.task_id in rows]).reindex(
            columns=list(COLUMNS)
        )
        for name, problems in selections.items()
    }


def _file_key(problem: Problem) -> tuple[str, str]:
    return problem.task_id.split("-")[0], problem.container["code_file"]


def main() -> None:
    problems = {
        p.task_id: p
        for name in (TESTGENEVAL_LITE_DOCKER, TESTGENEVAL_DOCKER)
        for p in create_repository(name).load()
    }
    path = Settings().report_dir / CHECKPOINT
    path.parent.mkdir(exist_ok=True)
    while True:
        done = load_rows()
        waiting = [p for p in problems.values() if p.task_id not in done]
        print(f"{len(done)}/{len(problems)}", flush=True)
        if not waiting:
            break
        ready = available(waiting)[:_CHUNK]
        if not ready:
            time.sleep(_WAIT_SECONDS)
            continue
        table = BatchService().run(ready)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            for row in table.astype(object).where(table.notna(), None).to_dict("records"):
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    for name, table in docker_tables().items():
        print(summarize(table, name))


if __name__ == "__main__":
    main()
