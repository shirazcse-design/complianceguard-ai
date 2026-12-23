"""Offline check of function-tool schemas against the Azure Responses API rules (Phase 12).

Phase 11 found a schema Azure rejected only at paid-run time (a required property had been
stripped). This catches that class of problem in tests: the top level must be an object without
oneOf/anyOf/allOf/enum/const/not, and at every level each `required` name must be a property.
"""

from __future__ import annotations

from typing import Any

FORBIDDEN_TOP_LEVEL = ("oneOf", "anyOf", "allOf", "enum", "const", "not")


def schema_problems(spec: dict[str, Any]) -> list[str]:
    params = spec.get("parameters", {})
    problems = []
    if params.get("type") != "object":
        problems.append("top level must have type 'object'")
    problems += [f"top level must not have {k}" for k in FORBIDDEN_TOP_LEVEL if k in params]

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if "$ref" in node:
                problems.append(f"{path}: unresolved $ref")
            props = node.get("properties", {})
            missing = set(node.get("required", [])) - set(props)
            if missing:
                problems.append(f"{path}: required but not defined: {sorted(missing)}")
            for k, v in props.items():
                walk(v, f"{path}.{k}")
            for k in ("items", "additionalProperties"):
                if isinstance(node.get(k), dict):
                    walk(node[k], f"{path}[{k}]")
            for k in ("anyOf", "oneOf", "allOf"):
                for i, sub in enumerate(node.get(k, [])):
                    walk(sub, f"{path}.{k}[{i}]")

    walk(params, spec.get("name", "?"))
    return problems
