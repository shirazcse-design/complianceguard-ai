# Rules baseline — development split (uc1-rules-v2)

- Scenarios: **26** from **13** families. Labels: `synthetic_provisional`. They were written by the same team that wrote the rules, so these numbers check internal consistency and are **not** evidence of real-world accuracy.
- Status accuracy: **26/26** (95% Wilson CI 0.87–1.00); macro F1 1.00.
- Sufficiency-level accuracy: **26/26**.
- Gap recall (gold NOT_SATISFIED detected): **6/6**.

## Status confusion matrix (rows = gold, columns = predicted)

| gold \ pred | SATISFIED | NOT_SATISFIED | INSUFFICIENT_EVIDENCE |
|---|---|---|---|
| SATISFIED | 6 | 0 | 0 |
| NOT_SATISFIED | 0 | 6 | 0 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 14 |

## Per-class status metrics

| class | support | precision | recall | F1 |
|---|---|---|---|---|
| SATISFIED | 6 | 1.00 | 1.00 | 1.00 |
| NOT_SATISFIED | 6 | 1.00 | 1.00 | 1.00 |
| INSUFFICIENT_EVIDENCE | 14 | 1.00 | 1.00 | 1.00 |

## Failure codes (binary, per scenario)

- None observed on this split.

Variant-inconsistent families (fairness/consistency probe): none.
