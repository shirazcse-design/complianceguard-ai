"""Embedding cache and a budget-capped Foundry embedder (Phase 3).

    python -m complianceguard.rag.embeddings status
    python -m complianceguard.rag.embeddings build --confirm-paid   # PAID: Foundry embeddings

Vectors are cached locally in `data/private/embeddings/` (git-ignored), keyed by the
SHA-256 of the exact text, so evaluations and tests run offline after one capped build.
The budget is enforced before any request is sent; endpoint values are never printed.
Authentication follows scripts/test_foundry.py (Microsoft Entra ID, no API keys).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = REPO_ROOT / "data/private/embeddings"
CACHE_FILE = CACHE_DIR / "cg-embedding-model.npz"
META_FILE = CACHE_DIR / "cg-embedding-model.meta.json"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class EmbeddingCache:
    def __init__(self, vectors: dict[str, np.ndarray] | None = None) -> None:
        self.vectors = vectors or {}

    @classmethod
    def load(cls, path: Path = CACHE_FILE) -> EmbeddingCache:
        if not path.exists():
            return cls()
        data = np.load(path, allow_pickle=False)
        return cls(dict(zip(data["hashes"].tolist(), data["matrix"], strict=True)))

    def save(self, path: Path = CACHE_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        hashes = sorted(self.vectors)
        matrix = np.stack([self.vectors[h] for h in hashes]) if hashes else np.zeros((0, 0))
        np.savez(path, hashes=np.array(hashes), matrix=matrix)

    def missing(self, texts: list[str]) -> list[str]:
        return [t for t in dict.fromkeys(texts) if text_hash(t) not in self.vectors]

    def __call__(self, text: str) -> np.ndarray:
        try:
            return self.vectors[text_hash(text)]
        except KeyError as exc:
            raise KeyError("text not in embedding cache; run the capped build") from exc


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class EmbeddingBudget:
    max_requests: int = 2
    max_tokens: int = 50_000
    requests: int = 0
    tokens: int = 0
    log: list[dict] = field(default_factory=list)

    @staticmethod
    def estimate_tokens(texts: list[str]) -> int:
        # Conservative upper bound (~4 chars/token, plus per-item overhead).
        return sum(len(t) // 3 + 4 for t in texts)

    def authorize(self, texts: list[str]) -> None:
        if self.requests + 1 > self.max_requests:
            raise BudgetExceeded(f"request cap {self.max_requests} reached")
        if self.tokens + self.estimate_tokens(texts) > self.max_tokens:
            raise BudgetExceeded(f"token cap {self.max_tokens} would be exceeded")

    def record(self, n_texts: int, usage_tokens: int) -> None:
        self.requests += 1
        self.tokens += usage_tokens
        self.log.append({"inputs": n_texts, "usage_tokens": usage_tokens})


def foundry_embed(texts: list[str], budget: EmbeddingBudget) -> list[np.ndarray]:
    """One budget-checked Foundry embeddings request. PAID."""
    budget.authorize(texts)
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider
    from openai import OpenAI

    from complianceguard.config import Settings

    settings = Settings()
    if not (settings.azure_openai_endpoint and settings.foundry_embedding_deployment):
        raise RuntimeError("AZURE_OPENAI_ENDPOINT / FOUNDRY_EMBEDDING_DEPLOYMENT not configured")
    with DefaultAzureCredential() as credential:
        token_provider = get_bearer_token_provider(credential, "https://ai.azure.com/.default")
        with OpenAI(base_url=settings.azure_openai_endpoint, api_key=token_provider) as client:
            response = client.embeddings.create(
                model=settings.foundry_embedding_deployment, input=texts
            )
    usage = getattr(response.usage, "total_tokens", None) or response.usage.prompt_tokens
    budget.record(len(texts), int(usage))
    return [np.asarray(d.embedding, dtype=np.float32) for d in response.data]


def corpus_texts() -> list[str]:
    """Every chunk text (all strategies) and every benchmark query, deduplicated."""
    from complianceguard.datagen.policies import load_policies
    from complianceguard.datagen.rag_queries import load_queries
    from complianceguard.rag.corpus import STRATEGIES, chunk_documents, ingest
    from complianceguard.sources.models import ExtractSet, SourceManifest

    extracts = ExtractSet.model_validate_json(
        (REPO_ROOT / "data/sources/uc1_extracts.json").read_text()
    )
    manifest = SourceManifest.model_validate_json(
        (REPO_ROOT / "data/sources/manifest.json").read_text()
    )
    documents = ingest(extracts, manifest, load_policies()).documents
    texts = [c.text for s in STRATEGIES for c in chunk_documents(documents, s)]
    texts += [q.query for q in load_queries()]
    return list(dict.fromkeys(texts))


def build(confirm_paid: bool, budget: EmbeddingBudget | None = None) -> dict:
    budget = budget or EmbeddingBudget()
    cache = EmbeddingCache.load()
    todo = cache.missing(corpus_texts())
    if not todo:
        return {"embedded": 0, "requests": 0, "usage_tokens": 0, "cached": len(cache.vectors)}
    if not confirm_paid:
        raise SystemExit(
            f"{len(todo)} texts need embedding (~{budget.estimate_tokens(todo)} tokens, "
            "paid). Re-run with --confirm-paid."
        )
    batch_size = -(-len(todo) // budget.max_requests)  # ceil: fits within the request cap
    for start in range(0, len(todo), batch_size):
        batch = todo[start : start + batch_size]
        for text, vector in zip(batch, foundry_embed(batch, budget), strict=True):
            cache.vectors[text_hash(text)] = vector
    cache.save()
    meta = {
        "model_label": "cg-embedding-model",
        "dimensions": int(next(iter(cache.vectors.values())).shape[0]),
        "vectors": len(cache.vectors),
        "requests": budget.requests,
        "usage_tokens": budget.tokens,
        "log": budget.log,
    }
    META_FILE.write_text(json.dumps(meta, indent=2) + "\n")
    return {"embedded": len(todo), "requests": budget.requests, "usage_tokens": budget.tokens,
            "cached": len(cache.vectors)}  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["status", "build"])
    parser.add_argument("--confirm-paid", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "status":
        cache = EmbeddingCache.load()
        todo = cache.missing(corpus_texts())
        est = EmbeddingBudget.estimate_tokens(todo)
        print(f"cached vectors: {len(cache.vectors)}; texts missing: {len(todo)} (~{est} tokens)")
        return
    print(json.dumps(build(args.confirm_paid), indent=2))


if __name__ == "__main__":
    main()
