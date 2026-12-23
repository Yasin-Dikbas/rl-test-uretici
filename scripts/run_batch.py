"""Runs the full batch experiment and writes an Excel report.

Usage: python scripts/run_batch.py [dataset ...]
"""

from __future__ import annotations

import sys

from run_docker_batch import docker_tables

from rltest.data.repositories import DATASET_ROLES, create_repository
from rltest.services.batch import BatchService, save_report, summarize

FULL_EXPERIMENT = "tam_deney"


def main() -> None:
    tables = {}
    local = [name for name in DATASET_ROLES if not name.endswith("(Docker)")]
    for name in sys.argv[1:] or local:
        tables[name] = BatchService().run(create_repository(name).load())
        print(summarize(tables[name], name))
        failed = tables[name][tables[name]["status"] != "ok"]
        print(failed[["task_id", "status", "message"]].to_string())
    if not sys.argv[1:]:  # finished results of run_docker_batch.py
        tables |= docker_tables()
    print(save_report(tables, name="" if sys.argv[1:] else FULL_EXPERIMENT))


if __name__ == "__main__":
    main()
