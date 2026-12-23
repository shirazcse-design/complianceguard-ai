# Remediation-days regression spike (calibration split)

- Dataset `uc1-remediation-v1` with labels `synthetic_generated`, produced by a documented formula plus noise. Recovering that formula shows the pipeline works; it is **not** evidence of real-world predictive power.
- Trained on development (150 records, 15 systems); evaluated once on calibration (140 records, 14 unseen systems).
- Forest selected by grouped CV MAE on development: `random_forest(depth=8,leaf=3)`.

| Model | MAE (days) | MAE 95% system bootstrap | RMSE | R² |
|---|---|---|---|---|
| median_baseline | 16.7 | 14.9–18.6 | 20.7 | -0.01 |
| linear | 10.3 | 8.4–12.1 | 13.1 | 0.60 |
| random_forest(depth=8,leaf=3) | 11.9 | 10.0–13.9 | 14.9 | 0.48 |

## Grouped 5-fold CV on development (MAE, days)

| Model | Mean | Std |
|---|---|---|
| median_baseline | 15.7 | 2.5 |
| linear | 11.5 | 2.2 |
| random_forest(depth=None,leaf=1) | 13.0 | 2.5 |
| random_forest(depth=None,leaf=3) | 12.8 | 2.3 |
| random_forest(depth=8,leaf=1) | 12.9 | 2.4 |
| random_forest(depth=8,leaf=3) | 12.8 | 2.3 |
