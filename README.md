# ComplianceGuard AI

An agentic enterprise compliance management platform. Bounded AI agents plan evidence collection, select authorized tools, resolve evidence gaps and draft explainable, cited findings. **Humans keep final decision authority.**

This is a portfolio project demonstrating end-to-end AI product development: PRD → architecture → agents → evaluation → safe deployment → continuous improvement. It uses **synthetic data only**. The source of truth is [`docs/PRD.docx`](docs/PRD.docx) (v1.1).

## MVP scope
- **UC1 — Evidence Collection & Control Assessment (P0, first):** covers NIST SP 800-171 Rev. 2 controls 3.5.3, 3.3.1 and 3.3.2 ([scope](docs/uc1-scope.md)). Findings are **SATISFIED**, **NOT_SATISFIED** or **INSUFFICIENT_EVIDENCE**, and missing evidence is never treated as noncompliance.
- **UC3 — Regulatory Intelligence & Cross-Framework Mapping (limited):** follows later.

## Current implementation status
| Phase | Scope | Status |
|---|---|---|
| **P0** | Foundation: docs, ADRs, schemas, security boundaries, config, offline tests, CI | **Complete, pending review** |
| P1 | Source verification, synthetic dataset, rules baseline, tracing | Not started |
| P2–P10 | ML, RAG, MCP + agent, app + HITL, evals, experiments, UC3, deploy, improvement loop | Not started |

What exists now:
- typed Pydantic schemas (`complianceguard/schemas/`)
- deterministic authorization, approval state machine, run budgets, hash-chained audit log and redaction (`complianceguard/guardrails/`, `complianceguard/observability/`)
- leakage-safe split utility (`complianceguard/evals/splits.py`)
- offline unit tests and CI

There is **no agent, RAG, ML, API or UI yet**. See the [roadmap](docs/roadmap.md).

### Results: proposed vs measured
- **Infrastructure connectivity:** the Foundry small, large and embedding deployments and the Langfuse smoke test passed earlier (user-reported, via `scripts/`). Phase 0 didn't re-run them.
- **Agent, ML and RAG quality:** **not yet measured.** Every target in the docs (for example task success ≥90% and p95 ≤45 s) is a *proposed* target. See [assumptions & results ledger](docs/assumptions.md).

## Architecture overview
Streamlit UI → FastAPI (auth, trusted request context, separate approval endpoint) → Python state-machine agent harness → rules → ML → Azure AI Foundry models (`cg-small-model` / `cg-large-model`) → MCP server with 7 typed tools that is deny-by-default and read-only except for drafts → local vector RAG over verified, versioned sources. Langfuse receives redacted traces, and GitHub Actions gates every change.

- [Architecture](docs/architecture.md)
- [Security boundaries](docs/security.md)
- [Evaluation (Analyze → Measure → Improve)](docs/evaluation.md)
- [Architecture decision records](docs/adr/README.md)
- [CLAUDE.md](CLAUDE.md): guidance for Claude Code sessions

## Repository layout
```
complianceguard/   config, schemas, guardrails, observability, evals; app/agents/ml/rag/mcp placeholders
tests/unit/        offline tests
data/              synthetic data and the UC1 control scope
demo/              demo assets (later)
docs/              PRD, architecture, roadmap, ADRs, evaluation, security
scripts/           live connectivity checks (paid calls; run manually)
requirements/      pinned constraints (lock)
```

## Setup
Requirements: Python 3.12 and git. You need the Azure CLI only for live checks.

```bash
python3.12 -m venv .venv
source .venv/bin/activate

# Install with pinned versions (needs network access to PyPI)
python -m pip install -c requirements/constraints.txt -e ".[dev]"

# Create a local .env ONLY if one does not already exist (never overwrite it)
[ -f .env ] || cp .env.example .env
# Then edit .env with your own values. Never commit it; it is git-ignored.
```

### Offline checks (no network, no credentials, no cost)
```bash
ruff check . && ruff format --check .
pytest -m "not live" -q
bandit -c pyproject.toml -r complianceguard -q
```

### Network checks (free, no credentials)
```bash
pip-audit --skip-editable      # queries vulnerability databases
```

### Live connectivity (makes **paid** model calls; run only when needed)
```bash
python -m pip install -c requirements/constraints.txt -e ".[azure,observability]"
az login                        # Microsoft Entra ID; no API keys
python scripts/test_foundry.py  # 3 small Foundry requests
python scripts/test_langfuse.py
```

## Security principles
- Agents read and draft only. Approval, rejection and override need an authorized human through a separate path.
- Tenant and case scope come from trusted application context, never from model-generated tool arguments.
- No secrets in code. `.env` is git-ignored, and CI fails if it is tracked. Secret scans cover every committable file.
- The audit log is hash-chained, which makes it **tamper-evident, not tamper-proof**.

## License and data
A portfolio demonstration. It uses only synthetic data and original implementation, and doesn't redistribute course materials or customer data.
