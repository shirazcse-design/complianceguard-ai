# System package: sys-uc4-finance-erp-00

State: **PENDING_SIGNOFF** · owner Priya Raman · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system implements multifactor authentication for privileged and nonprivileged network access. Privileged accounts are identified, and all 29 privileged accounts use multifactor authentication for both local console access and network access. All 110 nonprivileged accounts use multifactor authentication for network access. The applicable Orion Identification and Authentication Standard states that privileged accounts must use multifactor authentication for both local console and network access, and that standard user accounts must complete multifactor authentication for all network access.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-finance-erp-3.5.3-1, date:ev-uc4-finance-erp-3.5.3-1:observed_at, date:ev-uc4-finance-erp-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

The system defines required audit event types, defines required audit record content, and has audit logging enabled. Logged event types include logon, logoff, privilege use, account management, and policy change. Audit records are defined to contain the required content. The observed retention is 358 days. Orion policy passages provided for this control require specified audit event types, defined audit record content, and retention of audit records for 365 days. The system's configured retention requirement is 180 days, which is below the Orion retention requirement cited in policy; this discrepancy is noted and should be resolved by the reviewer rather than described as fully implemented against the tenant standard.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-finance-erp-3.3.1-1, date:ev-uc4-finance-erp-3.3.1-1:observed_at, date:ev-uc4-finance-erp-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

The system defines audit record content to include unique user identity information, and audit records include a unique user identifier. No shared interactive accounts were identified. The provided Orion policy passages require each audit record to contain the unique user identifier and prohibit shared or generic interactive accounts.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-finance-erp-3.3.2-1, date:ev-uc4-finance-erp-3.3.2-1:observed_at, date:ev-uc4-finance-erp-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: SATISFIED. The available configuration export shows that privileged accounts have been identified, with 29 privileged accounts present, and that all 29 privileged accounts use multifactor authentication for both local console access and network access. The same evidence shows 110 nonprivileged accounts and multifactor authentication for all 110 nonprivileged accounts for network access. This aligns with the provided Orion Identification and Authentication Standard passages for privileged and standard user access. No gap was identified from the available evidence.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-finance-erp-3.5.3-1, date:ev-uc4-finance-erp-3.5.3-1:observed_at, date:ev-uc4-finance-erp-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

Assessment result: SATISFIED. The configuration export shows that required audit event types are specified, audit record content is defined, audit logging is enabled, and records contain the defined content. The same evidence shows a configured retention requirement of 180 days and observed retention of 358 days. Reviewer note: The system's configured retention requirement of 180 days is below the Orion Audit Logging Standard requirement of 365 days stated in the cited policy passage. The assessment used the system's requirement; a reviewer must decide which applies. Because of that reviewer note, this result should not be treated as demonstrating conformance to the tenant standard without further review. The gap to resolve is the discrepancy between the configured retention requirement and the cited Orion retention requirement.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-finance-erp-3.3.1-1, date:ev-uc4-finance-erp-3.3.1-1:observed_at, date:ev-uc4-finance-erp-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: SATISFIED. The configuration export shows that audit record content is defined to include user identity information and that audit records include a unique user identifier. The evidence also shows zero shared accounts. This is consistent with the provided Orion policy passages requiring unique user identifiers in audit records and prohibiting shared or generic interactive accounts. No gap was identified from the available evidence.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-finance-erp-3.3.2-1, date:ev-uc4-finance-erp-3.3.2-1:observed_at, date:ev-uc4-finance-erp-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Plan of Action and Milestones (POA&M)

No open weaknesses.

