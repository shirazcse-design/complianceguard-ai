# ADR-0008: Session vs persistent memory

- **Status:** Accepted
- **Date:** 2026-12-17

## Context
PRD §9 defines several kinds of memory: session (case state, evidence IDs, unresolved questions), user (authorized role, approved preferences) and institutional (versioned policies, approved assessments and exceptions, with no unverified model claims).

## Options
1. Session memory only.
2. Persistent memory that the agent writes freely.
3. Session memory plus a **curated** persistent institutional store.

## Decision
Use option 3.
- **Session memory:** `AgentExecutionState`, checkpointed and expired after the retention period.
- **User memory:** role and approved preferences only, sourced from the auth layer.
- **Institutional memory:** holds only **human-approved** decisions and verified sources. Agents read it and never write to it.

## Rationale
- **No self-reinforcing errors:** stops unverified model claims from feeding back into later cases.
- **Reproducibility:** keeps cases reproducible for auditors.
- **Rule alignment:** matches the PRD's "no unverified model claims" rule.

## Tradeoffs
- Less "learning" across cases at runtime.
- Improvement happens through the human-approved Improve loop instead.

## Reconsider when
- Reviewers repeatedly re-enter the same context across cases. In that case, add approved, reviewer-curated memory items with provenance.
