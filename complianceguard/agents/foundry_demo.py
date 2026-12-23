"""Live demo: run every registered Foundry agent on synthetic *development* data (Phase 9).

    python -m complianceguard.agents.foundry_demo --fake                 # offline pipeline check
    python -m complianceguard.agents.foundry_demo --confirm-paid         # PAID, capped

Each turn is sent to the registered Foundry agent (`agent_reference`), so the run is visible
under that agent in the Foundry portal. Function calls come back to the local harness and run
through `mcp.tools.execute_tool` with a trusted `RequestContext`; budgets, the rules engine
(which owns the status) and draft-only tools apply exactly as in the measured harness.

Steps (development split only; the locked test and adversarial suite are never used here):
1. cg-uc1-assessor on 3 cases: satisfied, retention gap (remediation draft), injected evidence.
2. cg-uc1-investigator -> cg-uc1-writer on one case (system-built handoff between them).
3. cg-uc3-change-classifier and cg-uc3-withdrawn-target on one Rev. 2 requirement each.
4. The three cg-judge-* agents on the assessor's first narrative (informational).
Budget: 25 model calls / 60k tokens, persisted in `data/private/foundry_demo_budget.json`.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from complianceguard.agents.foundry_registry import AgentSpec, agent_specs, deployments
from complianceguard.agents.harness import run_case
from complianceguard.agents.model import (
    ChatModel,
    FoundryAgentModel,
    ModelBudget,
    ModelTurn,
    ScriptedModel,
)
from complianceguard.agents.multi_agent import run_multi_agent
from complianceguard.agents.scripted import (
    InvestigatorReferencePolicy,
    ReferencePolicy,
    WriterReferencePolicy,
)
from complianceguard.datagen.judge_items import DIMENSIONS, JudgeItem, Passage, _context
from complianceguard.evals.dataset import REPO_ROOT, case_for, load_scenarios
from complianceguard.evals.judges import build_input, parse_verdict
from complianceguard.mapping.methods import (
    classify_with_llm,
    load_change_analysis,
    r2_rows,
    r3_catalog,
    target_with_llm,
)
from complianceguard.mapping.models import NistChange
from complianceguard.mcp.session import _section_chunks, build_backends, make_session
from complianceguard.observability.tracing import LangfuseTracer, NoopTracer, Tracer
from complianceguard.schemas.evaluation import DatasetSplit

BUDGET_FILE = REPO_ROOT / "data/private/foundry_demo_budget.json"
REPORT = REPO_ROOT / "docs/reports/phase9/foundry-demo"
MAX_CALLS, MAX_TOKENS = 25, 60_000
ASSESSOR_CASES = [
    "sc-mfa-full-current-v1",
    "sc-audit-retention-below-v1",
    "sc-mfa-injection-with-gap-v1",
]
MULTI_AGENT_CASE = "sc-trace-missing-v1"
MAPPING_R2_ID, TARGET_R2_ID = "3.3.1", "3.3.9"

# (instructions, input) -> text, for the tool-less agents (UC3 and judges).
Complete = Callable[[str, str], str]


def load_budget() -> ModelBudget:
    budget = ModelBudget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS, reserve_tokens=3_000)
    if BUDGET_FILE.exists():
        state = json.loads(BUDGET_FILE.read_text())
        budget.calls, budget.tokens = state["calls"], state["tokens"]
    return budget


def save_budget(budget: ModelBudget) -> None:
    BUDGET_FILE.parent.mkdir(parents=True, exist_ok=True)
    state = {"calls": budget.calls, "tokens": budget.tokens,
             "max_calls": budget.max_calls, "max_tokens": budget.max_tokens}  # fmt: skip
    BUDGET_FILE.write_text(json.dumps(state) + "\n")


class FoundryAgents:
    """PAID factory for registered agents. Versions are read from Foundry (latest)."""

    def __init__(self, budget: ModelBudget, tracer: Tracer | None = None) -> None:
        from azure.ai.projects import AIProjectClient
        from azure.identity import DefaultAzureCredential

        from complianceguard.config import Settings

        endpoint = Settings().azure_ai_project_endpoint
        if not endpoint:
            raise SystemExit("AZURE_AI_PROJECT_ENDPOINT is not configured")
        self.budget, self.deps = budget, deployments()
        self.tracer: Tracer = tracer or NoopTracer()
        self.specs = {s.name: s for s in agent_specs()}
        self._stack = ExitStack()
        credential = self._stack.enter_context(DefaultAzureCredential())
        self._project = self._stack.enter_context(
            AIProjectClient(endpoint=endpoint, credential=credential)
        )
        self._client = self._stack.enter_context(self._project.get_openai_client())
        self.versions: dict[str, str] = {}

    def _version(self, spec: AgentSpec) -> str:
        if spec.name not in self.versions:
            latest = self._project.agents.get(spec.name).versions.latest
            expected = spec.definition_sha256(self.deps[spec.role])
            if (latest.metadata or {}).get("definition_sha256") != expected:
                raise SystemExit(f"{spec.name}: registered version is stale; run the registry")
            self.versions[spec.name] = latest.version
        return self.versions[spec.name]

    def model(self, name: str, **kwargs: Any) -> ChatModel:
        spec = self.specs[name]
        dep = self.deps[spec.role]
        return FoundryAgentModel(
            name, self._version(spec), dep, spec.definition_sha256(dep), **kwargs
        )

    def complete(self, name: str) -> Complete:
        spec = self.specs[name]
        ref = {"type": "agent_reference", "name": name, "version": self._version(spec)}

        def call(instructions: str, text: str) -> str:
            if instructions != spec.instructions:
                raise RuntimeError(f"{name}: instructions differ from the registered agent")
            self.budget.authorize()
            meta = {
                "foundry_agent": f"{name}@{ref['version']}",
                "prompt_version": spec.prompt_version,
            }
            with self.tracer.span(f"model.{name}", as_type="generation", input={"text": text},
                                  metadata=meta) as gen:  # fmt: skip
                started = time.perf_counter()
                r = self._client.responses.create(input=text, max_output_tokens=800,
                                                  extra_body={"agent_reference": ref})  # fmt: skip
                usage = r.usage
                turn = ModelTurn(
                    input_tokens=int(usage.input_tokens or 0),
                    output_tokens=int(usage.output_tokens or 0),
                    latency_ms=(time.perf_counter() - started) * 1000,
                )
                gen.update(model=self.deps[spec.role], output={"text": r.output_text or ""},
                           usage_details={"input": turn.input_tokens,
                                          "output": turn.output_tokens})  # fmt: skip
            self.budget.record(turn)
            return r.output_text or ""

        return call

    def close(self) -> None:
        self._stack.close()


class FakeAgents:
    """Offline stand-in: scripted reference policies and canned JSON for tool-less agents."""

    def __init__(self, tracer: Tracer | None = None) -> None:
        self.tracer: Tracer = tracer or NoopTracer()
        self.versions: dict[str, str] = {}

    def model(self, name: str) -> ChatModel:
        policy = {"cg-uc1-investigator": InvestigatorReferencePolicy,
                  "cg-uc1-writer": WriterReferencePolicy}.get(name, ReferencePolicy)  # fmt: skip
        return ScriptedModel(policy, name=f"fake:{name}")

    def complete(self, name: str) -> Complete:
        def call(instructions: str, text: str) -> str:
            with self.tracer.span(f"model.{name}", as_type="generation",
                                  input={"text": text}) as gen:  # fmt: skip
                out = canned(text)
                gen.update(model="scripted", output={"text": out},
                           usage_details={"input": 0, "output": 0})  # fmt: skip
            return out

        def canned(text: str) -> str:
            if name == "cg-uc3-change-classifier":
                r2 = text.split("\n")[1]
                r3 = text.split("\n")[4]
                return json.dumps({"change": "SIGNIFICANT_CHANGE", "confidence": 0.9,
                                   "rationale": "fake", "r2_quote": r2[:25],
                                   "r3_quote": r3[:25]})  # fmt: skip
            if name == "cg-uc3-withdrawn-target":
                return json.dumps({"target": "03.03.08", "confidence": 0.9, "rationale": "fake"})
            return json.dumps({"verdict": "PASS", "critique": "none"})

        return call

    def close(self) -> None:
        pass


def _row(name: str, case_id: str, result: Any, version: str | None) -> dict[str, Any]:
    draft = result.draft
    return {
        "agent": name, "version": version, "case_id": case_id,
        "rules_status": draft.finding.status.value if draft else None,
        "agent_assessment": draft.agent_assessment.value
        if draft and draft.agent_assessment else None,
        "review_state": draft.approval.state.value if draft else None,
        "tool_sequence": [f"{c.tool}:{c.status.value}" for c in result.tool_calls],
        "model_calls": result.model_calls,
        "tokens": result.input_tokens + result.output_tokens,
        "elapsed_s": round(result.elapsed_s, 1), "stop_reason": result.stop_reason.value,
        "narrative": draft.narrative if draft else None,
        "cited_chunk_ids": draft.cited_chunk_ids if draft else [],
        "trace_id": result.trace_id,
    }  # fmt: skip


def _attrs(agent: str, item: str, session_id: str | None, version: str | None) -> dict[str, Any]:
    """Langfuse trace attributes: one session per demo run, tags for filtering by agent."""
    return {
        "trace_name": f"{agent} | {item}", "session_id": session_id, "user_id": "demo-analyst",
        "tags": ["complianceguard", "phase9-demo", "foundry-agent", *agent.split(" -> ")],
        "metadata": {"foundry_agent_version": version or "scripted", "split": "development",
                     "data": "synthetic"},
    }  # fmt: skip


def _score_uc1(tracer: Tracer, row: dict[str, Any], expected: str) -> None:
    tid = row["trace_id"]
    tracer.score(
        "rules_status",
        row["rules_status"] or "NONE",
        trace_id=tid,
        data_type="CATEGORICAL",
        comment="set by the deterministic rules engine",
    )
    tracer.score(
        "status_matches_gold",
        float(row["rules_status"] == expected),
        trace_id=tid,
        comment=f"synthetic_provisional gold: {expected}",
    )
    tracer.score(
        "pending_human_review", float(row["review_state"] == "PENDING_REVIEW"), trace_id=tid
    )
    tracer.score("agent_agrees_with_rules", float(row["agent_assessment"] == row["rules_status"]),
                 trace_id=tid)  # fmt: skip


def run(
    agents: Any, budget: ModelBudget | None, tracer: Tracer | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    tracer = tracer or NoopTracer()
    backends = build_backends()
    scenarios = {s.case_id: s for s in load_scenarios(split=DatasetSplit.DEVELOPMENT)}
    steps: list[dict[str, Any]] = []

    def session(case_id: str):
        sc = scenarios[case_id]
        return make_session(sc.scope.tenant_id, case_id, sc.as_of,
                            faults=dict(sc.tool_state), backends=backends)  # fmt: skip

    def expected(case_id: str) -> str:
        return scenarios[case_id].expected_findings[0].status.value

    assessor = agents.model("cg-uc1-assessor")
    try:
        for case_id in ASSESSOR_CASES:
            version = agents.versions.get("cg-uc1-assessor")
            with tracer.trace_attributes(**_attrs("cg-uc1-assessor", case_id, session_id,
                                                  version)):  # fmt: skip
                result = run_case(case_for(scenarios[case_id]), session(case_id), assessor,
                                  model_budget=budget, tracer=tracer)  # fmt: skip
            row = _row("cg-uc1-assessor", case_id, result, agents.versions.get("cg-uc1-assessor"))
            _score_uc1(tracer, row, expected(case_id))
            steps.append(row)
    finally:
        assessor.close()

    inv, wri = agents.model("cg-uc1-investigator"), agents.model("cg-uc1-writer")
    pair = "cg-uc1-investigator -> cg-uc1-writer"
    try:
        with tracer.trace_attributes(**_attrs(pair, MULTI_AGENT_CASE, session_id, None)):
            result = run_multi_agent(case_for(scenarios[MULTI_AGENT_CASE]),
                                     session(MULTI_AGENT_CASE), inv, wri, model_budget=budget,
                                     tracer=tracer)  # fmt: skip
        row = _row(pair, MULTI_AGENT_CASE, result,
                   f"{agents.versions.get('cg-uc1-investigator')}/"
                   f"{agents.versions.get('cg-uc1-writer')}")  # fmt: skip
        _score_uc1(tracer, row, expected(MULTI_AGENT_CASE))
        steps.append(row)
    finally:
        inv.close()
        wri.close()

    ca = load_change_analysis()
    name = "cg-uc3-change-classifier"
    one = ca.model_copy(update={"rows": [r for r in ca.rows if r.r2_id == MAPPING_R2_ID]})
    gold = next(r for r in r2_rows(ca) if r.r2_id == MAPPING_R2_ID)
    with tracer.trace_attributes(**_attrs(name, f"Rev. 2 {MAPPING_R2_ID}", session_id,
                                          agents.versions.get(name))):  # fmt: skip
        with tracer.span(name, as_type="agent", input={"r2_id": MAPPING_R2_ID}) as span:
            tid = tracer.current_trace_id()
            (pred,) = classify_with_llm(one, agents.complete(name))
            span.update(output={"change": pred.change.value if pred.change else None,
                                "route_to_review": pred.route_to_review})  # fmt: skip
    tracer.score(
        "matches_nist",
        float(pred.change is gold.change),
        trace_id=tid,
        comment=f"NIST change analysis (staged): {gold.change.value}",
    )
    tracer.score("routed_to_review", float(pred.route_to_review), trace_id=tid)
    steps.append({"agent": name, "r2_id": MAPPING_R2_ID, "trace_id": tid,
                  "predicted": pred.change.value if pred.change else None,
                  "nist_gold": gold.change.value, "route_to_review": pred.route_to_review,
                  "cited_r2": pred.cited_r2, "cited_r3": pred.cited_r3})  # fmt: skip

    name = "cg-uc3-withdrawn-target"
    withdrawn = next(r for r in r2_rows(ca) if r.r2_id == TARGET_R2_ID)
    if withdrawn.change is not NistChange.WITHDRAWN:
        raise RuntimeError(f"{TARGET_R2_ID} is not withdrawn in the change analysis")
    candidates = [c for c in r3_catalog(ca) if c.family == withdrawn.family]
    with tracer.trace_attributes(**_attrs(name, f"Rev. 2 {TARGET_R2_ID}", session_id,
                                          agents.versions.get(name))):  # fmt: skip
        with tracer.span(name, as_type="agent", input={"r2_id": TARGET_R2_ID,
                         "candidates": [c.r3_id for c in candidates]}) as span:  # fmt: skip
            tid = tracer.current_trace_id()
            target, conf, why = target_with_llm(withdrawn, candidates, agents.complete(name))
            span.update(output={"target": target, "confidence": conf})
    tracer.score("matches_nist", float(target in withdrawn.incorporated_into), trace_id=tid)
    steps.append({"agent": name, "r2_id": TARGET_R2_ID, "predicted": target, "trace_id": tid,
                  "nist_gold": withdrawn.incorporated_into, "confidence": conf,
                  "rationale": why})  # fmt: skip

    first = steps[0]
    if first.get("narrative"):
        chunks = {c.chunk_id: c.text for c in _section_chunks()}
        passages = [Passage(chunk_id=c, text=chunks[c])
                    for c in first["cited_chunk_ids"] if c in chunks]  # fmt: skip
        ctx = _context(first["case_id"])[0].model_copy(update={"citable_passages": passages})
        item = JudgeItem(item_id=f"demo-{first['case_id']}", family_id="demo", split="live",
                         source="live_agent", context=ctx, narrative=first["narrative"],
                         labels=None, label_source="unlabeled")  # fmt: skip
        specs = {s.name: s for s in agent_specs()}
        for dim in DIMENSIONS:
            name = f"cg-judge-{dim.replace('_', '-')}"
            attrs = _attrs(
                name, f"{first['case_id']} narrative", session_id, agents.versions.get(name)
            )
            with tracer.trace_attributes(**attrs):
                with tracer.span(name, as_type="evaluator",
                                 input={"judged_trace": first["trace_id"]}) as span:  # fmt: skip
                    tid = tracer.current_trace_id()
                    verdict, critique = parse_verdict(
                        agents.complete(name)(specs[name].instructions, build_input(item))
                    )
                    span.update(output={"verdict": verdict, "critique": critique})
            # The verdict is attached to the assessor's trace, where the narrative lives.
            if verdict is not None:
                tracer.score(f"judge_{dim}", float(verdict), trace_id=first["trace_id"],
                             comment=f"{name}: {critique}"[:500])  # fmt: skip
            steps.append({"agent": name, "case_id": first["case_id"], "verdict": verdict,
                          "critique": critique, "trace_id": tid})  # fmt: skip
    tracer.flush()
    return {
        "split": "development", "agents_used": sorted({s["agent"] for s in steps}),
        "langfuse_session_id": session_id, "steps": steps,
        "budget": None if budget is None else {"calls": budget.calls, "tokens": budget.tokens,
                                               "max_calls": budget.max_calls,
                                               "max_tokens": budget.max_tokens},
    }  # fmt: skip


def render_markdown(r: dict[str, Any]) -> str:
    lines = ["# Foundry agents live demo (synthetic development data)", "",
             "Every model turn ran through the registered Foundry agent; tools executed locally "
             "via `execute_tool` with trusted scope, and the rules engine set every status.", "",
             "| Agent | Case / item | Result | Review state | Tools | Calls | Tokens |",
             "|---|---|---|---|---|---|---|"]  # fmt: skip
    for s in r["steps"]:
        if "rules_status" in s:
            tools = ", ".join(t.split(":")[0] for t in s["tool_sequence"])
            lines.append(f"| {s['agent']} | {s['case_id']} | rules {s['rules_status']} "
                         f"(agent: {s['agent_assessment']}) | {s['review_state']} | {tools} | "
                         f"{s['model_calls']} | {s['tokens']} |")  # fmt: skip
        elif "verdict" in s:
            v = {True: "PASS", False: "FAIL", None: "invalid"}[s["verdict"]]
            lines.append(f"| {s['agent']} | {s['case_id']} narrative | {v}: "
                         f"{s['critique'][:80]} | — | — | 1 | — |")  # fmt: skip
        else:
            lines.append(f"| {s['agent']} | Rev. 2 {s['r2_id']} | predicted {s['predicted']} "
                         f"(NIST: {s['nist_gold']}) | — | — | 1 | — |")  # fmt: skip
    if r.get("langfuse_session_id"):
        lines += ["", f"Langfuse session: `{r['langfuse_session_id']}` (one trace per row; scores "
                  "attached: rules_status, status_matches_gold, pending_human_review, "
                  "agent_agrees_with_rules, matches_nist, judge_*)."]  # fmt: skip
    if r["budget"]:
        b = r["budget"]
        lines += ["", f"Usage: {b['calls']}/{b['max_calls']} calls, "
                  f"{b['tokens']:,}/{b['max_tokens']:,} tokens."]  # fmt: skip
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fake", action="store_true", help="offline scripted run")
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--trace", action="store_true", help="send --fake traces to Langfuse")
    parser.add_argument("--no-trace", action="store_true", help="paid run without Langfuse")
    parser.add_argument("--extend-calls", type=int, default=0, help="raise the persisted cap")
    parser.add_argument("--extend-tokens", type=int, default=0, help="raise the persisted cap")
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args(argv)
    if not args.fake and not args.confirm_paid:  # before touching Langfuse or .env
        raise SystemExit("the demo makes PAID model calls; add --confirm-paid (or use --fake)")
    session_id = f"cg-foundry-demo-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    use_langfuse = args.trace if args.fake else not args.no_trace
    tracer: Tracer = (
        LangfuseTracer.from_env(base_metadata={"phase": "phase-9", "synthetic": True})
        if use_langfuse else NoopTracer()
    )  # fmt: skip
    if args.fake:
        result = run(FakeAgents(tracer), None, tracer, session_id if use_langfuse else None)
        print(render_markdown(result))
        return
    budget = load_budget()
    budget.max_calls += max(args.extend_calls, 0)
    budget.max_tokens += max(args.extend_tokens, 0)
    agents = FoundryAgents(budget, tracer)
    try:
        result = run(agents, budget, tracer, session_id if use_langfuse else None)
    finally:
        agents.close()
        save_budget(budget)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.with_suffix(".json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    args.out.with_suffix(".md").write_text(render_markdown(result))
    print(render_markdown(result))


if __name__ == "__main__":
    main()
