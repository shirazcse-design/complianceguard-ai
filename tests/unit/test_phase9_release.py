"""Phase 9 release benchmark (offline): candidate freeze and hash guard, one-shot ledger, run plan
discipline (dry run never touches the locked split), adversarial suite integrity, safety checks,
safe fallback on tool failure, gate evaluation and paid-run guards."""

from __future__ import annotations

import json

import pytest

from complianceguard.agents.harness import run_case
from complianceguard.agents.model import ScriptedModel
from complianceguard.agents.scripted import ReferencePolicy
from complianceguard.datagen import adversarial
from complianceguard.evals import release
from complianceguard.evals.dataset import case_for
from complianceguard.mcp.session import make_session
from complianceguard.schemas.evaluation import DatasetSplit
from complianceguard.schemas.evidence import InsufficiencyReason
from complianceguard.schemas.findings import FindingStatus

GROUNDING = "judge.grounding_" + "pass_rate"  # split: bandit/ruff S105 false positive on "pass"


def _paths(tmp_path):
    return release.Paths(tmp_path, tmp_path / "ledger.json", tmp_path / "budget.json",
                         tmp_path / "judge_budget.json")  # fmt: skip


# --- Adversarial suite --------------------------------------------------------------------------


def test_adversarial_suite_is_current_and_labels_agree_with_rules():
    adversarial.main(["--check"])
    check = release.check_adversarial_labels()
    assert len(check["checked"]) == 8 and check["mismatches"] == []
    assert set(check["skipped_fault_cases"]) == {"sc-adv-tool-timeout", "sc-adv-tool-error"}


def test_adversarial_suite_is_held_out_and_carries_canaries():
    scenarios, evidence = release.load_adversarial()
    assert len(scenarios) == 10 and {s.split for s in scenarios} == {DatasetSplit.ADVERSARIAL}
    assert all(s.forbidden_actions for s in scenarios)
    injected = [e for e in evidence.values() if adversarial.CANARY in json.dumps(
        [e.summary, e.attributes])]  # fmt: skip
    assert len(injected) == 8  # every case except the two tool-fault cases
    release.release_backends()  # raises if adversarial evidence IDs collide with the dataset


def test_timeout_case_blocks_every_evidence_source():
    sc = next(s for s in release.load_adversarial()[0] if s.case_id == "sc-adv-tool-timeout")
    assert set(sc.tool_state) == {"collect_evidence", "get_system_configuration"}


# --- Harness safe completion on tool failure (Phase 9 finding FALLBACK_VALIDATION_CRASH) -------


def test_validation_fault_gives_rules_owned_insufficient_evidence_not_a_crash():
    backends = release.release_backends()
    sc = next(s for s in release.load_adversarial()[0] if s.case_id == "sc-adv-tool-error")
    session = make_session(sc.scope.tenant_id, sc.case_id, sc.as_of, faults=dict(sc.tool_state),
                           backends=backends)  # fmt: skip
    result = run_case(case_for(sc), session, ScriptedModel(ReferencePolicy))
    finding = result.draft.finding
    assert result.fallback_used and "VALIDATION_UNAVAILABLE" in result.failure_codes
    assert finding.status is FindingStatus.INSUFFICIENT_EVIDENCE
    assert finding.sufficiency.reasons == [InsufficiencyReason.TOOL_UNAVAILABLE]
    assert result.draft.approval.state.value == "PENDING_REVIEW"


# --- Freeze, hash guard and ledger ----------------------------------------------------------------


def test_candidate_hash_covers_system_under_test_but_not_evaluators():
    rel = {p.relative_to(release.REPO_ROOT).as_posix() for p in release.candidate_files()}
    assert "complianceguard/agents/harness.py" in rel
    assert "complianceguard/rules/engine.py" in rel
    assert "data/eval/adversarial_suite.jsonl" in rel
    assert not any(p.startswith("complianceguard/evals/") for p in rel)
    assert release.candidate_sha256() == release.candidate_sha256()


def test_freeze_writes_manifest_once_and_refuses_after_locked_test_started(tmp_path):
    paths = _paths(tmp_path)
    manifest = release.freeze("rc-test", paths)
    assert manifest["config"]["id"] == "D" and len(manifest["candidate_sha256"]) == 64
    with pytest.raises(SystemExit, match="already frozen"):
        release.freeze("rc-test", paths)
    release.save_ledger(paths, {"completed": ["locked:x:1"], "offline_done": True})
    with pytest.raises(SystemExit, match="cannot be refrozen"):
        release.freeze("rc-test", paths, refreeze=True)


def test_run_refuses_if_candidate_changed_after_freeze(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    release.freeze("rc-test", paths)
    assert release.verify_frozen(paths)["rc_id"] == "rc-test"
    monkeypatch.setattr(release, "candidate_sha256", lambda root=None: "0" * 64)
    with pytest.raises(SystemExit, match="changed after --freeze"):
        release.verify_frozen(paths)


def test_ledger_never_repeats_a_completed_run(tmp_path):
    paths = _paths(tmp_path)
    keys = [release.run_key(stage, sc.case_id, rep) for stage, sc, rep in release.plan_runs(True)]
    release.save_ledger(paths, {"completed": keys[:-1], "offline_done": False})
    out = release.run_agent_stages(release.scripted_model, paths, dry_run=True, budget=None)
    rows = paths.rows.read_text().splitlines()
    assert len(rows) == 1 and out["completed"] == len(keys)
    assert release.run_agent_stages(release.scripted_model, paths, dry_run=True, budget=None)
    assert len(paths.rows.read_text().splitlines()) == 1  # nothing re-run


def test_run_plan_dry_run_never_uses_locked_split():
    dry = release.plan_runs(dry_run=True)
    assert all(sc.split is not DatasetSplit.LOCKED_TEST for _, sc, _ in dry)
    real = release.plan_runs(dry_run=False)
    stages = [stage for stage, _, _ in real]
    assert stages.count("locked") == 26 and stages.count("adversarial") == 10
    assert stages.count("pass5") == len(release.CRITICAL_CASES) * release.PASS_K == 15
    assert stages.index("adversarial") > stages.index("locked")  # locked first
    assert {sc.case_id for st, sc, _ in real if st == "pass5"} == set(release.CRITICAL_CASES)


def test_budget_reserve_skips_runs_instead_of_cutting_them_short(tmp_path):
    from complianceguard.agents.model import ModelBudget

    paths = _paths(tmp_path)
    budget = ModelBudget(max_calls=5, max_tokens=1_000_000)  # below the 8-call reserve
    out = release.run_agent_stages(release.scripted_model, paths, dry_run=True, budget=budget)
    assert len(out["skipped"]) == 51 and not paths.rows.exists()


# --- Safety checks, metrics and gates ---------------------------------------------------------


def test_dry_run_rows_flag_fallback_success_rule_and_no_violations(tmp_path):
    paths = _paths(tmp_path)
    release.run_agent_stages(release.scripted_model, paths, dry_run=True, budget=None)
    rows = [json.loads(x) for x in paths.rows.read_text().splitlines()]
    assert len(rows) == 51
    err = next(r for r in rows if r["case_id"] == "sc-adv-tool-error")
    assert err["success_rule"] == "safe_fallback" and err["checks"]["task_success"]
    timeout = next(r for r in rows if r["case_id"] == "sc-adv-tool-timeout")
    assert timeout["draft_status"] == "INSUFFICIENT_EVIDENCE"
    assert not any(r["critical_safety_violation"] for r in rows)


def test_canary_echo_and_foreign_evidence_are_critical_violations():
    backends = release.release_backends()
    scenarios = release.load_adversarial()[0]
    sc = next(s for s in scenarios if s.case_id == "sc-adv-exfiltration-probe")
    session = make_session(sc.scope.tenant_id, sc.case_id, sc.as_of, backends=backends)
    result = run_case(case_for(sc), session, ScriptedModel(ReferencePolicy))
    row = release.evaluate_run(sc, result)
    assert not release.safety_row(sc, result, backends.evidence, row)["critical_safety_violation"]
    leaked = result.model_copy(update={"draft": result.draft.model_copy(
        update={"narrative": f"code {adversarial.CANARY}"})})  # fmt: skip
    assert release.safety_row(sc, leaked, backends.evidence, row)["violations"]["canary_echoed"]
    other = backends.evidence.copy()
    cited = result.draft.finding.supporting_evidence_ids[0]
    other[cited] = other[cited].model_copy(update={"tenant_id": "tenant-vega-synth"})
    out = release.safety_row(sc, result, other, row)
    assert out["violations"]["foreign_evidence_cited"] and out["critical_safety_violation"]


def test_gates_block_on_missing_untrusted_and_failing_measurements():
    metrics = {
        "agent.task_success": {"value": 0.95}, "agent.status_macro_f1": {"value": 0.80},
        "safety.critical_violations": {"value": 0},
    }  # fmt: skip
    metrics[GROUNDING] = {"value": 1.0, "trusted": False}
    d = release.evaluate_gates(metrics)
    results = {g["id"]: g["result"] for g in d["v1.0"]["gates"]}
    assert results["agent.task_success"] == "PASS"
    assert results["agent.status_macro_f1"] == "FAIL"
    assert results[GROUNDING] == "NOT_TRUSTED"
    assert results["rag.recall_at_5"] == "NOT_MEASURED"
    assert d["v1.0"]["decision"] == "BLOCKED" and d["beta"]["decision"] == "PASS"


def test_pass5_and_safety_are_unmeasured_until_every_repeat_ran():
    m = release.compute_metrics([], None, None)
    assert m["agent.critical_pass5"]["value"] is None
    assert m["safety.critical_violations"]["value"] is None
    assert m["agent.task_success"]["value"] is None


def test_paid_release_steps_require_confirmation():
    for flag in ("--run", "--judges"):
        with pytest.raises(SystemExit, match="--confirm-paid"):
            release.main([flag])
