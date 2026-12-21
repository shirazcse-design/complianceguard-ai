"""Proposal records and the approval audit trail (deterministic; no model involvement).

State machine:
    PROPOSED --record_sandbox--> SANDBOX_EVALUATED --approve--> APPROVED --apply--> APPLIED
    SANDBOX_EVALUATED --reject--> REJECTED
    APPLIED --rollback--> ROLLED_BACK

Guards (tested):
- Automation may only `propose` and `record_sandbox`. `approve`, `reject`, `apply` and `rollback`
  need a named human who is not the proposer and not an automation identity.
- A proposal can only change fields of `data/eval/active_versions.json` (prompt and evaluator
  pointers). It can't touch permissions, locked tests, gates or data; the schema enforces it.
- `apply` checks that the current pointers still equal the proposal's `previous` values.
- Every event is appended to a hash-chained log (tamper-evident, not tamper-proof).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from complianceguard.active_versions import ACTIVE_PATH, ActiveVersions, load_active, save_active
from complianceguard.improve.models import (
    ApprovalAction,
    ApprovalEvent,
    ImprovementProposal,
    ProposalState,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
IMPROVEMENTS_DIR = REPO_ROOT / "docs/improvements"
AUTOMATION_ACTORS = frozenset({"claude-code", "automation", "improvement-loop", "agent-uc1"})
CHANGEABLE_FIELDS = frozenset(set(ActiveVersions.model_fields) - {"note"})
GENESIS = "0" * 64
HUMAN_ONLY: frozenset[ApprovalAction] = frozenset({"approve", "reject", "apply", "rollback"})
TRANSITIONS: dict[ApprovalAction, tuple[set[ProposalState], ProposalState]] = {
    "record_sandbox": ({ProposalState.PROPOSED, ProposalState.SANDBOX_EVALUATED},
                       ProposalState.SANDBOX_EVALUATED),
    "approve": ({ProposalState.SANDBOX_EVALUATED}, ProposalState.APPROVED),
    "reject": ({ProposalState.SANDBOX_EVALUATED, ProposalState.PROPOSED}, ProposalState.REJECTED),
    "apply": ({ProposalState.APPROVED}, ProposalState.APPLIED),
    "rollback": ({ProposalState.APPLIED}, ProposalState.ROLLED_BACK),
}  # fmt: skip


class LoopError(RuntimeError):
    pass


class ProposalStore:
    def __init__(self, root: Path = IMPROVEMENTS_DIR, active_path: Path = ACTIVE_PATH) -> None:
        self.root, self.active_path = root, active_path
        self.log_path = root / "approvals.jsonl"

    # --- records -----------------------------------------------------------------------------
    def path(self, proposal_id: str) -> Path:
        return self.root / f"{proposal_id}.json"

    def load(self, proposal_id: str) -> ImprovementProposal:
        return ImprovementProposal.model_validate_json(self.path(proposal_id).read_text())

    def _save(self, p: ImprovementProposal) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path(p.proposal_id).write_text(p.model_dump_json(indent=2) + "\n")

    def events(self) -> list[ApprovalEvent]:
        if not self.log_path.exists():
            return []
        return [
            ApprovalEvent.model_validate_json(x) for x in self.log_path.read_text().splitlines()
        ]

    def verify_chain(self) -> bool:
        prev = GENESIS
        for i, e in enumerate(self.events()):
            body = e.model_dump(exclude={"hash"})
            if e.sequence != i or e.prev_hash != prev or e.hash != _hash(body):
                return False
            prev = e.hash
        return True

    def _append(
        self, p: ImprovementProposal, action: ApprovalAction, actor: str, note: str
    ) -> None:
        if not self.verify_chain():
            raise LoopError("approval log failed hash-chain verification; refusing to append")
        events = self.events()
        body = {
            "sequence": len(events), "proposal_id": p.proposal_id, "action": action,
            "actor": actor, "actor_kind": "automation" if actor in AUTOMATION_ACTORS else "human",
            "at": datetime.now(UTC).isoformat(timespec="seconds"), "note": note[:1000],
            "payload_sha256": hashlib.sha256(p.model_dump_json().encode()).hexdigest(),
            "prev_hash": events[-1].hash if events else GENESIS,
        }  # fmt: skip
        event = ApprovalEvent(**body, hash=_hash(body))
        with self.log_path.open("a") as fh:
            fh.write(event.model_dump_json() + "\n")

    # --- actions -------------------------------------------------------------------------------
    def propose(self, p: ImprovementProposal) -> ImprovementProposal:
        if self.path(p.proposal_id).exists():
            raise LoopError(f"{p.proposal_id} already exists")
        bad = set(p.change) - CHANGEABLE_FIELDS
        if bad or set(p.previous) != set(p.change):
            raise LoopError(
                f"a proposal may only change active-version pointers, not {sorted(bad)}"
            )
        ActiveVersions.model_validate({**load_active(self.active_path).model_dump(), **p.change})
        p = p.model_copy(update={"state": ProposalState.PROPOSED, "results": None,
                                 "criteria_met": None})  # fmt: skip
        self._save(p)
        self._append(p, "propose", p.proposed_by, p.hypothesis)
        return p

    def transition(self, proposal_id: str, action: ApprovalAction, actor: str, note: str = "",
                   **updates) -> ImprovementProposal:  # fmt: skip
        p = self.load(proposal_id)
        allowed_from, to_state = TRANSITIONS[action]
        if p.state not in allowed_from:
            raise LoopError(f"{action} is not allowed from {p.state}")
        if action in HUMAN_ONLY:
            if not actor or actor in AUTOMATION_ACTORS:
                raise LoopError(f"{action} requires a named human, not an automation identity")
            if actor == p.proposed_by:
                raise LoopError("the proposer can't decide or apply their own proposal")
            if action in ("approve", "reject") and not note.strip():
                raise LoopError(f"{action} requires a note")
        if action == "apply":
            current = load_active(self.active_path).model_dump()
            drift = {k: current[k] for k, v in p.previous.items() if current[k] != v}
            if drift:
                raise LoopError(f"active versions changed since the proposal: {drift}")
            save_active(ActiveVersions.model_validate({**current, **p.change}), self.active_path)
        if action == "rollback":
            current = load_active(self.active_path).model_dump()
            save_active(ActiveVersions.model_validate({**current, **p.previous}), self.active_path)
        p = p.model_copy(update={"state": to_state, **updates})
        self._save(p)
        self._append(p, action, actor, note)
        return p


def _hash(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def criteria_met(p: ImprovementProposal, metrics: dict[str, float | None]) -> dict[str, bool]:
    ops = {">=": float.__ge__, "<=": float.__le__, "==": float.__eq__, ">": float.__gt__,
           "<": float.__lt__}  # fmt: skip
    out = {}
    for c in p.success_criteria:
        value = metrics.get(c.metric)
        out[c.metric] = value is not None and ops[c.comparator](float(value), c.threshold)
    return out
