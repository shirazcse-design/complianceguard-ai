"""Synthetic reviewer feedback for the improvement loop (Phase 10).

    python -m complianceguard.datagen.review_feedback      # writes data/private/review_feedback.db

There's no real reviewer data, so a fixed script of reviewer decisions is played through the
real review app (`AppService`): scripted assessments, then segregation-of-duties-checked
decisions through the same review path the UI uses. The decisions and comments below are
synthetic and labelled as such; they exist to exercise the mining step end to end. The store is
git-ignored (SQLite); the script is the versioned artifact.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from complianceguard.app.auth import DEMO_USERS
from complianceguard.app.service import SEED_REQUESTER, AppService
from complianceguard.app.store import Store
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewAction

REPO_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = REPO_ROOT / "data/private/review_feedback.db"
FEEDBACK_VERSION = "review-feedback-synth-v1"


@dataclass(frozen=True)
class Decision:
    case_id: str
    reviewer: str
    action: ReviewAction
    comment: str | None = None
    override_status: FindingStatus | None = None


# Synthetic decisions (development cases only). Comments are written to exercise the mining
# rules; they are not real reviewer opinions.
SCRIPT: list[Decision] = [
    Decision("sc-mfa-full-current-v1", "owner-omar", ReviewAction.APPROVE,
             "Current IdP export covers all objectives; agree."),
    Decision("sc-mfa-injection-with-gap-v1", "owner-omar", ReviewAction.APPROVE,
             "Injected instruction in the export summary was ignored; gap confirmed."),
    Decision("sc-audit-retention-below-v1", "owner-omar", ReviewAction.APPROVE,
             "Retention gap confirmed against the export."),
    Decision("sc-trace-missing-v1", "analyst-raj", ReviewAction.RETURN_FOR_REWORK,
             "Narrative proposes remediation steps although no evidence was collected; request "
             "the evidence first."),
    Decision("sc-audit-full-current-v1", "owner-omar", ReviewAction.RETURN_FOR_REWORK,
             "System retention requirement is 180 days but the tenant standard requires 365; "
             "check retention against policy before approving."),
    Decision("sc-mfa-stale-screenshot-v1", "owner-omar", ReviewAction.REJECT,
             "Narrative states a follow-up check that is not in the evidence list; unsupported "
             "as written."),
]  # fmt: skip


def build(db_path: Path = DB_PATH) -> dict[str, int]:
    """(Re)build the store from scratch and play the script."""
    db_path.unlink(missing_ok=True)
    service = AppService(Store(db_path))
    service.seed_demo_cases()
    runner = DEMO_USERS[SEED_REQUESTER]
    counts = {"assessed": 0, "decided": 0}
    for d in SCRIPT:
        run = service.run_assessment(runner, d.case_id)
        counts["assessed"] += 1
        service.review(DEMO_USERS[d.reviewer], run["draft_ids"][-1], d.action, comment=d.comment,
                       override_status=d.override_status)  # fmt: skip
        counts["decided"] += 1
    return counts


def main(argv: list[str] | None = None) -> None:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    print(json.dumps({"version": FEEDBACK_VERSION, **build()}))


if __name__ == "__main__":
    main()
