# Evidence categorization: keyword rules vs TF-IDF LR (calibration split)

- Corpus `uc1-text-v1`, labels `synthetic_provisional`. Trained on development (150 examples); evaluated once on calibration (90 examples, 18 template families never seen in training).
- Selected configuration (grouped 5-fold CV on development): `tfidf-lr(C=1.0+norm+kw)`.
- Iteration 1 (`tfidf-lr(C=10.0)`) was the first calibration look. The selected configuration came from development-only error analysis, so its calibration number is a **second look** and is optimistically biased.
- The keyword rules were written after all templates (including calibration ones), so the keyword results are optimistic too.

| Metric | Keyword rules | TF-IDF LR iter. 1 | TF-IDF LR selected |
|---|---|---|---|
| Category macro F1 | 0.84 | 0.46 | 0.90 |
| Category macro F1, 95% family bootstrap | 0.63–1.00 | 0.27–0.64 | 0.72–1.00 |
| Category accuracy (Wilson 95%) | 75/90 (0.74–0.90) | 42/90 (0.37–0.57) | 80/90 (0.81–0.94) |
| Control macro F1 | 0.84 | 0.56 | 0.93 |
| Joint exact match | 75/90 (0.74–0.90) | 28/90 (0.22–0.41) | 80/90 (0.81–0.94) |
| Category accuracy, adversarial variants | 15/18 (0.61–0.94) | 8/18 (0.25–0.66) | 16/18 (0.67–0.97) |
| Category accuracy, clean variants | 60/72 (0.73–0.90) | 34/72 (0.36–0.59) | 64/72 (0.80–0.94) |
| Low-confidence rate (< 0.6) | n/a | 76/90 | 57/90 |

## Per-class category metrics (calibration)

| Class | Support | Keyword P / R / F1 | TF-IDF selected P / R / F1 |
|---|---|---|---|
| IMPLEMENTED_CLAIM | 25 | 1.00 / 0.60 / 0.75 | 0.80 / 0.80 / 0.80 |
| GAP_REPORTED | 35 | 0.86 / 0.86 / 0.86 | 1.00 / 0.86 / 0.92 |
| REMEDIATION_IN_PROGRESS | 15 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| NOT_RELEVANT | 15 | 0.60 / 1.00 / 0.75 | 0.75 / 1.00 / 0.86 |

## Cross-validation on development (category macro F1)

| Config | Mean | Std |
|---|---|---|
| `tfidf-lr(C=0.3)` | 0.380 | 0.095 |
| `tfidf-lr(C=1.0)` | 0.381 | 0.096 |
| `tfidf-lr(C=3.0)` | 0.393 | 0.102 |
| `tfidf-lr(C=10.0)` | 0.399 | 0.095 |
| `tfidf-lr(C=0.3+char)` | 0.368 | 0.046 |
| `tfidf-lr(C=1.0+char)` | 0.370 | 0.043 |
| `tfidf-lr(C=3.0+char)` | 0.372 | 0.043 |
| `tfidf-lr(C=10.0+char)` | 0.368 | 0.043 |
| `tfidf-lr(C=0.3+norm)` | 0.367 | 0.035 |
| `tfidf-lr(C=1.0+norm)` | 0.371 | 0.059 |
| `tfidf-lr(C=3.0+norm)` | 0.383 | 0.053 |
| `tfidf-lr(C=10.0+norm)` | 0.388 | 0.060 |
| `tfidf-lr(C=0.3+norm+kw)` | 0.665 | 0.132 |
| `tfidf-lr(C=1.0+norm+kw)` | 0.666 | 0.130 |
| `tfidf-lr(C=3.0+norm+kw)` | 0.664 | 0.134 |
| `tfidf-lr(C=10.0+norm+kw)` | 0.658 | 0.145 |

Keyword rules on the same development folds: 0.676 ± 0.169. On all of development: 0.69.
