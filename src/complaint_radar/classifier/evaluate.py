"""Score every classifier the same way."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

import numpy as np
from sklearn.metrics import accuracy_score, classification_report, f1_score


def match_mix(
    probabilities: np.ndarray,
    classes: Sequence[str],
    trained_on: Sequence[str],
    expected: Sequence[str],
) -> np.ndarray:
    """Adjust probabilities from the capped training mix to the mix seen in real complaints."""
    train, real = Counter(trained_on), Counter(expected)
    weights = np.array(
        [(real[c] + 1) / len(expected) / (train[c] / len(trained_on)) for c in classes]
    )
    adjusted = probabilities * weights
    return adjusted / adjusted.sum(axis=1, keepdims=True)


def score(actual: Sequence[str], predicted: Sequence[str]) -> dict[str, Any]:
    """Accuracy, macro F1 (every product counts equally) and the scores per product."""
    products = sorted(set(actual))
    report = classification_report(
        actual, predicted, labels=products, output_dict=True, zero_division=0
    )
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "macro_f1": float(
            f1_score(actual, predicted, labels=products, average="macro", zero_division=0)
        ),
        "per_product": {p: report[p] for p in products},
    }


def score_probabilities(
    probabilities: np.ndarray,
    actual: Sequence[str],
    classes: np.ndarray,
    trained_on: Sequence[str],
    expected: Sequence[str] | None,
) -> dict[str, Any]:
    """Score the likeliest products, adjusting to an expected product mix if one is given."""
    if expected is not None:
        probabilities = match_mix(probabilities, classes, trained_on, expected)
    return score(actual, classes[probabilities.argmax(axis=1)])
