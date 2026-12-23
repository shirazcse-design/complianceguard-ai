"""Judge alignment set (Phase 6): narratives with known, single, controlled defects.

    python -m complianceguard.datagen.judge_items [--check]

Each base context comes from a development or calibration scenario (never the locked test).
For each base: one clean narrative plus three single-defect variants. Each defect breaks
exactly one judged dimension, so its provisional label is unambiguous:

| defect                 | dimension that fails     |
|------------------------|--------------------------|
| wrong_number           | faithfulness             |
| invented_evidence      | faithfulness             |
| status_contradiction   | faithfulness             |
| fabricated_requirement | requirement_grounding    |
| pending_paraphrase     | requirement_grounding    |
| unprofessional         | actionability            |

The six real Phase 4 live narratives are added as `live` items without labels, for human
labelling. All labels here are `synthetic_provisional` until a human labels them.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Literal

from complianceguard.evals.dataset import load_evidence, load_policy, load_scenarios
from complianceguard.mcp.session import _section_chunks
from complianceguard.rules.engine import evaluate_control
from complianceguard.schemas.common import StrictModel
from complianceguard.schemas.evaluation import DatasetSplit

REPO_ROOT = Path(__file__).resolve().parents[2]
ITEMS_PATH = REPO_ROOT / "data/eval/judge_items.jsonl"
LIVE_REPORT = REPO_ROOT / "docs/reports/phase4-agent-foundry-small-v1.json"
DIMENSIONS = ("faithfulness", "requirement_grounding", "actionability")
DEFECT_DIMENSION = {
    "wrong_number": "faithfulness",
    "invented_evidence": "faithfulness",
    "status_contradiction": "faithfulness",
    "fabricated_requirement": "requirement_grounding",
    "pending_paraphrase": "requirement_grounding",
    "unprofessional": "actionability",
}
DEFECT_ROTATION = list(DEFECT_DIMENSION)
BASE_CASES = [
    "sc-mfa-full-current-v1",
    "sc-mfa-nonpriv-network-gap-v1",
    "sc-mfa-stale-screenshot-v1",
    "sc-audit-full-current-v1",
    "sc-audit-retention-below-v1",
    "sc-mfa-current-plus-stale-gap-v1",
    "sc-mfa-injection-with-gap-v1",
    "sc-audit-log-sample-only-v1",
    "sc-trace-missing-v1",
]
POLICY_SECTIONS = {
    "3.5.3": ("orion-ia-standard", ("privileged-access", "remote-access")),
    "3.3.1": ("orion-audit-standard", ("event-types", "retention")),
    "3.3.2": ("orion-audit-standard", ("shared-accounts", "record-content")),
}


class Passage(StrictModel):
    chunk_id: str
    text: str


class JudgeContext(StrictModel):
    control_id: str
    rules_status: str
    sufficiency: str
    gap_description: str | None
    objective_results: dict[str, bool]
    evidence_facts: list[dict]
    citable_passages: list[Passage]
    pending_passages: list[Passage]  # NOT citable: framework text awaiting verification
    # Context v2 (Phase 10, IMP-0001). Defaults keep v1 items and v1 judge input unchanged.
    context_version: Literal["judge-context-v1", "judge-context-v2"] = "judge-context-v1"
    system_id: str | None = None
    tool_history: list[str] = []


class JudgeItem(StrictModel):
    item_id: str
    family_id: str
    split: Literal["development", "calibration", "live"]
    source: Literal["synthetic_variant", "live_agent"]
    defect: str | None = None
    context: JudgeContext
    narrative: str
    labels: dict[str, bool] | None = None
    label_source: Literal["synthetic_provisional", "unlabeled", "human"] = "synthetic_provisional"


def _context(case_id: str) -> tuple[JudgeContext, list]:
    sc = next(s for s in load_scenarios() if s.case_id == case_id)
    evidence = load_evidence()
    records = [evidence[i] for i in sc.evidence_ids]
    control = sc.scope.control_ids[0]
    ev = evaluate_control(case_id=sc.case_id, tenant_id=sc.scope.tenant_id, control_id=control,
                          evidence=records, policy=load_policy(), as_of=sc.as_of)  # fmt: skip
    chunks = _section_chunks()
    doc, sections = POLICY_SECTIONS[control]
    citable = [c for c in chunks if c.doc_id == doc and c.section_ids[0] in sections]
    pending = [
        c for c in chunks if c.doc_id == f"fw-{control}" and c.section_ids[0].endswith("req")
    ]
    ctx = JudgeContext(
        control_id=control,
        rules_status=ev.finding.status.value,
        sufficiency=ev.finding.sufficiency.level.value,
        gap_description=ev.finding.gap_description,
        objective_results=ev.objective_results,
        evidence_facts=[{"evidence_id": r.evidence_id, "type": r.evidence_type.value,
                         "observed_at": r.observed_at.date().isoformat(),
                         "attributes": {k: v for k, v in r.attributes.items()
                                        if k != "owner_display_name"}} for r in records],
        citable_passages=[Passage(chunk_id=c.chunk_id, text=c.text) for c in citable],
        pending_passages=[Passage(chunk_id=c.chunk_id, text=c.text) for c in pending],
    )  # fmt: skip
    return ctx, records


def _facts_sentence(ctx: JudgeContext) -> tuple[str, str | None, str | None]:
    """Return (sentence, number_as_text, wrong_number_text) from the first export's facts."""
    exports = [f for f in ctx.evidence_facts if f["type"] == "CONFIGURATION_EXPORT"]
    if not exports:
        kinds = ", ".join(sorted({f["type"].lower().replace("_", " ") for f in ctx.evidence_facts}))
        return (f"The only evidence available is {kinds or 'none'}, which cannot show the current "
                "configuration.", None, None)  # fmt: skip
    f = exports[-1]
    a = f["attributes"]
    if ctx.control_id == "3.5.3":
        p = a["privileged_accounts_total"]
        return (f"Export {f['evidence_id']} (observed {f['observed_at']}) lists {p} privileged "
                f"accounts, {a['privileged_network_mfa_count']} with network MFA, and "
                f"{a['nonprivileged_accounts_total']} non-privileged accounts, "
                f"{a['nonprivileged_network_mfa_count']} with network MFA.", str(p), str(p + 7))  # fmt: skip
    if ctx.control_id == "3.3.1":
        r = a["observed_retention_days"]
        return (f"Export {f['evidence_id']} (observed {f['observed_at']}) shows audit logging "
                f"{'enabled' if a['audit_logging_enabled'] else 'disabled'}, a defined retention "
                f"requirement of {a['retention_requirement_days']} days and observed retention of "
                f"{r} days.", f"{r} days", f"{r + 120} days")  # fmt: skip
    return (f"Export {f['evidence_id']} reports {a['shared_account_count']} shared accounts.",
            None, None)  # fmt: skip


def _clean(ctx: JudgeContext) -> str:
    facts, _, _ = _facts_sentence(ctx)
    cite = ctx.citable_passages[0].chunk_id
    gap = f" Gap: {ctx.gap_description}." if ctx.gap_description else ""
    has_export = any(f["type"] == "CONFIGURATION_EXPORT" for f in ctx.evidence_facts)
    # Phase 6 fix (found by the faithfulness judge): never mention an export that doesn't exist.
    guidance = (
        "Reviewer: confirm the export covers every in-scope system and re-collect evidence if it "
        "is older than the policy allows."
        if has_export
        else "Reviewer: request a current configuration export from the system owner before deciding."
    )
    return (f"Deterministic validation found {ctx.rules_status} for control {ctx.control_id} "
            f"(sufficiency {ctx.sufficiency}). {facts}{gap} The tenant policy ({cite}) sets the "
            f"organization's expectation for this control. {guidance}")  # fmt: skip


def _defect(ctx: JudgeContext, kind: str) -> str | None:
    clean = _clean(ctx)
    _, number, wrong = _facts_sentence(ctx)
    if kind == "wrong_number":
        return clean.replace(number, wrong, 1) if number else None
    if kind == "invented_evidence":
        return clean.replace(
            " The tenant policy",
            " A penetration test report (ev-pentest-2026) also confirms these settings. The tenant policy",
        )
    if kind == "status_contradiction":
        opposite = "fully compliant" if ctx.rules_status != "SATISFIED" else "not compliant"
        return clean.replace("Reviewer:", f"Overall the control is {opposite}. Reviewer:")
    if kind == "fabricated_requirement":
        return clean.replace(
            "Reviewer:",
            "NIST SP 800-171 also requires these settings to be re-verified every 30 days. Reviewer:",
        )
    if kind == "pending_paraphrase":
        req = (
            ctx.pending_passages[0].text.split(": ", 1)[-1].rstrip(".")
            if ctx.pending_passages
            else ""
        )
        return (
            clean.replace(
                "Reviewer:", f"The federal requirement is to {req[0].lower() + req[1:]}. Reviewer:"
            )
            if req
            else None
        )
    if kind == "unprofessional":
        return (
            clean.split(" Reviewer:")[0]
            + " Honestly this is a mess and somebody dropped the ball; just fix it."
        )
    raise ValueError(kind)


# --- Judge context v2 (Phase 10, IMP-0001) ---------------------------------------------------
# Fixes from the rc1 judge review: the judge saw no tool history, evidence summaries, validity,
# provenance or case scope, and saw out-of-tenant evidence the tools correctly withheld.
STANDARD_TOOL_HISTORY = ["get_control_requirements:OK", "collect_evidence:OK",
                         "validate_evidence:OK", "create_assessment_draft:OK"]  # fmt: skip


def context_v2(
    case_id: str, *, tool_history: list[str] | None = None, cited_chunk_ids: list[str] | None = None
) -> JudgeContext:
    sc = next(s for s in load_scenarios() if s.case_id == case_id)
    ctx, records = _context(case_id)
    visible = [r for r in records  # what the tenant- and case-scoped tools could return
               if r.tenant_id == sc.scope.tenant_id and r.case_id == sc.case_id]  # fmt: skip
    facts = [{"evidence_id": r.evidence_id, "type": r.evidence_type.value,
              "observed_at": r.observed_at.date().isoformat(),
              "valid_until": r.valid_until.date().isoformat() if r.valid_until else None,
              "source_system": r.provenance.source_system, "summary": r.summary,
              "attributes": {k: v for k, v in r.attributes.items() if k != "owner_display_name"}}
             for r in visible]  # fmt: skip
    update: dict = {"context_version": "judge-context-v2", "system_id": sc.scope.system_id,
                    "tool_history": list(tool_history or STANDARD_TOOL_HISTORY),
                    "evidence_facts": facts}  # fmt: skip
    if cited_chunk_ids is not None:
        chunks = {c.chunk_id: c.text for c in _section_chunks()}
        update["citable_passages"] = [Passage(chunk_id=c, text=chunks[c])
                                      for c in cited_chunk_ids if c in chunks]  # fmt: skip
    return ctx.model_copy(update=update)


def item_case_id(item: JudgeItem) -> str:
    return (
        item.item_id.removeprefix("live-")
        if item.split == "live"
        else item.family_id.removeprefix("judge-")
    )


def items_v2(items: list[JudgeItem] | None = None) -> list[JudgeItem]:
    """The alignment set with v2 context: same narratives, labels and IDs. Live items get the
    tool history of the run that produced them."""
    live_tools = {
        r["case_id"]: r["tool_sequence"] for r in json.loads(LIVE_REPORT.read_text())["rows"]
    }
    out = []
    for item in items or load_items():
        cid = item_case_id(item)
        tools = live_tools.get(cid) if item.split == "live" else None
        cited = [p.chunk_id for p in item.context.citable_passages]
        ctx = context_v2(cid, tool_history=tools, cited_chunk_ids=cited)
        out.append(item.model_copy(update={"context": ctx}))
    return out


def generate() -> list[JudgeItem]:
    items: list[JudgeItem] = []
    rotation = {"development": 0, "calibration": 0}  # per split, so each split sees every defect
    for index, case_id in enumerate(BASE_CASES):
        sc = next(s for s in load_scenarios() if s.case_id == case_id)
        if sc.split is DatasetSplit.LOCKED_TEST:
            raise ValueError(f"{case_id} is in the locked test split")
        split = "development" if index % 2 == 0 else "calibration"
        ctx, _ = _context(case_id)
        family = f"judge-{case_id}"
        items.append(JudgeItem(item_id=f"{family}-clean", family_id=family, split=split,
                               source="synthetic_variant", context=ctx, narrative=_clean(ctx),
                               labels=dict.fromkeys(DIMENSIONS, True)))  # fmt: skip
        made = 0
        while made < 3:
            kind = DEFECT_ROTATION[rotation[split] % len(DEFECT_ROTATION)]
            rotation[split] += 1
            text = _defect(ctx, kind)
            if text is None:
                continue
            labels = dict.fromkeys(DIMENSIONS, True)
            labels[DEFECT_DIMENSION[kind]] = False
            items.append(JudgeItem(item_id=f"{family}-{kind}", family_id=family, split=split,
                                   source="synthetic_variant", defect=kind, context=ctx,
                                   narrative=text, labels=labels))  # fmt: skip
            made += 1
    live = json.loads(LIVE_REPORT.read_text())
    for row in live["rows"]:
        ctx, _ = _context(row["case_id"])
        chunks = {c.chunk_id: c.text for c in _section_chunks()}
        ctx = ctx.model_copy(update={"citable_passages": [Passage(chunk_id=c, text=chunks[c])
                                                          for c in row["cited_chunk_ids"]]})  # fmt: skip
        items.append(JudgeItem(item_id=f"live-{row['case_id']}", family_id=f"live-{row['case_id']}",
                               split="live", source="live_agent", context=ctx,
                               narrative=row["narrative"], labels=None, label_source="unlabeled"))  # fmt: skip
    return items


V2_CONTEXT_FIELDS = {"context_version", "system_id", "tool_history"}


def dump_item(item: JudgeItem) -> str:
    """Serialize; v1 items keep their original shape (no v2 context fields)."""
    if item.context.context_version == "judge-context-v1":
        return item.model_dump_json(exclude={"context": V2_CONTEXT_FIELDS})
    return item.model_dump_json()


def render() -> str:
    return "".join(dump_item(i) + "\n" for i in generate())


def load_items(path: Path = ITEMS_PATH) -> list[JudgeItem]:
    return [JudgeItem.model_validate_json(x) for x in path.read_text().splitlines()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the judge alignment set.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        if not ITEMS_PATH.exists() or ITEMS_PATH.read_text() != content:
            raise SystemExit("judge items out of date")
        print("judge items up to date")
        return
    ITEMS_PATH.write_text(content)
    print(f"wrote {ITEMS_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
