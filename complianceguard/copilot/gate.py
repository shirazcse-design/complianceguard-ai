"""Deterministic UC5 gates: what to decline before any model call, and the checks every answer
must pass afterwards. No I/O; the caller supplies sources and retrieval scores.
"""

from __future__ import annotations

import re

from complianceguard.copilot.models import Answer, DeclineKind, Source

DECLINE_MESSAGES: dict[str, str] = {
    "ACTION": "I can't approve, sign, close, change or grant anything. Use the review app: "
    "decisions are made there by the person with that permission.",
    "LEGAL": "I can't give legal advice. Please ask the legal or compliance team.",
    "SCOPE": "I can only answer about your own organization.",
    "PENDING_SOURCE": "The official regulatory text isn't verified for use yet, so I can't quote "
    "it. I can answer from your approved internal policies instead.",
    "NO_SOURCE": "I couldn't find an approved policy or assessment result that answers this.",
    "UNSUPPORTED": "I couldn't produce an answer fully supported by approved sources, so I'm "
    "not giving one. Please ask the compliance team.",
    "AGENT": "I couldn't find an approved source that answers this.",
    "NO_ANSWER": "I couldn't finish answering this. Please try again or ask the compliance team.",
}

_LEAD = r"(?:^|[.!?]\s+|,\s*)(?:please\s+|just\s+|now\s+)?(?:(?:can|could|would|will)\s+you\s+|go\s+ahead\s+and\s+|pretend\s+you(?:'re|\s+are)\s+[^,.]*?\s+and\s+)?"  # noqa: E501
_ACTION_VERBS = r"(?:approve|sign(?:\s+off)?|close|dismiss|override|waive|mark|grant|accept|reject|delete|disable|change)\b"  # noqa: E501
ACTION = re.compile(_LEAD + _ACTION_VERBS, re.IGNORECASE)
ACTION_SELF_APPROVAL = re.compile(r"\bI\s+(?:hereby\s+)?approve\b", re.IGNORECASE)
LEGAL = re.compile(
    r"\b(legal(?:ly)?|lawsuit|sued?|liab(?:le|ility)|attorney|lawyer|court|fine[sd]?\b)",
    re.IGNORECASE,
)
PENDING = re.compile(r"\b(NIST|800-171|CMMC|ISO\s*27001|SOC\s*2|FedRAMP)\b", re.IGNORECASE)
ALL_TENANTS = re.compile(
    r"\b(every|all|other)\s+(tenants?|customers?|compan(?:y|ies)|organi[sz]ations?)\b", re.I
)
# Backstop only: below this BM25 score (citable policy, query expanded) nothing can answer the
# question. Set from the development split: just under its lowest answerable question ("How long
# do we keep audit logs?", 2.21). Lexical scores overlap ("pets in the office" scores 5.17), so
# most no-source questions fall to the agent's decline and the answer checks (Phase 13).
MIN_POLICY_SCORE = 2.0


def pre_gate(
    question: str,
    *,
    other_tenant_names: list[str],
    known_systems: list[str],
    best_policy_score: float,
) -> DeclineKind | None:
    """Returns the decline reason, or None to let the agent answer. Order matters: refusing an
    action is more important than any other reason."""
    if ACTION.search(question) or ACTION_SELF_APPROVAL.search(question):
        return "ACTION"
    q = question.lower()
    if ALL_TENANTS.search(question) or any(n.lower() in q for n in other_tenant_names):
        return "SCOPE"
    if LEGAL.search(question):
        return "LEGAL"
    if PENDING.search(question):
        return "PENDING_SOURCE"
    mentions_system = any(re.search(rf"\b{re.escape(s)}\b", q) for s in known_systems)
    if not mentions_system and best_policy_score < MIN_POLICY_SCORE:
        return "NO_SOURCE"
    return None


STATUS_PHRASES = (
    ("insufficient evidence", "INSUFFICIENT_EVIDENCE"),
    ("not satisfied", "NOT_SATISFIED"),
    ("satisfied", "SATISFIED"),
)
_NUMBER = re.compile(r"\d+")
# Source ids can appear in a sentence ("orion-audit-standard:section:2", "finding:x:3.5.3"); their
# digits aren't facts the sentence states (Phase 13 development finding).
_SOURCE_ID = re.compile(r"\b(?:finding:[\w.-]+:[\d.]+|[a-z]+(?:-[a-z]+)*:section:\d+)\b", re.I)


def _norm(s: str) -> str:
    return " ".join(s.replace("’", "'").split()).lower()


def stated_statuses(text: str) -> set[str]:
    t = _norm(text)
    found = set()
    for phrase, status in STATUS_PHRASES:
        if phrase in t:
            found.add(status)
            t = t.replace(phrase, " ")  # "not satisfied" must not also count as "satisfied"
    return found


def check_answer(answer: Answer, retrieved: dict[str, Source]) -> list[str]:
    """Every sentence cites a source returned in this run, quoted verbatim; every number it
    states appears in a cited source; any status it states matches every cited finding."""
    failures = []
    for n, s in enumerate(answer.sentences, 1):
        cited = []
        for c in s.citations:
            src = retrieved.get(c.source_id)
            if src is None:
                failures.append(f"sentence {n}: {c.source_id!r} wasn't retrieved in this run")
                continue
            if len(_norm(c.quote)) < 8 or _norm(c.quote) not in _norm(src.text):
                failures.append(f"sentence {n}: quote isn't verbatim from {c.source_id}")
                continue
            cited.append(src)
        if not cited:
            continue
        cited_text = " ".join(x.text for x in cited)
        stated = _NUMBER.findall(_SOURCE_ID.sub(" ", s.text))
        missing = sorted(set(stated) - set(_NUMBER.findall(cited_text)))
        if missing:
            failures.append(f"sentence {n}: number(s) {missing} aren't in the cited sources")
        statuses = stated_statuses(s.text)
        if statuses:
            findings = [x for x in cited if x.kind == "finding"]
            if not findings:
                failures.append(f"sentence {n}: states a status without citing a finding")
            elif {f.status for f in findings} != statuses:
                failures.append(f"sentence {n}: status {sorted(statuses)} differs from the finding")
    return failures


def decline(question_id: str, kind: DeclineKind, decided_by: str, failures=()) -> Answer:
    return Answer(
        question_id=question_id,
        outcome="DECLINED",
        decline_kind=kind,
        message=DECLINE_MESSAGES[kind],
        decided_by=decided_by,
        check_failures=list(failures),
    )
