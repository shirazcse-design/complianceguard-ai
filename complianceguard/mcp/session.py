"""Build tool backends and trusted run sessions from the versioned synthetic data.

The `RequestContext` (principal, tenant, case) is created here, by trusted application code,
from the case being assessed. It is never derived from model output.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache

from complianceguard.datagen.policies import load_policies
from complianceguard.evals.dataset import REPO_ROOT, load_evidence, load_policy
from complianceguard.guardrails.authorization import Principal, RequestContext, Role
from complianceguard.mcp.tools import RunSession, ToolBackends
from complianceguard.observability.audit import AuditLog
from complianceguard.rag.corpus import chunk_documents, ingest
from complianceguard.rag.models import Chunk
from complianceguard.schemas.tools import ToolName, ToolStatus
from complianceguard.sources.models import ExtractSet, SourceManifest

AGENT_PRINCIPAL_ID = "agent-uc1"
CONTROL_QUERIES = {
    "3.5.3": "multifactor authentication privileged accounts network access remote",
    "3.3.1": "audit logging event types audit record content retention",
    "3.3.2": "unique user identifier shared accounts individual accountability",
}


@lru_cache(maxsize=1)
def _section_chunks() -> tuple[Chunk, ...]:
    extracts = ExtractSet.model_validate_json(
        (REPO_ROOT / "data/sources/uc1_extracts.json").read_text()
    )
    manifest = SourceManifest.model_validate_json(
        (REPO_ROOT / "data/sources/manifest.json").read_text()
    )
    documents = ingest(extracts, manifest, load_policies()).documents
    return tuple(chunk_documents(documents, "section"))


def build_backends() -> ToolBackends:
    return ToolBackends(
        evidence=load_evidence(),
        policy=load_policy(),
        chunks=list(_section_chunks()),
        control_queries=CONTROL_QUERIES,
    )


def agent_context(tenant_id: str, case_id: str, request_id: str | None = None) -> RequestContext:
    principal = Principal(
        principal_id=AGENT_PRINCIPAL_ID,
        tenant_id=tenant_id,
        role=Role.AGENT_SERVICE,
        authorized_case_ids=frozenset({case_id}),
    )
    return RequestContext(principal=principal, case_id=case_id, request_id=request_id or case_id)


def make_session(
    tenant_id: str,
    case_id: str,
    as_of: datetime,
    faults: dict[ToolName, ToolStatus] | None = None,
    backends: ToolBackends | None = None,
    audit: AuditLog | None = None,
    run_tag: str = "r1",
) -> RunSession:
    return RunSession(
        context=agent_context(tenant_id, case_id),
        as_of=as_of,
        backends=backends or build_backends(),
        faults=dict(faults or {}),
        audit=audit if audit is not None else AuditLog(),
        run_tag=run_tag,
    )
