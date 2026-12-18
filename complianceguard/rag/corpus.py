"""Approved-only ingestion and chunking (PRD §8, §18 corpus poisoning).

Framework text comes only from the staged NIST extracts and keeps their verification
status (pending text is retrievable but never citable). Tenant policies are ingested only
when approved and their content hash matches. Everything rejected is reported with a reason.

Chunking strategies (sizes are word windows approximating the PRD's token sizes):
- `section`: one chunk per document section (control/section-aware).
- `window-N`: sliding windows of N words with 25% overlap across each document.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from complianceguard.datagen.policies import PolicyRecord, content_hash
from complianceguard.rag.models import (
    GLOBAL_TENANT,
    Chunk,
    CitationStatus,
    DocumentSection,
    SourceDocument,
    SourceKind,
)
from complianceguard.sources.models import ExtractSet, ExtractStatus, SourceManifest

STRATEGIES = ("section", "window-40", "window-80", "window-160")
_EXTRACT_STATUS = {
    ExtractStatus.CONFIRMED: CitationStatus.VERIFIED,
    ExtractStatus.AWAITING_HUMAN_CONFIRMATION: CitationStatus.PENDING_VERIFICATION,
}


@dataclass
class IngestionReport:
    documents: list[SourceDocument] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)


def section_key(control_id: str, objective_id: str | None) -> str:
    if objective_id is None:
        return f"{control_id}-req"
    return f"{control_id}-{objective_id.split('[')[1].rstrip(']')}"


def ingest(
    extracts: ExtractSet, manifest: SourceManifest, policies: list[PolicyRecord]
) -> IngestionReport:
    report = IngestionReport()
    by_control: dict[str, list] = {}
    for e in extracts.extracts:
        if e.status is ExtractStatus.REJECTED:
            report.rejected[e.extract_id] = "extract rejected by reviewer"
            continue
        by_control.setdefault(e.control_id, []).append(e)
    for control_id, items in sorted(by_control.items()):
        requirement = next(e for e in items if e.kind == "requirement")
        statuses = {_EXTRACT_STATUS[e.status] for e in items}
        status = (
            CitationStatus.VERIFIED
            if statuses == {CitationStatus.VERIFIED}
            else CitationStatus.PENDING_VERIFICATION
        )
        artifact = manifest.get(requirement.source_id)
        report.documents.append(
            SourceDocument(
                doc_id=f"fw-{control_id}",
                title=f"NIST SP 800-171 Rev. 2 / 800-171A {control_id}",
                kind=SourceKind.FRAMEWORK,
                tenant_id=GLOBAL_TENANT,
                version=artifact.version,
                status=status,
                source_ref=artifact.canonical_uri,
                sections=[
                    DocumentSection(
                        section_id=section_key(e.control_id, e.objective_id),
                        heading="Security requirement"
                        if e.kind == "requirement"
                        else f"Assessment objective {e.objective_id}",
                        text=e.text,
                    )
                    for e in items
                ],  # fmt: skip
            )
        )
    for p in policies:
        if not p.approved:
            report.rejected[p.policy_id] = "policy not approved"
            continue
        if content_hash(p.sections) != p.content_sha256:
            report.rejected[p.policy_id] = "content hash mismatch"
            continue
        report.documents.append(
            SourceDocument(
                doc_id=p.policy_id,
                title=p.title,
                kind=SourceKind.TENANT_POLICY,
                tenant_id=p.tenant_id,
                version=p.version,
                status=CitationStatus.APPROVED,
                source_ref=f"policy:{p.policy_id}@{p.version}",
                sections=p.sections,
            )
        )
    return report


def _make_chunk(doc: SourceDocument, index: int, strategy: str, sections, text) -> Chunk:
    return Chunk(
        chunk_id=f"{doc.doc_id}:{strategy}:{index}",
        doc_id=doc.doc_id,
        kind=doc.kind,
        tenant_id=doc.tenant_id,
        version=doc.version,
        status=doc.status,
        source_ref=doc.source_ref,
        section_ids=list(dict.fromkeys(sections)),
        text=text,
        sha256=hashlib.sha256(text.encode()).hexdigest(),
        strategy=strategy,
    )


def chunk_documents(documents: list[SourceDocument], strategy: str) -> list[Chunk]:
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown chunking strategy {strategy}")
    chunks: list[Chunk] = []
    for doc in documents:
        if strategy == "section":
            for i, s in enumerate(doc.sections):
                text = f"{doc.title} - {s.heading}: {s.text}"
                chunks.append(_make_chunk(doc, i, strategy, [s.section_id], text))
            continue
        size = int(strategy.split("-")[1])
        step = max(1, size * 3 // 4)
        words: list[tuple[str, str]] = [
            (w, s.section_id) for s in doc.sections for w in f"{s.heading}: {s.text}".split()
        ]
        start, i = 0, 0
        while start < len(words):
            window = words[start : start + size]
            text = f"{doc.title} - " + " ".join(w for w, _ in window)
            chunks.append(_make_chunk(doc, i, strategy, [sid for _, sid in window], text))
            if start + size >= len(words):
                break
            start, i = start + step, i + 1
    return chunks
