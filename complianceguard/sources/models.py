"""Source verification schemas: the artifact manifest and staged text extracts.

Extracts are staged as AWAITING_HUMAN_CONFIRMATION. Only `promote.py`, run after a named
human has reviewed them, copies text into the control catalog and marks it VERIFIED.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from complianceguard.schemas.common import Identifier, Sha256Hex, StrictModel


class PublisherStatus(StrEnum):
    CURRENT = "CURRENT"
    WITHDRAWN = "WITHDRAWN"


class SourceArtifact(StrictModel):
    source_id: Identifier
    series_number: str
    document_title: str
    publisher: str
    version: str
    publication_date: str
    includes_updates_as_of: str | None = None
    canonical_uri: str
    download_uri: str
    retrieved_at: datetime
    sha256: Sha256Hex
    size_bytes: int = Field(gt=0)
    media_type: Literal[
        "application/pdf", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ]
    publisher_status: PublisherStatus
    withdrawal_date: str | None = None
    superseded_by: str | None = None
    redistribution_note: str
    # The artifact itself is not committed; it is stored locally (git-ignored).
    local_filename: str

    @model_validator(mode="after")
    def _withdrawn_needs_details(self) -> SourceArtifact:
        if self.publisher_status is PublisherStatus.WITHDRAWN and not (
            self.withdrawal_date and self.superseded_by
        ):
            raise ValueError("WITHDRAWN sources must record withdrawal_date and superseded_by")
        return self


class SourceManifest(StrictModel):
    manifest_version: int = Field(ge=1)
    sources: list[SourceArtifact] = Field(min_length=1)
    applicability_notes: list[str] = []

    def get(self, source_id: str) -> SourceArtifact:
        for source in self.sources:
            if source.source_id == source_id:
                return source
        raise KeyError(source_id)


class ExtractStatus(StrEnum):
    AWAITING_HUMAN_CONFIRMATION = "AWAITING_HUMAN_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class SourceExtract(StrictModel):
    extract_id: Identifier
    source_id: Identifier
    control_id: Identifier
    objective_id: str | None = None
    kind: Literal["requirement", "objective"]
    text: str = Field(min_length=1)
    pdf_page: int = Field(ge=1)  # 1-based page in the downloaded PDF
    printed_page: str | None = None
    section: str
    status: ExtractStatus = ExtractStatus.AWAITING_HUMAN_CONFIRMATION
    reviewer_note: str | None = None

    @model_validator(mode="after")
    def _objective_shape(self) -> SourceExtract:
        if (self.kind == "objective") != (self.objective_id is not None):
            raise ValueError("objective extracts need objective_id; requirements must not have one")
        return self


class ExtractSet(StrictModel):
    extraction_method: str
    normalization: str
    extracts: list[SourceExtract] = Field(min_length=1)
    discrepancies: list[str] = []
