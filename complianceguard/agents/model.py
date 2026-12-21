"""Chat-model interface for the agent harness, with a budget enforced before every call.

- `ScriptedModel` wraps a deterministic policy (offline tests and the harness baseline).
- `FoundryResponsesModel` calls a Foundry deployment through the OpenAI Responses API with
  function tools, authenticated with Microsoft Entra ID as in scripts/test_foundry.py. PAID:
  it is only constructed by the live evaluation path behind `--confirm-paid`. Conversation
  state is chained with `previous_response_id`, which stores responses in the Foundry project
  (synthetic data only).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import Field

from complianceguard.schemas.common import StrictModel


class ToolCallRequest(StrictModel):
    call_id: str
    name: str
    arguments: str  # raw JSON text from the model (untrusted)


class ModelTurn(StrictModel):
    tool_calls: list[ToolCallRequest] = []
    text: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)


class ChatModel(Protocol):
    name: str

    def start(self, instructions: str, task: str, tools: list[dict[str, Any]]) -> ModelTurn: ...

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn: ...

    def close(self) -> None: ...


class ModelBudgetExceeded(RuntimeError):
    pass


@dataclass
class ModelBudget:
    """Global cap across a whole evaluation run (in addition to per-run RunBudget)."""

    max_calls: int = 40
    max_tokens: int = 150_000
    reserve_tokens: int = 6_000  # refuse a call unless this much token budget remains
    calls: int = 0
    tokens: int = 0
    log: list[dict[str, int]] = field(default_factory=list)

    def authorize(self) -> None:
        if self.calls + 1 > self.max_calls:
            raise ModelBudgetExceeded(f"model call cap {self.max_calls} reached")
        if self.tokens + self.reserve_tokens > self.max_tokens:
            raise ModelBudgetExceeded(f"token cap {self.max_tokens} would be exceeded")

    def record(self, turn: ModelTurn) -> None:
        self.calls += 1
        self.tokens += turn.input_tokens + turn.output_tokens
        self.log.append({"input": turn.input_tokens, "output": turn.output_tokens})


class ScriptedPolicy(Protocol):
    def start(self, task: str) -> ModelTurn: ...

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn: ...


class ScriptedModel:
    """`start` builds a fresh policy, so no state leaks between cases (like a new conversation)."""

    def __init__(
        self, policy_factory: Callable[[], ScriptedPolicy], name: str = "scripted-reference"
    ) -> None:
        self.policy_factory = policy_factory
        self.policy: ScriptedPolicy | None = None
        self.name = name

    def start(self, instructions: str, task: str, tools: list[dict[str, Any]]) -> ModelTurn:
        self.policy = self.policy_factory()
        return self.policy.start(task)

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        return self.policy.respond(outputs)

    def close(self) -> None:
        return None


class FoundryResponsesModel:
    """PAID. One instance per evaluation run; `start` begins a fresh conversation."""

    def __init__(
        self, deployment: str, *, max_output_tokens: int = 2000, timeout_s: float = 60.0
    ) -> None:
        self.name = f"foundry:{deployment}"
        self.deployment = deployment
        self.max_output_tokens = max_output_tokens
        # Phase 11 finding: without an explicit timeout one hung request stalled a run for 10+
        # minutes (the SDK default is 600 s per attempt). Fail fast; callers fall back safely.
        self.timeout_s = timeout_s
        self._stack = ExitStack()
        self._client: Any = None
        self._instructions = ""
        self._tools: list[dict[str, Any]] = []
        self._previous_id: str | None = None

    def _ensure_client(self) -> Any:
        if self._client is None:
            from azure.ai.projects import AIProjectClient
            from azure.identity import DefaultAzureCredential

            from complianceguard.config import Settings

            endpoint = Settings().azure_ai_project_endpoint
            if not endpoint:
                raise RuntimeError("AZURE_AI_PROJECT_ENDPOINT is not configured")
            credential = self._stack.enter_context(DefaultAzureCredential())
            project = self._stack.enter_context(
                AIProjectClient(endpoint=endpoint, credential=credential)
            )
            client = self._stack.enter_context(project.get_openai_client())
            self._client = client.with_options(timeout=self.timeout_s, max_retries=2)
        return self._client

    def _call(self, input_items: Any) -> ModelTurn:
        client = self._ensure_client()
        started = time.perf_counter()
        kwargs = self._request_kwargs(input_items)
        if self._previous_id:
            kwargs["previous_response_id"] = self._previous_id
        response = client.responses.create(**kwargs)
        latency = (time.perf_counter() - started) * 1000
        self._previous_id = response.id
        calls = [
            ToolCallRequest(call_id=item.call_id, name=item.name, arguments=item.arguments)
            for item in response.output
            if getattr(item, "type", None) == "function_call"
        ]
        usage = response.usage
        return ModelTurn(
            tool_calls=calls,
            text=None if calls else (response.output_text or ""),
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            latency_ms=latency,
        )

    def _request_kwargs(self, input_items: Any) -> dict[str, Any]:
        return {
            "model": self.deployment,
            "instructions": self._instructions,
            "input": input_items,
            "tools": self._tools,
            "max_output_tokens": self.max_output_tokens,
        }

    def start(self, instructions: str, task: str, tools: list[dict[str, Any]]) -> ModelTurn:
        self._instructions, self._tools, self._previous_id = instructions, tools, None
        return self._call(task)

    def respond(self, outputs: list[tuple[str, str]]) -> ModelTurn:
        return self._call(
            [
                {"type": "function_call_output", "call_id": cid, "output": out}
                for cid, out in outputs
            ]
        )

    def close(self) -> None:
        self._stack.close()
        self._client = None


class FoundryAgentModel(FoundryResponsesModel):
    """PAID. Routes each turn to a registered Foundry agent (`agent_reference`) instead of sending
    model, instructions and tools inline. Function calls still come back to the harness and run
    through `execute_tool` with trusted scope. `start` refuses to run if the harness's
    instructions and tools differ from the registered definition (hash check)."""

    def __init__(
        self, agent_name: str, version: str, deployment: str, expected_sha256: str,
        *, max_output_tokens: int = 2000, timeout_s: float = 60.0,
    ) -> None:  # fmt: skip
        super().__init__(deployment, max_output_tokens=max_output_tokens, timeout_s=timeout_s)
        self.name = f"foundry-agent:{agent_name}@{version}"
        self.agent_name, self.version, self.expected_sha256 = agent_name, version, expected_sha256

    def _request_kwargs(self, input_items: Any) -> dict[str, Any]:
        ref = {"type": "agent_reference", "name": self.agent_name, "version": self.version}
        return {"input": input_items, "max_output_tokens": self.max_output_tokens,
                "extra_body": {"agent_reference": ref}}  # fmt: skip

    def start(self, instructions: str, task: str, tools: list[dict[str, Any]]) -> ModelTurn:
        payload = {"model": self.deployment, "instructions": instructions, "tools": tools}
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        if digest != self.expected_sha256:
            raise RuntimeError(
                f"{self.agent_name}: harness definition differs from registered agent"
            )
        return super().start(instructions, task, tools)
