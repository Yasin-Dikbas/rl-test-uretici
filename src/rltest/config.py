"""Application settings, shared through a single instance."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class SingletonMeta(type):
    """Creates the object on the first call and returns the same one afterwards."""

    _instances: ClassVar[dict[type, object]] = {}

    def __call__(cls, *args, **kwargs):
        if cls not in cls._instances:
            cls._instances[cls] = super().__call__(*args, **kwargs)
        return cls._instances[cls]


@dataclass
class Settings(metaclass=SingletonMeta):
    """Singleton: every ``Settings()`` call returns the same object."""

    data_dir: Path = PROJECT_ROOT / "data"
    model_path: Path = PROJECT_ROOT / "models" / "q_table.json"
    report_dir: Path = PROJECT_ROOT / "reports"
    budget: int = 80
    max_mutants: int = 30
    step_limit: int = 20_000
    timeout_seconds: float = 60.0
    project_timeout_seconds: float = 120.0  # for each file of a project
    project_workers: int = 4
    container_timeout_seconds: float = 600.0
    container_workers: int = 5
    seed: int = 42
