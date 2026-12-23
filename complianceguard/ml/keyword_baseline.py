"""Keyword-rules categorizer: the deterministic baseline the ML model must beat.

Written from general compliance vocabulary before held-out evaluation and not tuned on
calibration data. Precedence: no control vocabulary -> NOT_RELEVANT; otherwise
in-progress cues > gap cues > implemented cues; no cue -> NOT_RELEVANT.
"""

from __future__ import annotations

import re

from complianceguard.ml.categories import ControlLabel, EvidenceCategory, Prediction

MODEL_VERSION = "keyword-v1"

CONTROL_PATTERNS: dict[ControlLabel, re.Pattern[str]] = {
    ControlLabel.MFA: re.compile(
        r"\b(mfa|multi-?factor|two-?factor|2fa|second factor|two-step|authenticator|"
        r"hardware token|conditional access)\b",
        re.IGNORECASE,
    ),
    ControlLabel.AUDIT_LOGGING: re.compile(
        r"\b(audit log(s|ging)?|log retention|retention|siem|security event logs?|"
        r"log forwarder|audit polic(y|ies)|event types?)\b",
        re.IGNORECASE,
    ),
    ControlLabel.TRACEABILITY: re.compile(
        r"\b(shared (account|login)s?|common login|generic .{0,10}account|unique user|"
        r"user id|individual accounts?|named accounts?|traceab\w*|accountability)\b",
        re.IGNORECASE,
    ),
}
IN_PROGRESS = re.compile(
    r"\b(in progress|underway|scheduled|planned|rollout|pilot|pending|migrating|working on|"
    r"milestone|target|next (sprint|release|maintenance window)|kicked off|approved)\b",
    re.IGNORECASE,
)
GAP = re.compile(
    r"\b(exempt|without|not enforced|not configured|not defined|disabled|turned off|failing|"
    r"only retained|below|lacks|missing|cannot|can't|don't|isn't|password[- ]only|"
    r"single-factor|anonymous|no audit records)\b",
    re.IGNORECASE,
)
IMPLEMENTED = re.compile(
    r"\b(enabled|enforce[sd]?|configured|requires?|required|mandatory|verified|confirmed|"
    r"removed|retired|replaced|retained|present|include[sd]?)\b",
    re.IGNORECASE,
)


class KeywordCategorizer:
    name = MODEL_VERSION

    def predict(self, texts: list[str]) -> list[Prediction]:
        return [self._one(text) for text in texts]

    @staticmethod
    def _one(text: str) -> Prediction:
        hits = {c: len(p.findall(text)) for c, p in CONTROL_PATTERNS.items()}
        best = max(hits, key=lambda c: hits[c])
        if hits[best] == 0:
            return Prediction(EvidenceCategory.NOT_RELEVANT, ControlLabel.NONE, 1.0, 1.0)
        if IN_PROGRESS.search(text):
            category = EvidenceCategory.REMEDIATION_IN_PROGRESS
        elif GAP.search(text):
            category = EvidenceCategory.GAP_REPORTED
        elif IMPLEMENTED.search(text):
            category = EvidenceCategory.IMPLEMENTED_CLAIM
        else:
            return Prediction(EvidenceCategory.NOT_RELEVANT, ControlLabel.NONE, 1.0, 1.0)
        return Prediction(category, best, 1.0, 1.0)
