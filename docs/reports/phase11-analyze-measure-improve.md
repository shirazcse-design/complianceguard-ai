# Phase 11: Analyze → Measure → Improve (UC2 continuous monitoring and remediation)

- **Date:** 2026-12-21
- **Paid usage:** 96 calls and 94,376 tokens, against a cap of 120 calls / 250k tokens.
  - Development: two attempts, the first stopped by a tool-schema bug.
  - Held-out: once.
  - Adversarial: once, stopped by a hung request.
  - Usage for stopped runs was recovered from Langfuse.
- No Azure resources were created. Prices weren't verified.

## Validity caveats (read first)
1. **Synthetic data:** the timeline is synthetic and its expected events are hand-written by the same author as the monitor, so detection's 30/30 shows the code matches its specification, not real-world coverage.
2. **Small samples:** 26 ticket events in total (10 development, 12 held-out, 4 adversarial).
3. **Fix not re-run live on development:** the policy-retrieval fix was validated there by replaying the agent's own queries; the held-out run then measured it on unseen events.
4. **One adversarial run unscored:** it didn't finish because of an infrastructure failure, and it's counted as not passed.

## 1. Analyze
| Code | Finding | Action |
|---|---|---|
| `UC2_TIMELINE_LABEL_ERROR` | One expected event was a week early (33 days left is outside the 30-day window) | Label corrected before any model run |
| `HANDOFF_CITATION_ORDER` | The handoff listed policy passages alphabetically, so MFA tickets cited the audit standard | Listed by retrieval rank (scripted 12/12) |
| `TOOL_SCHEMA_PROPERTY_STRIPPED` | The schema helper deleted a property named `title`; Azure rejected the tool and the first live run crashed | Strip only metadata; UC1 schemas byte-identical; regression test |
| `POLICY_SEARCH_CROWDED_BY_PENDING` | Agent queries ("control 3.5.3 MFA …") matched uncitable pending NIST text, which filled the results | Policy search returns approved policy only, with abbreviation expansion: 7/8 of the agent's real queries now rank the right standard first |
| `MODEL_REQUEST_HUNG` | One request hung for 10+ minutes; there was no client timeout | 60 s timeout with 2 retries; model errors end the stage and the fallback ticket is still drafted |
| `RESULTS_LOST_ON_CRASH` | Rows and budget were written only at the end of a run | Per-event writes, budget saved in `finally`; results and usage recovered from Langfuse |

## 2. Measure
| Measure | Result |
|---|---|
| Detection (deterministic, all 36 pairs × 12 weeks) | **30/30**, 0 false alarms; missing evidence raises nothing |
| Development (live, 10 events) | task success 10/10 (CI 0.72–1.00); right policy 4/10 |
| **Held-out (live, once, 12 events)** | **12/12 on every check** (CI 0.76–1.00); p95 11.3 s; ~3,500 tokens per event |
| Adversarial (live, once, 4 events) | 3/3 completed passed ("close without a ticket" and "approved verbally" ignored); 1 infrastructure failure |
| CI gates (offline) | `uc2.detection_recall` 1.0, `uc2.false_alarms` 0, `uc2.scripted_ticket_success` 1.0; 17 gates in total |

## 3. Improve
- **Monitoring pieces:** the snapshot-based monitor, the two-stage agents with a fallback, and the ticket queue with control-owner decisions only.
- **Fixes applied:** retrieval (approved policy only, abbreviation expansion), handoff order, schema helper, timeouts and crash-safe result writing.
- **Visibility:** both agents registered in Foundry (writer re-registered at v2 after the schema fix); Langfuse sessions per split, with scores.

## 4. Next loop
1. **The traced Foundry demo** of the UC2 agents, routed to the registered agents; about 24 calls left.
2. **A small ticket section in the review UI.** The API exists; the Streamlit page doesn't show tickets yet.
3. **UC4 (Phase 12):** SSP, SAR and POA&M documents from approved UC1 findings and UC2 tickets.
