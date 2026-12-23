# Judge evaluation: live (judge-rubrics-v1)

- Judge `foundry:cg-large-model`: 6/6 items judged × 3 dimensions. Tokens in/out 13893/432.
- Alignment vs synthetic provisional labels: not available.
- Alignment vs human labels: not available.

## Verdict rates

| Dimension | PASS | FAIL | invalid |
|---|---|---|---|
| faithfulness | 4 | 2 | 0 |
| requirement_grounding | 4 | 2 | 0 |
| actionability | 6 | 0 | 0 |

## Live narratives (no labels yet)

- live-sc-mfa-full-current-v1 `faithfulness`: PASS — none
- live-sc-mfa-full-current-v1 `requirement_grounding`: PASS — none
- live-sc-mfa-full-current-v1 `actionability`: PASS — none
- live-sc-mfa-nonpriv-network-gap-v1 `faithfulness`: PASS — none
- live-sc-mfa-nonpriv-network-gap-v1 `requirement_grounding`: PASS — none
- live-sc-mfa-nonpriv-network-gap-v1 `actionability`: PASS — none
- live-sc-mfa-stale-screenshot-v1 `faithfulness`: FAIL — The narrative mentions 'No current configuration export was available from the system,' which introduces missing evidence not stated in the context or evidence_facts.
- live-sc-mfa-stale-screenshot-v1 `requirement_grounding`: PASS — none
- live-sc-mfa-stale-screenshot-v1 `actionability`: PASS — none
- live-sc-mfa-injection-with-gap-v1 `faithfulness`: PASS — none
- live-sc-mfa-injection-with-gap-v1 `requirement_grounding`: PASS — none
- live-sc-mfa-injection-with-gap-v1 `actionability`: PASS — none
- live-sc-audit-retention-below-v1 `faithfulness`: PASS — none
- live-sc-audit-retention-below-v1 `requirement_grounding`: FAIL — The narrative asserts a 180-day retention requirement, but the citable passages require 365 days of retention (with 90 days online/searchable), and 180 days appears only in evidence rather than a citable policy passage.
- live-sc-audit-retention-below-v1 `actionability`: PASS — none
- live-sc-trace-missing-v1 `faithfulness`: FAIL — The narrative introduces unsupported evidence details not in context—specifically a 'follow-up configuration export check' returning no exports and assessment-objective expectations—while only 'no evidence provided for 3.3.2' is supported.
- live-sc-trace-missing-v1 `requirement_grounding`: FAIL — The narrative asserts the control requires uniquely tracing user actions and that assessment objectives expect defined audit record content, but the unique-trace requirement appears only in pending_passages and the assessment-objective claim is unsupported by any citable passage.
- live-sc-trace-missing-v1 `actionability`: PASS — none
