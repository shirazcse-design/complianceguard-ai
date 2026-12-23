"""Append-only, hash-chained audit log.

Each event stores the SHA-256 of its canonical content plus the previous event's hash, so
any in-place edit, deletion or reordering is detected by `verify()`.

The chain is tamper-EVIDENT, not tamper-PROOF: someone with write access to the storage can
rewrite the entire chain consistently. Tamper resistance requires anchoring the head hash
outside the writer's control (e.g. WORM/immutable storage or periodically signed digests),
which is planned for the persistent store and not provided by this in-memory implementation.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import Field

from complianceguard.observability.redaction import redact
from complianceguard.schemas.common import StrictModel, utcnow

GENESIS_HASH = "0" * 64


class AuditOutcome(StrEnum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class AuditEvent(StrictModel):
    sequence: int = Field(ge=0)
    event_id: str
    timestamp: datetime
    tenant_id: str
    case_id: str | None
    actor_id: str
    actor_role: str
    action: str
    outcome: AuditOutcome
    details: dict[str, Any] = {}
    prev_hash: str
    hash: str


class AuditIntegrityError(RuntimeError):
    pass


def _compute_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLog:
    """In-memory append-only audit log. No update or delete operations are exposed."""

    def __init__(self, sink: Callable[[AuditEvent], None] | None = None) -> None:
        self._events: list[AuditEvent] = []
        self._sink = sink  # e.g. append-only persistence; called after each append

    @classmethod
    def from_events(
        cls, events: Iterable[AuditEvent], sink: Callable[[AuditEvent], None] | None = None
    ) -> AuditLog:
        """Rebuild a log from persisted events, refusing a broken chain."""
        log = cls(sink=sink)
        log._events = list(events)
        log.verify()
        return log

    def append(
        self,
        *,
        tenant_id: str,
        case_id: str | None,
        actor_id: str,
        actor_role: str,
        action: str,
        outcome: AuditOutcome,
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        prev_hash = self._events[-1].hash if self._events else GENESIS_HASH
        payload: dict[str, Any] = {
            "sequence": len(self._events),
            "event_id": f"audit-{uuid4().hex}",
            "timestamp": utcnow(),
            "tenant_id": tenant_id,
            "case_id": case_id,
            "actor_id": actor_id,
            "actor_role": actor_role,
            "action": action,
            "outcome": outcome,
            "details": redact(details or {}),
            "prev_hash": prev_hash,
        }
        event = AuditEvent(**payload, hash=_compute_hash(payload))
        self._events.append(event)
        if self._sink is not None:
            self._sink(event)
        return event

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def verify(self) -> None:
        """Raise AuditIntegrityError if any event was altered, removed or reordered."""
        verify_chain(self._events)


def verify_chain(events: list[AuditEvent] | tuple[AuditEvent, ...]) -> None:
    prev_hash = GENESIS_HASH
    for index, event in enumerate(events):
        if event.sequence != index:
            raise AuditIntegrityError(f"sequence gap at position {index}")
        if event.prev_hash != prev_hash:
            raise AuditIntegrityError(f"broken chain at sequence {index}")
        payload = event.model_dump(exclude={"hash"})
        if _compute_hash(payload) != event.hash:
            raise AuditIntegrityError(f"content hash mismatch at sequence {index}")
        prev_hash = event.hash
