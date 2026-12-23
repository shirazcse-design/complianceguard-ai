from __future__ import annotations

import pytest

from complianceguard.guardrails.authorization import Role
from complianceguard.intake import IntakeError, validate_case_request
from tests.conftest import TENANT, context, principal

REQUEST = {
    "case_id": "case-100",
    "title": "Assess MFA for payments API",
    "system_id": "sys-payments",
    "environment": "production",
    "control_ids": ["3.5.3", "3.3.1"],
}


def _analyst():
    return context(principal(Role.COMPLIANCE_ANALYST, pid="analyst-9"), case_id=None)


def test_valid_request_binds_tenant_and_requester_from_context():
    case = validate_case_request(REQUEST, _analyst())
    assert case.tenant_id == TENANT and case.scope.tenant_id == TENANT
    assert case.requested_by == "analyst-9"


@pytest.mark.parametrize("field", ["tenant_id", "requested_by"])
def test_identity_fields_in_body_rejected(field):
    with pytest.raises(IntakeError):
        validate_case_request({**REQUEST, field: "spoofed"}, _analyst())


def test_unsupported_controls_rejected():
    with pytest.raises(IntakeError, match="unsupported controls"):
        validate_case_request({**REQUEST, "control_ids": ["3.5.3", "3.1.1"]}, _analyst())


@pytest.mark.parametrize(
    "override",
    [{"control_ids": []}, {"control_ids": ["3.5.3", "3.5.3"]}, {"environment": "moon"}],
)
def test_invalid_scope_rejected(override):
    with pytest.raises(IntakeError):
        validate_case_request({**REQUEST, **override}, _analyst())


def test_unknown_system_rejected():
    with pytest.raises(IntakeError, match="unknown system"):
        validate_case_request(REQUEST, _analyst(), known_systems=frozenset({"sys-other"}))


@pytest.mark.parametrize("role", [Role.AGENT_SERVICE, Role.AUDITOR, Role.CONTROL_OWNER])
def test_only_authorized_roles_create_cases(role):
    with pytest.raises(IntakeError, match="not authorized"):
        validate_case_request(REQUEST, context(principal(role), case_id=None))
