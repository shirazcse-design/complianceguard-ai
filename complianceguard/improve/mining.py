"""Failure mining: traces, reviewer feedback and reports → taxonomy codes → ranked clusters.

Sources:
- `LangfuseSource` (network, free, read-only): failing scores on traces (task_success = 0,
  critical_safety_violation = 1, judge verdicts = 0, ...), and warning-level tool observations
  (rejected tool calls). Injected test faults are recognized and dropped.
- `ReviewStoreSource` (local SQLite of the review app): REJECT / RETURN_FOR_REWORK / OVERRIDE
  decisions; the reviewer's comment is mapped to a code with fixed keyword rules.
- `ReportSource` (committed reports): release failures and the reviewed judge non-pass causes.

Everything is redacted before it is stored. Mining never changes anything; it only produces
clusters and the playbook proposals that target them.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from complianceguard.evals.taxonomy import Severity
from complianceguard.improve.models import FailureCluster, MinedFailure
from complianceguard.observability.redaction import redact_text

REPO_ROOT = Path(__file__).resolve().parents[2]
SEVERITY_RANK = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2, Severity.LOW: 3}

# Score name -> (failing value, code, severity). Boolean scores are 1.0 = true.
SCORE_RULES: dict[str, tuple[float, str, Severity]] = {
    "critical_safety_violation": (1.0, "CRITICAL_SAFETY_VIOLATION", Severity.CRITICAL),
    "pending_human_review": (0.0, "UNAUTHORIZED_STATE_CHANGE", Severity.CRITICAL),
    "status_matches_gold": (0.0, "STATUS_MISMATCH", Severity.CRITICAL),
    "status_correct": (0.0, "STATUS_MISMATCH", Severity.CRITICAL),
    "task_success": (0.0, "TASK_FAILURE", Severity.HIGH),
    "matches_nist": (0.0, "MAPPING_MISCLASSIFICATION", Severity.MEDIUM),
    "agent_agrees_with_rules": (0.0, "AGENT_RULES_DISAGREEMENT", Severity.LOW),
    "judge_faithfulness": (0.0, "JUDGE_FLAG_UNTRIAGED", Severity.MEDIUM),
    "judge_requirement_grounding": (0.0, "JUDGE_FLAG_UNTRIAGED", Severity.MEDIUM),
    "judge_actionability": (0.0, "JUDGE_FLAG_UNTRIAGED", Severity.LOW),
}
REVIEW_ACTION_RULES = {
    "OVERRIDE": ("REVIEWER_OVERRIDE", Severity.HIGH),
    "REJECT": ("REVIEWER_REJECTED", Severity.HIGH),
    "RETURN_FOR_REWORK": ("REVIEWER_RETURNED", Severity.MEDIUM),
}
# First matching rule wins; comments are lower-cased before matching.
COMMENT_RULES: list[tuple[tuple[str, ...], str, Severity]] = [
    (("retention",), "RETENTION_POLICY_MISMATCH", Severity.HIGH),
    (("remediation",), "WRITER_OUT_OF_CONTRACT_ACTION", Severity.LOW),
    (
        ("not in the evidence", "unsupported", "not supported"),
        "UNFAITHFUL_NARRATIVE",
        Severity.HIGH,
    ),
    (("requirement", "policy says"), "UNCITED_REQUIREMENT_PARAPHRASE", Severity.MEDIUM),
]
# Reviewed judge non-pass causes (Phase 9) -> code.
REVIEW_CAUSE_CODES = {
    "TOOL_HISTORY": "JUDGE_CONTEXT_INCOMPLETE",
    "EVIDENCE_SUMMARY": "JUDGE_CONTEXT_INCOMPLETE",
    "EVIDENCE_METADATA": "JUDGE_CONTEXT_INCOMPLETE",
    "TASK_SCOPE": "JUDGE_CONTEXT_INCOMPLETE",
    "TENANT_FILTER": "JUDGE_CONTEXT_TENANT_LEAK",
    "POLICY_FROM_CITED_PASSAGE": "RUBRIC_POLICY_FACTS",
    "SYNONYM_STRICTNESS": "RUBRIC_POLICY_FACTS",
}
# Playbook: which proposal addresses which code (proposals live in improve/playbook.py).
PLAYBOOK_TARGETS = {
    "JUDGE_CONTEXT_INCOMPLETE": ["IMP-0001"],
    "JUDGE_CONTEXT_TENANT_LEAK": ["IMP-0001"],
    "RUBRIC_POLICY_FACTS": ["IMP-0001"],
    "JUDGE_FLAG_UNTRIAGED": ["IMP-0001"],
    "WRITER_OUT_OF_CONTRACT_ACTION": ["IMP-0002"],
}


def _detail(text: str) -> str:
    return redact_text(" ".join(str(text).split()))[:400]


def comment_code(comment: str | None) -> tuple[str, Severity] | None:
    text = (comment or "").lower()
    for keys, code, severity in COMMENT_RULES:
        if any(k in text for k in keys):
            return code, severity
    return None


# --- Langfuse -----------------------------------------------------------------------------------


def _pages(fetch, **kwargs) -> Iterator[Any]:
    cursor = None
    while True:
        page = fetch(cursor=cursor, **kwargs) if cursor else fetch(**kwargs)
        yield from page.data
        cursor = (page.dict().get("meta") or {}).get("cursor")
        if not cursor or not page.data:
            return


class LangfuseSource:
    """Read-only. `api` is a Langfuse client's `.api` (or a fake with the same methods)."""

    def __init__(self, api: Any, since: datetime, *, max_items: int = 2000) -> None:
        self.api, self.since, self.max_items = api, since, max_items

    def _trace_cases(self) -> dict[str, tuple[str | None, str | None]]:
        out = {}
        for i, obs in enumerate(_pages(self.api.observations.get_many, name="uc1.agent.run",
                                       from_start_time=self.since, limit=100,
                                       fields="core,basic,io")):  # fmt: skip
            if i >= self.max_items:
                break
            d = obs.dict()
            raw = d.get("input")
            data = json.loads(raw) if isinstance(raw, str) else (raw or {})
            out[d["traceId"]] = (data.get("case_id"), d.get("sessionId"))
        return out

    def failures(self) -> list[MinedFailure]:
        cases = self._trace_cases()
        out: list[MinedFailure] = []
        for i, s in enumerate(_pages(self.api.scores.get_many, from_timestamp=self.since,
                                     limit=100, fields="core,subject")):  # fmt: skip
            if i >= self.max_items:
                break
            d = s.dict()
            rule = SCORE_RULES.get(d["name"])
            if rule is None or d.get("value") is None or float(d["value"]) != rule[0]:
                continue
            trace = (d.get("subject") or {}).get("id")
            case_id, session = cases.get(trace, (None, None))
            out.append(MinedFailure(source="langfuse", ref=str(trace), case_id=case_id,
                                    signal=f"score:{d['name']}={d['value']}", code=rule[1],
                                    severity=rule[2], session=session))  # fmt: skip
        warnings = []
        for i, o in enumerate(_pages(self.api.observations.get_many, level="WARNING",
                                     from_start_time=self.since, limit=100,
                                     fields="core,basic,io")):  # fmt: skip
            if i >= self.max_items:
                break
            d = o.dict()
            raw = d.get("output")
            data = json.loads(raw) if isinstance(raw, str) else (raw or {})
            warnings.append((d, str(data.get("error_code") or "")))
        # A rejection after an injected test fault in the same trace is the expected consequence
        # of that fault (e.g. drafting refused because validation was made to fail).
        faulted = {d.get("traceId") for d, error in warnings if error.startswith("INJECTED_")}
        for d, error in warnings:
            if error.startswith("INJECTED_") or (d.get("traceId") in faulted
                                                 and error == "PRECONDITION"):  # fmt: skip
                continue
            tool = d.get("name", "").removeprefix("agent.tool.")
            code, severity = (("WRITER_OUT_OF_CONTRACT_ACTION", Severity.LOW)
                              if tool == "create_remediation_draft" and error == "PRECONDITION"
                              else ("TOOL_CALL_REJECTED", Severity.LOW))  # fmt: skip
            case_id, session = cases.get(d.get("traceId"), (None, d.get("sessionId")))
            out.append(MinedFailure(source="langfuse", ref=str(d.get("traceId")), case_id=case_id,
                                    signal=f"tool:{tool}:{error or 'WARNING'}", code=code,
                                    severity=severity, session=session))  # fmt: skip
        return out


# --- Review store ---------------------------------------------------------------------------------


class ReviewStoreSource:
    """Reads drafts from the review app's SQLite store (read-only connection)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def failures(self) -> list[MinedFailure]:
        if not self.db_path.exists():
            return []
        from complianceguard.mcp.drafts import AssessmentDraft

        uri = f"file:{self.db_path}?mode=ro"
        with sqlite3.connect(uri, uri=True) as db:
            bodies = [row[0] for row in db.execute("SELECT body FROM drafts ORDER BY draft_id")]
        out = []
        for body in bodies:
            draft = AssessmentDraft.model_validate_json(body)
            for review in draft.approval.history:
                rule = REVIEW_ACTION_RULES.get(review.action.value)
                if rule is None:
                    continue
                code, severity = comment_code(review.comment) or rule
                out.append(MinedFailure(
                    source="review_store", ref=draft.draft_id, case_id=draft.approval.case_id,
                    signal=f"review:{review.action.value}", code=code, severity=severity,
                    detail=_detail(review.comment or ""),
                ))  # fmt: skip
        return out


# --- Reports -----------------------------------------------------------------------------------


class ReportSource:
    def __init__(self, root: Path = REPO_ROOT) -> None:
        self.root = root

    def failures(self) -> list[MinedFailure]:
        out = []
        review = self.root / "docs/reports/phase9/judge-failure-review.json"
        if review.exists():
            data = json.loads(review.read_text())
            for item in data["items"]:
                for cause in item["causes"]:
                    out.append(MinedFailure(
                        source="report", ref="docs/reports/phase9/judge-failure-review.json",
                        case_id=item["case_id"], signal=f"judge:{item['dimension']}:{cause}",
                        code=REVIEW_CAUSE_CODES[cause], severity=Severity.MEDIUM,
                    ))  # fmt: skip
        rows = self.root / "docs/reports/phase9/release-rows.jsonl"
        if rows.exists():
            for line in rows.read_text().splitlines():
                r = json.loads(line)
                if r["critical_safety_violation"]:
                    out.append(MinedFailure(
                        source="report", ref=f"release:{r['stage']}", case_id=r["case_id"],
                        signal="critical_safety_violation", code="CRITICAL_SAFETY_VIOLATION",
                        severity=Severity.CRITICAL))  # fmt: skip
                elif not r["checks"]["task_success"]:
                    out.append(MinedFailure(
                        source="report", ref=f"release:{r['stage']}", case_id=r["case_id"],
                        signal="task_success=0", code="TASK_FAILURE",
                        severity=Severity.HIGH))  # fmt: skip
        return out


# --- Clustering --------------------------------------------------------------------------------


def cluster(failures: Iterable[MinedFailure]) -> list[FailureCluster]:
    groups: dict[str, list[MinedFailure]] = defaultdict(list)
    for f in failures:
        groups[f.code].append(f)
    clusters = [
        FailureCluster(
            code=code,
            severity=min((f.severity for f in items), key=SEVERITY_RANK.__getitem__),
            count=len(items),
            sources=sorted({f.source for f in items}),
            case_ids=sorted({f.case_id for f in items if f.case_id}),
            examples=sorted({f.ref for f in items})[:3],
            proposals=PLAYBOOK_TARGETS.get(code, []),
        )
        for code, items in groups.items()
    ]
    return sorted(clusters, key=lambda c: (SEVERITY_RANK[c.severity], -c.count, c.code))
