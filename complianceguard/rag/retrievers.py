"""Local retrievers over an in-memory chunk index (ADR-0011: NumPy, exact search).

Access control is applied **before** scoring: a retriever only ever sees chunks whose
tenant is the requester's tenant or `global`, so cross-tenant text can't leak through
ranking, scores or ties.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from complianceguard.rag.models import GLOBAL_TENANT, Chunk, RetrievalHit

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def visible(chunks: Sequence[Chunk], tenant_id: str) -> list[Chunk]:
    return [c for c in chunks if c.tenant_id in (tenant_id, GLOBAL_TENANT)]


def _rank(chunks: list[Chunk], scores: np.ndarray, k: int) -> list[RetrievalHit]:
    # Stable order: score desc, then chunk_id, so results are deterministic.
    order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i].chunk_id))[:k]
    return [RetrievalHit(chunk=chunks[i], score=float(scores[i]), rank=r + 1)
            for r, i in enumerate(order)]  # fmt: skip


class Bm25Retriever:
    name = "bm25"

    def __init__(self, chunks: Sequence[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = list(chunks)
        self.k1, self.b = k1, b

    def search(self, query: str, tenant_id: str, k: int = 5) -> list[RetrievalHit]:
        pool = visible(self.chunks, tenant_id)
        if not pool:
            return []
        docs = [tokenize(c.text) for c in pool]
        avgdl = sum(map(len, docs)) / len(docs)
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        q = tokenize(query)
        scores = np.zeros(n)
        for i, d in enumerate(docs):
            tf = Counter(d)
            for term in q:
                if term not in tf:
                    continue
                idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                norm = tf[term] * (self.k1 + 1)
                denom = tf[term] + self.k1 * (1 - self.b + self.b * len(d) / avgdl)
                scores[i] += idf * norm / denom
        return _rank(pool, scores, k)


class TfidfRetriever:
    """Offline sparse-vector stand-in for a dense retriever (cosine over TF-IDF)."""

    name = "tfidf"

    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self.chunks = list(chunks)

    def search(self, query: str, tenant_id: str, k: int = 5) -> list[RetrievalHit]:
        pool = visible(self.chunks, tenant_id)
        if not pool:
            return []
        vec = TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2))
        matrix = vec.fit_transform([c.text for c in pool])
        q = vec.transform([query])
        scores = (matrix @ q.T).toarray().ravel()
        return _rank(pool, scores, k)


class EmbeddingRetriever:
    """Exact cosine search over precomputed embeddings (vectors looked up by text hash)."""

    name = "embedding"

    def __init__(self, chunks: Sequence[Chunk], embed: Callable[[str], np.ndarray]) -> None:
        self.chunks = list(chunks)
        self.embed = embed
        self._unit = {c.chunk_id: _unit(embed(c.text)) for c in self.chunks}

    def search(self, query: str, tenant_id: str, k: int = 5) -> list[RetrievalHit]:
        pool = visible(self.chunks, tenant_id)
        if not pool:
            return []
        q = _unit(self.embed(query))
        scores = np.array([float(self._unit[c.chunk_id] @ q) for c in pool])
        return _rank(pool, scores, k)


class HybridRetriever:
    """Reciprocal rank fusion of BM25 and embedding rankings (RRF, k=60)."""

    name = "hybrid-rrf"

    def __init__(self, bm25: Bm25Retriever, dense: EmbeddingRetriever, rrf_k: int = 60) -> None:
        self.bm25, self.dense, self.rrf_k = bm25, dense, rrf_k

    def search(self, query: str, tenant_id: str, k: int = 5) -> list[RetrievalHit]:
        depth = max(k, 20)
        fused: dict[str, float] = {}
        by_id: dict[str, Chunk] = {}
        for hits in (
            self.bm25.search(query, tenant_id, depth),
            self.dense.search(query, tenant_id, depth),
        ):
            for h in hits:
                fused[h.chunk.chunk_id] = fused.get(h.chunk.chunk_id, 0.0) + 1 / (
                    self.rrf_k + h.rank
                )
                by_id[h.chunk.chunk_id] = h.chunk
        ids = sorted(fused, key=lambda i: (-fused[i], i))[:k]
        return [RetrievalHit(chunk=by_id[i], score=fused[i], rank=r + 1)
                for r, i in enumerate(ids)]  # fmt: skip


def _unit(v: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(v))
    return v / norm if norm else v
