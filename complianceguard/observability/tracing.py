"""Tracing facade with mandatory redaction (PRD §15).

`NoopTracer` is the default, so offline code and tests make no network calls.
`LangfuseTracer` wraps a Langfuse client using the same API as scripts/test_langfuse.py
(`start_as_current_observation` + `update` + `flush`). Every input, output, metadata, attribute
and score comment passes through `redact()` before it reaches the client.

Agent observability (Phase 9) uses Langfuse's typed observations: `agent` for a run or a
multi-agent stage, `generation` for model calls (model name + token usage), `tool` for tool
calls and `guardrail` for deterministic checks. `trace_attributes` groups traces into sessions
with tags, and `score` attaches evaluation results (rules status, gold match, judge verdicts).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal, Protocol

from complianceguard.observability.redaction import redact

ObservationType = Literal["span", "agent", "generation", "tool", "guardrail", "chain", "evaluator"]
ScoreType = Literal["BOOLEAN", "NUMERIC", "CATEGORICAL"]


class Span(Protocol):
    def update(self, **fields: Any) -> None: ...


class Tracer(Protocol):
    def span(
        self,
        name: str,
        *,
        input: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        as_type: ObservationType = "span",
    ) -> Any: ...

    def trace_attributes(
        self,
        *,
        trace_name: str | None = None,
        session_id: str | None = None,
        user_id: str | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, str] | None = None,
        version: str | None = None,
    ) -> Any: ...

    def score(
        self,
        name: str,
        value: float | str,
        *,
        trace_id: str | None,
        data_type: ScoreType = "BOOLEAN",
        comment: str | None = None,
    ) -> None: ...

    def current_trace_id(self) -> str | None: ...

    def flush(self) -> None: ...


class _NoopSpan:
    def update(self, **fields: Any) -> None:
        return None


class NoopTracer:
    @contextmanager
    def span(
        self,
        name: str,
        *,
        input: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        as_type: ObservationType = "span",
    ) -> Iterator[_NoopSpan]:
        yield _NoopSpan()

    @contextmanager
    def trace_attributes(self, **attributes: Any) -> Iterator[None]:
        yield None

    def score(self, name: str, value: float | str, *, trace_id: str | None, **kw: Any) -> None:
        return None

    def current_trace_id(self) -> str | None:
        return None

    def flush(self) -> None:
        return None


class _RedactingSpan:
    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def update(self, **fields: Any) -> None:
        self._inner.update(**{key: redact(value) for key, value in fields.items()})


class LangfuseTracer:
    """Redacting wrapper over a Langfuse client. Network use only when a span is emitted."""

    def __init__(self, client: Any, *, base_metadata: dict[str, Any] | None = None) -> None:
        self._client = client
        self._base_metadata = base_metadata or {}

    @classmethod
    def from_env(cls, *, base_metadata: dict[str, Any] | None = None) -> LangfuseTracer:
        import os
        from pathlib import Path

        from dotenv import load_dotenv

        # Loads LANGFUSE_* into this process only (never printed); existing env vars win.
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        # Name the service explicitly; otherwise traces show "unknown_service:python".
        os.environ.setdefault("OTEL_SERVICE_NAME", "complianceguard-ai")
        os.environ.setdefault("LANGFUSE_TRACING_ENVIRONMENT", "development")
        from langfuse import get_client  # optional dependency: .[observability]

        return cls(get_client(), base_metadata=base_metadata)

    @contextmanager
    def span(
        self,
        name: str,
        *,
        input: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        as_type: ObservationType = "span",
    ) -> Iterator[_RedactingSpan]:
        with self._client.start_as_current_observation(as_type=as_type, name=name) as inner:
            span = _RedactingSpan(inner)
            span.update(input=input or {}, metadata={**self._base_metadata, **(metadata or {})})
            yield span

    @contextmanager
    def trace_attributes(
        self,
        *,
        trace_name: str | None = None,
        session_id: str | None = None,
        user_id: str | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, str] | None = None,
        version: str | None = None,
    ) -> Iterator[None]:
        """Applies to every observation created inside (Langfuse `propagate_attributes`)."""
        from langfuse import propagate_attributes

        clean_meta = {k: str(redact(v))[:200] for k, v in (metadata or {}).items()}
        with propagate_attributes(
            trace_name=trace_name, session_id=session_id, user_id=user_id,
            tags=[str(redact(t))[:200] for t in tags or []] or None,
            metadata=clean_meta or None, version=version,
        ):  # fmt: skip
            yield None

    def score(
        self,
        name: str,
        value: float | str,
        *,
        trace_id: str | None,
        data_type: ScoreType = "BOOLEAN",
        comment: str | None = None,
    ) -> None:
        if not trace_id:
            return
        self._client.create_score(
            name=name, value=value, trace_id=trace_id, data_type=data_type,
            comment=redact(comment) if comment else None,
        )  # fmt: skip

    def current_trace_id(self) -> str | None:
        return self._client.get_current_trace_id()

    def flush(self) -> None:
        self._client.flush()
