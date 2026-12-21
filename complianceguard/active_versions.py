"""Active prompt and evaluator versions (Phase 10 improvement loop).

Candidate versions live in code next to the versions they would replace. Which one runs is a
single pointer file, `data/eval/active_versions.json`, changed only by the improvement loop's
`apply` step after a recorded human approval and restored by `rollback`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from complianceguard.schemas.common import StrictModel

ACTIVE_PATH = Path(__file__).resolve().parents[1] / "data/eval/active_versions.json"


class ActiveVersions(StrictModel):
    note: str = ""
    writer_prompt: Literal["uc1-writer-v1", "uc1-writer-v2"]
    judge_rubrics: Literal["judge-rubrics-v1", "judge-rubrics-v2"]
    judge_context: Literal["judge-context-v1", "judge-context-v2"]


def load_active(path: Path = ACTIVE_PATH) -> ActiveVersions:
    return ActiveVersions.model_validate(json.loads(path.read_text()))


def save_active(versions: ActiveVersions, path: Path = ACTIVE_PATH) -> None:
    path.write_text(json.dumps(versions.model_dump(), indent=2, ensure_ascii=False) + "\n")
