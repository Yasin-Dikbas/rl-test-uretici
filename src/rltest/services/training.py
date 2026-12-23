"""Use case: train the agent and compare it with the baselines."""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from statistics import mean

from rltest.domain.models import AnalysisResult, Policy, Problem, Status
from rltest.rl.actions import Action
from rltest.services.analysis import AnalysisService

QTable = dict[str, list[float]]


def merge_updates(base: QTable, updates: list[QTable]) -> QTable:
    """Average the changes that parallel workers made to a shared table."""
    zeros = [0.0] * len(Action)
    merged = {key: list(values) for key, values in base.items()}
    for key in {key for update in updates for key in update}:
        origin = base.get(key, zeros)
        changed = [u[key] for u in updates if key in u and u[key] != origin]
        if changed:
            merged[key] = [mean(column) for column in zip(*changed, strict=True)]
        else:
            merged.setdefault(key, list(origin))
    return merged


class TrainingService:
    """Off-line training on the development dataset only."""

    def __init__(self, workers: int | None = None) -> None:
        self._workers = workers or max(1, (os.cpu_count() or 2) // 2)

    def train(
        self,
        problems: list[Problem],
        epochs: int,
        budget: int,
        progress: Callable[[dict], None] | None = None,
    ) -> dict:
        """Return the Q-table and the per-epoch learning history."""
        table: QTable = {}
        history = []
        for epoch in range(epochs):
            epsilon = max(0.1, 1.0 - epoch / (epochs * 0.7))
            rewards, rates = [], []
            for start in range(0, len(problems), self._workers):
                chunk = problems[start : start + self._workers]
                results = self._run_chunk(chunk, table, epsilon, budget, seed=epoch)
                table = merge_updates(table, [r.q_table for r in results if r.q_table])
                rewards += [r.total_reward for r in results]
                rates += [r.coverage_curve[-1] for r in results if r.coverage_curve]
            record = {
                "epoch": epoch + 1,
                "epsilon": round(epsilon, 3),
                "reward": round(mean(rewards), 4),
                "coverage": round(mean(rates), 3),
            }
            history.append(record)
            if progress:
                progress(record)
        return {"q_table": table, "history": history}

    def _run_chunk(
        self, chunk: list[Problem], table: QTable, epsilon: float, budget: int, seed: int
    ) -> list[AnalysisResult]:
        service = AnalysisService(q_table=table)
        with ThreadPoolExecutor(self._workers) as pool:
            futures = [
                pool.submit(
                    service.analyze,
                    p,
                    epsilon=epsilon,
                    budget=budget,
                    seed=seed,
                    coverage_only=True,
                )
                for p in chunk
            ]
            results = [future.result() for future in futures]
        return [r for r in results if r.status is Status.OK]


def compare_policies(
    problems: list[Problem],
    service: AnalysisService,
    budget: int,
    seeds: range,
    workers: int | None = None,
) -> dict[str, list[float]]:
    """Mean coverage after every execution for each policy, same budget and seeds."""
    curves: dict[str, list[float]] = {}
    with ThreadPoolExecutor(workers or max(1, (os.cpu_count() or 2) // 2)) as pool:
        for policy in Policy:
            futures = [
                pool.submit(
                    service.analyze, p, policy, budget=budget, seed=seed, coverage_only=True
                )
                for seed in seeds
                for p in problems
            ]
            results = [future.result().coverage_curve for future in futures]
            padded = [c + [c[-1]] * (budget - len(c)) for c in results if c]
            curves[policy.value] = [round(mean(step), 3) for step in zip(*padded, strict=False)]
    return curves
