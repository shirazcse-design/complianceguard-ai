# System package: sys-uc4-mail-gateway-07

State: **PENDING_SIGNOFF** · owner Hiroshi Tanaka · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system enforces multifactor authentication for all identified privileged accounts for both local console access and network access, consistent with the Orion Identification and Authentication Standard. The current configuration identifies 22 privileged accounts, and all 22 are configured to use MFA for local access and all 22 are configured to use MFA for network access. Nonprivileged network access also requires MFA for all 267 nonprivileged accounts. No exemption is indicated in the available records.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-mail-gateway-3.5.3-1, date:ev-uc4-mail-gateway-3.5.3-1:observed_at, date:ev-uc4-mail-gateway-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

The system defines audit record content, has logging enabled, and retains records beyond 90 days in the observed configuration. However, the implementation does not meet the required event logging scope because the configured logged event types are limited to logon and logoff. Required event types for privilege use, account management, and policy change are missing. The available information also shows a configured retention requirement of 90 days, which is noted by the reviewer as potentially inconsistent with the Orion Audit Logging Standard requirement of 365 days; this point requires reviewer determination and is not described here as implemented beyond the observed configuration.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-mail-gateway-3.3.1-1, date:ev-uc4-mail-gateway-3.3.1-1:observed_at, date:ev-uc4-mail-gateway-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

The system defines audit record content to include unique user identity information, and the observed records include a unique user identifier. No shared interactive accounts are indicated in the available configuration. Based on the available evidence, user actions recorded by the system are attributable to uniquely identified users.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-mail-gateway-3.3.2-1, date:ev-uc4-mail-gateway-3.3.2-1:observed_at, date:ev-uc4-mail-gateway-3.3.2-1:valid_until, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: SATISFIED. The reviewed configuration shows that privileged accounts are identified and that all identified privileged accounts are configured for multifactor authentication for both local console access and network access. Specifically, 22 privileged accounts were identified, with 22 configured for local MFA and 22 configured for network MFA. The same configuration also shows MFA for all 267 nonprivileged accounts for network access. The evidence reviewed was a configuration export observed on 2026-11-20 and valid until 2027-11-20. Based on the available evidence, no gap was identified for this control.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-mail-gateway-3.5.3-1, date:ev-uc4-mail-gateway-3.5.3-1:observed_at, date:ev-uc4-mail-gateway-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

Assessment result: NOT_SATISFIED. The reviewed configuration shows that logged event types are specified, audit record content is defined, audit logging is enabled, audit records contain the defined content, and observed retention is 275 days. However, the configured logged event types are limited to logon and logoff. Required event types for privilege use, account management, and policy change are not logged, so the control is not met. Evidence reviewed consisted of a configuration export observed on 2026-11-17 and valid until 2027-11-17. Reviewer note: The system's configured retention requirement is 90 days, which is below the Orion Audit Logging Standard requirement of 365 days in orion-audit-standard:section:2. The assessment used the system's requirement; a reviewer must decide which applies. Gap: enable logging for privilege use, account management, and policy change events. Additional reviewer determination is needed regarding the applicable retention requirement.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-mail-gateway-3.3.1-1, date:ev-uc4-mail-gateway-3.3.1-1:observed_at, date:ev-uc4-mail-gateway-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: SATISFIED. The reviewed configuration shows that audit record content defines user identity content and that records include a unique user identifier. The available configuration also shows zero shared accounts. Evidence reviewed consisted of a configuration export observed on 2026-11-20 and valid until 2027-11-20. Based on the available evidence, the system supports attribution of audited actions to uniquely identified users, and no gap was identified for this control.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-mail-gateway-3.3.2-1, date:ev-uc4-mail-gateway-3.3.2-1:observed_at, date:ev-uc4-mail-gateway-3.3.2-1:valid_until, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Plan of Action and Milestones (POA&M)

- **3.3.1** (due 2026-12-30): The system does not log all required audit event types. The current configuration logs only logon and logoff events and is missing logging for privilege use, account management, and policy change events.
  - Update the audit logging configuration to enable event collection for privilege use, account management, and policy change events.
  - Deploy the revised logging configuration to the production mail gateway and confirm event forwarding to the SIEM.
  - Generate representative test events for each newly enabled event type and verify that complete audit records are captured.
  - Document the corrected logging scope and obtain review before the POA&M due date of 2026-12-30.
