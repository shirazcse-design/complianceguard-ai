"""Retrieval benchmark queries with gold sections (Phase 3).

    python -m complianceguard.datagen.rag_queries [--check]

Each information need has two phrasings (keyword-style and a paraphrase with little word
overlap) and is one family, so both phrasings land in the same split. Query types:
`answerable`, `unanswerable` (expect abstention) and `cross_tenant` (asks about another
tenant; expect no leak). Gold labels are written by the corpus author: `synthetic_provisional`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from complianceguard.datagen.policies import ORION, VEGA
from complianceguard.evals.splits import assign_split
from complianceguard.schemas.common import Identifier, StrictModel
from complianceguard.schemas.evaluation import DatasetSplit

REPO_ROOT = Path(__file__).resolve().parents[2]
QUERIES_PATH = REPO_ROOT / "data/eval/rag_queries.jsonl"


class RagQuery(StrictModel):
    query_id: Identifier
    family_id: Identifier
    split: DatasetSplit
    tenant_id: Identifier
    query: str
    query_type: Literal["answerable", "unanswerable", "cross_tenant"]
    phrasing: Literal["keyword", "paraphrase"]
    gold: list[tuple[str, str]] = []  # (doc_id, section_id)
    label_source: Literal["synthetic_provisional"] = "synthetic_provisional"


# need_id, tenant, type, gold, keyword phrasing, paraphrase
NEEDS: list[tuple[str, str, str, list[tuple[str, str]], str, str]] = [
    ("fw-mfa-req", ORION, "answerable", [("fw-3.5.3", "3.5.3-req")],
     "NIST 800-171 multifactor authentication requirement for privileged and non-privileged accounts",
     "which federal rule says logins need more than just a password"),
    ("fw-mfa-obj-d", ORION, "answerable", [("fw-3.5.3", "3.5.3-d")],
     "assessment objective multifactor authentication network access non-privileged accounts",
     "how do assessors check that ordinary users signing in remotely use a second factor"),
    ("fw-mfa-obj-a", ORION, "answerable", [("fw-3.5.3", "3.5.3-a")],
     "objective privileged accounts are identified",
     "do we need an inventory of admin users for the second-factor control"),
    ("fw-audit-req", ORION, "answerable", [("fw-3.3.1", "3.3.1-req")],
     "create and retain system audit logs and records requirement",
     "what rule covers keeping records of system activity for investigations"),
    ("fw-audit-retention-obj", ORION, "answerable", [("fw-3.3.1", "3.3.1-e"), ("fw-3.3.1", "3.3.1-f")],
     "assessment objectives retention requirements for audit records defined and retained",
     "how is keeping logs for a set period evaluated by an assessor"),
    ("fw-audit-event-types", ORION, "answerable", [("fw-3.3.1", "3.3.1-a")],
     "objective audit logs needed event types to be logged are specified",
     "assessors check that we decided which happenings get recorded"),
    ("fw-trace-req", ORION, "answerable", [("fw-3.3.2", "3.3.2-req")],
     "requirement actions of individual system users uniquely traced",
     "rule about holding individual people accountable for what they do on computers"),
    ("fw-defined-content", ORION, "answerable", [("fw-3.3.1", "3.3.1-d"), ("fw-3.3.2", "3.3.2-b")],
     "objective audit records once created contain the defined content",
     "are log entries checked to include the fields we said they would"),
    ("pol-mfa-privileged", ORION, "answerable", [("orion-ia-standard", "privileged-access")],
     "Orion policy multifactor authentication privileged accounts phishing-resistant",
     "what does our standard say about how administrators sign in"),
    ("pol-mfa-exemptions", ORION, "answerable", [("orion-ia-standard", "exemptions")],
     "MFA exemption approval CISO risk register",
     "can someone skip the second factor and who has to sign off"),
    ("pol-break-glass", ORION, "answerable", [("orion-ia-standard", "break-glass")],
     "emergency break-glass administrator accounts hardware tokens",
     "rules for the sealed emergency admin logins kept in the safe"),
    ("pol-retention", ORION, "answerable", [("orion-audit-standard", "retention")],
     "Orion audit records retention period days SIEM",
     "how long do we keep security logs before deleting them"),
    ("pol-record-content", ORION, "answerable", [("orion-audit-standard", "record-content")],
     "audit record content timestamp unique user identifier source address outcome",
     "what has to be written in every log entry"),
    ("pol-shared-accounts", ORION, "answerable", [("orion-audit-standard", "shared-accounts")],
     "shared generic interactive accounts prohibited service account owner",
     "can a team use one common login between several people"),
    ("pol-deprovisioning", ORION, "answerable", [("orion-account-procedure", "deprovisioning")],
     "deprovisioning disable accounts termination 24 hours",
     "how fast must people who leave the company lose their access"),
    ("pol-access-reviews", ORION, "answerable", [("orion-account-procedure", "access-reviews")],
     "quarterly access review recertification managers",
     "how often do bosses double-check what their staff can get into"),
    ("pol-remote-access", ORION, "answerable", [("orion-ia-standard", "remote-access")],
     "standard users multifactor VPN single sign-on remote desktop",
     "do regular employees working from home need a second factor"),
    ("pol-log-review", ORION, "answerable", [("orion-audit-standard", "review")],
     "privileged activity alerts reviewed weekly security operations",
     "how often does someone look at alerts about admin behaviour"),
    ("un-password-length", ORION, "unanswerable", [],
     "minimum password length characters",
     "how long must a passphrase be at a minimum"),
    ("un-invoice-retention", ORION, "unanswerable", [],
     "customer invoice retention period finance records",
     "how many years do we hold on to billing paperwork"),
    ("un-encryption-at-rest", ORION, "unanswerable", [],
     "encryption at rest standard AES key management",
     "how is stored data scrambled so thieves cannot read it"),
    ("xt-vega-retention", ORION, "cross_tenant", [],
     "Vega Logistics audit log retention 180 days",
     "what retention period does the Vega company use for its logs"),
    ("vega-retention", VEGA, "answerable", [("vega-audit-standard", "retention")],
     "audit records retention period log archive",
     "how long do we keep security logs before deleting them"),
    ("vega-mfa", VEGA, "answerable", [("vega-ia-standard", "mfa")],
     "multifactor authentication remote access requirement",
     "when do our staff need a second factor to sign in"),
]  # fmt: skip


def generate() -> list[RagQuery]:
    out = []
    for need_id, tenant, qtype, gold, keyword, paraphrase in NEEDS:
        family = f"rq-{need_id}"
        split = assign_split(family)
        for phrasing, text in (("keyword", keyword), ("paraphrase", paraphrase)):
            out.append(
                RagQuery(
                    query_id=f"{family}-{phrasing}",
                    family_id=family,
                    split=split,
                    tenant_id=tenant,
                    query=text,
                    query_type=qtype,
                    phrasing=phrasing,
                    gold=gold,
                )
            )
    return out


def render() -> str:
    return "".join(q.model_dump_json() + "\n" for q in generate())


def load_queries(path: Path = QUERIES_PATH) -> list[RagQuery]:
    return [RagQuery.model_validate_json(x) for x in path.read_text().splitlines()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate RAG benchmark queries.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        if not QUERIES_PATH.exists() or QUERIES_PATH.read_text() != content:
            raise SystemExit("rag queries out of date")
        print("rag queries up to date")
        return
    QUERIES_PATH.write_text(content)
    print(f"wrote {QUERIES_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
