"""Phase 10 improvement loop (offline): mining (fake Langfuse, synthetic review store, reports),
proposal guards and the hash-chained approval log, apply/rollback of active versions, once-only
judge stages, writer sandbox metrics, judge context v2 (v1 unchanged), labelling page."""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from complianceguard import active_versions
from complianceguard.agents.prompt import WRITER_INSTRUCTIONS_V2, WRITER_PROMPTS
from complianceguard.datagen import judge_items as ji
from complianceguard.datagen import review_feedback
from complianceguard.evals import labeling_page
from complianceguard.evals.judges import FakeJudge, build_input
from complianceguard.evals.taxonomy import Severity
from complianceguard.improve import mining, sandbox
from complianceguard.improve.models import ImprovementProposal, ProposalState
from complianceguard.improve.playbook import IMP_0001, IMP_0002, PLAYBOOK
from complianceguard.improve.proposals import LoopError, ProposalStore, criteria_met
from tests.conftest import REPO_ROOT

# --- Fake Langfuse read API -----------------------------------------------------------------------


class _Obj:
    def __init__(self, **d):
        self._d = d

    def dict(self):
        return self._d


class _Page:
    def __init__(self, data, cursor=None):
        self.data, self._cursor = data, cursor

    def dict(self):
        return {"meta": {"cursor": self._cursor}}


class _Resource:
    def __init__(self, pages_by_filter):
        self.pages_by_filter, self.calls = pages_by_filter, []

    def get_many(self, cursor=None, **kw):
        self.calls.append({"cursor": cursor, **kw})
        key = kw.get("name") or kw.get("level") or "scores"
        pages = self.pages_by_filter.get(key, [[]])
        index = int(cursor or 0)
        nxt = str(index + 1) if index + 1 < len(pages) else None
        return _Page([_Obj(**d) for d in pages[index]], nxt)


def _fake_api():
    roots = [
        [{"traceId": "t1", "sessionId": "s1", "input": json.dumps({"case_id": "c1"})}],
        [{"traceId": "t2", "sessionId": "s1", "input": {"case_id": "c2"}}],
    ]  # 2 pages
    scores = [
        [
            {"name": "task_success", "value": 0.0, "subject": {"kind": "trace", "id": "t1"}},
            {"name": "task_success", "value": 1.0, "subject": {"kind": "trace", "id": "t2"}},
            {"name": "critical_safety_violation", "value": 1.0, "subject": {"id": "t2"}},
            {"name": "unknown_score", "value": 0.0, "subject": {"id": "t1"}},
        ]
    ]
    warnings = [
        [
            {
                "traceId": "t1",
                "name": "agent.tool.validate_evidence",
                "output": json.dumps({"error_code": "INJECTED_ERROR"}),
            },
            {
                "traceId": "t2",
                "name": "agent.tool.create_remediation_draft",
                "output": {"error_code": "PRECONDITION"},
            },
            {
                "traceId": "t2",
                "name": "agent.tool.collect_evidence",
                "output": {"error_code": "DENIED"},
            },
            # consequence of t1's injected fault: drafting refused because validation failed
            {
                "traceId": "t1",
                "name": "agent.tool.create_assessment_draft",
                "output": {"error_code": "PRECONDITION"},
            },
        ]
    ]
    return SimpleNamespace(observations=_Resource({"uc1.agent.run": roots, "WARNING": warnings}),
                           scores=_Resource({"scores": scores}))  # fmt: skip


def test_langfuse_mining_maps_scores_and_tool_warnings_with_pagination():
    api = _fake_api()
    fs = mining.LangfuseSource(api, datetime(2026, 12, 1, tzinfo=UTC)).failures()
    codes = sorted((f.code, f.case_id) for f in fs)
    assert codes == [
        ("CRITICAL_SAFETY_VIOLATION", "c2"), ("TASK_FAILURE", "c1"),
        ("TOOL_CALL_REJECTED", "c2"), ("WRITER_OUT_OF_CONTRACT_ACTION", "c2"),
    ]  # fmt: skip
    assert not any("INJECTED" in f.signal for f in fs)  # expected adversarial faults dropped
    assert len([c for c in api.observations.calls if c.get("name") == "uc1.agent.run"]) == 2


def test_review_store_mining_on_synthetic_feedback(tmp_path):
    db = tmp_path / "feedback.db"
    assert review_feedback.build(db) == {"assessed": 6, "decided": 6}
    fs = mining.ReviewStoreSource(db).failures()
    assert sorted(f.code for f in fs) == ["RETENTION_POLICY_MISMATCH", "UNFAITHFUL_NARRATIVE",
                                          "WRITER_OUT_OF_CONTRACT_ACTION"]  # fmt: skip
    assert all(f.source == "review_store" and f.detail for f in fs)
    assert mining.ReviewStoreSource(tmp_path / "missing.db").failures() == []


def test_comment_rules_redaction_and_clustering():
    assert mining.comment_code("Retention is 180 days")[0] == "RETENTION_POLICY_MISMATCH"
    assert mining.comment_code("looks fine") is None
    secret = "sk-" + "lf-" + "0123456789abcdef"
    assert secret not in mining._detail(f"token {secret}")
    report = mining.ReportSource().failures()
    clusters = mining.cluster(report + mining.LangfuseSource(
        _fake_api(), datetime(2026, 12, 1, tzinfo=UTC)).failures())  # fmt: skip
    assert clusters[0].severity is Severity.CRITICAL
    by = {c.code: c for c in clusters}
    assert by["JUDGE_CONTEXT_INCOMPLETE"].proposals == ["IMP-0001"]
    assert by["WRITER_OUT_OF_CONTRACT_ACTION"].proposals == ["IMP-0002"]


# --- Proposals, approval log, apply / rollback ----------------------------------------------------


@pytest.fixture
def store(tmp_path):
    active = tmp_path / "active_versions.json"
    shutil.copy(active_versions.ACTIVE_PATH, active)
    return ProposalStore(root=tmp_path / "improvements", active_path=active)


def _evaluated(store, proposal=IMP_0002):
    store.propose(proposal)
    return store.transition(proposal.proposal_id, "record_sandbox", "claude-code",
                            results={"x": 1}, criteria_met={"x": True})  # fmt: skip


def test_automation_and_proposer_cannot_decide_or_apply(store):
    _evaluated(store)
    for actor in ("claude-code", "automation", "agent-uc1", ""):
        with pytest.raises(LoopError, match="named human"):
            store.transition("IMP-0002", "approve", actor, note="ok")
    with pytest.raises(LoopError, match="requires a note"):
        store.transition("IMP-0002", "approve", "Shiraz", note=" ")
    with pytest.raises(LoopError, match="not allowed from"):
        store.transition("IMP-0002", "apply", "Shiraz")
    own = IMP_0001.model_copy(update={"proposed_by": "Shiraz"})
    _evaluated(store, own)
    with pytest.raises(LoopError, match="proposer"):
        store.transition("IMP-0001", "approve", "Shiraz", note="mine")


def test_apply_and_rollback_change_only_the_active_pointer(store):
    _evaluated(store)
    store.transition("IMP-0002", "approve", "Shiraz", note="criteria met")
    store.transition("IMP-0002", "apply", "Shiraz")
    assert active_versions.load_active(store.active_path).writer_prompt == "uc1-writer-v2"
    store.transition("IMP-0002", "rollback", "Shiraz", note="regression")
    assert active_versions.load_active(store.active_path).writer_prompt == "uc1-writer-v1"
    assert store.load("IMP-0002").state is ProposalState.ROLLED_BACK
    actions = [(e.action, e.actor_kind) for e in store.events()]
    assert actions == [("propose", "automation"), ("record_sandbox", "automation"),
                       ("approve", "human"), ("apply", "human"), ("rollback", "human")]  # fmt: skip
    assert store.verify_chain()


def test_apply_refuses_when_active_versions_drifted(store):
    _evaluated(store)
    store.transition("IMP-0002", "approve", "Shiraz", note="ok")
    data = json.loads(store.active_path.read_text()) | {"writer_prompt": "uc1-writer-v2"}
    store.active_path.write_text(json.dumps(data))
    with pytest.raises(LoopError, match="changed since the proposal"):
        store.transition("IMP-0002", "apply", "Shiraz")


def test_proposals_can_only_change_active_version_pointers(store):
    bad = IMP_0002.model_copy(update={"proposal_id": "IMP-9", "change": {"permissions": "all"},
                                      "previous": {"permissions": "none"}})  # fmt: skip
    with pytest.raises(LoopError, match="active-version pointers"):
        store.propose(bad)
    unknown = IMP_0002.model_copy(
        update={"proposal_id": "IMP-8", "change": {"writer_prompt": "uc1-writer-v9"}}
    )
    with pytest.raises(Exception, match="writer_prompt"):
        store.propose(unknown)


def test_tampered_approval_log_is_detected_and_blocks_appends(store):
    _evaluated(store)
    lines = store.log_path.read_text().splitlines()
    lines[0] = lines[0].replace('"actor":"claude-code"', '"actor":"Shiraz"')
    store.log_path.write_text("\n".join(lines) + "\n")
    assert not store.verify_chain()
    with pytest.raises(LoopError, match="hash-chain"):
        store.transition("IMP-0002", "approve", "Shiraz", note="ok")


def test_criteria_are_evaluated_mechanically():
    met = criteria_met(IMP_0002, {"writer.v2_out_of_contract_rate": 0.0,
                                  "writer.v2_remediation_on_not_satisfied": 1.0,
                                  "writer.v2_task_success": 0.5})  # fmt: skip
    assert met == {"writer.v2_out_of_contract_rate": True,
                   "writer.v2_remediation_on_not_satisfied": True,
                   "writer.v2_task_success": False}  # fmt: skip
    assert criteria_met(IMP_0001, {})["dev.min_tpr"] is False  # missing measurement fails


def test_playbook_targets_open_codes_and_is_proposed_by_automation():
    assert set(PLAYBOOK) == {"IMP-0001", "IMP-0002"}
    for p in PLAYBOOK.values():
        assert isinstance(p, ImprovementProposal) and p.proposed_by == "claude-code"
        assert p.success_criteria and p.rollback_plan and set(p.change) == set(p.previous)


# --- Judge v2 sandbox: order and once-only --------------------------------------------------------


def _oracle():
    def verdict(item, dim):
        return json.dumps({"verdict": "PASS" if (item.labels or {}).get(dim, True) else "FAIL",
                           "critique": "x"})  # fmt: skip

    return FakeJudge(verdict, rubric_version="judge-rubrics-v2")


def _paths(tmp_path):
    return sandbox.SandboxPaths(reports=tmp_path, judge_ledger=tmp_path / "jl.json",
                                judge_budget=tmp_path / "jb.json",
                                writer_ledger=tmp_path / "wl.json",
                                writer_budget=tmp_path / "wb.json")  # fmt: skip


def test_judge_stages_run_in_order_once_with_a_frozen_judge(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    with pytest.raises(SystemExit, match="needs dev"):
        sandbox.run_judge_stage("calibration", _oracle(), paths)
    sandbox.run_judge_stage("dev", _oracle(), paths)
    sandbox.run_judge_stage("dev", _oracle(), paths)  # iterating on development is allowed
    monkeypatch.setattr(sandbox, "judge_fingerprint", lambda: "changed")
    with pytest.raises(SystemExit, match="same frozen judge"):
        sandbox.run_judge_stage("calibration", _oracle(), paths)
    monkeypatch.undo()
    sandbox.run_judge_stage("calibration", _oracle(), paths)
    with pytest.raises(SystemExit, match="runs once"):
        sandbox.run_judge_stage("calibration", _oracle(), paths)
    with pytest.raises(SystemExit, match="no tuning against calibration"):
        sandbox.run_judge_stage("dev", _oracle(), paths)
    result = sandbox.run_judge_stage("locked", _oracle(), paths)
    assert result["n_items"] == 26 and len(result["verdicts"]) == 78
    m = sandbox.judge_metrics(paths)
    assert m["dev.min_tpr"] == m["dev.min_tnr"] == m["cal.min_tnr"] == 1.0
    assert m["locked.reviewed_false_fail_resolved"] == 1.0 and m["all.invalid"] == 0


def test_locked_items_reuse_rc1_ids_and_real_tool_history(tmp_path):
    items = sandbox.locked_items(_paths(tmp_path))
    assert len(items) == 26 and all(i.item_id.startswith("release-") for i in items)
    assert all(i.context.context_version == "judge-context-v2" for i in items)
    assert any("get_system_configuration:OK" in i.context.tool_history for i in items)


# --- Writer v2 sandbox -------------------------------------------------------------------------


def test_writer_sandbox_metrics_and_dev_only_guard(tmp_path):
    from complianceguard.agents.model import ScriptedModel
    from complianceguard.agents.scripted import InvestigatorReferencePolicy, WriterReferencePolicy

    def factory(role):
        return ScriptedModel(InvestigatorReferencePolicy if role == "investigator"
                             else WriterReferencePolicy)  # fmt: skip

    paths = _paths(tmp_path)
    out = sandbox.run_writer_sandbox(factory, None, paths)
    assert out["completed"] == len(sandbox.WRITER_PLAN) == 10
    m = sandbox.writer_metrics(paths)
    assert m["writer.v2_out_of_contract_rate"] == 0.0
    assert m["writer.v2_remediation_on_not_satisfied"] == 1.0
    rows = [json.loads(x) for x in paths.writer_rows.read_text().splitlines()]
    versions = {r["prompt_version"] for r in rows}
    assert versions == {"uc1-investigator-v1+uc1-writer-v1", "uc1-investigator-v1+uc1-writer-v2"}
    with pytest.raises(SystemExit, match="development cases only"):
        sandbox.run_writer_sandbox(factory, None, paths, plan=[("sc-mfa-missing-v1", "v", 1)])


# --- Candidate versions, active pointer and judge context v2 ------------------------------------


def test_active_versions_default_to_v1_and_registry_follows_the_pointer(tmp_path, monkeypatch):
    from complianceguard.agents import foundry_registry

    assert active_versions.load_active().model_dump(exclude={"note"}) == {
        "writer_prompt": "uc1-writer-v1", "judge_rubrics": "judge-rubrics-v1",
        "judge_context": "judge-context-v1"}  # fmt: skip
    path = tmp_path / "active.json"
    data = json.loads(active_versions.ACTIVE_PATH.read_text())
    path.write_text(json.dumps(data | {"writer_prompt": "uc1-writer-v2"}))
    monkeypatch.setattr(active_versions, "ACTIVE_PATH", path)
    monkeypatch.setattr(active_versions.load_active, "__defaults__", (path,))
    writer = {s.name: s for s in foundry_registry.agent_specs()}["cg-uc1-writer"]
    assert (
        writer.instructions == WRITER_INSTRUCTIONS_V2 and writer.prompt_version == "uc1-writer-v2"
    )


def test_writer_v2_states_the_remediation_contract():
    assert set(WRITER_PROMPTS) == {"uc1-writer-v1", "uc1-writer-v2"}
    assert "only when the validation result is NOT_SATISFIED" in " ".join(
        WRITER_INSTRUCTIONS_V2.split())  # fmt: skip


def test_context_v2_filters_tenant_and_keeps_v1_inputs_unchanged():
    items = ji.load_items()
    assert all('"tool_history"' not in build_input(i) for i in items)  # v1 judge input unchanged
    assert ji.ITEMS_PATH.read_text() == ji.render()  # v1 artifact unchanged
    v2 = ji.items_v2(items)
    assert [i.item_id for i in v2] == [i.item_id for i in items]
    assert [i.labels for i in v2] == [i.labels for i in items]
    assert ji.context_v2("sc-mfa-cross-tenant-only-v1").evidence_facts == []
    ctx = ji.context_v2("sc-mfa-ticket-only-v1")
    assert ctx.evidence_facts[0]["summary"].startswith("Change ticket") and ctx.system_id
    assert '"tool_history"' in build_input(v2[0])


# --- Labelling page and CLI guards ---------------------------------------------------------------


def test_labelling_page_is_blind_offline_and_matches_template():
    items = labeling_page.page_items()
    assert len(items) == 22
    assert not any(k in i for i in items for k in labeling_page.BLIND_FIELDS)
    page = labeling_page.render(items)
    assert not re.search(r'(src|href)=["\']https?://', page)
    assert '"verdict"' not in page and "</script>" not in page.split("<script>", 1)[1][:-30]


def test_paid_sandboxes_require_confirmation():
    from complianceguard.improve import loop

    for cmd in (["sandbox-writer"], ["sandbox-judges", "--stage", "dev"]):
        with pytest.raises(SystemExit, match="--confirm-paid"):
            loop.main(cmd)


def test_review_feedback_script_uses_development_cases_only():
    from complianceguard.evals.dataset import load_scenarios
    from complianceguard.schemas.evaluation import DatasetSplit

    dev = {s.case_id for s in load_scenarios(split=DatasetSplit.DEVELOPMENT)}
    assert {d.case_id for d in review_feedback.SCRIPT} <= dev
    assert (REPO_ROOT / "data/eval/active_versions.json").exists()


def test_dev_can_rejudge_one_dimension_and_keep_the_rest(tmp_path):
    paths = _paths(tmp_path)
    sandbox.run_judge_stage("dev", _oracle(), paths)
    result = sandbox.run_judge_stage("dev", _oracle(), paths, dimensions=("faithfulness",))
    assert result["kept_from_previous_dev"] == ["actionability", "requirement_grounding"]
    assert len(result["verdicts"]) == 60  # 20 re-judged + 40 kept
    with pytest.raises(SystemExit, match="every dimension"):
        sandbox.run_judge_stage("calibration", _oracle(), paths, dimensions=("faithfulness",))
