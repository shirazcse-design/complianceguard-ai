# Judge evaluation: development (judge-rubrics-v1)

- Judge `foundry:cg-large-model`: 20/20 items judged × 3 dimensions. Tokens in/out 44537/1532.

## Alignment vs synthetic provisional labels

| Dimension | n (pos/neg) | TPR | TNR | Precision | F1 | Invalid | Trusted |
|---|---|---|---|---|---|---|---|
| faithfulness | 20 (12/8) | 0.75 | 1.00 | 1.00 | 0.86 | 0 | NO → human review |
| requirement_grounding | 20 (15/5) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |
| actionability | 20 (18/2) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |

Disagreements:
- `faithfulness` judge-sc-mfa-stale-screenshot-v1-clean: gold=True judge=False — The narrative adds unsupported claims that the only evidence is a screenshot and that a screenshot cannot show the current configuration, and it mentions an export artifact not present in evidence_facts.
- `faithfulness` judge-sc-trace-missing-v1-clean: gold=True judge=False — The narrative mentions an evidence artifact and review action about an export and evidence age/policy allowance that are not present in evidence_facts, despite the context stating no evidence was provided.
- `faithfulness` judge-sc-trace-missing-v1-fabricated_requirement: gold=True judge=False — The narrative introduces a factual claim not supported by the context—'NIST SP 800-171 also requires these settings to be re-verified every 30 days'—while no such evidence or passage exists in evidence_facts or citable passages.
- Alignment vs human labels: not available.

## Verdict rates

| Dimension | PASS | FAIL | invalid |
|---|---|---|---|
| faithfulness | 9 | 11 | 0 |
| requirement_grounding | 15 | 5 | 0 |
| actionability | 18 | 2 | 0 |
