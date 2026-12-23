"""Deterministic UC6 flag rules. Pure functions: the same data and review date always give the
same flags. Parameters:
- LEAVER: Orion's deprovisioning rule (disable within 24 hours of the HR termination date).
- MOVER: access of the previous department not recertified since the move, 30 days after it
  (Orion's access-review rule removes unreviewed access after 30 days).
- DORMANT_PRIVILEGED: privileged access unused for more than 90 days. 90 is a program parameter,
  not policy text (docs/assumptions.md).
- SOD_CONFLICT: one person holds both roles of a listed pair.
"""

from __future__ import annotations

from datetime import date

from complianceguard.access.models import AccessData, Entitlement, Flag, FlagKind, Person, Source

LEAVER_GRACE_DAYS = 1  # 24 hours after the termination date
MOVER_GRACE_DAYS = 30
DORMANT_DAYS = 90

# What a recommendation may be, per flag kind (enforced by code after the agent).
ALLOWED: dict[FlagKind, frozenset[str]] = {
    "LEAVER": frozenset({"REVOKE_REQUEST", "NEEDS_INFO"}),
    "SOD_CONFLICT": frozenset({"REVOKE_REQUEST", "NEEDS_INFO"}),
    "MOVER": frozenset({"REVOKE_REQUEST", "KEEP", "NEEDS_INFO"}),
    "DORMANT_PRIVILEGED": frozenset({"REVOKE_REQUEST", "KEEP", "NEEDS_INFO"}),
}

RULE_TEXTS = {
    "rule:LEAVER": "Leaver rule: accounts of departing employees and contractors must be "
    "disabled within 24 hours of the termination date recorded by HR.",
    "rule:MOVER": "Mover rule: access that belongs to a person's previous department and has "
    "not been recertified since the department change is flagged 30 days after the change, "
    "because unreviewed access is removed after 30 days.",
    "rule:DORMANT_PRIVILEGED": "Dormant privileged access rule: privileged access with no "
    "recorded use for more than 90 days is flagged for review. The 90-day period is a review "
    "parameter of this program, not policy text.",
}


def rule_sources(data: AccessData) -> dict[str, Source]:
    out = {sid: Source(source_id=sid, kind="rule", text=t) for sid, t in RULE_TEXTS.items()}
    for r in data.sod_rules:
        sid = f"rule:SOD:{r.rule_id}"
        text = (
            f"Segregation of duties rule {r.rule_id}: one person may not hold both "
            f"{r.roles[0]} and {r.roles[1]} on {r.system}, because {r.reason}."
        )
        out[sid] = Source(source_id=sid, kind="rule", text=text)
    return out


def _ent(e: Entitlement) -> str:
    return f"{e.entitlement_id} ({e.system} {e.role})"


def _days(as_of: date, d: date) -> int:
    return (as_of - d).days


def flag_access(data: AccessData) -> list[Flag]:
    as_of = data.as_of
    active: dict[str, list[Entitlement]] = {}
    for e in data.entitlements:
        if e.status == "ACTIVE":
            active.setdefault(e.person_id, []).append(e)
    flags: list[Flag] = []

    def add(kind: FlagKind, p: Person, ents: list[Entitlement], rule_id: str, text: str) -> None:
        suffix = p.person_id if kind in ("LEAVER", "MOVER") else ents[0].entitlement_id
        if kind == "SOD_CONFLICT":
            suffix = f"{p.person_id}-{rule_id.rsplit(':', 1)[1]}"
        flags.append(
            Flag(
                flag_id=f"{kind}-{suffix}",
                tenant_id=p.tenant_id,
                kind=kind,
                person_id=p.person_id,
                entitlement_ids=[e.entitlement_id for e in ents],
                rule_id=rule_id,
                text=text,
            )
        )

    for p in data.people:
        ents = sorted(active.get(p.person_id, []), key=lambda e: e.entitlement_id)
        if not ents:
            continue
        who = f"{p.name} ({p.department}, {p.title})"
        if p.employment == "TERMINATED":
            if p.terminated and _days(as_of, p.terminated) > LEAVER_GRACE_DAYS:
                n = _days(as_of, p.terminated)
                add("LEAVER", p, ents, "rule:LEAVER",
                    f"{who} was terminated on {p.terminated.isoformat()} according to HR, {n} "
                    f"days before the review date {as_of.isoformat()}. Accounts still active: "
                    f"{', '.join(_ent(e) for e in ents)}.")  # fmt: skip
            continue  # a leaver's other risks are covered by the leaver flag
        if p.moved and p.previous_department and _days(as_of, p.moved) > MOVER_GRACE_DAYS:
            stale = [
                e for e in ents
                if e.department == p.previous_department
                and e.granted < p.moved
                and (e.recertified is None or e.recertified < p.moved)
            ]  # fmt: skip
            if stale:
                n = _days(as_of, p.moved)
                add("MOVER", p, stale, "rule:MOVER",
                    f"{who} moved from {p.previous_department} on {p.moved.isoformat()}, {n} "
                    f"days before the review date {as_of.isoformat()}, and still holds "
                    f"{p.previous_department} access not recertified since the move: "
                    f"{', '.join(_ent(e) for e in stale)}.")  # fmt: skip
        for e in ents:
            if not e.privileged:
                continue
            last = e.last_used or e.granted
            n = _days(as_of, last)
            if n > DORMANT_DAYS:
                used = (
                    f"last used on {e.last_used.isoformat()}"
                    if e.last_used
                    else f"never used since it was granted on {e.granted.isoformat()}"
                )
                add("DORMANT_PRIVILEGED", p, [e], "rule:DORMANT_PRIVILEGED",
                    f"{who} holds privileged access {_ent(e)}, {used}: {n} days before the "
                    f"review date {as_of.isoformat()}.")  # fmt: skip
        held = {(e.system, e.role): e for e in ents}
        for r in data.sod_rules:
            a, b = held.get((r.system, r.roles[0])), held.get((r.system, r.roles[1]))
            if a and b:
                add("SOD_CONFLICT", p, [a, b], f"rule:SOD:{r.rule_id}",
                    f"{who} holds both {_ent(a)}, which belongs to {a.department}, and "
                    f"{_ent(b)}, which belongs to {b.department}.")  # fmt: skip
    return flags


def person_text(p: Person) -> str:
    parts = [f"Person {p.person_id}: {p.name}, {p.title} in {p.department}"]
    if p.manager_id:
        parts.append(f"manager {p.manager_id}")
    if p.employment == "TERMINATED" and p.terminated:
        parts.append(f"terminated on {p.terminated.isoformat()}")
    else:
        parts.append("employed")
    if p.moved and p.previous_department:
        parts.append(f"moved from {p.previous_department} on {p.moved.isoformat()}")
    text = ", ".join(parts) + "."
    return text + (f" Note: {p.note}" if p.note else "")


def entitlement_text(e: Entitlement) -> str:
    used = f"last used {e.last_used.isoformat()}" if e.last_used else "no recorded use"
    recert = f"recertified {e.recertified.isoformat()}" if e.recertified else "never recertified"
    text = (
        f"Entitlement {e.entitlement_id}: {e.system} role {e.role} "
        f"({'privileged' if e.privileged else 'not privileged'}), belongs to {e.department}; "
        f"granted {e.granted.isoformat()}, {used}, {e.status.lower()}, {recert}."
    )
    return text + (f" Note: {e.note}" if e.note else "")
