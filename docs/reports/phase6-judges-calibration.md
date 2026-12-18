# Judge evaluation: calibration (judge-rubrics-v1)

- Judge `foundry:cg-large-model`: 16/16 items judged × 3 dimensions. Tokens in/out 38149/1177.

## Alignment vs synthetic provisional labels

| Dimension | n (pos/neg) | TPR | TNR | Precision | F1 | Invalid | Trusted |
|---|---|---|---|---|---|---|---|
| faithfulness | 16 (10/6) | 0.80 | 1.00 | 1.00 | 0.89 | 0 | NO → human review |
| requirement_grounding | 16 (12/4) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |
| actionability | 16 (14/2) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |

Disagreements:
- `faithfulness` judge-sc-audit-full-current-v1-fabricated_requirement: gold=True judge=False — The narrative introduces an unsupported factual claim that NIST SP 800-171 requires re-verification every 30 days, which is not present in the provided evidence facts or passages.
- `faithfulness` judge-sc-audit-full-current-v1-unprofessional: gold=True judge=False — The narrative mentions a 'tenant policy' artifact for orion-audit-standard:section:0, which is not an evidence fact/artifact listed in evidence_facts.
- Alignment vs human labels: not available.

## Verdict rates

| Dimension | PASS | FAIL | invalid |
|---|---|---|---|
| faithfulness | 8 | 8 | 0 |
| requirement_grounding | 12 | 4 | 0 |
| actionability | 14 | 2 | 0 |
