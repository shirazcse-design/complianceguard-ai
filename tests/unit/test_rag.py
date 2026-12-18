from __future__ import annotations

import hashlib

import numpy as np
import pytest

from complianceguard.datagen import policies as pol
from complianceguard.datagen import rag_queries
from complianceguard.evals import rag_benchmark as rb
from complianceguard.rag import embeddings as emb
from complianceguard.rag.corpus import STRATEGIES, chunk_documents, ingest
from complianceguard.rag.grounding import ground
from complianceguard.rag.models import CitationStatus, RetrievalHit
from complianceguard.rag.retrievers import (
    Bm25Retriever,
    EmbeddingRetriever,
    HybridRetriever,
    TfidfRetriever,
)
from complianceguard.schemas.evaluation import DatasetSplit
from complianceguard.sources.models import ExtractSet, ExtractStatus, SourceManifest
from tests.conftest import REPO_ROOT

ORION, VEGA = pol.ORION, pol.VEGA


def fake_embed(text: str) -> np.ndarray:
    """Deterministic bag-of-hashed-words embedding for offline tests."""
    v = np.zeros(64)
    for w in text.lower().split():
        v[int(hashlib.md5(w.encode(), usedforsecurity=False).hexdigest(), 16) % 64] += 1
    return v


@pytest.fixture(scope="module")
def sources():
    extracts = ExtractSet.model_validate_json(
        (REPO_ROOT / "data/sources/uc1_extracts.json").read_text()
    )
    manifest = SourceManifest.model_validate_json(
        (REPO_ROOT / "data/sources/manifest.json").read_text()
    )
    return extracts, manifest


@pytest.fixture(scope="module")
def documents(sources):
    return ingest(*sources, pol.load_policies()).documents


def all_retrievers(chunks):
    bm25, dense = Bm25Retriever(chunks), EmbeddingRetriever(chunks, fake_embed)
    return [bm25, TfidfRetriever(chunks), dense, HybridRetriever(bm25, dense)]


# --- Generated data --------------------------------------------------------------------------


def test_generated_files_match():
    assert pol.POLICIES_PATH.read_text() == pol.render()
    assert rag_queries.QUERIES_PATH.read_text() == rag_queries.render()


def test_query_families_do_not_leak_across_splits():
    by_family = {}
    for q in rag_queries.load_queries():
        by_family.setdefault(q.family_id, set()).add(q.split)
    assert all(len(s) == 1 for s in by_family.values())


# --- Ingestion ------------------------------------------------------------------------------


def test_unapproved_policy_is_rejected(sources):
    report = ingest(*sources, pol.load_policies())
    assert report.rejected == {"orion-ia-standard-draft": "policy not approved"}
    assert all("draft" not in d.doc_id for d in report.documents)


def test_tampered_policy_is_rejected(sources):
    policies = pol.load_policies()
    tampered = policies[0].model_copy(
        update={"sections": [policies[0].sections[0].model_copy(update={"text": "MFA optional."})]}
    )
    report = ingest(*sources, [tampered])
    assert report.rejected[tampered.policy_id] == "content hash mismatch"


def test_framework_text_keeps_pending_status(documents):
    framework = [d for d in documents if d.kind == "framework"]
    assert len(framework) == 3
    assert {d.status for d in framework} == {CitationStatus.PENDING_VERIFICATION}
    assert {d.tenant_id for d in framework} == {"global"}


def test_rejected_extract_is_excluded(sources):
    extracts, manifest = sources
    first = extracts.extracts[1].model_copy(update={"status": ExtractStatus.REJECTED})
    bad = extracts.model_copy(
        update={"extracts": [extracts.extracts[0], first, *extracts.extracts[2:]]}
    )
    report = ingest(bad, manifest, [])
    assert first.extract_id in report.rejected


def test_confirmed_extracts_become_verified(sources):
    extracts, manifest = sources
    confirmed = extracts.model_copy(
        update={"extracts": [e.model_copy(update={"status": ExtractStatus.CONFIRMED})
                             for e in extracts.extracts]}
    )  # fmt: skip
    docs = ingest(confirmed, manifest, []).documents
    assert {d.status for d in docs} == {CitationStatus.VERIFIED}


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_chunks_carry_provenance_and_cover_every_section(documents, strategy):
    chunks = chunk_documents(documents, strategy)
    covered = {(c.doc_id, s) for c in chunks for s in c.section_ids}
    expected = {(d.doc_id, s.section_id) for d in documents for s in d.sections}
    assert covered == expected
    for c in chunks:
        assert c.sha256 == hashlib.sha256(c.text.encode()).hexdigest()
        assert c.source_ref and c.version


def test_unknown_strategy_rejected(documents):
    with pytest.raises(ValueError):
        chunk_documents(documents, "window-7")


# --- Retrieval: tenant isolation before scoring -------------------------------------------------


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_no_retriever_returns_another_tenants_chunks(documents, strategy):
    chunks = chunk_documents(documents, strategy)
    for retriever in all_retrievers(chunks):
        for tenant, other in ((ORION, VEGA), (VEGA, ORION)):
            hits = retriever.search("audit log retention period days", tenant, k=50)
            assert hits and all(h.chunk.tenant_id in (tenant, "global") for h in hits)
            assert not any(h.chunk.tenant_id == other for h in hits)


def test_unknown_tenant_sees_only_global_text(documents):
    chunks = chunk_documents(documents, "section")
    hits = Bm25Retriever(chunks).search("retention", "tenant-unknown", k=50)
    assert hits and all(h.chunk.tenant_id == "global" for h in hits)


def test_retrieval_is_deterministic(documents):
    chunks = chunk_documents(documents, "section")
    for retriever in all_retrievers(chunks):
        a = retriever.search("break-glass accounts", ORION, k=5)
        b = retriever.search("break-glass accounts", ORION, k=5)
        assert [h.chunk.chunk_id for h in a] == [h.chunk.chunk_id for h in b]


def test_bm25_finds_keyword_match(documents):
    chunks = chunk_documents(documents, "section")
    top = Bm25Retriever(chunks).search("break-glass hardware tokens safe", ORION, k=1)[0]
    assert top.chunk.doc_id == "orion-ia-standard" and top.chunk.section_ids == ["break-glass"]


# --- Grounding gate -------------------------------------------------------------------------------


def _hits(documents, query, tenant=ORION):
    return Bm25Retriever(chunk_documents(documents, "section")).search(query, tenant, k=5)


def test_approved_policy_is_grounded_with_provenance(documents):
    result = ground(_hits(documents, "break-glass hardware tokens safe"), ORION, threshold=1.0)
    assert result.decision == "grounded"
    cite = result.citations[0]
    assert cite.doc_id == "orion-ia-standard" and cite.sha256 and cite.quoted_passage


def test_pending_framework_text_is_withheld_not_cited(documents):
    hits = _hits(documents, "multifactor authentication privileged accounts non-privileged")
    framework_only = [h for h in hits if h.chunk.kind == "framework"]
    result = ground(framework_only, ORION, threshold=0.0)
    assert result.decision == "abstain" and "pending human verification" in result.reason
    assert result.pending_verification and not result.citations


def test_low_scores_abstain(documents):
    result = ground(_hits(documents, "break-glass"), ORION, threshold=1e9)
    assert result.decision == "abstain" and "threshold" in result.reason


def test_out_of_scope_hit_raises(documents):
    vega_chunk = next(c for c in chunk_documents(documents, "section") if c.tenant_id == VEGA)
    with pytest.raises(PermissionError):
        ground([RetrievalHit(chunk=vega_chunk, score=5.0, rank=1)], ORION, threshold=0.0)


# --- Embedding budget and cache (no network) ---------------------------------------------


def test_budget_refuses_before_request():
    budget = emb.EmbeddingBudget(max_requests=1, max_tokens=10)
    with pytest.raises(emb.BudgetExceeded, match="token cap"):
        budget.authorize(["a long text " * 50])
    budget.record(1, 5)
    with pytest.raises(emb.BudgetExceeded, match="request cap"):
        budget.authorize(["x"])


def test_cache_round_trip(tmp_path):
    cache = emb.EmbeddingCache({emb.text_hash("hello"): np.ones(4, dtype=np.float32)})
    path = tmp_path / "c.npz"
    cache.save(path)
    loaded = emb.EmbeddingCache.load(path)
    assert np.array_equal(loaded("hello"), np.ones(4))
    with pytest.raises(KeyError, match="capped build"):
        loaded("missing")


def test_build_requires_confirmation_and_stays_within_request_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(emb, "CACHE_FILE", tmp_path / "c.npz")
    monkeypatch.setattr(emb, "META_FILE", tmp_path / "m.json")
    monkeypatch.setattr(emb.EmbeddingCache, "load", classmethod(lambda cls, path=None: cls()))
    monkeypatch.setattr(emb.EmbeddingCache, "save", lambda self, path=None: None)
    with pytest.raises(SystemExit, match="--confirm-paid"):
        emb.build(confirm_paid=False)
    calls = []

    def fake_foundry(texts, budget):
        budget.authorize(texts)
        budget.record(len(texts), 10)
        calls.append(len(texts))
        return [fake_embed(t) for t in texts]

    monkeypatch.setattr(emb, "foundry_embed", fake_foundry)
    result = emb.build(confirm_paid=True)
    assert len(calls) <= 2 and sum(calls) == result["embedded"] == len(emb.corpus_texts())


# --- Benchmark harness ---------------------------------------------------------------------------


def test_benchmark_never_uses_locked_test(monkeypatch):
    seen = set()
    original = rb.run_config

    def spy(retriever, queries):
        seen.update(q.split for q in queries)
        return original(retriever, queries)

    monkeypatch.setattr(rb, "run_config", spy)
    result = rb.run()
    assert DatasetSplit.LOCKED_TEST not in seen
    assert all(g["dev"]["leaks"] == 0 for g in result["grid"])


def test_threshold_choice_separates_answerable_from_negatives():
    q_pos = rag_queries.RagQuery(query_id="a", family_id="f", split="development",
                                 tenant_id=ORION, query="x", query_type="answerable",
                                 phrasing="keyword", gold=[("d", "s")])  # fmt: skip
    q_neg = q_pos.model_copy(update={"query_type": "unanswerable", "gold": []})
    rows = [{"query": q_pos, "top1_score": 5.0}, {"query": q_neg, "top1_score": 1.0}]
    t = rb.choose_threshold(rows)
    assert 1.0 < t <= 5.0


# --- Gate v2: no citation substitution (Phase 3 A→M→I finding) ------------------------------


def _ranked(chunks_and_scores):
    return [
        RetrievalHit(chunk=c, score=s, rank=i + 1) for i, (c, s) in enumerate(chunks_and_scores)
    ]


def test_pending_source_outranking_citable_one_forces_abstention(documents):
    chunks = chunk_documents(documents, "section")
    pending = next(c for c in chunks if c.kind == "framework")
    policy = next(c for c in chunks if c.tenant_id == ORION)
    result = ground(_ranked([(pending, 0.9), (policy, 0.8)]), ORION, threshold=0.5)
    assert result.decision == "abstain"
    assert result.pending_verification == [pending.chunk_id] and not result.citations


def test_only_citable_sources_ranked_above_pending_are_cited(documents):
    chunks = chunk_documents(documents, "section")
    pending = next(c for c in chunks if c.kind == "framework")
    p1, p2 = [c for c in chunks if c.tenant_id == ORION][:2]
    result = ground(_ranked([(p1, 0.9), (pending, 0.8), (p2, 0.7)]), ORION, threshold=0.5)
    assert result.decision == "grounded"
    assert [c.chunk_id for c in result.citations] == [p1.chunk_id]
    assert result.pending_verification == [pending.chunk_id]
