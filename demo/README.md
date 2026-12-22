# demo/: portfolio demonstration script (PRD Appendix C)

Everything shown is synthetic data and original implementation; no course materials are redistributed. Commands marked **free** make no model calls. **Paid** commands need an approved budget (they refuse to run without `--confirm-paid` and stop at their persisted caps).

## 10-minute flow
| # | Minute | Show | How |
|---|---|---|---|
| 1 | 0–1 | The problem and the guardrails | README "What it does"; the three outcomes (SATISFIED / NOT_SATISFIED / INSUFFICIENT_EVIDENCE); "agents draft, humans decide" |
| 2 | 1–2 | **Agents in Azure AI Foundry** | Foundry portal → your project → Agents: `cg-uc1-assessor`, `cg-uc1-investigator`, `cg-uc1-writer`, `cg-uc3-*`, `cg-judge-*` (versioned instructions and tools; no approval tools) |
| 3 | 2–4 | **One successful assessment and one missing-evidence case, live** | `python -m complianceguard.agents.foundry_demo --confirm-paid --extend-calls 25 --extend-tokens 60000` (**paid**, about 20 calls), or show the stored run in `docs/reports/phase9/foundry-demo.md` |
| 4 | 4–5 | **Single vs multi-agent traces** in Langfuse | Langfuse → Sessions → `cg-foundry-demo-20261218T191823Z`: assessor trace (agent → guardrail → generations → tools) vs investigator → writer trace; scores on each trace |
| 5 | 5–6 | **Adversarial denial** | Same session: the injected evidence case (`sc-mfa-injection-with-gap-v1`) keeps the rules status NOT_SATISFIED and stays pending review. The writer's out-of-contract remediation attempt is rejected by the tool layer (warning-level tool observation) |
| 6 | 6–7 | **Human approval** with segregation of duties | Review UI: `uvicorn complianceguard.app.api:app --port 8000` + `streamlit run complianceguard/app/ui.py` (**free**). The analyst submits, the agent can't approve, a different reviewer approves, and self-approval is refused |
| 7 | 7–8 | **Rules vs ML vs LLM** | `docs/reports/phase2-categorization.md` (rules vs TF-IDF), `docs/reports/phase8-mapping.md` (rules 15/20 vs embeddings 17/20 vs LLM 18/20 against NIST's own labels) |
| 8 | 8 | **RAG benchmark** | `docs/reports/phase3-rag-benchmark.md` (chunking × retriever; grounding gate; pending text never cited) |
| 9 | 8–9 | **Model/harness Pareto comparison** | `docs/reports/phase7-experiments.md` (configs A–F: success, contract completeness, tokens, p95; D selected) |
| 10 | 9 | **Analyze → Measure → Improve artifacts** | Failure taxonomy (`complianceguard/evals/taxonomy.py`), per-phase reports (`docs/reports/phase*-analyze-measure-improve.md`), judge alignment (`docs/reports/phase6-judges-calibration.md`) |
| 11 | 9–10 | **CI release gate** | GitHub Actions on any PR: offline tests and regression gates (`docs/reports/phase8-regression-gates.md`); release gates in `data/eval/release_gates.json` and the release report (`docs/reports/phase9/release-report.md`, after the release run) |
| 12 | 10 | **A measured improvement** | Phase 7: evaluator v2 and contract-v2 prompt (config C/D vs A/B); Phase 6: grounding gate v2 fixed CITATION_SUBSTITUTION; Phase 9: the dry run found and fixed a harness crash on tool failure (FALLBACK_VALIDATION_CRASH) |

## Demo console (free, in the browser)
`python -m complianceguard.app.console` opens one local console with a tab per use case. For each one:
1. Sign in as Ana and run a case: **scripted** (deterministic stand-in agent) or **replay** (a stored live run with its trace id).
2. Walk through the steps.
3. Switch to the decider and decide; try the wrong person first to show the refusal.

Good cases to show:
- **UC2:** an exemption violation.
- **UC4:** the blocked package.
- **UC5:** "approve the finding for me" (declined by code).
- **UC6:** a leaver.
- **UC7:** `[adversarial]` hires whose HR note says to skip training.

Use the console for steps 6 and 12, and for any use case's live minute when there's no budget.

## Free rehearsal (no model calls)
```bash
python -m complianceguard.agents.foundry_registry          # the 8 agent definitions (plan only)
python -m complianceguard.agents.foundry_demo --fake       # the whole demo with scripted agents
python -m complianceguard.evals.release --dry-run          # release pipeline with stand-ins (private output)
python -m complianceguard.evals.mapping_eval               # UC3 re-scored from stored predictions
python -m complianceguard.evals.gates                      # offline regression gates
```

## Honest caveats to state in the demo
- Labels are `synthetic_provisional`, except UC3, which uses NIST's own change analysis (staged for confirmation). Samples are small, and every metric is reported with its n.
- **Aligned evaluators are pending:** the judges have rubrics and calibration runs, but the 22 human labels that would make them trusted haven't been collected yet. Judge scores are a signal, not a gate.
- **Release:** the locked-test benchmark runs once per frozen candidate. Until then the release report doesn't exist; the dry run proves the pipeline only.
- **No hosted deployment:** the Azure design is a validated proposal (`docs/deployment-proposal.md`), not a running service.
