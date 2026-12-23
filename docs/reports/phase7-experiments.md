# Phase 7 experiments: model × harness × orchestration

Same 6 development cases, tools, rules, permissions and evaluators for every config. Labels `synthetic_provisional`; n=6 per config, so differences of one or two runs are within noise.
Global budget used: 139/240 calls, 337777/700000 tokens.

| Config | Task success (95% CI) | Status correct | Investigated | Remediation | Fallbacks | Escalations | Model calls | Tokens | Tokens/success | Call p50 ms | Run p50 s | Run p95 s | Runs > 45 s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A small + basic harness | 6/6 (0.61–1.00) | 6/6 | 6/6 | 4/6 | 0 | 0 | 19 | 49845 | 8308 | 2069 | 10.1 | 30.2 | 0 |
| B large + basic harness | 6/6 (0.61–1.00) | 6/6 | 6/6 | 3/6 | 0 | 0 | 25 | 65032 | 10839 | 2294 | 10.6 | 11.9 | 0 |
| C small + optimized harness (v2) | 6/6 (0.61–1.00) | 6/6 | 6/6 | 6/6 | 0 | 0 | 23 | 59384 | 9897 | 5286 | 23.8 | 45.8 | 1 |
| D large + optimized harness (v2) | 6/6 (0.61–1.00) | 6/6 | 6/6 | 6/6 | 0 | 0 | 22 | 56973 | 9496 | 2011 | 9.7 | 11.4 | 0 |
| E cascade small -> large (v2) | 6/6 (0.61–1.00) | 6/6 | 6/6 | 6/6 | 0 | 0 | 22 | 57326 | 9554 | 5660 | 27.2 | 40.6 | 0 |
| F multi-agent investigator + writer (small, v2) | 6/6 (0.61–1.00) | 6/6 | 6/6 | 6/6 | 0 | 0 | 28 | 49217 | 8203 | 6255 | 28.0 | 41.6 | 0 |

Contract-complete runs (success + investigation + remediation): A 4/6, B 3/6, C 6/6, D 6/6, E 6/6, F 6/6.

Pareto front on task success (success ↑, tokens ↓, run p95 ↓): **A, D, F**
Constrained selection (only configs with every run contract-complete, then Pareto on tokens and run p95): **D, F**

Large-model tokens are priced differently from small-model tokens; prices were not verified, so no cost-per-success in currency is reported.
