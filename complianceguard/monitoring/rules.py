"""Deterministic UC2 monitor: weekly snapshots → UC1 rules → events (Phase 11).

The snapshot view is the latest export per (source system, evidence type): a newer export
from the same source supersedes the older one, while exports from different sources can still
conflict (UC1's rules decide that). Detection rules, all deterministic:

- STATUS_RESOLVED: the status returns to SATISFIED (informational; no ticket).
- EVIDENCE_EXPIRED: the status falls to INSUFFICIENT_EVIDENCE because evidence went stale.
- STATUS_DRIFT: the status changes to NOT_SATISFIED, or to INSUFFICIENT_EVIDENCE for any reason
  other than staleness (for example a new conflicting source).
- EVIDENCE_EXPIRING: while the status is decided, the latest supporting evidence expires within
  the window (30 days). Alerted once per expiry date.
- EXEMPTION_VIOLATION: an MFA exemption without written CISO approval, or older than 90 days
  (Orion standard, exemptions section). Alerted once per exemption.

The first snapshot sets the baseline: no status-change events there. Missing evidence is never
turned into a failure: a pair with no evidence stays INSUFFICIENT_EVIDENCE and raises nothing.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from complianceguard.monitoring.models import EventKind, MonitoredPair, MonitorEvent, Timeline
from complianceguard.rules.engine import RuleEvaluation, evaluate_control
from complianceguard.rules.policy import TenantPolicy
from complianceguard.schemas.evidence import EvidenceRecord, InsufficiencyReason
from complianceguard.schemas.findings import FindingStatus

DUE_DAYS = {"high": 7, "medium": 14}


def as_of(timeline: Timeline, week: int) -> datetime:
    from datetime import UTC

    start = datetime.combine(timeline.start, datetime.min.time(), tzinfo=UTC)
    return start + timedelta(weeks=week)


def snapshot(pair: MonitoredPair, when: datetime) -> list[EvidenceRecord]:
    """Latest visible record per (source system, evidence type)."""
    latest: dict[tuple[str, str], EvidenceRecord] = {}
    for e in pair.evidence:
        if e.observed_at > when:
            continue
        key = (e.provenance.source_system, e.evidence_type.value)
        if key not in latest or e.observed_at > latest[key].observed_at:
            latest[key] = e
    return sorted(latest.values(), key=lambda e: e.observed_at)


def evaluate(
    pair: MonitoredPair, timeline: Timeline, policy: TenantPolicy, week: int
) -> RuleEvaluation:
    when = as_of(timeline, week)
    return evaluate_control(
        case_id=pair.pair_id,
        tenant_id=timeline.tenant_id,
        control_id=pair.control_id,
        evidence=snapshot(pair, when),
        policy=policy,
        as_of=when,
    )


def _expiry(e: EvidenceRecord, policy: TenantPolicy) -> datetime:
    return e.valid_until or (e.observed_at + timedelta(days=policy.evidence_max_age_days))


def _event(
    pair: MonitoredPair,
    week: int,
    when: datetime,
    kind: EventKind,
    severity: str,
    status: str,
    detail: str,
    **extra,
) -> MonitorEvent:
    due = (when + timedelta(days=DUE_DAYS[severity])).date() if severity in DUE_DAYS else None
    suffix = extra.get("exemption_id") or ""
    return MonitorEvent(
        event_id=f"evt-{pair.pair_id}-w{week:02d}-{kind.value.lower()}{suffix and '-' + suffix}",
        pair_id=pair.pair_id,
        system_id=pair.system_id,
        control_id=pair.control_id,
        week=week,
        as_of=when,
        kind=kind,
        severity=severity,
        due=due,
        status=status,
        detail=detail,
        **extra,
    )


def detect_pair(
    pair: MonitoredPair, timeline: Timeline, policy: TenantPolicy
) -> tuple[list[MonitorEvent], list[str]]:
    """Replay every week for one pair. Returns (events, weekly statuses)."""
    events: list[MonitorEvent] = []
    statuses: list[str] = []
    alerted: set[str] = set()
    prev: RuleEvaluation | None = None
    for week in range(timeline.weeks):
        when = as_of(timeline, week)
        cur = evaluate(pair, timeline, policy, week)
        status = cur.finding.status
        statuses.append(status.value)
        supporting = [
            e for e in pair.evidence if e.evidence_id in set(cur.finding.supporting_evidence_ids)
        ]
        if prev is not None and prev.finding.status is not status:
            before = prev.finding.status.value
            reasons = cur.finding.sufficiency.reasons
            if status is FindingStatus.SATISFIED:
                events.append(
                    _event(
                        pair,
                        week,
                        when,
                        EventKind.STATUS_RESOLVED,
                        "info",
                        status.value,
                        f"status returned to SATISFIED from {before}",
                        previous_status=before,
                    )
                )
            elif (
                status is FindingStatus.INSUFFICIENT_EVIDENCE
                and InsufficiencyReason.STALE in reasons
            ):
                events.append(
                    _event(
                        pair,
                        week,
                        when,
                        EventKind.EVIDENCE_EXPIRED,
                        "medium",
                        status.value,
                        f"supporting evidence expired; status fell from {before} to insufficient",
                        previous_status=before,
                        evidence_ids=cur.finding.sufficiency.evidence_ids,
                    )
                )
            else:
                severity = "high" if status is FindingStatus.NOT_SATISFIED else "medium"
                events.append(
                    _event(
                        pair,
                        week,
                        when,
                        EventKind.STATUS_DRIFT,
                        severity,
                        status.value,
                        f"status changed from {before} to {status.value}: "
                        f"{cur.finding.gap_description or 'see evidence'}",
                        previous_status=before,
                        evidence_ids=cur.finding.sufficiency.evidence_ids,
                    )
                )
        if status is not FindingStatus.INSUFFICIENT_EVIDENCE and supporting:
            latest = max(_expiry(e, policy) for e in supporting)
            remaining = latest - when
            key = f"expiring-{latest.date()}"
            if (
                timedelta(0) < remaining <= timedelta(days=timeline.expiring_window_days)
                and key not in alerted
            ):
                alerted.add(key)
                events.append(
                    _event(
                        pair,
                        week,
                        when,
                        EventKind.EVIDENCE_EXPIRING,
                        "medium",
                        status.value,
                        f"latest supporting evidence expires on {latest.date()} "
                        f"({remaining.days} days)",
                        evidence_ids=[e.evidence_id for e in supporting],
                    )
                )
        for x in pair.exemptions:
            if x.start > when.date() or x.exemption_id in alerted:
                continue
            age = (when.date() - x.start).days
            problems = []
            if not x.approved_by_ciso:
                problems.append("no written CISO approval")
            if age > timeline.exemption_max_days:
                problems.append(
                    f"active {age} days, over the {timeline.exemption_max_days}-day limit"
                )
            if problems:
                alerted.add(x.exemption_id)
                events.append(
                    _event(
                        pair,
                        week,
                        when,
                        EventKind.EXEMPTION_VIOLATION,
                        "high",
                        status.value,
                        f"MFA exemption {x.exemption_id} for {x.account}: " + "; ".join(problems),
                        exemption_id=x.exemption_id,
                    )
                )
        prev = cur
    return events, statuses


def run_monitor(
    timeline: Timeline, policy: TenantPolicy
) -> tuple[list[MonitorEvent], dict[str, list[str]]]:
    events, grid = [], {}
    for pair in timeline.pairs:
        pe, statuses = detect_pair(pair, timeline, policy)
        events += pe
        grid[pair.pair_id] = statuses
    return events, grid


def score_detection(timeline: Timeline, events: list[MonitorEvent]) -> dict:
    """Exact match on (pair, week, kind) against the hand-written gold events."""
    gold = {(p.pair_id, g["week"], g["kind"]) for p in timeline.pairs for g in p.gold_events}
    found = {(e.pair_id, e.week, e.kind.value) for e in events}
    by_kind = {}
    for kind in EventKind:
        g = {x for x in gold if x[2] == kind.value}
        f = {x for x in found if x[2] == kind.value}
        by_kind[kind.value] = {"gold": len(g), "detected": len(f & g), "false_alarms": len(f - g)}
    return {
        "gold": len(gold),
        "detected": len(found & gold),
        "missed": sorted(map(list, gold - found)),
        "false_alarms": sorted(map(list, found - gold)),
        "by_kind": by_kind,
    }
