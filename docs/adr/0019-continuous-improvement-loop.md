# ADR-0019: Continuous-improvement loop: automation proposes, humans approve

- **Status:** Accepted (Phase 10)
- **Date:** 2026-12-20

## Context
PRD roadmap P10 asks for a formalized loop:
- traces and reviewer feedback → failure mining → curated cases → candidate change → sandbox evaluation → safety and cost comparison → **human approval** → PR → controlled release, with rollback
- **constraint:** automation may propose changes, but never rewrites permissions or locked tests
- **acceptance:** a before/after report, a rollback plan, and an audit trail of approvals

## Decisions
1. **Mining** (`improve/mining.py`) reads three sources:
   - **Langfuse** (read-only): failing scores and warning-level tool calls
   - **The review app's store:** reject, return-for-rework and override decisions, with each comment mapped to a code by fixed keyword rules
   - **The committed reports**

   Everything is redacted and mapped to taxonomy codes, then clustered and ranked by severity. Rejections that follow an injected test fault are treated as expected.
2. **Candidate versions live in code next to the versions they'd replace.** What runs is decided by one pointer file, `data/eval/active_versions.json`, holding the writer prompt, judge rubrics and judge context.
3. **Proposals** (`improve/playbook.py`) carry their target codes, hypothesis, pointer change, evaluation plan, **success criteria fixed before any sandbox run**, and a rollback plan.
4. **State machine and guards** (`improve/proposals.py`):
   - **The flow:** propose, then record the sandbox results, then approve or reject, then apply, then roll back if needed.
   - **Who can do what:** automation identities may only propose and record. Approve, reject, apply and roll back need a named human who isn't the proposer, and approve or reject needs a note.
   - **What a proposal can change:** only fields of `active_versions.json`, which the schema enforces.
   - **Drift check:** `apply` refuses if the pointers changed since the proposal.
   - **Audit:** every event goes to a hash-chained log (`docs/improvements/approvals.jsonl`), which is tamper-evident, not tamper-proof.
5. **Sandbox discipline for evaluator changes** (`improve/sandbox.py`):
   - judge v2 is iterated on **development** only
   - **calibration** runs once, recording a fingerprint of the rubric and the context builder
   - the frozen judge then re-grades rc1's stored **locked** narratives once, making no new agent runs
6. **Human labels decide trust.** A blind labelling page (`evals/labeling_page.py`) produces the labels. Synthetic labels can show a judge isn't broken, but only human labels can make it trusted enough to gate a release.

## Results (first loop)
- **Mining:** 30 signals across the 3 sources, falling into 7 clusters. Two of those clusters are left for human triage, with no automated change proposed.
- **IMP-0001 (judge context v2 and rubrics v2), 6 of 7 criteria met:**
  - rc1 non-pass verdicts fell from 17 to 3
  - faithfulness rose from 10/26 to 24/26
  - calibration faithfulness TPR rose from 0.80 to 1.00, and defects were still caught (TNR 1.00)
  - **criterion missed:** 2 new fails against ≤ 1 allowed. Of those, 1 is a judge error and 1 is a plausible true positive (an uncited paraphrase of the pending NIST requirement text).
  - **state:** SANDBOX_EVALUATED, awaiting a human decision
- **IMP-0002 (writer v2):** proposed. Its sandbox was deferred because it isn't on the UC1 v1.0 path: config D doesn't use the writer.
- **Usage:** 224 judge calls and 214,598 tokens, against an approved cap of 230 / 320k. No agent runs touched the locked test.

## Consequences
- **Nothing changed in behaviour this phase:** the active versions are still v1. Applying IMP-0001 is one command for a human, and so is rolling it back.
- **v1.0 still needs human labels:** UC1 v1.0 stays blocked until the judge is trusted against human labels, and then an rc2 run.
- **Caveat:** judge v2's context fixes were informed by rc1's locked judge errors. Re-grading rc1 is therefore not independent, which is why rc2 should be run.
