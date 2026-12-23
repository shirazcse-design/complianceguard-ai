# System package: sys-uc4-payments-api-04

State: **PENDING_SIGNOFF** · owner Olga Petrova · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system identifies privileged accounts and enforces multifactor authentication for all privileged accounts for both local console access and network access. For standard user accounts, multifactor authentication is enforced for most, but not all, network access. As observed, 211 of 228 non-privileged accounts have network MFA enabled, leaving 17 non-privileged accounts without MFA for network access. The Orion Identification and Authentication Standard requires standard user accounts to complete multifactor authentication for all network access, so this control is not fully implemented for non-privileged network access. No approved exemption record is evidenced here for the uncovered accounts.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-payments-api-3.5.3-1, date:ev-uc4-payments-api-3.5.3-1:observed_at, date:ev-uc4-payments-api-3.5.3-1:valid_until, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:1*

### 3.3.1

The system defines required audit event types, defines required audit record content, enables audit logging, and records the specified event types with the defined content. Observed retention is 266 days. The available evidence supports that audit logging is configured and operating for the listed event categories and record content. However, the system's configured retention requirement is 180 days, and reviewer notes indicate this is below the Orion Audit Logging Standard retention of 365 days. Accordingly, this section describes the implementation as observed, but the retention requirement needs reviewer determination against the cited standard and should not be treated as meeting the tenant standard without that decision.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-payments-api-3.3.1-1, date:ev-uc4-payments-api-3.3.1-1:observed_at, date:ev-uc4-payments-api-3.3.1-1:valid_until, policy:orion-audit-standard:section:2*

### 3.3.2

The system defines user identity content in audit records and records include a unique user identifier. No shared interactive accounts were observed. Based on the available evidence, the audit trail supports association of actions with individual users through unique user identifiers.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-payments-api-3.3.2-1, date:ev-uc4-payments-api-3.3.2-1:observed_at, date:ev-uc4-payments-api-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: NOT SATISFIED. The evidence shows that privileged accounts are identified and that all 13 privileged accounts use multifactor authentication for both local console access and network access. For non-privileged accounts, 211 of 228 accounts have network MFA enabled, leaving 17 non-privileged accounts without MFA for network access. The cited authentication standard requires standard user accounts to complete multifactor authentication for all network access. Based on the available configuration evidence, the gap is the absence of network MFA coverage for those 17 non-privileged accounts. If any of those accounts are intended to be exempt, evidence still needed would be written CISO approval, risk register entries, named owners, compensating controls, and confirmation that any exemption does not exceed 90 days.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-payments-api-3.5.3-1, date:ev-uc4-payments-api-3.5.3-1:observed_at, date:ev-uc4-payments-api-3.5.3-1:valid_until, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:3*

### 3.3.1

Assessment result: SATISFIED. The available configuration evidence shows that required audit event types are specified, required audit record content is defined, audit logging is enabled, the specified event types are logged, and the records contain the defined content. The observed retention period is 266 days, and the configured retention requirement is 180 days. Reviewer note: The system's configured retention requirement of 180 days is below the Orion Audit Logging Standard's 365 days in orion-audit-standard:section:2. The assessment used the system's requirement; a reviewer must decide which applies. Because of that reviewer note, this control should not be presented as meeting the tenant standard without a reviewer determination on the retention requirement. Evidence still needed for that determination would be authoritative confirmation of the applicable retention requirement for this system and, if the Orion standard applies without exception, updated configuration or approved exception documentation.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-payments-api-3.3.1-1, date:ev-uc4-payments-api-3.3.1-1:observed_at, date:ev-uc4-payments-api-3.3.1-1:valid_until, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: SATISFIED. The available configuration evidence shows that audit record content includes a unique user identifier and that user identity content is defined. No shared accounts were observed. On that basis, the audit trail supports attribution of actions to individual users through unique user identifiers. No additional gap is identified from the available evidence.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-payments-api-3.3.2-1, date:ev-uc4-payments-api-3.3.2-1:observed_at, date:ev-uc4-payments-api-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Plan of Action and Milestones (POA&M)

- **3.5.3** (due 2026-12-30): Seventeen of 228 non-privileged accounts do not have multifactor authentication enabled for network access, leaving the system short of full MFA coverage for standard user network access.
  - Identify the 17 non-privileged accounts without network MFA and confirm each account's business owner and access path.
  - Enable network MFA for each uncovered non-privileged account or disable network access for accounts that do not require it.
  - For any account that cannot immediately support MFA, obtain written CISO approval, record the exception in the risk register with named owner and compensating controls, and set an expiration within 90 days.
  - Re-run the identity provider configuration review and verify that all non-privileged accounts with network access are covered by MFA.
