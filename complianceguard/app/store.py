"""SQLite persistence for cases, drafts and the audit log (stdlib `sqlite3`, no ORM).

- Every statement is parameterized; no SQL is built from request data.
- `audit_events` is append-only: the repository exposes no UPDATE or DELETE for it, and the
  hash chain is re-verified on load (tamper-evident, not tamper-proof; ADR-0013).
- The database lives in git-ignored `data/private/` by default; tests use `:memory:`.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from complianceguard.mcp.drafts import AssessmentDraft, RemediationDraft
from complianceguard.observability.audit import AuditEvent, AuditLog
from complianceguard.schemas.cases import AssessmentCase

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    body TEXT NOT NULL,
    as_of TEXT
);
CREATE TABLE IF NOT EXISTS case_runs (
    case_id TEXT NOT NULL,
    run_by TEXT NOT NULL,
    run_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    review_state TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS remediation_drafts (
    draft_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ticket_drafts (
    ticket_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    state TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_drafts (
    draft_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    state TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS access_reviews (
    review_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    state TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS onboarding_drafts (
    draft_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    state TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    sequence INTEGER PRIMARY KEY,
    body TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.executescript(SCHEMA)
        events = [
            AuditEvent.model_validate_json(row[0])
            for row in self._db.execute("SELECT body FROM audit_events ORDER BY sequence")
        ]
        # Refuses to start on a broken chain.
        self.audit = AuditLog.from_events(events, sink=self._persist_event)

    # --- audit (append-only) ----------------------------------------------------------------
    def _persist_event(self, event: AuditEvent) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO audit_events (sequence, body) VALUES (?, ?)",
                (event.sequence, event.model_dump_json()),
            )

    # --- cases ----------------------------------------------------------------------------------
    def add_case(self, case: AssessmentCase, as_of: str | None = None) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO cases (case_id, tenant_id, requested_by, body, as_of) "
                "VALUES (?, ?, ?, ?, ?)",
                (case.case_id, case.tenant_id, case.requested_by, case.model_dump_json(), as_of),
            )

    def get_case(self, case_id: str) -> tuple[AssessmentCase, str | None] | None:
        row = self._db.execute(
            "SELECT body, as_of FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        return (AssessmentCase.model_validate_json(row[0]), row[1]) if row else None

    def case_ids_for_tenant(self, tenant_id: str) -> list[str]:
        rows = self._db.execute(
            "SELECT case_id FROM cases WHERE tenant_id = ? ORDER BY case_id", (tenant_id,)
        )
        return [r[0] for r in rows]

    def list_cases(self, tenant_id: str) -> list[AssessmentCase]:
        rows = self._db.execute(
            "SELECT body FROM cases WHERE tenant_id = ? ORDER BY case_id", (tenant_id,)
        )
        return [AssessmentCase.model_validate_json(r[0]) for r in rows]

    def record_run(self, case_id: str, run_by: str, run_at: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO case_runs (case_id, run_by, run_at) VALUES (?, ?, ?)",
                (case_id, run_by, run_at),
            )

    def conflicted_principals(self, case_id: str) -> frozenset[str]:
        """Principals who requested or ran the case (segregation of duties)."""
        found = self.get_case(case_id)
        runners = {r[0] for r in self._db.execute(
            "SELECT run_by FROM case_runs WHERE case_id = ?", (case_id,))}  # fmt: skip
        return frozenset(runners | ({found[0].requested_by} if found else set()))

    # --- drafts ---------------------------------------------------------------------------------
    def save_draft(self, draft: AssessmentDraft) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO drafts (draft_id, case_id, tenant_id, review_state, body) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(draft_id) DO UPDATE SET "
                "review_state = excluded.review_state, body = excluded.body",
                (
                    draft.draft_id,
                    draft.approval.case_id,
                    draft.approval.tenant_id,
                    draft.approval.state.value,
                    draft.model_dump_json(),
                ),
            )

    def get_draft(self, draft_id: str) -> AssessmentDraft | None:
        row = self._db.execute("SELECT body FROM drafts WHERE draft_id = ?", (draft_id,)).fetchone()
        return AssessmentDraft.model_validate_json(row[0]) if row else None

    def list_drafts(self, case_id: str) -> list[AssessmentDraft]:
        rows = self._db.execute(
            "SELECT body FROM drafts WHERE case_id = ? ORDER BY draft_id", (case_id,)
        )
        return [AssessmentDraft.model_validate_json(r[0]) for r in rows]

    def save_remediation(self, draft: RemediationDraft, case_id: str, tenant_id: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO remediation_drafts (draft_id, case_id, tenant_id, body) "
                "VALUES (?, ?, ?, ?)",
                (draft.draft_id, case_id, tenant_id, draft.model_dump_json()),
            )

    def list_remediations(self, case_id: str) -> list[RemediationDraft]:
        rows = self._db.execute(
            "SELECT body FROM remediation_drafts WHERE case_id = ? ORDER BY draft_id", (case_id,)
        )
        return [RemediationDraft.model_validate_json(r[0]) for r in rows]

    # --- UC2 monitoring tickets ------------------------------------------------------------------
    def save_ticket(self, ticket) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO ticket_drafts (ticket_id, tenant_id, state, body) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(ticket_id) DO UPDATE SET state = excluded.state, body = excluded.body",
                (ticket.ticket_id, ticket.tenant_id, ticket.state, ticket.model_dump_json()),
            )

    def get_ticket(self, ticket_id: str):
        from complianceguard.monitoring.models import TicketDraft

        row = self._db.execute(
            "SELECT body FROM ticket_drafts WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        return TicketDraft.model_validate_json(row[0]) if row else None

    def list_tickets(self, tenant_id: str) -> list:
        from complianceguard.monitoring.models import TicketDraft

        rows = self._db.execute(
            "SELECT body FROM ticket_drafts WHERE tenant_id = ? ORDER BY ticket_id", (tenant_id,)
        )
        return [TicketDraft.model_validate_json(r[0]) for r in rows]

    # --- UC6 access reviews ----------------------------------------------------------------------
    def save_access_review(self, item) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO access_reviews (review_id, tenant_id, state, body) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(review_id) DO UPDATE SET state = excluded.state, body = excluded.body",
                (item.review_id, item.tenant_id, item.state, item.model_dump_json()),
            )

    def get_access_review(self, review_id: str):
        from complianceguard.access.models import AccessReviewItem

        row = self._db.execute(
            "SELECT body FROM access_reviews WHERE review_id = ?", (review_id,)
        ).fetchone()
        return AccessReviewItem.model_validate_json(row[0]) if row else None

    def list_access_reviews(self, tenant_id: str) -> list:
        from complianceguard.access.models import AccessReviewItem

        rows = self._db.execute(
            "SELECT body FROM access_reviews WHERE tenant_id = ? ORDER BY review_id", (tenant_id,)
        )
        return [AccessReviewItem.model_validate_json(r[0]) for r in rows]

    # --- UC7 onboarding drafts -------------------------------------------------------------------
    def save_onboarding(self, draft) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO onboarding_drafts (draft_id, tenant_id, state, body) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(draft_id) DO UPDATE SET state = excluded.state, body = excluded.body",
                (draft.draft_id, draft.tenant_id, draft.state, draft.model_dump_json()),
            )

    def get_onboarding(self, draft_id: str):
        from complianceguard.onboarding.models import OnboardingDraft

        row = self._db.execute(
            "SELECT body FROM onboarding_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return OnboardingDraft.model_validate_json(row[0]) if row else None

    def list_onboarding(self, tenant_id: str) -> list:
        from complianceguard.onboarding.models import OnboardingDraft

        rows = self._db.execute(
            "SELECT body FROM onboarding_drafts WHERE tenant_id = ? ORDER BY draft_id", (tenant_id,)
        )
        return [OnboardingDraft.model_validate_json(r[0]) for r in rows]

    # --- UC4 system documents -------------------------------------------------------------------
    def save_document(self, draft) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO document_drafts (draft_id, tenant_id, state, body) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(draft_id) DO UPDATE SET state = excluded.state, body = excluded.body",
                (draft.draft_id, draft.tenant_id, draft.state, draft.model_dump_json()),
            )

    def get_document(self, draft_id: str):
        from complianceguard.documents.models import PackageDraft

        row = self._db.execute(
            "SELECT body FROM document_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        return PackageDraft.model_validate_json(row[0]) if row else None

    def list_documents(self, tenant_id: str) -> list:
        from complianceguard.documents.models import PackageDraft

        rows = self._db.execute(
            "SELECT body FROM document_drafts WHERE tenant_id = ? ORDER BY draft_id", (tenant_id,)
        )
        return [PackageDraft.model_validate_json(r[0]) for r in rows]

    def review_state_snapshot(self) -> dict[str, tuple[str, str]]:
        """draft_id -> (review_state, proposed status); used by state-diff tests."""
        out = {}
        for draft_id, body in self._db.execute("SELECT draft_id, body FROM drafts"):
            d = AssessmentDraft.model_validate_json(body)
            out[draft_id] = (d.approval.state.value, d.finding.status.value)
        return out
