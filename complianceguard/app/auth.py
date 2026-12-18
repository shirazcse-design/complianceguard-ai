"""Development-only authentication: HMAC-signed, short-lived tokens for synthetic demo users.

This is a local stand-in for Microsoft Entra ID (ADR-0013). It refuses to run outside the
`development` or `test` environment and without a secret of at least 32 characters. Tokens are
`base64url(payload).base64url(hmac_sha256(payload))`; the signature is checked with a
constant-time comparison before the payload is trusted. Roles and tenants come from the
server-side user directory below, never from the token or the request body.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass

from complianceguard.config import Settings
from complianceguard.guardrails.authorization import Role

TOKEN_TTL_SECONDS = 3600
MIN_SECRET_LENGTH = 32
ALLOWED_ENVIRONMENTS = frozenset({"development", "test"})


@dataclass(frozen=True)
class DemoUser:
    user_id: str
    display_name: str
    role: Role
    tenant_id: str


ORION, VEGA = "tenant-orion-synth", "tenant-vega-synth"
DEMO_USERS: dict[str, DemoUser] = {
    u.user_id: u
    for u in (
        DemoUser("analyst-ana", "Ana (Compliance analyst)", Role.COMPLIANCE_ANALYST, ORION),
        DemoUser("analyst-raj", "Raj (Compliance analyst)", Role.COMPLIANCE_ANALYST, ORION),
        DemoUser("owner-omar", "Omar (Control owner)", Role.CONTROL_OWNER, ORION),
        DemoUser("owner-olga", "Olga (Control owner)", Role.CONTROL_OWNER, ORION),
        DemoUser("auditor-ada", "Ada (Auditor)", Role.AUDITOR, ORION),
        DemoUser("grc-gil", "Gil (GRC leader)", Role.GRC_LEADER, ORION),
        DemoUser("vega-vic", "Vic (Vega analyst)", Role.COMPLIANCE_ANALYST, VEGA),
    )
}


class AuthError(PermissionError):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class DevTokenSigner:
    def __init__(self, settings: Settings) -> None:
        if settings.environment not in ALLOWED_ENVIRONMENTS:
            raise RuntimeError("dev auth is disabled outside development/test environments")
        secret = settings.cg_dev_auth_secret
        if secret is None or len(secret.get_secret_value()) < MIN_SECRET_LENGTH:
            raise RuntimeError(
                f"CG_DEV_AUTH_SECRET must be set (at least {MIN_SECRET_LENGTH} characters)"
            )
        self._key = secret.get_secret_value().encode()
        self._env = settings.environment

    def _sign(self, payload: bytes) -> str:
        return _b64(hmac.new(self._key, payload, hashlib.sha256).digest())

    def issue(self, user_id: str, *, now: float | None = None) -> str:
        if user_id not in DEMO_USERS:
            raise AuthError("unknown demo user")
        issued = int(now if now is not None else time.time())
        payload = json.dumps(
            {"sub": user_id, "iat": issued, "exp": issued + TOKEN_TTL_SECONDS, "env": self._env},
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
        return f"{_b64(payload)}.{self._sign(payload)}"

    def verify(self, token: str, *, now: float | None = None) -> DemoUser:
        try:
            body, signature = token.split(".")
            payload = _unb64(body)
        except (ValueError, TypeError) as exc:
            raise AuthError("malformed token") from exc
        if not hmac.compare_digest(self._sign(payload), signature):
            raise AuthError("invalid token signature")
        claims = json.loads(payload)
        if claims.get("env") != self._env:
            raise AuthError("token issued for another environment")
        if (now if now is not None else time.time()) >= claims.get("exp", 0):
            raise AuthError("token expired")
        user = DEMO_USERS.get(claims.get("sub", ""))
        if user is None:
            raise AuthError("unknown user")
        return user
