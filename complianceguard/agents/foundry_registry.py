"""Register the project's agents in Azure AI Foundry (Foundry Agent Service) for demonstration.

    python -m complianceguard.agents.foundry_registry                  # offline: print the plan
    python -m complianceguard.agents.foundry_registry --apply --confirm-create   # NETWORK

Definitions are built from the same versioned constants the harness, mapping and judges use
(instructions, tool schemas, model roles), so the portal shows exactly what the code runs.
Registration creates agent *versions* inside the existing Foundry project: no new Azure resource
and no model inference. It is idempotent: a new version is created only when the definition's
SHA-256 differs from the latest registered version's metadata.

Safety invariants (tested):
- No agent gets an approval, rejection, remediation-execution or permission tool.
- Tool calls from a Foundry agent are client-side function calls; they execute only through
  `mcp.tools.execute_tool` with a trusted `RequestContext`, so scope never comes from the model.
- The finding status still comes from the rules engine, not from any agent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from complianceguard.active_versions import load_active
from complianceguard.agents.harness import HARNESS_VERSION
from complianceguard.agents.multi_agent import INVESTIGATOR_TOOLS, WRITER_TOOLS
from complianceguard.agents.prompt import (
    INSTRUCTIONS,
    INVESTIGATOR_INSTRUCTIONS,
    INVESTIGATOR_PROMPT_VERSION,
    PROMPT_VERSION,
    active_writer,
    tool_specs,
)
from complianceguard.evals.judges import RUBRIC_SETS
from complianceguard.mapping.methods import (
    PROMPT_VERSION as MAPPING_PROMPT_VERSION,
)
from complianceguard.mapping.methods import (
    TARGET_PROMPT,
    TARGET_PROMPT_VERSION,
    classify_prompt,
    load_change_analysis,
)

REGISTRY_VERSION = "foundry-registry-v1"
FORBIDDEN_TOOLS = frozenset({
    "approve_finding", "reject_finding", "override_finding", "execute_remediation",
    "modify_permissions", "apply_review_action",
    # UC2 (Phase 11): tickets are drafted for humans; nothing is created, closed or sent.
    "create_ticket", "close_ticket", "close_alert", "decide_ticket", "send_notification",
    # UC4 (Phase 12): documents are drafted and verified; only a human signs off or publishes.
    "sign_off_document", "publish_document",
    # UC6 (Phase 14): access is only recommended for review; only a human decides, IT revokes.
    "revoke_access", "disable_account", "modify_entitlement", "decide_access_review",
    # UC7 (Phase 15): onboarding is drafted for approval; nothing is sent, assigned or recorded.
    "send_email", "send_welcome", "assign_training", "record_acknowledgment", "approve_onboarding",
})  # fmt: skip


def all_tool_specs() -> dict[str, list[dict[str, Any]]]:
    """Tool definitions by use case; an agent draws its tools from exactly one set."""
    from complianceguard.access.tools import tool_specs as uc6_tool_specs
    from complianceguard.copilot.tools import tool_specs as uc5_tool_specs
    from complianceguard.documents.agents import VERIFIER_TOOL, WRITER_TOOL
    from complianceguard.monitoring.tools import tool_specs as uc2_tool_specs
    from complianceguard.onboarding.tools import tool_specs as uc7_tool_specs

    return {
        "uc1": tool_specs(),
        "uc2": uc2_tool_specs(),
        "uc4": [WRITER_TOOL, VERIFIER_TOOL],
        "uc5": uc5_tool_specs(),
        "uc6": uc6_tool_specs(),
        "uc7": uc7_tool_specs(),
    }


@dataclass(frozen=True)
class AgentSpec:
    name: str
    role: str  # "large" | "small": resolved to a deployment name at apply time
    description: str
    instructions: str
    prompt_version: str
    tools: tuple[str, ...] = ()
    extra_metadata: dict[str, str] = field(default_factory=dict)
    tool_set: str = "uc1"

    def tool_definitions(self) -> list[dict[str, Any]]:
        by_name = {t["name"]: t for t in all_tool_specs()[self.tool_set]}
        return [by_name[n] for n in self.tools]

    def definition_sha256(self, deployment: str) -> str:
        payload = {"model": deployment, "instructions": self.instructions,
                   "tools": self.tool_definitions()}  # fmt: skip
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def metadata(self, deployment: str) -> dict[str, str]:
        # Foundry metadata values are short strings; keep them identifiers, never secrets.
        return {
            "project": "complianceguard-ai",
            "registry_version": REGISTRY_VERSION,
            "prompt_version": self.prompt_version,
            "definition_sha256": self.definition_sha256(deployment),
            "tool_execution": "client-side via mcp.tools.execute_tool" if self.tools else "none",
            **self.extra_metadata,
        }


def agent_specs() -> list[AgentSpec]:
    all_tools = tuple(t["name"] for t in tool_specs())
    ca = load_change_analysis()
    judge_desc = {
        "faithfulness": "statements consistent with the rules result and evidence facts",
        "requirement_grounding": "requirements restated only from citable verified chunks",
        "actionability": "clear reviewer actions and professional tone",
    }
    specs = [
        AgentSpec(
            "cg-uc1-assessor",
            "large",
            "UC1 control assessor (release candidate, Phase 7 config D). Collects and validates "
            "evidence, then writes a draft for human review. Cannot approve or remediate.",
            INSTRUCTIONS,
            PROMPT_VERSION,
            all_tools,
            {"harness_version": HARNESS_VERSION},
        ),
        AgentSpec(
            "cg-uc1-investigator",
            "small",
            "UC1 multi-agent investigator (Phase 7 config F): gathers and validates evidence only.",
            INVESTIGATOR_INSTRUCTIONS,
            INVESTIGATOR_PROMPT_VERSION,
            tuple(t for t in all_tools if t in INVESTIGATOR_TOOLS),
        ),
        AgentSpec(
            "cg-uc1-writer",
            "small",
            "UC1 multi-agent writer (Phase 7 config F): writes assessment and remediation drafts "
            "from a system-built handoff.",
            *active_writer(),
            tuple(t for t in all_tools if t in WRITER_TOOLS),
        ),
        AgentSpec(
            "cg-uc3-change-classifier",
            "large",
            "UC3 Rev. 2 -> Rev. 3 change classifier using NIST's category definitions; quotes "
            "must be verbatim or the prediction goes to human review.",
            classify_prompt(ca.category_definitions),
            MAPPING_PROMPT_VERSION,
        ),
        AgentSpec(
            "cg-uc3-withdrawn-target",
            "large",
            "UC3 withdrawn-requirement target picker: chooses the Rev. 3 requirement that absorbed "
            "a withdrawn Rev. 2 requirement, or NONE.",
            TARGET_PROMPT,
            TARGET_PROMPT_VERSION,
        ),
    ]
    from complianceguard.monitoring import agent as uc2
    from complianceguard.monitoring.tools import INVESTIGATOR_TOOLS as UC2_INV
    from complianceguard.monitoring.tools import WRITER_TOOLS as UC2_WRI
    from complianceguard.monitoring.tools import tool_specs as uc2_specs

    uc2_names = tuple(s["name"] for s in uc2_specs())
    specs += [
        AgentSpec(
            "cg-uc2-monitor",
            "large",
            "UC2 compliance monitor: investigates an event the rules detected (expiring or expired "
            "evidence, status drift, MFA-exemption violation) with read-only tools.",
            uc2.MONITOR_INSTRUCTIONS,
            uc2.MONITOR_PROMPT_VERSION,
            tuple(n for n in uc2_names if n in UC2_INV),
            tool_set="uc2",
        ),
        AgentSpec(
            "cg-uc2-ticket-writer",
            "large",
            "UC2 ticket writer: drafts one remediation ticket for human review from a system-built "
            "handoff. Severity and due date come from the rules; nothing is sent.",
            uc2.WRITER_INSTRUCTIONS,
            uc2.WRITER_PROMPT_VERSION,
            tuple(n for n in uc2_names if n in UC2_WRI),
            tool_set="uc2",
        ),
    ]
    from complianceguard.documents import agents as uc4

    specs += [
        AgentSpec(
            "cg-uc4-document-writer",
            "large",
            "UC4 document writer: drafts the SSP, SAR and POA&M for one system from its "
            "rules-decided fact sheet, with every material claim structured for code checks.",
            uc4.WRITER_INSTRUCTIONS,
            uc4.WRITER_PROMPT_VERSION,
            ("submit_package",),
            tool_set="uc4",
        ),
        AgentSpec(
            "cg-uc4-claim-verifier",
            "large",
            "UC4 claim verifier: flags overstated or unsupported sentences in a drafted package. "
            "Any issue blocks the package from sign-off; it can't sign anything.",
            uc4.VERIFIER_INSTRUCTIONS,
            uc4.VERIFIER_PROMPT_VERSION,
            ("report_issues",),
            tool_set="uc4",
        ),
    ]
    from complianceguard.copilot import agent as uc5

    specs.append(
        AgentSpec(
            "cg-uc5-copilot",
            "large",
            "UC5 policy and audit copilot: answers from approved policy and the rules' findings "
            "with verbatim quotes that code checks, or declines. Read-only; can't approve or sign.",
            uc5.INSTRUCTIONS,
            uc5.PROMPT_VERSION,
            ("search_policy", "get_control_status", "get_open_gaps", "submit_answer", "decline"),
            tool_set="uc5",
        )
    )
    from complianceguard.access import agent as uc6

    specs.append(
        AgentSpec(
            "cg-uc6-access-reviewer",
            "large",
            "UC6 access reviewer: recommends revoke-request, keep or needs-info on access flags "
            "raised by the rules, with quotes that code checks. Read-only; can't revoke or decide.",
            uc6.INSTRUCTIONS,
            uc6.PROMPT_VERSION,
            ("get_person", "get_entitlements", "search_policy", "submit_recommendation"),
            tool_set="uc6",
        )
    )
    from complianceguard.onboarding import agent as uc7

    specs.append(
        AgentSpec(
            "cg-uc7-onboarding-drafter",
            "large",
            "UC7 onboarding drafter: writes a welcome and training plan from the rules-built plan, "
            "with quotes that code checks. Read-only; can't send, assign or approve.",
            uc7.INSTRUCTIONS,
            uc7.PROMPT_VERSION,
            ("get_course", "search_policy", "submit_draft"),
            tool_set="uc7",
        )
    )
    rubric_version = load_active().judge_rubrics
    for dim, desc in judge_desc.items():
        specs.append(AgentSpec(
            f"cg-judge-{dim.replace('_', '-')}", "large",
            f"LLM judge ({rubric_version}), informational only until human-aligned: {desc}.",
            RUBRIC_SETS[rubric_version][dim], rubric_version,
        ))  # fmt: skip
    return specs


def check_safety(specs: list[AgentSpec]) -> None:
    for s in specs:
        bad = FORBIDDEN_TOOLS & set(s.tools)
        if bad:
            raise ValueError(f"{s.name} would expose forbidden tools: {sorted(bad)}")
        unknown = set(s.tools) - {t["name"] for t in all_tool_specs()[s.tool_set]}
        if unknown:
            raise ValueError(f"{s.name} references unknown tools: {sorted(unknown)}")


def deployments() -> dict[str, str]:
    from complianceguard.config import Settings

    settings = Settings()
    out = {"large": settings.foundry_large_model_deployment,
           "small": settings.foundry_small_model_deployment}  # fmt: skip
    missing = [k for k, v in out.items() if not v]
    if missing:
        raise SystemExit(f"Foundry deployment names not configured for roles: {missing}")
    return out  # type: ignore[return-value]


def plan(specs: list[AgentSpec], deps: dict[str, str]) -> list[dict[str, Any]]:
    return [{"name": s.name, "model": deps[s.role], "prompt_version": s.prompt_version,
             "tools": list(s.tools), "instructions_chars": len(s.instructions),
             "definition_sha256": s.definition_sha256(deps[s.role])[:12]}
            for s in specs]  # fmt: skip


def apply(specs: list[AgentSpec], deps: dict[str, str], project: Any) -> list[dict[str, str]]:
    """NETWORK (no inference). `project` is an AIProjectClient."""
    from azure.ai.projects.models import FunctionTool, PromptAgentDefinition
    from azure.core.exceptions import ResourceNotFoundError

    results = []
    for s in specs:
        deployment = deps[s.role]
        digest = s.definition_sha256(deployment)
        try:
            latest = project.agents.get(s.name).versions.latest
            if (latest.metadata or {}).get("definition_sha256") == digest:
                results.append({"name": s.name, "action": "unchanged", "version": latest.version})
                continue
        except ResourceNotFoundError:
            pass
        tools = [FunctionTool(name=t["name"], description=t["description"],
                              parameters=t["parameters"], strict=t["strict"])
                 for t in s.tool_definitions()]  # fmt: skip
        created = project.agents.create_version(
            s.name,
            definition=PromptAgentDefinition(model=deployment, instructions=s.instructions,
                                             tools=tools or None),
            metadata=s.metadata(deployment),
            description=s.description[:512],
        )  # fmt: skip
        results.append({"name": s.name, "action": "created", "version": created.version})
    return results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="create/update agents in Foundry")
    parser.add_argument("--confirm-create", action="store_true")
    args = parser.parse_args(argv)
    specs = agent_specs()
    check_safety(specs)
    if args.apply and not args.confirm_create:
        raise SystemExit("--apply creates agents in your Foundry project; add --confirm-create")
    deps = deployments()
    print(json.dumps(plan(specs, deps), indent=2))
    if not args.apply:
        return
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    from complianceguard.config import Settings

    endpoint = Settings().azure_ai_project_endpoint
    if not endpoint:
        raise SystemExit("AZURE_AI_PROJECT_ENDPOINT is not configured")
    with (DefaultAzureCredential() as credential,
          AIProjectClient(endpoint=endpoint, credential=credential) as project):  # fmt: skip
        print(json.dumps(apply(specs, deps, project), indent=2))


if __name__ == "__main__":
    main()
