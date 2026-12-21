# System package: sys-uc4-build-ci-06

State: **PENDING_SIGNOFF** · owner Aisha Bello · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

Multifactor authentication requirements are defined for both standard and privileged access. The available evidence for this system is a screenshot of the MFA policy page, but that evidence is no longer within its validity window. Based on the current record, implementation of multifactor authentication for network access and any privileged access cannot be confirmed. Updated evidence is needed to show the current MFA configuration, the authenticator methods in use, and any approved exemption records if exemptions exist.

*Claims checked: status:3.5.3, evidence:ev-uc4-build-ci-3.5.3-1, date:ev-uc4-build-ci-3.5.3-1:observed_at, date:ev-uc4-build-ci-3.5.3-1:valid_until, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

The system defines required audit event types and audit record content, and audit logging is enabled. Logged event types include logon, logoff, privilege use, account management, and policy change. Audit records include the defined content, and retention exceeds the 365-day requirement, with 540 days observed. Based on the available configuration export, the control is implemented for this system.

*Claims checked: status:3.3.1, evidence:ev-uc4-build-ci-3.3.1-1, date:ev-uc4-build-ci-3.3.1-1:observed_at, date:ev-uc4-build-ci-3.3.1-1:valid_until, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, policy:orion-audit-standard:section:0*

### 3.3.2

Audit records include a unique user identifier, but the system still has shared accounts. Six shared accounts prevent actions from being traced to individual users. Because shared or generic interactive accounts are prohibited and actions must remain attributable to an individual, this control is not implemented for the current system state.

*Claims checked: status:3.3.2, evidence:ev-uc4-build-ci-3.3.2-1, date:ev-uc4-build-ci-3.3.2-1:observed_at, date:ev-uc4-build-ci-3.3.2-1:valid_until, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: INSUFFICIENT EVIDENCE. One screenshot of the MFA policy page was provided, but it was observed on 2025-10-06 and was valid only through 2026-10-06, so it does not support the system state as of 2026-11-30. The applicable policy requires multifactor authentication for standard user network access, phishing-resistant multifactor authentication for privileged accounts, and written, time-bound approval with risk register tracking for any exemption. Current evidence is still needed to show the active MFA configuration for standard and privileged access and any active exemption documentation, if applicable.

*Claims checked: status:3.5.3, evidence:ev-uc4-build-ci-3.5.3-1, date:ev-uc4-build-ci-3.5.3-1:observed_at, date:ev-uc4-build-ci-3.5.3-1:valid_until, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

Assessment result: SATISFIED. The reviewed configuration export shows that required event types are specified, audit record content is defined, and audit logging is enabled. Logged event types include logon, logoff, privilege use, account management, and policy change. Audit records contain the defined content, and observed retention is 540 days, which exceeds the 365-day requirement. No gap was identified from the available evidence.

*Claims checked: status:3.3.1, evidence:ev-uc4-build-ci-3.3.1-1, date:ev-uc4-build-ci-3.3.1-1:observed_at, date:ev-uc4-build-ci-3.3.1-1:valid_until, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: NOT SATISFIED. The reviewed configuration export indicates that user identity content is defined and that records include a unique user ID. However, six shared accounts remain in use. This prevents actions from being traced to individual users and does not meet the policy requirement that shared or generic interactive accounts are prohibited and service accounts are mapped to named owners. Gap: eliminate or replace the six shared accounts and ensure remaining non-person accounts are attributable to named owners.

*Claims checked: status:3.3.2, evidence:ev-uc4-build-ci-3.3.2-1, date:ev-uc4-build-ci-3.3.2-1:observed_at, date:ev-uc4-build-ci-3.3.2-1:valid_until, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Plan of Action and Milestones (POA&M)

- **3.3.2** (due 2026-12-30): Six shared accounts prevent actions from being traced to individual users, leaving the system out of compliance with the requirement to prohibit shared or generic interactive accounts and maintain attributable account ownership.
  - Inventory the six shared accounts and classify each as interactive or service use, with a named remediation owner for each account.
  - Disable or replace all shared interactive accounts with individual user accounts and update access procedures accordingly.
  - Map every remaining service account to a named owner and document the ownership record in the account inventory.
  - Validate through updated logging and account configuration evidence that no shared interactive accounts remain and that actions are attributable to individuals.
