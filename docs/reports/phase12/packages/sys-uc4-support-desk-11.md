# System package: sys-uc4-support-desk-11

State: **PENDING_SIGNOFF** · owner Wei Zhang · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system enforces multifactor authentication for account access in production. Privileged accounts are identified, and all 22 privileged accounts use multifactor authentication for both local console access and network access. All 339 nonprivileged accounts use multifactor authentication for network access. The implementation is aligned to the Orion Identification and Authentication Standard passages requiring multifactor authentication for privileged local and network access and for standard user network access. No exemption is documented in the available materials.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-support-desk-3.5.3-1, date:ev-uc4-support-desk-3.5.3-1:observed_at, date:ev-uc4-support-desk-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:3*

### 3.3.1

The system defines required audit event types and audit record content, and audit logging is enabled. Logged event types include logon, logoff, privilege use, account management, and policy change, and records contain the defined content. However, the implemented retention period does not meet the defined online searchable retention period shown in the available materials. The configured retention requirement is 90 days, and the observed retention is 60 days, so the control is not fully implemented. The available policy passages also state that audit records are retained for 365 days and that the most recent 90 days remain online and searchable, which requires further review against the system configuration.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:observed_retention_days, evidence:ev-uc4-support-desk-3.3.1-1, date:ev-uc4-support-desk-3.3.1-1:observed_at, date:ev-uc4-support-desk-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

The system defines user identity content in audit records, and records include a unique user identifier. However, the environment includes 6 shared accounts. Because shared or generic interactive accounts are prohibited by the available policy passage, actions cannot be fully traced to individual users while those accounts remain in use. The control is therefore not fully implemented.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-support-desk-3.3.2-1, date:ev-uc4-support-desk-3.3.2-1:observed_at, date:ev-uc4-support-desk-3.3.2-1:valid_until, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: satisfied. The reviewed configuration export shows that privileged accounts are identified, with 22 privileged accounts present. All 22 privileged accounts use multifactor authentication for local console access and for network access. The same evidence shows 339 nonprivileged accounts, and all 339 use multifactor authentication for network access. The assessed implementation aligns with the cited Orion Identification and Authentication Standard passages for privileged and standard user access. No gap was identified from the available materials. Additional evidence would be needed only if verification of authenticator type or any exemption approval were required.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-support-desk-3.5.3-1, date:ev-uc4-support-desk-3.5.3-1:observed_at, date:ev-uc4-support-desk-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

Assessment result: not satisfied. The reviewed configuration export shows that required audit event types are specified, audit record content is defined, audit logging is enabled, and records contain the defined content. Logged event types are logon, logoff, privilege use, account management, and policy change. The retention-related requirement shown in the available materials is 90 days, but observed retention is 60 days, leaving the retention objective unmet. Reviewer note: the system's configured retention requirement of 90 days is below the Orion Audit Logging Standard passage that states audit records are retained for 365 days and that the most recent 90 days remain online and searchable; a reviewer must determine which requirement applies. Gap: increase retention to at least the applicable required period and confirm that the online searchable period is met. Evidence still needed: confirmation of the authoritative retention requirement for this system if the policy passage is to be enforced directly.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:observed_retention_days, evidence:ev-uc4-support-desk-3.3.1-1, date:ev-uc4-support-desk-3.3.1-1:observed_at, date:ev-uc4-support-desk-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: not satisfied. The reviewed configuration export shows that user identity content is defined in audit records and that records include a unique user identifier. However, 6 shared accounts remain in the environment. The cited Orion Audit Logging Standard passage prohibits shared or generic interactive accounts, and the presence of those accounts prevents full attribution of actions to individual users. Gap: eliminate shared interactive accounts or replace them with individually assigned accounts and named ownership where applicable. Evidence still needed after remediation: updated account inventory and configuration evidence showing that shared accounts have been removed or converted.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-support-desk-3.3.2-1, date:ev-uc4-support-desk-3.3.2-1:observed_at, date:ev-uc4-support-desk-3.3.2-1:valid_until, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Plan of Action and Milestones (POA&M)

- **3.3.1** (due 2026-12-30): Audit retention is not implemented to the level shown in the available materials: the configured retention requirement is 90 days and observed retention is 60 days, leaving the retention objective unmet.
  - Confirm the authoritative retention requirement for the system and document the approved retention baseline.
  - Update SIEM and log pipeline retention settings to meet or exceed the approved requirement, including the required online searchable period.
  - Validate retained audit data availability through configuration review and test searches across the required retention window.
  - Obtain assessor re-evaluation with updated retention evidence before 2026-12-30.
- **3.3.2** (due 2026-12-30): Six shared accounts remain in use, preventing reliable attribution of actions to individual users.
  - Identify all six shared accounts, their owners, usage patterns, and any dependent processes.
  - Replace shared interactive accounts with individually assigned accounts and assign named owners to any remaining service accounts as applicable.
  - Disable or remove the shared accounts after transition and update account management records.
  - Collect updated account inventory and configuration evidence showing that shared accounts are no longer used before 2026-12-30.
