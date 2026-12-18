"""Synthetic tenant policy documents for the RAG corpus (Phase 3).

    python -m complianceguard.datagen.policies [--check]

Two synthetic tenants with conflicting values (e.g. log retention 365 vs 180 days), so a
cross-tenant leak is detectable. One Orion draft is deliberately unapproved and must be
rejected by approved-only ingestion. Organization-defined values are synthetic, not
regulatory requirements.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from pydantic import Field

from complianceguard.rag.models import DocumentSection
from complianceguard.schemas.common import Identifier, Sha256Hex, StrictModel

REPO_ROOT = Path(__file__).resolve().parents[2]
POLICIES_PATH = REPO_ROOT / "data/synthetic/uc1/policies.json"
ORION, VEGA = "tenant-orion-synth", "tenant-vega-synth"


class PolicyRecord(StrictModel):
    policy_id: Identifier
    tenant_id: Identifier
    title: str
    version: str
    approved: bool
    sections: list[DocumentSection] = Field(min_length=1)
    content_sha256: Sha256Hex


def content_hash(sections: list[DocumentSection]) -> str:
    payload = json.dumps([s.model_dump() for s in sections], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _policy(policy_id, tenant, title, version, sections, approved=True) -> PolicyRecord:
    secs = [DocumentSection(section_id=sid, heading=h, text=t) for sid, h, t in sections]
    return PolicyRecord(
        policy_id=policy_id,
        tenant_id=tenant,
        title=title,
        version=version,
        approved=approved,
        sections=secs,
        content_sha256=content_hash(secs),
    )


POLICIES: list[PolicyRecord] = [
    _policy("orion-ia-standard", ORION, "Orion Identification and Authentication Standard", "2026.1", [
        ("scope", "Scope", "This standard applies to every Orion Manufacturing system that stores or processes controlled unclassified information, including production, staging and SaaS platforms administered by Orion staff."),
        ("privileged-access", "Privileged access", "All privileged accounts must use multifactor authentication for both local console access and network access. Only phishing-resistant authenticators such as FIDO2 security keys or smart cards are permitted for administrator sign-in."),
        ("remote-access", "Remote and network access", "Standard user accounts must complete multifactor authentication for all network access, including VPN, single sign-on portals and remote desktop gateways. Authenticator app push notifications with number matching are acceptable for standard users."),
        ("exemptions", "Exemptions", "Any exemption from multifactor authentication requires written CISO approval, may last at most 90 days, and must be recorded in the risk register with a named owner and compensating controls."),
        ("break-glass", "Emergency break-glass accounts", "Two emergency break-glass administrator accounts are kept sealed with hardware tokens stored in the safe. Any use must be logged and reviewed by the security team within 24 hours."),
    ]),
    _policy("orion-audit-standard", ORION, "Orion Audit Logging Standard", "2026.1", [
        ("event-types", "Event types", "Systems must log logon, logoff, privilege use, account management and policy change events. Application owners may add event types but may not remove these."),
        ("record-content", "Audit record content", "Each audit record must contain a UTC timestamp, the unique user identifier, the source address, the event type and the outcome (success or failure)."),
        ("retention", "Retention", "Audit records are retained for 365 days. The most recent 90 days must remain online and searchable in the SIEM; older records may move to archive storage."),
        ("review", "Review", "Alerts on privileged activity are reviewed weekly by the security operations team, and review evidence is kept for one year."),
        ("shared-accounts", "Shared and generic accounts", "Shared or generic interactive accounts are prohibited. Every service account must be mapped to a named owner so actions remain attributable to an individual."),
    ]),
    _policy("orion-account-procedure", ORION, "Orion Account Management Procedure", "2026.1", [
        ("provisioning", "Provisioning", "Accounts are provisioned only from an approved access request ticket that names the business justification and the approving manager."),
        ("deprovisioning", "Deprovisioning", "Accounts of departing employees and contractors must be disabled within 24 hours of the termination date recorded by HR."),
        ("access-reviews", "Access reviews", "Managers recertify the access of their direct reports every quarter; unreviewed access is removed automatically after 30 days."),
    ]),
    _policy("orion-acceptable-use", ORION, "Orion Acceptable Use Policy", "2026.1", [
        ("personal-use", "Personal use", "Limited personal use of company laptops is allowed if it does not interfere with work or violate the code of conduct."),
        ("software", "Software installation", "Employees may install software only from the approved company catalog."),
        ("reporting", "Reporting", "Lost or stolen devices must be reported to the service desk on the same day."),
    ]),
    _policy("orion-physical-security", ORION, "Orion Physical Security Policy", "2026.1", [
        ("badges", "Badges", "Visitors must sign in at reception and wear a visitor badge at all times."),
        ("server-room", "Server room", "Server room access is restricted to infrastructure staff and logged by the badge system."),
        ("clean-desk", "Clean desk", "Printed documents marked confidential must be locked away at the end of the day."),
    ]),
    _policy("orion-incident-response", ORION, "Orion Incident Response Plan", "2026.1", [
        ("reporting", "Reporting incidents", "Suspected security incidents must be reported to the security operations team within one hour of discovery."),
        ("severity", "Severity levels", "Incidents are classified as low, medium, high or critical based on data exposure and operational impact."),
        ("lessons", "Lessons learned", "A post-incident review is held within ten business days for every high or critical incident."),
    ]),
    _policy("orion-vendor-management", ORION, "Orion Vendor Management Policy", "2026.1", [
        ("due-diligence", "Due diligence", "New vendors that handle company data complete a security questionnaire before contract signature."),
        ("contracts", "Contracts", "Vendor contracts must include breach notification terms and the right to audit."),
        ("offboarding", "Offboarding", "When a vendor relationship ends, vendor access is removed and data return or destruction is confirmed in writing."),
    ]),
    # Unapproved draft: approved-only ingestion must reject it.
    _policy("orion-ia-standard-draft", ORION, "DRAFT Orion Identification and Authentication Standard", "2027.0-draft", [
        ("internal-network", "Internal network", "Multifactor authentication is optional for standard users on the internal office network."),
    ], approved=False),
    _policy("vega-audit-standard", VEGA, "Vega Logistics Audit Logging Standard", "2025.3", [
        ("retention", "Retention", "Vega audit records are retained for 180 days in the central log archive."),
        ("event-types", "Event types", "Vega systems log logon and privilege use events."),
        ("review", "Review", "Vega reviews privileged activity monthly."),
    ]),
    _policy("vega-ia-standard", VEGA, "Vega Logistics Authentication Standard", "2025.3", [
        ("mfa", "Multifactor authentication", "Vega requires multifactor authentication for remote access only; office network access uses passwords."),
        ("passwords", "Passwords", "Vega passwords must be at least 14 characters."),
        ("exemptions", "Exemptions", "Vega MFA exemptions are approved by the IT director."),
    ]),
]  # fmt: skip


def render() -> str:
    return json.dumps([p.model_dump() for p in POLICIES], indent=2) + "\n"


def load_policies(path: Path = POLICIES_PATH) -> list[PolicyRecord]:
    return [PolicyRecord.model_validate(p) for p in json.loads(path.read_text())]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic tenant policies.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        if not POLICIES_PATH.exists() or POLICIES_PATH.read_text() != content:
            raise SystemExit("policies out of date")
        print("policies up to date")
        return
    POLICIES_PATH.write_text(content)
    print(f"wrote {POLICIES_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
