# System package: sys-uc4-data-warehouse-05

State: **BLOCKED** · owner James O'Connor · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system enforces multifactor authentication for network access by standard user accounts and for both local console access and network access by privileged accounts. The configured population includes 19 privileged accounts, all 19 of which require MFA for local access and all 19 for network access. The system also includes 381 nonprivileged accounts, and all 381 require MFA for network access. This implementation aligns with the identified authentication requirements for privileged and standard user access.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-data-warehouse-3.5.3-1, date:ev-uc4-data-warehouse-3.5.3-1:observed_at, date:ev-uc4-data-warehouse-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

The system defines the required audit event types and audit record content, and the available configuration indicates retention exceeding the 365-day requirement. However, audit logging is disabled. Because logging is not enabled, the control is not implemented as required and the system is not currently generating the required audit records despite the configured definitions and retention settings.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-data-warehouse-3.3.1-1, date:ev-uc4-data-warehouse-3.3.1-1:observed_at, date:ev-uc4-data-warehouse-3.3.1-1:valid_until, policy:orion-audit-standard:section:0*

### 3.3.2

The system defines audit record content for user identity, and no shared interactive accounts were identified. However, the available audit records do not include a unique user identifier. As a result, user actions are not attributable through the audit trail as required, and the control is not implemented satisfactorily.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-data-warehouse-3.3.2-1, date:ev-uc4-data-warehouse-3.3.2-1:observed_at, date:ev-uc4-data-warehouse-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: SATISFIED. Configuration evidence shows that privileged accounts have been identified and that all privileged accounts require multifactor authentication for both local console and network access. The same evidence shows that all nonprivileged accounts require multifactor authentication for network access. Specifically, 19 privileged accounts were identified, with 19 covered by local MFA and 19 covered by network MFA, and 381 nonprivileged accounts were covered by network MFA. The available evidence is sufficient to support the result. No gap was identified based on the assessed evidence.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-data-warehouse-3.5.3-1, date:ev-uc4-data-warehouse-3.5.3-1:observed_at, date:ev-uc4-data-warehouse-3.5.3-1:valid_until*

### 3.3.1

Assessment result: NOT_SATISFIED. The system specifies the required audit event types and defines audit record content. The configuration also indicates a retention setting of 494 days against a 365-day requirement. However, the assessed configuration shows that audit logging is disabled. Because logging is disabled, the system is not meeting the requirement to generate the required audit records even though event selection, record content, and retention settings are otherwise defined. The evidence is sufficient to support this result. Gap: audit logging must be enabled so the required events are recorded with the defined content and retained per policy.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-data-warehouse-3.3.1-1, date:ev-uc4-data-warehouse-3.3.1-1:observed_at, date:ev-uc4-data-warehouse-3.3.1-1:valid_until, policy:orion-audit-standard:section:0*

### 3.3.2

Assessment result: NOT_SATISFIED. The system defines audit content related to user identity, and no shared interactive accounts were identified. However, the assessed audit records do not include a unique user identifier. This prevents the audit trail from attributing actions to a uniquely identified user as required. The evidence is sufficient to support this result. Gap: audit records must include a unique user identifier for each recorded event.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-data-warehouse-3.3.2-1, date:ev-uc4-data-warehouse-3.3.2-1:observed_at, date:ev-uc4-data-warehouse-3.3.2-1:valid_until, policy:orion-audit-standard:section:1*

## Plan of Action and Milestones (POA&M)

- **3.3.1** (due 2026-12-30): Audit logging is disabled, so required audit events are not being recorded even though event types, record content, and retention settings are defined.
  - Enable audit logging for the system and verify that logging is active in the production environment.
  - Configure the system to record the required event types: logon, logoff, privilege use, account management, and policy change.
  - Validate that generated audit records contain the defined content and are forwarded to the SIEM.
  - Collect updated configuration and sample audit record evidence demonstrating active logging and required retention settings.
- **3.3.2** (due 2026-12-30): Audit records do not include a unique user identifier, preventing reliable attribution of actions to individual users.
  - Update audit logging configuration so each audit record includes a unique user identifier.
  - Test representative events to confirm the unique user identifier is present in generated audit records.
  - Verify that downstream SIEM ingestion preserves the unique user identifier field for searchable records.
  - Collect updated configuration and sample audit record evidence showing user-attributable audit entries.

## Why this package is blocked

- code: SAR 3.5.3 3.5.3-a-10: ev-uc4-data-warehouse-3.5.3-1:valid_until is 2027-11-20, not ''
