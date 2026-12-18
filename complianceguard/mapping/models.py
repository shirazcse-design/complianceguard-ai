"""UC3 (limited) cross-framework mapping schemas: NIST SP 800-171 Rev. 2 -> Rev. 3.

Gold labels come from NIST's own published change analysis
(`sp800-171r2-to-r3-analysis.xlsx`), staged for human confirmation, so they are independent
of the system under test. NIST's native change categories are the primary target; the PRD's
full/partial/none overlap is derived conservatively (any change -> partial).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from complianceguard.schemas.common import StrictModel
from complianceguard.sources.models import ExtractStatus


class NistChange(StrEnum):
    NO_SIGNIFICANT_CHANGE = "NO_SIGNIFICANT_CHANGE"
    MINOR_CHANGE = "MINOR_CHANGE"
    SIGNIFICANT_CHANGE = "SIGNIFICANT_CHANGE"
    WITHDRAWN = "WITHDRAWN"
    NEW_REQUIREMENT = "NEW_REQUIREMENT"


class Overlap(StrEnum):
    FULL = "FULL"
    PARTIAL = "PARTIAL"
    NONE = "NONE"


# Conservative derivation: only "no significant change" is a full overlap; any change needs
# review; withdrawn or new requirements have no one-to-one counterpart.
OVERLAP_FOR_CHANGE: dict[NistChange, Overlap] = {
    NistChange.NO_SIGNIFICANT_CHANGE: Overlap.FULL,
    NistChange.MINOR_CHANGE: Overlap.PARTIAL,
    NistChange.SIGNIFICANT_CHANGE: Overlap.PARTIAL,
    NistChange.WITHDRAWN: Overlap.NONE,
    NistChange.NEW_REQUIREMENT: Overlap.NONE,
}


class ChangeAnalysisRow(StrictModel):
    source_row: int = Field(ge=2)  # row number in the NIST spreadsheet
    family: str
    r2_id: str | None  # None for requirements new in Rev. 3
    r3_id: str
    r3_name: str
    change: NistChange
    new_odp: bool = False
    r2_text: str | None
    r3_text: str
    summary: str | None = None
    incorporated_into: list[str] = []  # for withdrawn: where NIST says the content went
    target_stated: bool = True  # False when NIST gives no incorporation target
    status: ExtractStatus = ExtractStatus.AWAITING_HUMAN_CONFIRMATION
    reviewer_note: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> ChangeAnalysisRow:
        if (self.r2_id is None) != (self.change is NistChange.NEW_REQUIREMENT):
            raise ValueError("only new requirements lack a Rev. 2 identifier")
        if self.incorporated_into and self.change is not NistChange.WITHDRAWN:
            raise ValueError("incorporation targets apply to withdrawn requirements only")
        return self

    @property
    def overlap(self) -> Overlap:
        return OVERLAP_FOR_CHANGE[self.change]


class ChangeAnalysis(StrictModel):
    source_id: str
    extraction_method: str
    category_definitions: dict[str, str]  # NIST's own definitions, from the spreadsheet
    rows: list[ChangeAnalysisRow] = Field(min_length=1)
    discrepancies: list[str] = []


class MappingPrediction(StrictModel):
    r2_id: str
    method: str
    change: NistChange | None  # None = no prediction / invalid model output
    overlap: Overlap | None
    target_r3_ids: list[str] = []
    confidence: float | None = None
    rationale: str = ""
    cited_r2: str | None = None
    cited_r3: str | None = None
    route_to_review: bool = False
    label_source: Literal["nist_change_analysis"] = "nist_change_analysis"
