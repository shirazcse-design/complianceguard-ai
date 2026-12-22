"""Foundry agent registry (offline): definitions mirror the repo constants, no forbidden tools,
idempotent apply against a fake project client, and an explicit create confirmation."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from complianceguard.agents import foundry_registry as reg
from complianceguard.agents.prompt import INSTRUCTIONS, tool_specs
from complianceguard.evals.judges import RUBRICS

DEPS = {"large": "large-deployment", "small": "small-deployment"}


def test_eight_agents_with_valid_names_and_no_forbidden_tools():
    specs = reg.agent_specs()
    assert len(specs) == 15 and len({s.name for s in specs}) == 15  # + UC2, UC4-UC7 agents
    assert all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", s.name) for s in specs)
    reg.check_safety(specs)
    exposed = {t for s in specs for t in s.tools}
    assert not exposed & reg.FORBIDDEN_TOOLS
    known = {t["name"] for specs_ in reg.all_tool_specs().values() for t in specs_}
    assert exposed <= known
    for s in specs:  # each agent draws only from its own use case's tool set
        assert set(s.tools) <= {t["name"] for t in reg.all_tool_specs()[s.tool_set]}


def test_definitions_mirror_harness_and_judges():
    by = {s.name: s for s in reg.agent_specs()}
    assert (
        by["cg-uc1-assessor"].instructions == INSTRUCTIONS and by["cg-uc1-assessor"].role == "large"
    )
    assert by["cg-uc1-assessor"].tool_definitions() == tool_specs()
    assert set(by["cg-uc1-writer"].tools) == {"create_assessment_draft", "create_remediation_draft"}
    assert "create_assessment_draft" not in by["cg-uc1-investigator"].tools
    assert by["cg-judge-faithfulness"].instructions == RUBRICS["faithfulness"]
    assert by["cg-uc3-change-classifier"].tools == ()


def test_safety_check_rejects_forbidden_tool():
    bad = reg.AgentSpec("x", "large", "d", "i", "v", ("approve_finding",))
    with pytest.raises(ValueError, match="forbidden"):
        reg.check_safety([bad])


def test_metadata_has_no_endpoints_and_hash_tracks_definition():
    s = reg.agent_specs()[0]
    meta = s.metadata(DEPS["large"])
    assert all(len(v) <= 512 and "://" not in v for v in meta.values())
    assert s.definition_sha256("a") != s.definition_sha256("b")


class _FakeAgents:
    def __init__(self, existing):
        self.existing, self.created = existing, []

    def get(self, name):
        from azure.core.exceptions import ResourceNotFoundError

        if name not in self.existing:
            raise ResourceNotFoundError("not found")
        return SimpleNamespace(versions=SimpleNamespace(latest=self.existing[name]))

    def create_version(self, name, *, definition, metadata, description):
        self.created.append((name, definition, metadata))
        return SimpleNamespace(version="2" if name in self.existing else "1")


def test_apply_is_idempotent_and_creates_only_changed_agents():
    specs = reg.agent_specs()
    unchanged = specs[0]
    existing = {
        unchanged.name: SimpleNamespace(version="1", metadata=unchanged.metadata(DEPS["large"])),
        specs[1].name: SimpleNamespace(version="1", metadata={"definition_sha256": "old"}),
    }
    fake = SimpleNamespace(agents=_FakeAgents(existing))
    results = {r["name"]: r for r in reg.apply(specs, DEPS, fake)}
    assert results[unchanged.name]["action"] == "unchanged"
    assert results[specs[1].name] == {"name": specs[1].name, "action": "created", "version": "2"}
    assert len(fake.agents.created) == len(specs) - 1  # all but the unchanged one
    name, definition, metadata = next(c for c in fake.agents.created if c[0] == "cg-uc1-writer")
    assert definition.model == "small-deployment"
    assert [t.name for t in definition.tools] == [
        "create_assessment_draft",
        "create_remediation_draft",
    ]
    assert metadata["definition_sha256"] == specs[2].definition_sha256("small-deployment")


def test_apply_requires_confirmation():
    with pytest.raises(SystemExit, match="--confirm-create"):
        reg.main(["--apply"])


# --- FoundryAgentModel and the live demo (offline) -------------------------------------------


def test_agent_model_sends_agent_reference_not_inline_definition():
    from complianceguard.agents.model import FoundryAgentModel

    spec = reg.agent_specs()[0]
    m = FoundryAgentModel(
        spec.name, "1", "large-deployment", spec.definition_sha256("large-deployment")
    )
    kwargs = m._request_kwargs("task")
    assert kwargs["extra_body"]["agent_reference"] == {
        "type": "agent_reference",
        "name": "cg-uc1-assessor",
        "version": "1",
    }
    assert not {"model", "instructions", "tools"} & set(kwargs)


def test_agent_model_refuses_when_harness_differs_from_registered_definition():
    from complianceguard.agents.model import FoundryAgentModel

    spec = reg.agent_specs()[0]
    m = FoundryAgentModel(spec.name, "1", "large-deployment", "0" * 64)
    with pytest.raises(RuntimeError, match="differs from registered agent"):
        m.start(spec.instructions, "task", spec.tool_definitions())


def test_fake_demo_runs_every_agent_on_development_cases_only():
    from complianceguard.agents import foundry_demo
    from complianceguard.evals.dataset import load_scenarios
    from complianceguard.schemas.evaluation import DatasetSplit

    dev = {s.case_id for s in load_scenarios(split=DatasetSplit.DEVELOPMENT)}
    assert set(foundry_demo.ASSESSOR_CASES) | {foundry_demo.MULTI_AGENT_CASE} <= dev
    result = foundry_demo.run(foundry_demo.FakeAgents(), None)
    agents_seen = {a for s in result["steps"] for a in s["agent"].split(" -> ")}
    # The Phase 9 demo covers UC1, UC3 and the judges; UC2 agents run in the UC2 demo.
    assert agents_seen == {
        s.name
        for s in reg.agent_specs()
        if not s.name.startswith(("cg-uc2-", "cg-uc4-", "cg-uc5-", "cg-uc6-", "cg-uc7-"))
    }
    uc1 = [s for s in result["steps"] if "rules_status" in s]
    assert all(s["review_state"] == "PENDING_REVIEW" for s in uc1)
    assert not any(t.split(":")[0] in reg.FORBIDDEN_TOOLS for s in uc1 for t in s["tool_sequence"])


def test_demo_requires_paid_confirmation():
    from complianceguard.agents import foundry_demo

    with pytest.raises(SystemExit, match="--confirm-paid"):
        foundry_demo.main([])


def test_demo_traces_every_agent_to_langfuse_with_scores():
    """Phase 9 agent observability: typed observations per agent, scores on the right traces."""
    from complianceguard.agents import foundry_demo
    from complianceguard.observability.tracing import LangfuseTracer
    from tests.unit.test_tracing_and_eval import FakeLangfuse

    client = FakeLangfuse()
    tracer = LangfuseTracer(client)
    result = foundry_demo.run(foundry_demo.FakeAgents(tracer), None, tracer, "sess-test")
    types = {(o.name, o.as_type) for o in client.observations}
    assert ("uc1.agent.run", "agent") in types and ("agent.investigator", "agent") in types
    assert ("agent.writer", "agent") in types
    assert ("cg-uc3-change-classifier", "agent") in types
    assert ("model.cg-uc3-withdrawn-target", "generation") in types
    assert ("cg-judge-faithfulness", "evaluator") in types
    assert any(t == "tool" for _, t in types) and any(t == "guardrail" for _, t in types)
    names = {s["name"] for s in client.scores}
    assert {
        "rules_status",
        "status_matches_gold",
        "pending_human_review",
        "matches_nist",
        "judge_faithfulness",
        "judge_actionability",
    } <= names
    assert all(s["trace_id"] == "trace-fake" for s in client.scores)
    assert result["langfuse_session_id"] == "sess-test" and client.flushed
    pending = [s for s in client.scores if s["name"] == "pending_human_review"]
    assert len(pending) == 4 and all(s["value"] == 1.0 for s in pending)


def test_trace_attributes_and_scores_are_redacted():
    from complianceguard.observability.tracing import LangfuseTracer
    from tests.unit.test_tracing_and_eval import FakeLangfuse

    client = FakeLangfuse()
    tracer = LangfuseTracer(client)
    secret = "sk-" + "lf-" + "0123456789abcdef"
    tracer.score("x", 1.0, trace_id="t", comment=f"leak {secret}")
    tracer.score("y", 1.0, trace_id=None)  # no trace: nothing sent
    assert len(client.scores) == 1 and secret not in client.scores[0]["comment"]
    with tracer.trace_attributes(trace_name="n", tags=[secret], metadata={"k": secret}):
        pass
