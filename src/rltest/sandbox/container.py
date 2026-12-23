"""Runs a repository file of TestGenEval in the Docker image of its project."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from rltest.core.executor import Execution, Outcome
from rltest.core.signatures import Target
from rltest.core.source_map import SourceMap

_DOCKER_FOLDER = Path(r"C:\Program Files\Docker\Docker\resources\bin")
_FOLDER = "/tmp/rltest"
_HERE = Path(__file__).parent
_SOURCE_ROOTS = ("src/", "lib/")
_LIFETIME_SECONDS = "900"
_REPLY_SECONDS = 15
_IMPORT_SECONDS = 150
_MAX_RESTARTS = 12
_NO_IMAGE = re.compile(r"no such image|unable to find image", re.IGNORECASE)
_NO_DAEMON = re.compile(r"docker API|docker daemon|docker_engine|dockerDesktop", re.IGNORECASE)
_LIMIT = Execution(Outcome("limit"), frozenset())
_CHECK_OUT = f"""
set -e
cd "$REPO_DIR"
if [ -n "$1" ]; then git checkout -q -f "$1"; fi
cp {_FOLDER}/tested_source.txt "$2"
mkdir -p {_FOLDER}/work
pwd -P
"""
_START_WORKER = f"""
environment="$HOME/miniconda3/envs/$TESTBED_NAME"
if [ -d "$environment" ]; then PATH="$environment/bin:$PATH"; fi
exec python {_FOLDER}/container_worker.py
"""
_STOP_WORKERS = """
for p in /proc/[0-9]*; do
  if [ "${p#/proc/}" != $$ ] && grep -q container_worker.py $p/cmdline 2>/dev/null; then
    kill -9 ${p#/proc/}
  fi
done
true
"""


class ContainerError(RuntimeError):
    """Docker is unavailable or the project cannot be imported."""


class DockerUnavailable(ContainerError):  # noqa: N818 - reads better without "Error"
    """Docker is not installed or Docker Desktop is closed."""


class ImageMissing(ContainerError):  # noqa: N818
    """The image of the project has not been downloaded."""


def docker_command() -> str:
    """Docker Desktop does not always add its folder to PATH."""
    if not shutil.which("docker") and _DOCKER_FOLDER.exists():
        os.environ["PATH"] += os.pathsep + str(_DOCKER_FOLDER)
    return shutil.which("docker") or "docker"


def docker(*arguments: str, text: str = "", timeout: float = 180) -> str:
    """Run one Docker command and return its output."""
    try:
        result = subprocess.run(
            [docker_command(), *arguments],
            input=text.encode(),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except OSError as error:
        raise DockerUnavailable(f"Docker: {error}") from error
    except subprocess.TimeoutExpired as error:
        raise ContainerError(f"Docker: {error}") from error
    if result.returncode:
        message = result.stderr.decode("utf-8", "replace").strip()[-400:]
        if _NO_IMAGE.search(message):
            raise ImageMissing(message)
        if _NO_DAEMON.search(message):
            raise DockerUnavailable(message)
        raise ContainerError(message or f"Docker exit code {result.returncode}")
    return result.stdout.decode("utf-8", "replace").strip()


def is_docker_running() -> bool:
    try:
        docker("info", "--format", "{{.ServerVersion}}", timeout=20)
    except ContainerError:
        return False
    return True


def remove_container(name: str) -> None:
    with contextlib.suppress(OSError):  # Docker is not installed
        subprocess.run([docker_command(), "rm", "-f", name], capture_output=True, check=False)


def image_name(repo: str, version: str, instance_id: str) -> str:
    """Docker Hub image published by the authors of TestGenEval.

    There is one image per project version, but scikit-learn has to be compiled for
    every commit and therefore has one image per record.
    """
    prefix = f"kdjain/swe-bench-{repo.replace('/', '_')}"
    if repo == "scikit-learn/scikit-learn":
        return f"{prefix}-instance:{instance_id}"
    return f"{prefix}-testbed:{version}"


def module_path(code_file: str) -> str:
    """``src/_pytest/mark.py`` -> ``_pytest.mark``"""
    for root in _SOURCE_ROOTS:
        code_file = code_file.removeprefix(root)
    return code_file.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


@dataclass(frozen=True)
class ContainerSpec:
    """Where a problem has to be executed."""

    image: str
    commit: str
    code_file: str


class Container:
    """One isolated container: no network, no host folders, limited memory."""

    def __init__(self, spec: ContainerSpec, name: str, source: str) -> None:
        self.spec = spec
        self.name = name
        self.repository = ""
        self._source = source

    def __enter__(self) -> Container:
        options = ["--network", "none", "--memory", "1500m", "--pids-limit", "256"]
        options += ["--cap-drop", "ALL", "--security-opt", "no-new-privileges"]
        options += ["--pull", "never", "--init", "--rm", "--entrypoint", "sleep"]
        docker("run", "-d", "--name", self.name, *options, self.spec.image, _LIFETIME_SECONDS)
        self._write("tested_source.txt", self._source)
        for path in (_HERE / "container_worker.py", _HERE.parent / "core" / "stub.py"):
            self._write(path.name, path.read_text(encoding="utf-8"))
        return self

    def __exit__(self, *_error) -> None:
        remove_container(self.name)

    def _write(self, name: str, text: str) -> None:
        command = f"mkdir -p {_FOLDER} && cat > {_FOLDER}/{name}"
        docker("exec", "-i", self.name, "sh", "-c", command, text=text)

    def run_script(self, script: str, *arguments: str) -> str:
        return docker("exec", self.name, "bash", "-c", script, "script", *arguments)

    def check_out(self, commit: str) -> None:
        """Switch the project to ``commit`` (if given) and insert the tested file."""
        self.repository = self.run_script(_CHECK_OUT, commit, self.spec.code_file)


class ContainerExecutor:
    """Same interface as ``core.executor.Executor`` for code inside a container."""

    def __init__(self, container: Container, source_map: SourceMap, step_limit: int) -> None:
        self._container = container
        self._setup = {
            "path": f"{container.repository}/{container.spec.code_file}",
            "module": module_path(container.spec.code_file),
            "search_paths": [container.repository + root for root in ("", "/src", "/lib")],
            "step_limit": step_limit,
            "maps": {
                "owner": source_map.owner,
                "body_start": source_map.body_start,
                "loops": sorted(source_map.loops),
            },
        }
        self._restarts = 0
        self._process: subprocess.Popen | None = None
        self._replies: queue.Queue = queue.Queue()
        self.import_goals: frozenset = frozenset()
        self.restart()

    def restart(self) -> None:
        """Start a fresh interpreter in the same container."""
        self.close()
        command = [docker_command(), "exec", "-i", "-w", f"{_FOLDER}/work"]
        command += ["-e", "PYTHONHASHSEED=0", "-e", "MPLBACKEND=Agg", self._container.name]
        self._process = subprocess.Popen(
            [*command, "bash", "-c", _START_WORKER],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
        )
        self._replies = queue.Queue()
        forward = threading.Thread(
            target=_forward, args=(self._process.stdout, self._replies), daemon=True
        )
        forward.start()
        reply = self._ask(self._setup, _IMPORT_SECONDS)
        if reply is None or "error" in reply:
            raise ContainerError(reply["error"] if reply else "The worker stopped while importing.")
        self.import_goals = _goals(reply["goals"])

    def close(self) -> None:
        if self._process:
            self._process.kill()
            self._process.wait()
            self._process = None
            self._container.run_script(_STOP_WORKERS)

    def _ask(self, message: dict, timeout: float) -> dict | None:
        """Send one command; ``None`` means that the worker died or hangs."""
        try:
            self._process.stdin.write(json.dumps(message) + "\n")
            self._process.stdin.flush()
            return self._replies.get(timeout=timeout)
        except (OSError, AttributeError, queue.Empty):
            return None

    def _request(self, message: dict, timeout: float = _REPLY_SECONDS) -> dict | None:
        if self._restarts >= _MAX_RESTARTS:
            return None
        reply = self._ask(message, timeout)
        if reply is None:
            self._restarts += 1
            try:
                self.restart()
            except ContainerError:
                self._restarts = _MAX_RESTARTS
        return reply

    def call(self, target: Target, args: list) -> Execution:
        command = {
            "op": "call",
            "name": target.name,
            "owner": target.owner,
            "on_class": target.on_class,
            "split": len(target.ctor_params),
            "args": repr(args),
        }
        reply = self._request(command)
        if reply is None:
            return _LIMIT
        return Execution(Outcome(**reply["outcome"]), _goals(reply["goals"]))

    def mutate(self, source: str, name: str, line: int) -> bool:
        """Activate a mutant; false if it cannot be applied."""
        command = {"op": "mutate", "source": source, "name": name, "line": line}
        reply = self._request(command)
        return bool(reply and reply["applied"])

    def restore(self) -> None:
        self._request({"op": "restore"})

    def run_suite(self, code: str, timeout: float) -> dict | None:
        return self._request({"op": "suite", "code": code}, timeout)


def _forward(stream, replies: queue.Queue) -> None:
    for line in stream:
        replies.put(json.loads(line))
    replies.put(None)


def _goals(data: dict) -> frozenset:
    return frozenset(data["lines"]) | {tuple(branch) for branch in data["branches"]}
