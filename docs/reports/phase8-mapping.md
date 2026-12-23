# UC3 (limited): Rev. 2 → Rev. 3 mapping vs NIST change analysis

Gold: NIST change analysis (staged). 20 Rev. 2 requirements (Audit & Accountability, Identification & Authentication). Small n; methods fixed before scoring.

| Method | Change accuracy (95% CI) | Continuing (S/M/N) correct | Macro F1 | Overlap correct | Routed to review |
|---|---|---|---|---|---|
| rules | 15/20 (0.53–0.89) | 10/15 | 0.47 | 18/20 | 0 |
| embedding | 17/20 (0.64–0.95) | 12/15 | 0.65 | 19/20 | 0 |
| llm | 18/20 (0.70–0.97) | 13/15 | 0.85 | 20/20 | 2 |

## Withdrawn-target retrieval (from Rev. 2 text only; note hidden)

| Method | Top-1 on stated targets |
|---|---|
| lexical | 3/3 |
| embedding | 3/3 |
| llm | 3/3 |

lexical detail: 3.3.9→gold 03.03.08 rank 1; 3.5.9→gold 03.05.07 rank 1; 3.5.10→gold 03.05.07 rank 1 | unscored (no NIST target): 3.5.6: top ['03.05.05', '03.03.04']; 3.5.8: top ['03.03.03', '03.05.07']

embedding detail: 3.3.9→gold 03.03.08 rank 1; 3.5.9→gold 03.05.07 rank 1; 3.5.10→gold 03.05.07 rank 1 | unscored (no NIST target): 3.5.6: top ['03.05.05', '03.05.02']; 3.5.8: top ['03.05.07', '03.05.04']

## Errors by method
- rules 3.3.8: gold SIGNIFICANT_CHANGE, predicted MINOR_CHANGE — similarity 0.689
- rules 3.5.2: gold MINOR_CHANGE, predicted SIGNIFICANT_CHANGE — similarity 0.101
- rules 3.5.3: gold MINOR_CHANGE, predicted SIGNIFICANT_CHANGE — similarity 0.439
- rules 3.5.4: gold NO_SIGNIFICANT_CHANGE, predicted MINOR_CHANGE — similarity 0.797
- rules 3.5.11: gold NO_SIGNIFICANT_CHANGE, predicted MINOR_CHANGE — similarity 0.720
- embedding 3.5.2: gold MINOR_CHANGE, predicted SIGNIFICANT_CHANGE — similarity 0.642
- embedding 3.5.3: gold MINOR_CHANGE, predicted SIGNIFICANT_CHANGE — similarity 0.829
- embedding 3.5.4: gold NO_SIGNIFICANT_CHANGE, predicted MINOR_CHANGE — similarity 0.908
- llm 3.3.7: gold SIGNIFICANT_CHANGE, predicted MINOR_CHANGE — The Rev. 3 requirement preserves the same core outcome of generating audit-record time stamps from internal system clocks, while adding limited specificity abou
- llm 3.5.2: gold MINOR_CHANGE, predicted SIGNIFICANT_CHANGE — Revision 3 narrows the requirement from users, processes, or devices generally to uniquely identifying and authenticating organization-defined devices before es
