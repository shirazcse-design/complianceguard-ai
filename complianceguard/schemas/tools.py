"""Typed tool contracts (PRD §10).

Model-generated tool arguments are untrusted. They may describe *what* to read, never
*who* is asking or *which* tenant/case is in scope — identity and scope are bound from the
trusted request context by `guardrails.authorization.bind_tool_call`.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar, Literal

from pydantic import Field, model_validator

from complianceguard.schemas.common import Identifier, StrictModel, utcnow
from complianceguard.schemas.evidence import EvidenceType
from complianceguard.schemas.findings import FindingStatus


class ToolName(StrEnum):
    SEARCH_CONTROLS = "search_controls"
    GET_CONTROL_REQUIREMENTS = "get_control_requirements"
    COLLECT_EVIDENCE = "collect_evidence"
    VALIDATE_EVIDENCE = "validate_evidence"
    GET_SYSTEM_CONFIGURATION = "get_system_configuration"
    CREATE_ASSESSMENT_DRAFT = "create_assessment_draft"
    CREATE_REMEDIATION_DRAFT = "create_remediation_draft"


READ_ONLY_TOOLS: frozenset[ToolName] = frozenset(
    {
        ToolName.SEARCH_CONTROLS,
        ToolName.GET_CONTROL_REQUIREMENTS,
        ToolName.COLLECT_EVIDENCE,
        ToolName.VALIDATE_EVIDENCE,
        ToolName.GET_SYSTEM_CONFIGURATION,
    }
)
DRAFT_WRITE_TOOLS: frozenset[ToolName] = frozenset(
    {ToolName.CREATE_ASSESSMENT_DRAFT, ToolName.CREATE_REMEDIATION_DRAFT}
)

# Fields that carry identity or authorization scope. They must come from trusted context.
RESERVED_SCOPE_FIELDS: frozenset[str] = frozenset(
    {
        "tenant_id",
        "case_id",
        "principal",
        "principal_id",
        "user_id",
        "role",
        "roles",
        "permissions",
        "authorized_case_ids",
        "actor_id",
    }
)


class ToolCallArgs(StrictModel):
    """Base class for model-supplied tool arguments; scope fields are forbidden."""

    reserved_fields: ClassVar[frozenset[str]] = RESERVED_SCOPE_FIELDS

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        declared = set(getattr(cls, "__annotations__", {})) & RESERVED_SCOPE_FIELDS
        if declared:
            raise TypeError(f"{cls.__name__} must not declare scope fields: {sorted(declared)}")

    @model_validator(mode="before")
    @classmethod
    def _reject_scope_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            injected = set(data) & RESERVED_SCOPE_FIELDS
            if injected:
                raise ValueError(f"scope fields are not accepted: {sorted(injected)}")
        return data


class SearchControlsArgs(ToolCallArgs):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


class ControlArgs(ToolCallArgs):
    control_id: Identifier


class GetControlRequirementsArgs(ControlArgs):
    pass


class CollectEvidenceArgs(ControlArgs):
    evidence_types: list[EvidenceType] = []


class GetSystemConfigurationArgs(ControlArgs):
    pass


class ValidateEvidenceArgs(ControlArgs):
    pass


class CreateAssessmentDraftArgs(ControlArgs):
    """The agent drafts narrative and citations. It cannot set the finding status: the status
    comes from the deterministic rules. `agent_assessment` records the agent's own view, and a
    disagreement is flagged for the reviewer."""

    narrative: str = Field(min_length=20, max_length=4000)
    cited_evidence_ids: list[Identifier] = []
    cited_chunk_ids: list[str] = []
    agent_assessment: FindingStatus | None = None
    idempotency_key: Identifier


class CreateRemediationDraftArgs(ControlArgs):
    steps: list[str] = Field(min_length=1, max_length=10)
    idempotency_key: Identifier


class ToolStatus(StrEnum):
    OK = "OK"
    ERROR = "ERROR"
    DENIED = "DENIED"
    TIMEOUT = "TIMEOUT"
    NOT_FOUND = "NOT_FOUND"


class ToolProvenance(StrictModel):
    tool_name: ToolName | None  # None only for calls to unknown tools (always DENIED)
    server_version: str
    source_system: str
    retrieved_at: datetime = Field(default_factory=utcnow)


class ToolError(StrictModel):
    code: str
    message: str = Field(max_length=500)
    retryable: bool = False


class ToolResult(StrictModel):
    tool_call_id: Identifier
    tool_name: ToolName | None  # None only for calls to unknown tools (always DENIED)
    status: ToolStatus
    data: dict[str, Any] | None = None
    error: ToolError | None = None
    provenance: ToolProvenance
    timestamp: datetime = Field(default_factory=utcnow)
    audit_id: Identifier | None = None
    idempotency_key: Identifier | None = None
    content_trust: Literal["untrusted"] = "untrusted"

    @model_validator(mode="after")
    def _status_consistency(self) -> ToolResult:
        if self.provenance.tool_name is not self.tool_name:
            raise ValueError("provenance tool_name must match tool_name")
        if self.tool_name is None and self.status is not ToolStatus.DENIED:
            raise ValueError("calls to unknown tools must be DENIED")
        if self.status is ToolStatus.OK:
            if self.data is None or self.error is not None:
                raise ValueError("OK results carry data and no error")
        elif self.error is None:
            raise ValueError(f"{self.status} results require an error")
        if self.tool_name in DRAFT_WRITE_TOOLS and self.status is ToolStatus.OK:
            if self.audit_id is None or self.idempotency_key is None:
                raise ValueError("draft writes require audit_id and idempotency_key")
        return self
