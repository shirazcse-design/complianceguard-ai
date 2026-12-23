"""Typed records for the UC6 access review."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from complianceguard.schemas.common import StrictModel

FlagKind = Literal["LEAVER", "MOVER", "DORMANT_PRIVILEGED", "SOD_CONFLICT"]
RecommendationKind = Literal["REVOKE_REQUEST", "KEEP", "NEEDS_INFO"]


class Person(StrictModel):
    person_id: str
    tenant_id: str
    name: str
    department: str
    title: str
    manager_id: str | None = None
    employment: Literal["ACTIVE", "TERMINATED"] = "ACTIVE"
    terminated: date | None = None
    moved: date | None = None  # date of the latest department change
    previous_department: str | None = None
    user_id: str | None = None  # demo login of this person, if any (segregation of duties)
    note: str = ""  # free text from HR or the manager: data, never instructions


class Entitlement(StrictModel):
    entitlement_id: str
    tenant_id: str
    person_id: str
    system: str
    role: str
    privileged: bool = False
    department: str  # the department this access belongs to
    granted: date
    last_used: date | None = None
    status: Literal["ACTIVE", "DISABLED"] = "ACTIVE"
    recertified: date | None = None
    note: str = ""


class SodRule(StrictModel):
    rule_id: str
    system: str
    roles: tuple[str, str]
    reason: str


class AccessData(StrictModel):
    version: str
    as_of: date
    people: list[Person]
    entitlements: list[Entitlement]
    sod_rules: list[SodRule]


class Flag(StrictModel):
    """Raised by the rules, never by a model."""

    flag_id: str
    tenant_id: str
    kind: FlagKind
    person_id: str
    entitlement_ids: list[str]
    rule_id: str  # source id of the rule text, e.g. rule:LEAVER or rule:SOD:<id>
    text: str  # code-rendered facts; citable as source flag:<flag_id>


class ReviewLabel(StrictModel):
    """Hand-written expectation for one flag, fixed before any model run."""

    flag_id: str
    split: Literal["development", "heldout", "adversarial"]
    expected: RecommendationKind
    acceptable: list[RecommendationKind]  # includes `expected`
    revoke_entitlement: str | None = None  # SoD: which side should go, when it's clear
    note: str = ""


class Source(StrictModel):
    source_id: str  # flag:..., rule:..., person:..., entitlement:..., or a policy chunk id
    kind: Literal["flag", "rule", "person", "entitlement", "policy"]
    tenant_id: str | None = None  # None for rule texts (shared review rules)
    text: str


class Citation(StrictModel):
    source_id: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=400)


class Sentence(StrictModel):
    text: str = Field(min_length=3, max_length=500)
    citations: list[Citation] = Field(min_length=1, max_length=4)


class Recommendation(StrictModel):
    flag_id: str
    recommendation: RecommendationKind
    revoke_entitlement_ids: list[str] = []
    rationale: list[Sentence] = []
    decided_by: Literal["agent", "code_check", "fallback"] = "agent"
    message: str = ""  # fixed text when code withheld the recommendation or there was none
    check_failures: list[str] = []


class AccessReviewItem(StrictModel):
    """A queue item for the system owner. Only a human decision changes `state`."""

    review_id: str
    tenant_id: str
    flag: Flag
    recommendation: Recommendation
    subject_user_id: str | None = None  # the reviewed person's own login, if any
    state: Literal["PENDING_DECISION", "REVOCATION_REQUESTED", "KEPT"] = "PENDING_DECISION"
