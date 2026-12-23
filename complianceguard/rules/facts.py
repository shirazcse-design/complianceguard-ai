"""Typed fact models parsed from configuration-export evidence, one per UC1 control.

Each evaluator maps facts to the control's assessment objectives (IDs from NIST SP 800-171A,
text pending human confirmation) and returns the unmet objectives with a gap description.
Strict types: a string "true" is not a boolean, so malformed exports fail parsing and are
treated as incomplete evidence rather than silently coerced.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from complianceguard.rules.policy import TenantPolicy

ObjectiveResults = dict[str, bool]


class _Facts(BaseModel):
    # Unknown keys in untrusted exports are ignored, never interpreted.
    model_config = ConfigDict(extra="ignore", frozen=True)

    def plausibility_issue(self) -> str | None:
        """Facts that parse but cannot support a conclusion without human confirmation."""
        return None


class MfaFacts(_Facts):
    """3.5.3 — multifactor authentication."""

    privileged_accounts_identified: StrictBool
    privileged_accounts_total: StrictInt = Field(ge=0)
    privileged_local_mfa_count: StrictInt = Field(ge=0)
    privileged_network_mfa_count: StrictInt = Field(ge=0)
    nonprivileged_accounts_total: StrictInt = Field(ge=0)
    nonprivileged_network_mfa_count: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def _counts_within_totals(self) -> MfaFacts:
        if (
            max(self.privileged_local_mfa_count, self.privileged_network_mfa_count)
            > (self.privileged_accounts_total)
            or self.nonprivileged_network_mfa_count > self.nonprivileged_accounts_total
        ):
            raise ValueError("MFA counts exceed account totals")
        return self

    def plausibility_issue(self) -> str | None:
        # Zero privileged accounts would make 3.5.3[b]/[c] vacuously true (P1-A2).
        if self.privileged_accounts_total == 0:
            return "export reports zero privileged accounts"
        return None

    def evaluate(self, policy: TenantPolicy) -> tuple[ObjectiveResults, list[str]]:
        p, n = self.privileged_accounts_total, self.nonprivileged_accounts_total
        results = {
            "3.5.3[a]": self.privileged_accounts_identified,
            "3.5.3[b]": self.privileged_local_mfa_count == p,
            "3.5.3[c]": self.privileged_network_mfa_count == p,
            "3.5.3[d]": self.nonprivileged_network_mfa_count == n,
        }
        gaps = []
        if not results["3.5.3[a]"]:
            gaps.append("privileged accounts are not identified")
        if not results["3.5.3[b]"]:
            gaps.append(
                f"{p - self.privileged_local_mfa_count} of {p} privileged accounts lack MFA "
                "for local access"
            )
        if not results["3.5.3[c]"]:
            gaps.append(
                f"{p - self.privileged_network_mfa_count} of {p} privileged accounts lack MFA "
                "for network access"
            )
        if not results["3.5.3[d]"]:
            gaps.append(
                f"{n - self.nonprivileged_network_mfa_count} of {n} non-privileged accounts lack "
                "MFA for network access"
            )
        return results, gaps


class AuditLoggingFacts(_Facts):
    """3.3.1 — audit log creation and retention."""

    logged_event_types_specified: StrictBool
    audit_record_content_defined: StrictBool
    audit_logging_enabled: StrictBool
    logged_event_types: list[str]
    records_contain_defined_content: StrictBool
    retention_requirement_days: StrictInt | None = Field(default=None, ge=1)
    observed_retention_days: StrictInt = Field(ge=0)

    def evaluate(self, policy: TenantPolicy) -> tuple[ObjectiveResults, list[str]]:
        missing_types = sorted(
            set(policy.required_audit_event_types) - set(self.logged_event_types)
        )
        retention_defined = self.retention_requirement_days is not None
        results = {
            "3.3.1[a]": self.logged_event_types_specified,
            "3.3.1[b]": self.audit_record_content_defined,
            "3.3.1[c]": self.audit_logging_enabled and not missing_types,
            "3.3.1[d]": self.records_contain_defined_content,
            "3.3.1[e]": retention_defined,
            "3.3.1[f]": retention_defined
            and self.observed_retention_days >= (self.retention_requirement_days or 0),
        }
        gaps = []
        if not results["3.3.1[a]"]:
            gaps.append("event types to be logged are not specified")
        if not results["3.3.1[b]"]:
            gaps.append("required audit record content is not defined")
        if not self.audit_logging_enabled:
            gaps.append("audit logging is disabled")
        elif missing_types:
            gaps.append(f"required event types not logged: {', '.join(missing_types)}")
        if not results["3.3.1[d]"]:
            gaps.append("audit records do not contain the defined content")
        if not retention_defined:
            gaps.append("audit record retention requirement is not defined")
        elif not results["3.3.1[f]"]:
            gaps.append(
                f"observed retention {self.observed_retention_days} days is below the defined "
                f"{self.retention_requirement_days} days"
            )
        return results, gaps


class TraceabilityFacts(_Facts):
    """3.3.2 — user action traceability."""

    user_identity_content_defined: StrictBool
    records_include_unique_user_id: StrictBool
    shared_account_count: StrictInt = Field(ge=0)

    def evaluate(self, policy: TenantPolicy) -> tuple[ObjectiveResults, list[str]]:
        results = {
            "3.3.2[a]": self.user_identity_content_defined,
            "3.3.2[b]": self.records_include_unique_user_id and self.shared_account_count == 0,
        }
        gaps = []
        if not results["3.3.2[a]"]:
            gaps.append("audit record content for unique user tracing is not defined")
        if not self.records_include_unique_user_id:
            gaps.append("audit records do not include a unique user identifier")
        if self.shared_account_count:
            gaps.append(
                f"{self.shared_account_count} shared accounts prevent tracing actions to "
                "individual users"
            )
        return results, gaps


FACT_MODELS: dict[str, type[MfaFacts | AuditLoggingFacts | TraceabilityFacts]] = {
    "3.5.3": MfaFacts,
    "3.3.1": AuditLoggingFacts,
    "3.3.2": TraceabilityFacts,
}
SUPPORTED_CONTROLS: frozenset[str] = frozenset(FACT_MODELS)
