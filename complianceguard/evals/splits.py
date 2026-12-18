"""Leakage-safe dataset splits (PRD §13: 40% development / 30% calibration / 30% locked test).

Splits are assigned per scenario family, so every variant of a family (same entity, same
evidence pattern) lands in exactly one split.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

from complianceguard.schemas.evaluation import DatasetSplit, EvaluationScenario

SPLIT_BOUNDARIES: tuple[tuple[int, DatasetSplit], ...] = (
    (40, DatasetSplit.DEVELOPMENT),
    (70, DatasetSplit.CALIBRATION),
    (100, DatasetSplit.LOCKED_TEST),
)
# The splits assign_split can return. ADVERSARIAL (Phase 9) is a held-out red-team suite.
HASH_SPLITS = frozenset(split for _, split in SPLIT_BOUNDARIES)


def assign_split(family_id: str, salt: str = "cg-v1") -> DatasetSplit:
    """Deterministically map a family to a split via a salted hash bucket in [0, 100)."""
    digest = hashlib.sha256(f"{salt}:{family_id}".encode()).hexdigest()
    bucket = int(digest[:8], 16) % 100
    for upper, split in SPLIT_BOUNDARIES:
        if bucket < upper:
            return split
    raise AssertionError("unreachable")


class SplitLeakageError(ValueError):
    pass


def check_no_family_leakage(scenarios: Iterable[EvaluationScenario]) -> None:
    """Raise if any family appears in more than one split."""
    seen: dict[str, DatasetSplit] = {}
    for scenario in scenarios:
        previous = seen.setdefault(scenario.family_id, scenario.split)
        if previous is not scenario.split:
            raise SplitLeakageError(
                f"family {scenario.family_id} appears in {previous} and {scenario.split}"
            )
