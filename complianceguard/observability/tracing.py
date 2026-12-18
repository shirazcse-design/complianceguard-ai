"""Tracing facade with mandatory redaction (PRD §15).

`NoopTracer` is the default, so offline code and tests make no network calls.
`LangfuseTracer` wraps a Langfuse client using the same API as scripts/test_langfuse.py
(`start_as_current_observation` + `update` + `flush`). Every input, output and metadata
payload passes through `redact()` before it reaches the client.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol

from complianceguard.observability.redaction import redact


class Span(Protocol):
    def update(self, **fields: Any) -> None: ...


class Tracer(Protocol):
    def span(
        self,
        name: str,
        *,
        input: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any: ...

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
    ) -> Iterator[_NoopSpan]:
        yield _NoopSpan()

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

        # Name the service explicitly; otherwise traces show "unknown_service:python".
        os.environ.setdefault("OTEL_SERVICE_NAME", "complianceguard-ai")
        from langfuse import get_client  # optional dependency: .[observability]

        return cls(get_client(), base_metadata=base_metadata)

    @contextmanager
    def span(
        self,
        name: str,
        *,
        input: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[_RedactingSpan]:
        with self._client.start_as_current_observation(as_type="span", name=name) as inner:
            span = _RedactingSpan(inner)
            span.update(input=input or {}, metadata={**self._base_metadata, **(metadata or {})})
            yield span

    def flush(self) -> None:
        self._client.flush()
