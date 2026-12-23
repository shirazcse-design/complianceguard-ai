"""MCP server exposing the seven typed tools in PRD §10 (Phase 4; ADR-0009).

The package is `complianceguard.mcp` so that it does not shadow the official `mcp` SDK.
The server binds identity and scope from trusted context (guardrails.authorization), denies
by default and exposes no approval tool. Not implemented yet.
"""
