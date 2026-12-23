"""Shared schema primitives."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}$")]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


def utcnow() -> datetime:
    return datetime.now(UTC)


class StrictModel(BaseModel):
    """Base for all domain schemas: unknown fields are rejected, assignments re-validated."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class VerificationStatus(StrEnum):
    PENDING_SOURCE_VERIFICATION = "PENDING_SOURCE_VERIFICATION"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class SourceReference(StrictModel):
    """Provenance of authoritative text (framework publication, policy, etc.).

    A reference may only be marked VERIFIED once a human has recorded where the text came
    from and a hash of the exact source artifact.
    """

    document_title: str
    publisher: str
    version: str
    uri: str | None = None
    section: str | None = None
    effective_date: date | None = None
    sha256: Sha256Hex | None = None
    verification_status: VerificationStatus = VerificationStatus.PENDING_SOURCE_VERIFICATION
    verified_by: str | None = None
    verified_at: datetime | None = None

    @model_validator(mode="after")
    def _verified_requires_provenance(self) -> SourceReference:
        if self.verification_status is VerificationStatus.VERIFIED:
            missing = [
                name
                for name in ("uri", "section", "sha256", "verified_by", "verified_at")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"VERIFIED source reference is missing: {', '.join(missing)}")
        return self

    @property
    def is_verified(self) -> bool:
        return self.verification_status is VerificationStatus.VERIFIED
