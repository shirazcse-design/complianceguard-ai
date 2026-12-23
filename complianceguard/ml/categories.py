"""Evidence categorization labels and shared types (Phase 2).

Categorization describes what an unstructured evidence item *claims*. It never establishes
compliance: findings built on text-only evidence stay INSUFFICIENT_EVIDENCE until a
configuration export confirms them (ADR-0003).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import Field

from complianceguard.schemas.common import Identifier, StrictModel
from complianceguard.schemas.evaluation import DatasetSplit


class EvidenceCategory(StrEnum):
    IMPLEMENTED_CLAIM = "IMPLEMENTED_CLAIM"
    GAP_REPORTED = "GAP_REPORTED"
    REMEDIATION_IN_PROGRESS = "REMEDIATION_IN_PROGRESS"
    NOT_RELEVANT = "NOT_RELEVANT"


class ControlLabel(StrEnum):
    MFA = "3.5.3"
    AUDIT_LOGGING = "3.3.1"
    TRACEABILITY = "3.3.2"
    NONE = "NONE"


class TextEvidenceExample(StrictModel):
    example_id: Identifier
    family_id: Identifier  # one family per template phrasing (leakage-safe split unit)
    split: DatasetSplit
    text: str = Field(min_length=1, max_length=2000)
    control: ControlLabel
    category: EvidenceCategory
    adversarial: bool = False
    label_source: Literal["synthetic_provisional"] = "synthetic_provisional"


@dataclass(frozen=True)
class Prediction:
    category: EvidenceCategory
    control: ControlLabel
    category_confidence: float
    control_confidence: float
    valid: bool = True  # False when a model output could not be parsed


class Categorizer(Protocol):
    name: str

    def predict(self, texts: list[str]) -> list[Prediction]: ...
