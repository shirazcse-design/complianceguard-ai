"""RAG corpus schemas (PRD §8): every chunk carries source, section, version, hash, tenant
scope and verification status, so retrieval can filter and the grounding gate can refuse
unverified text."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from complianceguard.schemas.common import Identifier, Sha256Hex, StrictModel

GLOBAL_TENANT = "global"  # framework text, visible to every tenant


class SourceKind(StrEnum):
    FRAMEWORK = "framework"
    TENANT_POLICY = "tenant_policy"


class CitationStatus(StrEnum):
    VERIFIED = "VERIFIED"  # framework text promoted after human verification
    APPROVED = "APPROVED"  # tenant policy approved for ingestion
    PENDING_VERIFICATION = "PENDING_VERIFICATION"  # retrievable, never citable


CITABLE_STATUSES = frozenset({CitationStatus.VERIFIED, CitationStatus.APPROVED})


class DocumentSection(StrictModel):
    section_id: Identifier
    heading: str
    text: str = Field(min_length=1)


class SourceDocument(StrictModel):
    doc_id: Identifier
    title: str
    kind: SourceKind
    tenant_id: Identifier
    version: str
    status: CitationStatus
    source_ref: str  # URI / manifest id / policy id
    sections: list[DocumentSection] = Field(min_length=1)


class Chunk(StrictModel):
    chunk_id: Identifier
    doc_id: Identifier
    kind: SourceKind
    tenant_id: Identifier
    version: str
    status: CitationStatus
    source_ref: str
    section_ids: list[Identifier] = Field(min_length=1)  # sections this chunk spans
    text: str = Field(min_length=1)
    sha256: Sha256Hex
    strategy: str

    @property
    def citable(self) -> bool:
        return self.status in CITABLE_STATUSES


class RetrievalHit(StrictModel):
    chunk: Chunk
    score: float
    rank: int = Field(ge=1)


class GroundedCitation(StrictModel):
    chunk_id: str
    doc_id: str
    section_ids: list[str]
    source_ref: str
    version: str
    sha256: str
    quoted_passage: str


class GroundingResult(StrictModel):
    decision: Literal["grounded", "abstain"]
    reason: str
    citations: list[GroundedCitation] = []
    pending_verification: list[str] = []  # relevant chunk ids withheld as not yet citable
