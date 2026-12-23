"""Compliance control catalog schemas.

Authoritative requirement and objective text must never be invented. Text fields stay empty
until the corresponding source reference is VERIFIED (see docs/uc1-scope.md).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints, model_validator

from complianceguard.schemas.common import Identifier, SourceReference, StrictModel

ObjectiveId = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z.\-]+\[[a-z0-9]+\]$")]


class Framework(StrEnum):
    NIST_SP_800_171_R2 = "NIST_SP_800_171_R2"
    CMMC_L2 = "CMMC_L2"


class AssessmentObjective(StrictModel):
    objective_id: ObjectiveId
    text: str | None = None
    source: SourceReference

    @model_validator(mode="after")
    def _no_unverified_text(self) -> AssessmentObjective:
        if self.text is not None and not self.source.is_verified:
            raise ValueError("objective text requires a VERIFIED source reference")
        return self


class ComplianceControl(StrictModel):
    framework: Framework
    framework_version: str
    control_id: Identifier
    family: str
    # Non-authoritative working label written by the project team, not regulatory text.
    working_label: str
    requirement_text: str | None = None
    objectives: list[AssessmentObjective] = []
    source: SourceReference

    @model_validator(mode="after")
    def _no_unverified_text(self) -> ComplianceControl:
        if self.requirement_text is not None and not self.source.is_verified:
            raise ValueError("requirement text requires a VERIFIED source reference")
        ids = [o.objective_id for o in self.objectives]
        if len(ids) != len(set(ids)):
            raise ValueError("objective ids must be unique")
        for objective_id in ids:
            if not objective_id.startswith(f"{self.control_id}["):
                raise ValueError(f"objective {objective_id} does not belong to {self.control_id}")
        return self
