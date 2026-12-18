"""Assessment case schemas (CG-01: typed intake; invalid scope is rejected)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator

from complianceguard.schemas.common import Identifier, StrictModel, utcnow


class SystemEnvironment(StrEnum):
    PRODUCTION = "production"
    STAGING = "staging"
    DEVELOPMENT = "development"


class AssessmentScope(StrictModel):
    tenant_id: Identifier
    system_id: Identifier
    environment: SystemEnvironment
    control_ids: list[Identifier] = Field(min_length=1)

    @field_validator("control_ids")
    @classmethod
    def _unique_controls(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("control_ids must be unique")
        return value


class CaseStatus(StrEnum):
    INTAKE = "INTAKE"
    IN_PROGRESS = "IN_PROGRESS"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    CLOSED = "CLOSED"
    ABSTAINED = "ABSTAINED"


class AssessmentCase(StrictModel):
    case_id: Identifier
    tenant_id: Identifier
    title: str = Field(min_length=1, max_length=200)
    scope: AssessmentScope
    requested_by: Identifier
    created_at: datetime = Field(default_factory=utcnow)
    status: CaseStatus = CaseStatus.INTAKE
    # MVP constraint: synthetic enterprise data only.
    data_classification: Literal["synthetic"] = "synthetic"

    @model_validator(mode="after")
    def _scope_matches_tenant(self) -> AssessmentCase:
        if self.scope.tenant_id != self.tenant_id:
            raise ValueError("scope tenant_id must match case tenant_id")
        return self
