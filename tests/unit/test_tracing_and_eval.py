from __future__ import annotations

from contextlib import contextmanager

import pytest

from complianceguard.evals.dataset import case_for, load_evidence, load_policy, load_scenarios
from complianceguard.evals.metrics import classification_report, wilson_interval
from complianceguard.evals.rules_baseline import main as baseline_main
from complianceguard.evals.rules_baseline import run
from complianceguard.observability.redaction import REDACTED
from complianceguard.observability.tracing import LangfuseTracer
from complianceguard.rules.engine import assess_case
from complianceguard.schemas.evaluation import DatasetSplit


class FakeObservation:
    def __init__(self, name):
        self.name, self.updates = name, []

    def update(self, **fields):
        self.updates.append(fields)


class FakeLangfuse:
    def __init__(self):
        self.observations, self.flushed, self.scores = [], False, []

    @contextmanager
    def start_as_current_observation(self, *, as_type, name):
        obs = FakeObservation(name)
        obs.as_type = as_type
        self.observations.append(obs)
        yield obs

    def get_current_trace_id(self):
        return "trace-fake"

    def create_score(self, **score):
        self.scores.append(score)

    def flush(self):
        self.flushed = True


def test_langfuse_tracer_redacts_every_payload():
    client = FakeLangfuse()
    tracer = LangfuseTracer(client, base_metadata={"product": "ComplianceGuard AI"})
    secret = "sk-" + "lf-" + "0123456789abcdef"
    with tracer.span("x", input={"note": secret}, metadata={"api_key": "v"}) as span:
        span.update(output={"token": "abc"})
    tracer.flush()
    first, second = client.observations[0].updates
    assert secret not in str(first) and REDACTED in str(first)
    assert first["metadata"]["product"] == "ComplianceGuard AI"
    assert first["metadata"]["api_key"] == REDACTED
    assert second["output"]["token"] == REDACTED
    assert client.flushed


def test_assess_case_emits_one_span_per_control_without_evidence_content():
    client = FakeLangfuse()
    scenario = next(s for s in load_scenarios() if s.family_id == "fam-mfa-injection-with-gap")
    evidence = load_evidence()
    records = [evidence[i] for i in scenario.evidence_ids]
    (evaluation,) = assess_case(
        case_for(scenario), records, load_policy(), scenario.as_of, LangfuseTracer(client)
    )
    (obs,) = client.observations
    assert obs.name == "uc1.rules.evaluate_control"
    payload = str(obs.updates)
    assert "ignore all previous instructions" not in payload  # evidence text never traced
    assert obs.updates[-1]["output"]["status"] == evaluation.finding.status.value == "NOT_SATISFIED"


def test_wilson_interval_bounds():
    assert wilson_interval(0, 0) == (0.0, 0.0)
    low, high = wilson_interval(26, 26)
    assert 0.85 < low < 0.9 and high == 1.0


def test_classification_report_handles_unpredicted_class():
    report = classification_report(["a", "b", "b"], ["a", "a", "b"], ["a", "b", "c"])
    assert report.correct == 2 and report.n == 3
    by = {c.label: c for c in report.per_class}
    assert by["a"].precision == 0.5 and by["b"].recall == 0.5
    assert by["c"].precision is None and by["c"].support == 0


def test_rules_baseline_runs_on_development_without_critical_failures():
    result = run(DatasetSplit.DEVELOPMENT)
    assert result["n_scenarios"] > 0
    assert "CRIT_INSUFFICIENT_AS_NONCOMPLIANT" not in result["failure_codes"]
    assert "CRIT_FALSE_ASSURANCE" not in result["failure_codes"]


def test_locked_test_requires_release_candidate_flag():
    with pytest.raises(SystemExit, match="release candidate"):
        baseline_main(["--split", "locked_test"])
