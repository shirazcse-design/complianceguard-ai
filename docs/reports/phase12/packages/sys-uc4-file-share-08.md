# System package: sys-uc4-file-share-08

State: **PENDING_SIGNOFF** · owner Priya Raman · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system enforces multifactor authentication for network access for standard user accounts and for both local console and network access for the 30 accounts currently treated as privileged in the identity provider configuration. However, the system has not identified which accounts are privileged. Because privileged accounts are not identified, the implementation does not fully meet the requirement that all privileged accounts use multifactor authentication for both local console and network access. No exemption record is described here.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-file-share-3.5.3-1, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

The system defines required audit event types and audit record content, and audit logging is enabled. Logged event types include logon, logoff, privilege use, account management, and policy change, and records contain the defined content. However, observed audit retention is 335 days, which is below the required 365 days. The control is therefore not fully implemented for retention.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-file-share-3.3.1-1, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

The implementation for this control cannot be described because no assessment evidence was provided. To determine whether actions can be attributed to individual users, evidence is needed showing the audit record fields in use, whether shared or generic interactive accounts are prohibited in this system, and how any service accounts are mapped to named owners.

*Claims checked: status:3.3.2, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4, policy:orion-ia-standard:section:2*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: not satisfied. The available configuration export shows that multifactor authentication is configured for network access for 387 nonprivileged accounts and for both local console and network access for 30 accounts counted as privileged. However, the configuration data also shows that privileged accounts are not identified. Because privileged accounts are not identified, the assessor could not determine that all privileged accounts are subject to the privileged access requirements. The gap is the absence of privileged account identification. Additional evidence that would close the gap includes an authoritative privileged account inventory or role mapping showing which accounts are privileged and demonstrating that each such account is covered by the required multifactor authentication controls.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-file-share-3.5.3-1, date:ev-uc4-file-share-3.5.3-1:observed_at, date:ev-uc4-file-share-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

Assessment result: not satisfied. The configuration export shows that required audit event types are specified, audit record content is defined, audit logging is enabled, and the logged event types include logon, logoff, privilege use, account management, and policy change. The records also contain the defined content. The gap is retention: the observed retention period is 335 days, which is below the 365-day requirement. Evidence sufficient to show closure would include updated SIEM or archive retention settings and confirmation from current configuration or retention reports that audit records are retained for at least 365 days, with the most recent 90 days online and searchable if applicable.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-file-share-3.3.1-1, date:ev-uc4-file-share-3.3.1-1:observed_at, date:ev-uc4-file-share-3.3.1-1:valid_until, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: insufficient evidence. No evidence was provided for this control. On the current record, the assessor could not determine whether audit records contain the fields needed for attribution, whether shared or generic interactive accounts are prohibited in this system, or whether each service account is mapped to a named owner. Evidence still needed includes sample audit records or logging configuration showing the required fields, account management records showing the absence of shared or generic interactive accounts, and a service account inventory with named owners.

*Claims checked: status:3.3.2, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4, policy:orion-ia-standard:section:2*

## Plan of Action and Milestones (POA&M)

- **3.5.3** (due 2026-12-30): Privileged accounts are not identified, so the system cannot demonstrate that all privileged accounts are subject to the required multifactor authentication controls for both local console and network access.
  - Create and approve an authoritative inventory of all privileged accounts and privileged roles for the system.
  - Map existing accounts to the privileged inventory and reconcile any accounts with elevated access that are not currently designated as privileged.
  - Update identity provider policies and group assignments so every identified privileged account is covered by the required MFA controls for local console and network access.
  - Retest the privileged account population and retain evidence showing the full identified set is enforced under the required MFA controls.
- **3.3.1** (due 2026-12-30): Audit record retention is configured or operating at 335 days, which is below the required 365-day retention period.
  - Update SIEM and any archive retention settings to retain audit records for at least 365 days.
  - Verify that the most recent 90 days remain online and searchable where required by the standard.
  - Run a retention validation report or configuration export confirming the effective retention period is 365 days or greater.
  - Collect and store updated evidence demonstrating compliant retention settings and observed retention.
