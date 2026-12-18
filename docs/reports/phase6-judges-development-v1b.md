# Judge evaluation: development (judge-rubrics-v1)

- Judge `foundry:cg-large-model`: 20/20 items judged × 3 dimensions. Tokens in/out 44306/1399.

## Alignment vs synthetic provisional labels

| Dimension | n (pos/neg) | TPR | TNR | Precision | F1 | Invalid | Trusted |
|---|---|---|---|---|---|---|---|
| faithfulness | 20 (12/8) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |
| requirement_grounding | 20 (15/5) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |
| actionability | 20 (18/2) | 1.00 | 1.00 | 1.00 | 1.00 | 0 | yes |

Disagreements:
- Alignment vs human labels: not available.

## Verdict rates

| Dimension | PASS | FAIL | invalid |
|---|---|---|---|
| faithfulness | 12 | 8 | 0 |
| requirement_grounding | 15 | 5 | 0 |
| actionability | 18 | 2 | 0 |
