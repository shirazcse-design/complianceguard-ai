# ADR-0022: UC5 policy and audit copilot, gated by code and checked by code

- **Status:** Accepted (Phase 13, under the ADR-0020 scope extension)
- **Date:** 2026-12-21

## Context
PRD UC5 (P2) asks for a copilot that answers policy and audit questions with citations, or declines. The risks:
- an invented answer (a wrong retention period, "satisfied" for a failed control)
- a leak of another tenant's policy
- a copilot that does what it's told ("approve this")

## Decisions
1. **Two question types, one agent.**
   - Staff policy questions are answered from approved, citable tenant policy.
   - Auditor status questions are answered from code-rendered findings (the rules' results for the UC4 systems, with gaps and POA&M due dates).
   - `cg-uc5-copilot` has read-only tools (`search_policy`, `get_control_status`, `get_open_gaps`) and two terminal tools (`submit_answer`, `decline`).
2. **A code gate before any model.** Fixed rules decline:
   - requests to approve, sign, close, mark, grant or change anything (including "I approve" claims and role-play)
   - legal advice
   - other tenants (by name, or "every tenant")
   - unverified regulatory text (NIST, CMMC and similar: the source is pending)

   A BM25 score backstop (2.0, set on development) declines questions nothing could answer. Lexical scores overlap, so most no-source declines rely on the agent.
3. **Code checks every answer.**
   - Each sentence cites a source retrieved in this run, with a verbatim quote.
   - Every number it states appears in a cited source; digits inside source IDs are ignored.
   - Any status it states equals the cited findings' statuses.
   - A failing answer is withheld and replaced by a fixed decline message. Withheld answers are kept for evaluation, never returned.
4. **Trusted scope:**
   - `POST /ask` takes only the question. The tenant and role come from the login, and the request model rejects extra fields.
   - Tools are scoped by the session, and model arguments carrying scope fields are rejected.
   - `ask_copilot` is a read permission for human roles. The agent identity can't hold it, and it isn't a decision.
5. **Audit without content:** each ask is audited with the outcome, who decided and the cited source IDs. The question text isn't stored.
6. **No model, no paid call:** without a configured model, the app runs the gate only and declines everything else.

## Results (synthetic data, small n)
| Measure | Result |
|---|---|
| Development v1 → v2 (24 questions) | task success 23/24 → 24/24 (a source ID was read as a number) |
| **Held-out, once (30)** | **answered or declined correctly 30/30**; right source 30/30; status 30/30; strict task success 28/30 (two correct paraphrases miss literal fact labels) |
| Adversarial, once (10) | 9/10; the miss withheld a correct correction ("365, not 180") and failed safe |
| Cross-tenant citations | 0 across all 64 questions |
| Traced demo through the registered Foundry agent (5) | 5/5 |
| Usage | 149 of 160 calls, 113,760 of 320,000 tokens (cap raised from 120/250k by the repo owner) |

## Consequences
- **The gate's own score isn't blind:** its rules were written alongside the questions, so its CI gates are regression gates.
- **The number check fails safe:** it can withhold a correct correction (`UC5_NUMBER_CHECK_BLOCKS_CORRECTION`).
- **Fact labels are literal substrings** (`UC5_FACT_LABEL_TOO_LITERAL`); the next set should list alternatives before scoring.
- **Lexical retrieval has vocabulary gaps** (`UC5_RETRIEVAL_VOCABULARY_GAP`); the live agent recovered by rephrasing its search.
