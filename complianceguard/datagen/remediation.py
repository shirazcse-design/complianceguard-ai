"""Deterministic synthetic remediation history for the optional regression spike (Phase 2, P1).

    python -m complianceguard.datagen.remediation [--check]

Each synthetic system is a family (leakage-safe split unit). Remediation days come from a
documented generating process with a per-system random effect and multiplicative noise, so
models that "recover" it are demonstrating the pipeline, not real-world predictive power.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import Field

from complianceguard.evals.splits import assign_split
from complianceguard.schemas.common import Identifier, StrictModel
from complianceguard.schemas.evaluation import DatasetSplit

REPO_ROOT = Path(__file__).resolve().parents[2]
HISTORY_PATH = REPO_ROOT / "data/synthetic/uc1/remediation_history.jsonl"
DATASET_VERSION = "uc1-remediation-v1"
SEED = 20261219
N_SYSTEMS = 40
RECORDS_PER_SYSTEM = 10

GAP_TYPES: dict[str, dict[str, float]] = {
    "3.5.3": {"privileged_exempt": 21, "nonprivileged_network": 35, "local_admin": 14},
    "3.3.1": {"retention_short": 18, "logging_disabled": 7, "missing_event_types": 25},
    "3.3.2": {"shared_accounts": 40, "no_user_id": 30},
}
SEVERITY_MULTIPLIER = {"low": 1.4, "medium": 1.0, "high": 0.7, "critical": 0.45}
TEAM_OFFSET = {"IAM": -2.0, "SecOps": 0.0, "Platform": 3.0, "ServiceDesk": 5.0, "Infra": 1.0}

Severity = Literal["low", "medium", "high", "critical"]


class RemediationRecord(StrictModel):
    record_id: Identifier
    family_id: Identifier
    split: DatasetSplit
    control_id: Identifier
    gap_type: str
    severity: Severity
    affected_accounts: int = Field(ge=1)
    system_criticality: int = Field(ge=1, le=3)
    owner_team: str
    change_freeze: bool
    remediation_days: int = Field(ge=1)
    label_source: Literal["synthetic_generated"] = "synthetic_generated"


def generate() -> list[RemediationRecord]:
    rng = np.random.default_rng(SEED)
    records = []
    for s in range(N_SYSTEMS):
        family_id = f"rem-sys-{s:02d}"
        split = assign_split(family_id)
        criticality = int(rng.integers(1, 4))
        team = str(rng.choice(list(TEAM_OFFSET)))
        system_effect = float(rng.normal(0, 4))  # unobserved per-system effect
        for r in range(RECORDS_PER_SYSTEM):
            control = str(rng.choice(list(GAP_TYPES)))
            gap_type = str(rng.choice(list(GAP_TYPES[control])))
            severity = str(rng.choice(list(SEVERITY_MULTIPLIER), p=[0.25, 0.35, 0.28, 0.12]))
            affected = max(1, int(rng.lognormal(mean=3.0, sigma=1.1)))
            freeze = bool(rng.random() < 0.15)
            mean_days = (
                GAP_TYPES[control][gap_type] * SEVERITY_MULTIPLIER[severity]
                + 3.0 * math.log1p(affected)
                + 6.0 * (criticality - 1)
                + 14.0 * freeze
                + TEAM_OFFSET[team]
                + system_effect
            )
            days = max(1, round(max(mean_days, 1.0) * float(rng.lognormal(0, 0.25))))
            records.append(
                RemediationRecord(
                    record_id=f"{family_id}-r{r:02d}",
                    family_id=family_id,
                    split=split,
                    control_id=control,
                    gap_type=gap_type,
                    severity=severity,
                    affected_accounts=affected,
                    system_criticality=criticality,
                    owner_team=team,
                    change_freeze=freeze,
                    remediation_days=days,
                )
            )
    return records


def render() -> str:
    return "".join(r.model_dump_json() + "\n" for r in generate())


def load_history(path: Path = HISTORY_PATH) -> list[RemediationRecord]:
    return [RemediationRecord.model_validate_json(x) for x in path.read_text().splitlines()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic remediation history.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        if not HISTORY_PATH.exists() or HISTORY_PATH.read_text() != content:
            raise SystemExit("remediation history out of date")
        print("remediation history up to date")
        return
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(content)
    print(f"wrote {HISTORY_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
