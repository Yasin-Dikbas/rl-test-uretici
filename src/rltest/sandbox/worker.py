"""Entry point of the sandbox process: ``python -m rltest.sandbox.worker``."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

from rltest.sandbox.container_session import ContainerSession
from rltest.sandbox.project_session import ProjectSession
from rltest.sandbox.session import AnalysisSession, Job


def main(job_path: str, result_path: str) -> None:
    job = Job(**json.loads(Path(job_path).read_text(encoding="utf-8")))
    session_type = AnalysisSession
    if job.container:
        session_type = ContainerSession
    elif job.files:
        session_type = ProjectSession
    result = session_type(job).run()
    Path(result_path).write_text(json.dumps(asdict(result)), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
