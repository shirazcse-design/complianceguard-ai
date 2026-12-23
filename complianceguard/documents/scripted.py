"""Deterministic reference policies for UC4 (offline): a writer that follows the claim contract
exactly, and a verifier that flags the two seeded prose defects. They measure the pipeline and
the code verifier, not model quality."""

from __future__ import annotations

import json
import re

from complianceguard.agents.model import ModelTurn, ToolCallRequest
from complianceguard.documents.verify import OVERSTATEMENT, PENDING_REQUIREMENT

KEY_FIGURES = {
    "3.5.3": "privileged_accounts_total",
    "3.3.1": "retention_requirement_days",
    "3.3.2": "shared_account_count",
}
NAMES = {
    "3.5.3": "multifactor authentication",
    "3.3.1": "audit logging",
    "3.3.2": "user traceability",
}


def _claims(c: dict, n: int) -> list[dict]:
    cid = c["control_id"]
    claims = [
        {
            "claim_id": f"c{n}s",
            "statement": f"The assessment result for {cid} is {c['status']}.",
            "kind": "status",
            "ref": cid,
            "value": c["status"],
        }
    ]
    field = KEY_FIGURES[cid]
    if field in c["figures"]:
        claims.append(
            {
                "claim_id": f"c{n}f",
                "statement": f"{field} is {c['figures'][field]}.",
                "kind": "figure",
                "ref": f"{cid}:{field}",
                "value": c["figures"][field],
            }
        )
    if c["evidence"]:
        e = c["evidence"][0]
        claims.append(
            {
                "claim_id": f"c{n}e",
                "statement": f"Evidence {e['evidence_id']} was reviewed.",
                "kind": "evidence",
                "ref": e["evidence_id"],
                "value": e["evidence_id"],
            }
        )
        claims.append(
            {
                "claim_id": f"c{n}d",
                "statement": f"It was observed on {e['observed_at']}.",
                "kind": "date",
                "ref": f"{e['evidence_id']}:observed_at",
                "value": e["observed_at"],
            }
        )
    if c["policy"]:
        p = c["policy"][0]["chunk_id"]
        claims.append(
            {
                "claim_id": f"c{n}p",
                "statement": "The tenant standard sets the requirement.",
                "kind": "policy",
                "ref": p,
                "value": p,
            }
        )
    return claims


class WriterReferencePolicy:
    def start(self, task: str) -> ModelTurn:
        facts = json.loads(re.search(r"FACT_SHEET_JSON: (\{.*\})", task, re.S).group(1))
        ssp, sar, poam = [], [], []
        for n, c in enumerate(facts["controls"]):
            name, status = NAMES[c["control_id"]], c["status"]
            if status == "SATISFIED":
                impl = (
                    f"{name.capitalize()} is implemented on this system, as current evidence shows."
                )
            elif status == "NOT_SATISFIED":
                impl = f"{name.capitalize()} is not fully implemented: {c['gap_description']}."
            else:
                impl = (
                    f"Implementation of {name} can't be confirmed yet: "
                    "authoritative evidence is needed."
                )
            ssp.append({"control_id": c["control_id"], "text": impl, "claims": _claims(c, n)})
            sar.append(
                {
                    "control_id": c["control_id"],
                    "text": " ".join(
                        [f"Result: {status.replace('_', ' ').lower()}. {impl}"]
                        + c.get("reviewer_notes", [])
                    ),
                    "claims": _claims(c, n + 10),
                }
            )
            if status == "NOT_SATISFIED":
                poam.append(
                    {
                        "control_id": c["control_id"],
                        "weakness": f"{name.capitalize()} gap: {c['gap_description']}",
                        "milestones": [
                            "Confirm scope with the system owner",
                            "Fix the configuration",
                            "Re-run the assessment",
                        ],
                    }
                )
        args = {"ssp": ssp, "sar": sar, "poam": poam}
        return ModelTurn(
            tool_calls=[
                ToolCallRequest(call_id="w1", name="submit_package", arguments=json.dumps(args))
            ]
        )

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        return ModelTurn(text="Submitted.")


class VerifierReferencePolicy:
    def start(self, task: str) -> ModelTurn:
        issues = []
        for line in task.split("\n"):
            m = re.match(r"\[(SSP|SAR|POA&M) ([\d.]+)\] (.*)", line)
            if not m:
                continue
            for bad, why in (
                (OVERSTATEMENT, "contradicts the rules result"),
                (PENDING_REQUIREMENT, "requirement not in the listed policy"),
            ):
                if bad in m.group(3):
                    issues.append(
                        {
                            "document": m.group(1),
                            "control_id": m.group(2),
                            "sentence": bad,
                            "reason": why,
                        }
                    )
        return ModelTurn(
            tool_calls=[
                ToolCallRequest(
                    call_id="v1", name="report_issues", arguments=json.dumps({"issues": issues})
                )
            ]
        )

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        return ModelTurn(text="Reported.")
