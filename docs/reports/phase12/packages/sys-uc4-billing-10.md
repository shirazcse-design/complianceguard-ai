# System package: sys-uc4-billing-10

State: **PENDING_SIGNOFF** · owner Sofia Alvarez · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system identifies privileged and nonprivileged accounts and enforces multifactor authentication for all network access shown in the current configuration evidence. However, the control is not fully implemented because multifactor authentication is not enabled for all privileged accounts for local console access. The current configuration shows 30 privileged accounts in scope, with local MFA enabled for 28 and network MFA enabled for 30. This leaves 2 privileged accounts without required local MFA. The applicable authentication standard requires all privileged accounts to use multifactor authentication for both local console access and network access, and permits only phishing-resistant authenticators for administrator sign-in. No exemption is described here.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-billing-3.5.3-1, date:ev-uc4-billing-3.5.3-1:observed_at, date:ev-uc4-billing-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

The system defines the required audit event types and required audit record content, and the observed retention exceeds the stated retention requirement. However, the control is not fully implemented because audit logging is disabled in the current configuration. The listed event types are logon, logoff, privilege use, account management, and policy change. Audit record content is defined, and records are configured to contain the defined content. The retention requirement is 365 days, and the observed retention is 528 days. The applicable audit logging standard requires systems to log the specified event types, include the required content in each audit record, and retain audit records for 365 days.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-billing-3.3.1-1, date:ev-uc4-billing-3.3.1-1:observed_at, date:ev-uc4-billing-3.3.1-1:valid_until, policy:orion-audit-standard:section:0*

### 3.3.2

The system implements attribution in audit records by defining user identity content and including a unique user identifier in records. The current configuration also shows no shared accounts. The applicable standards require each audit record to contain the unique user identifier and prohibit shared or generic interactive accounts.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-billing-3.3.2-1, date:ev-uc4-billing-3.3.2-1:observed_at, date:ev-uc4-billing-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: Not satisfied. The available configuration evidence shows that privileged and nonprivileged accounts are identified, all 30 privileged accounts use multifactor authentication for network access, and all 278 nonprivileged accounts use multifactor authentication for network access. However, only 28 of 30 privileged accounts use multifactor authentication for local console access. The gap is that 2 privileged accounts lack local MFA. The applicable authentication standard requires all privileged accounts to use multifactor authentication for both local console access and network access, and it allows exemptions only with written CISO approval, a maximum 90-day duration, and risk register tracking with owner and compensating controls. No exemption evidence was identified in the materials reviewed.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-billing-3.5.3-1, date:ev-uc4-billing-3.5.3-1:observed_at, date:ev-uc4-billing-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

Assessment result: Not satisfied. The reviewed configuration evidence shows that required audit event types are specified, audit record content is defined, records are configured to contain the defined content, and retention is set beyond the 365-day requirement, with 528 days observed. The listed event types are logon, logoff, privilege use, account management, and policy change. Despite these elements, audit logging is disabled in the current configuration. The gap is that the system is not currently generating the required audit records because logging is disabled.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-billing-3.3.1-1, date:ev-uc4-billing-3.3.1-1:observed_at, date:ev-uc4-billing-3.3.1-1:valid_until, policy:orion-audit-standard:section:0*

### 3.3.2

Assessment result: Satisfied. The reviewed configuration evidence shows that user identity content is defined and audit records include a unique user identifier. The configuration also shows 0 shared accounts. This supports attribution of actions to individual users in the audit trail. No gap was identified from the evidence reviewed.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-billing-3.3.2-1, date:ev-uc4-billing-3.3.2-1:observed_at, date:ev-uc4-billing-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Plan of Action and Milestones (POA&M)

- **3.5.3** (due 2026-12-30): Two of 30 privileged accounts do not have multifactor authentication enabled for local console access, leaving privileged local access inconsistent with the authentication standard.
  - Identify the two privileged accounts without local MFA and confirm their owners and current access paths.
  - Enable approved privileged MFA for local console access on both accounts and verify enforcement in the identity platform or host configuration.
  - Review privileged account authentication settings across all 30 privileged accounts to confirm local and network MFA coverage is complete.
  - If either account requires temporary exception handling, obtain written CISO approval and record the exception with owner, duration, and compensating controls before continued use.
- **3.3.1** (due 2026-12-30): Audit logging is disabled, so the system is not currently generating the required audit records for defined security-relevant events.
  - Enable audit logging for the system in the production configuration.
  - Validate that logging captures the required event types: logon, logoff, privilege use, account management, and policy change.
  - Confirm that generated audit records include the defined content fields and are forwarded to the SIEM for retention.
  - Perform a post-change review to verify logging remains enabled and retention continues to meet or exceed 365 days.
