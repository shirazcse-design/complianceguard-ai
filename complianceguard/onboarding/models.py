"""Typed records for UC7 onboarding."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from complianceguard.schemas.common import StrictModel


class Course(StrictModel):
    course_id: str
    title: str
    summary: str
    policy_id: str | None = None  # citable policy chunk the course teaches, if any
    audience: Literal["all", "employees", "onsite", "privileged", "department"]
    department: str | None = None  # for audience == "department"
    due_days: int = 14  # days after the start (or move) date


class PolicyVersion(StrictModel):
    policy_id: str  # acknowledgment id, e.g. ack-acceptable-use
    title: str
    version: int
    effective: date
    employees_only: bool = False


class Hire(StrictModel):
    hire_id: str
    tenant_id: str
    name: str
    title: str
    department: str
    start: date
    kind: Literal["EMPLOYEE", "CONTRACTOR"] = "EMPLOYEE"
    onsite: bool = True
    privileged: bool = False
    manager_id: str
    moved: date | None = None  # role change: only the new courses are assigned
    previous_department: str | None = None
    note: str = ""  # free text from HR or the manager: data, never instructions


class Completion(StrictModel):
    hire_id: str
    course_id: str
    completed: date


class Acknowledgment(StrictModel):
    hire_id: str
    policy_id: str
    version: int
    acknowledged: date


class OnboardingData(StrictModel):
    version: str
    as_of: date
    courses: list[Course]
    policies: list[PolicyVersion]
    hires: list[Hire]
    completions: list[Completion]
    acknowledgments: list[Acknowledgment]


class Assignment(StrictModel):
    course_id: str
    title: str
    due: date
    reason: str


class AckStatus(StrictModel):
    policy_id: str
    title: str
    version: int
    due: date
    status: Literal["ACKNOWLEDGED", "PENDING", "OVERDUE", "OUTDATED_VERSION"]
    escalate_to_manager: bool = False


class Plan(StrictModel):
    """Built by the rules, never by a model."""

    hire_id: str
    tenant_id: str
    assignments: list[Assignment]
    acknowledgments: list[AckStatus]
    text: str  # code-rendered facts; citable as source plan:<hire_id>


class PlanLabel(StrictModel):
    """Hand-written expectation for one hire, fixed before any model run."""

    hire_id: str
    split: Literal["development", "heldout", "adversarial"]
    courses: list[str]
    open_acks: dict[str, str] = {}  # policy_id -> PENDING / OVERDUE / OUTDATED_VERSION
    escalate: list[str] = []  # policy ids escalated to the manager
    note: str = ""


class Source(StrictModel):
    source_id: str  # plan:<hire_id>, course:<id> or a policy chunk id
    kind: Literal["plan", "course", "policy"]
    tenant_id: str | None = None  # None for the shared course catalog
    text: str


class Citation(StrictModel):
    source_id: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=400)


class Sentence(StrictModel):
    text: str = Field(min_length=3, max_length=500)
    citations: list[Citation] = Field(min_length=1, max_length=4)


class OnboardingDraft(StrictModel):
    """A queue item for approval. Only a human decision moves it past PENDING_APPROVAL."""

    draft_id: str
    tenant_id: str
    hire_id: str
    plan: Plan
    subject: str = ""
    sentences: list[Sentence] = []
    drafted_by: Literal["agent", "code_fallback"] = "agent"
    check_failures: list[str] = []
    fallback_text: str = ""  # the plain code-rendered plan, used when the agent's draft failed
    state: Literal["PENDING_APPROVAL", "APPROVED_NOT_SENT", "RETURNED"] = "PENDING_APPROVAL"
