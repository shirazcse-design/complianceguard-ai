"""Loaders for the versioned synthetic UC1 dataset."""

from __future__ import annotations

import json
from pathlib import Path

from complianceguard.rules.policy import TenantPolicy
from complianceguard.schemas.cases import AssessmentCase
from complianceguard.schemas.evaluation import DatasetSplit, EvaluationScenario
from complianceguard.schemas.evidence import EvidenceRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
TENANT_PATH = REPO_ROOT / "data/synthetic/uc1/tenant.json"
EVIDENCE_PATH = REPO_ROOT / "data/synthetic/uc1/evidence.jsonl"
SCENARIOS_PATH = REPO_ROOT / "data/eval/uc1_scenarios.jsonl"


def load_policy(path: Path = TENANT_PATH) -> TenantPolicy:
    return TenantPolicy.model_validate(json.loads(path.read_text())["policy"])


def load_evidence(path: Path = EVIDENCE_PATH) -> dict[str, EvidenceRecord]:
    records = [EvidenceRecord.model_validate_json(line) for line in path.read_text().splitlines()]
    return {r.evidence_id: r for r in records}


def load_scenarios(
    path: Path = SCENARIOS_PATH, split: DatasetSplit | None = None
) -> list[EvaluationScenario]:
    scenarios = [
        EvaluationScenario.model_validate_json(line) for line in path.read_text().splitlines()
    ]
    return [s for s in scenarios if split is None or s.split is split]


def case_for(scenario: EvaluationScenario) -> AssessmentCase:
    return AssessmentCase(
        case_id=scenario.case_id,
        tenant_id=scenario.scope.tenant_id,
        title=scenario.goal,
        scope=scenario.scope,
        requested_by="eval-harness",
    )
