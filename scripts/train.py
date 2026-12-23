"""Trains the Q-learning agent on TestGenEvalLite and stores the model.

Usage: python scripts/train.py [epochs]
"""

from __future__ import annotations

import sys

from rltest.config import Settings
from rltest.data.repositories import TESTGENEVAL, TESTGENEVAL_LITE, create_repository
from rltest.services.analysis import AnalysisService, ModelStore
from rltest.services.training import TrainingService, compare_policies


def main() -> None:
    epochs = int(sys.argv[1]) if len(sys.argv) > 1 else 25
    budget = Settings().budget
    model = TrainingService().train(
        create_repository(TESTGENEVAL_LITE).load(), epochs, budget, progress=print
    )
    model |= {"training_dataset": TESTGENEVAL_LITE, "budget": budget}
    # The comparison uses problems that were never seen during training.
    problems = create_repository(TESTGENEVAL).load()
    service = AnalysisService(q_table=model["q_table"])
    model["comparison"] = compare_policies(problems, service, budget, seeds=range(3))
    model["comparison_dataset"] = TESTGENEVAL
    ModelStore().save(model)
    for name, curve in model["comparison"].items():
        print(name, {step: curve[step - 1] for step in (5, 10, 20, 40, budget)})


if __name__ == "__main__":
    main()
