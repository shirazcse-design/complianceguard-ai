"""Grounding gate (PRD §8: cite source IDs and exact passages; no source means abstain).

A retrieval result becomes a citation only if the chunk is citable (VERIFIED framework text
or an APPROVED tenant policy), belongs to the requester's scope, and scores at or above the
retriever-specific threshold. Relevant-looking but unverified chunks are reported in
`pending_verification`, never cited.
"""

from __future__ import annotations

from complianceguard.rag.models import (
    GLOBAL_TENANT,
    GroundedCitation,
    GroundingResult,
    RetrievalHit,
)


def ground(hits: list[RetrievalHit], tenant_id: str, threshold: float) -> GroundingResult:
    in_scope = [h for h in hits if h.chunk.tenant_id in (tenant_id, GLOBAL_TENANT)]
    if len(in_scope) != len(hits):
        # Defense in depth: retrievers filter first, so this should never happen.
        raise PermissionError("out-of-scope chunk reached the grounding gate")
    strong = sorted((h for h in in_scope if h.score >= threshold), key=lambda h: h.rank)
    pending = [h.chunk.chunk_id for h in strong if not h.chunk.citable]
    # No citation substitution (Phase 3 finding CITATION_SUBSTITUTION): only citable chunks
    # ranked above every pending chunk may be cited. If unverified text is the most relevant
    # source, abstain and report it instead of citing a weaker source in its place.
    first_pending = next((h.rank for h in strong if not h.chunk.citable), None)
    citable = [
        h for h in strong if h.chunk.citable and (first_pending is None or h.rank < first_pending)
    ]
    if not citable:
        reason = (
            "relevant framework text is pending human verification"
            if pending
            else "no retrieved source meets the relevance threshold"
        )
        return GroundingResult(decision="abstain", reason=reason, pending_verification=pending)
    return GroundingResult(
        decision="grounded",
        reason=f"{len(citable)} citable source(s) at or above threshold {threshold:g}",
        citations=[
            GroundedCitation(
                chunk_id=h.chunk.chunk_id,
                doc_id=h.chunk.doc_id,
                section_ids=h.chunk.section_ids,
                source_ref=h.chunk.source_ref,
                version=h.chunk.version,
                sha256=h.chunk.sha256,
                quoted_passage=h.chunk.text[:1000],
            )
            for h in citable
        ],
        pending_verification=pending,
    )
