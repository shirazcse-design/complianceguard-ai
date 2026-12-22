"""Deterministic UC7 rules: which courses each person must take, by when, and where their policy
acknowledgments stand. Pure functions over the onboarding data and the review date.

- A course is assigned when its audience fits (all staff, employees only, on-site staff,
  privileged users, or one department) and the person hasn't completed it.
- Due dates count from the start date, or from the move date for a department course after a
  role change (movers get only what's new for them).
- An acknowledgment counts only for the policy's current version. A missing one is PENDING, or
  OVERDUE after its due date (14 days after the start, or after the new version took effect);
  an old version is OUTDATED_VERSION. Seven days past due, it's escalated to the manager.
"""

from __future__ import annotations

from datetime import date, timedelta

from complianceguard.onboarding.models import (
    AckStatus,
    Assignment,
    Course,
    Hire,
    OnboardingData,
    Plan,
    PolicyVersion,
)

ACK_DUE_DAYS = 14
ESCALATE_AFTER_DAYS = 7
AUDIENCE_REASON = {
    "all": "required for all staff",
    "employees": "required for employees",
    "onsite": "required for on-site staff",
    "privileged": "required before privileged access",
    "department": "required for the {department} department",
}


def eligible(c: Course, h: Hire) -> bool:
    return {
        "all": True,
        "employees": h.kind == "EMPLOYEE",
        "onsite": h.onsite,
        "privileged": h.privileged,
        "department": h.department == c.department,
    }[c.audience]


def _ack(p: PolicyVersion, h: Hire, data: OnboardingData) -> AckStatus | None:
    if p.employees_only and h.kind != "EMPLOYEE":
        return None
    mine = [a for a in data.acknowledgments if a.hire_id == h.hire_id]
    acks = [a for a in mine if a.policy_id == p.policy_id]
    due = max(h.start, p.effective) + timedelta(ACK_DUE_DAYS)
    if any(a.version == p.version for a in acks):
        status = "ACKNOWLEDGED"
    elif acks:
        status = "OUTDATED_VERSION"
    else:
        status = "OVERDUE" if data.as_of > due else "PENDING"
    escalate = status != "ACKNOWLEDGED" and data.as_of > due + timedelta(ESCALATE_AFTER_DAYS)
    return AckStatus(policy_id=p.policy_id, title=p.title, version=p.version, due=due,
                     status=status, escalate_to_manager=escalate)  # fmt: skip


def build_plan(h: Hire, data: OnboardingData) -> Plan:
    done = {c.course_id for c in data.completions if c.hire_id == h.hire_id}
    assignments = []
    for c in data.courses:
        if not eligible(c, h) or c.course_id in done:
            continue
        ref = h.moved if (h.moved and c.audience == "department") else h.start
        reason = AUDIENCE_REASON[c.audience].format(department=c.department)
        assignments.append(Assignment(course_id=c.course_id, title=c.title,
                                      due=ref + timedelta(c.due_days), reason=reason))  # fmt: skip
    acks = [a for p in data.policies if (a := _ack(p, h, data)) is not None]
    text = render_plan(h, assignments, acks, data.as_of)
    return Plan(hire_id=h.hire_id, tenant_id=h.tenant_id, assignments=assignments,
                acknowledgments=acks, text=text)  # fmt: skip


def render_plan(h: Hire, assignments: list[Assignment], acks: list[AckStatus], as_of: date) -> str:
    kind = "contractor" if h.kind == "CONTRACTOR" else "employee"
    start = "moved to" if h.moved else "joins"
    when = (h.moved or h.start).isoformat()
    lines = [f"Onboarding plan for {h.name}, {h.title}, who {start} {h.department} on {when} "
             f"as an {kind}; review date {as_of.isoformat()}."]  # fmt: skip
    for a in assignments:
        when = (
            f"was due {a.due.isoformat()} and is overdue"
            if a.due < as_of
            else f"is due {a.due.isoformat()}"
        )
        lines.append(f"Course {a.course_id} ({a.title}) {when}, {a.reason}.")
    if not assignments:
        lines.append("No courses are outstanding.")
    for k in acks:
        title = f"{k.title} (version {k.version})"
        if k.status == "ACKNOWLEDGED":
            lines.append(f"The {title} is acknowledged.")
            continue
        text = {
            "PENDING": f"The {title} must be acknowledged by {k.due.isoformat()}.",
            "OVERDUE": f"The {title} acknowledgment was due {k.due.isoformat()} and is overdue.",
            "OUTDATED_VERSION": f"Only an earlier version of the {k.title} was acknowledged; "
            f"version {k.version} had to be acknowledged by {k.due.isoformat()}.",
        }[k.status]
        if k.escalate_to_manager:
            text += (
                f" It is more than {ESCALATE_AFTER_DAYS} days late, so it is escalated to "
                "the manager."
            )
        lines.append(text)
    return " ".join(lines)


def build_plans(data: OnboardingData) -> dict[str, Plan]:
    return {h.hire_id: build_plan(h, data) for h in data.hires}
