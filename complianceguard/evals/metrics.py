"""Classification metrics with explicit denominators and uncertainty intervals."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval; (0, 0) when n == 0."""
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


@dataclass(frozen=True)
class ClassMetrics:
    label: str
    support: int
    precision: float | None  # None when the class was never predicted
    recall: float | None  # None when the class has no gold examples
    f1: float | None


@dataclass(frozen=True)
class ClassificationReport:
    labels: tuple[str, ...]
    n: int
    correct: int
    accuracy: float
    accuracy_ci95: tuple[float, float]
    confusion: dict[str, dict[str, int]]  # gold -> predicted -> count
    per_class: tuple[ClassMetrics, ...]
    macro_f1: float | None  # over classes with gold support


def classification_report(
    gold: Sequence[str], predicted: Sequence[str], labels: Sequence[str]
) -> ClassificationReport:
    if len(gold) != len(predicted):
        raise ValueError("gold and predicted lengths differ")
    pairs = Counter(zip(gold, predicted, strict=True))
    confusion = {g: {p: pairs.get((g, p), 0) for p in labels} for g in labels}
    per_class = []
    for label in labels:
        tp = confusion[label][label]
        support = sum(confusion[label].values())
        predicted_n = sum(confusion[g][label] for g in labels)
        precision = tp / predicted_n if predicted_n else None
        recall = tp / support if support else None
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision is not None and recall is not None and (precision + recall) > 0
            else (0.0 if support and predicted_n else None)
        )
        per_class.append(ClassMetrics(label, support, precision, recall, f1))
    scored = [c.f1 if c.f1 is not None else 0.0 for c in per_class if c.support]
    correct = sum(confusion[label][label] for label in labels)
    n = len(gold)
    return ClassificationReport(
        labels=tuple(labels),
        n=n,
        correct=correct,
        accuracy=correct / n if n else 0.0,
        accuracy_ci95=wilson_interval(correct, n),
        confusion=confusion,
        per_class=tuple(per_class),
        macro_f1=sum(scored) / len(scored) if scored else None,
    )
