"""Tests TestGenEval files whose image is not on disk: download, test, delete, one by one.

Usage: python scripts/stream_docker_batch.py [coverage]
``coverage`` is the share of all Docker files to reach, 0.95 by default. Images used by the
most untested files come first. At most ``_AHEAD`` images are on disk at the same time, so the
disk does not fill up. Results go to the same file as run_docker_batch.py, so both scripts can
be stopped and restarted.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from pull_testbeds import pull
from run_docker_batch import CHECKPOINT, docker_tables, load_rows

from rltest.config import Settings
from rltest.data.repositories import (
    TESTGENEVAL_DOCKER,
    TESTGENEVAL_LITE_DOCKER,
    create_repository,
)
from rltest.sandbox.container import docker_command
from rltest.services.batch import BatchService, summarize

_AHEAD = 2
_ATTEMPTS = 12  # Docker Desktop sometimes fails to resolve the registry for a while
_WAIT = 15


def plan(problems: dict, target: float) -> list[str]:
    """Images, most untested files first, until the target share of files is reached."""
    done = load_rows()
    counts = Counter(p.container["image"] for p in problems.values() if p.task_id not in done)
    needed = -(-round(target * len(problems) * 100) // 100) - len(done)
    images = []
    for image, count in counts.most_common():
        if needed <= 0:
            break
        images.append(image)
        needed -= count
    return images


def main() -> None:
    docker_command()  # adds the folder of Docker to PATH, also for its credential helper
    target = float(sys.argv[1]) if len(sys.argv) > 1 else 0.95
    problems = {
        p.task_id: p
        for name in (TESTGENEVAL_LITE_DOCKER, TESTGENEVAL_DOCKER)
        for p in create_repository(name).load()
    }
    images = plan(problems, target)
    path = Settings().report_dir / CHECKPOINT
    print(f"{len(load_rows())}/{len(problems)} done, {len(images)} images to go", flush=True)
    with ThreadPoolExecutor(_AHEAD) as pool:
        downloads = [pool.submit(pull, image, _ATTEMPTS, _WAIT) for image in images[:_AHEAD]]
        for index, image in enumerate(images):
            _, ok = downloads[index].result()
            if index + _AHEAD < len(images):
                downloads.append(pool.submit(pull, images[index + _AHEAD], _ATTEMPTS, _WAIT))
            if not ok:
                print(f"{index + 1}/{len(images)} FAILED {image}", flush=True)
                continue
            done = load_rows()
            waiting = [
                p for p in problems.values()
                if p.container["image"] == image and p.task_id not in done
            ]
            table = BatchService().run(waiting)
            with path.open("a", encoding="utf-8", newline="\n") as stream:
                for row in table.astype(object).where(table.notna(), None).to_dict("records"):
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            subprocess.run(["docker", "rmi", image], capture_output=True)
            print(f"{index + 1}/{len(images)} ok {image} ({len(load_rows())} done)", flush=True)
    for name, table in docker_tables().items():
        print(summarize(table, name))


if __name__ == "__main__":
    main()
