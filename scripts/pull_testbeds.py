"""Downloads the TestGenEval Docker image of every project version (about 300 GB in all).

Usage: python scripts/pull_testbeds.py [count]
With ``count`` only the images used by the most files are downloaded.
Finished images are skipped, so the script can be restarted at any time.
"""

from __future__ import annotations

import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from rltest.data.repositories import (
    TESTGENEVAL_DOCKER,
    TESTGENEVAL_LITE_DOCKER,
    create_repository,
)
from rltest.sandbox.container import docker_command

ATTEMPTS = 6
WORKERS = 4


def pull(image: str, attempts: int = ATTEMPTS, wait: int = 60) -> tuple[str, bool]:
    """Pull one image; waits between attempts because Docker Hub limits requests."""
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0:
        return image, True
    for attempt in range(attempts):
        result = subprocess.run(["docker", "pull", "-q", image], capture_output=True, text=True)
        if result.returncode == 0:
            return image, True
        print(image, result.stderr.strip()[-200:], flush=True)
        time.sleep(wait * (attempt + 1))
    return image, False


def main() -> None:
    docker_command()  # adds the folder of Docker to PATH, also for its credential helper
    problems = {
        p.task_id: p
        for name in (TESTGENEVAL_LITE_DOCKER, TESTGENEVAL_DOCKER)
        for p in create_repository(name).load()
    }
    counts = Counter(p.container["image"] for p in problems.values())
    images = [image for image, _ in counts.most_common()]  # most files first
    if len(sys.argv) > 1:
        images = images[: int(sys.argv[1])]
    with ThreadPoolExecutor(WORKERS) as pool:
        for done, (image, ok) in enumerate(pool.map(pull, images), 1):
            print(f"{done}/{len(images)} {'ok' if ok else 'FAILED'} {image}", flush=True)


if __name__ == "__main__":
    main()
