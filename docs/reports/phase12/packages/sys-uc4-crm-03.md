# System package: sys-uc4-crm-03

State: **BLOCKED** · owner Wei Zhang · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system implements multifactor authentication for privileged and nonprivileged account access in production. Privileged accounts are identified, and all 17 privileged accounts use multifactor authentication for both local console access and network access. All 364 nonprivileged accounts use multifactor authentication for network access. The implementation aligns with the tenant policy passages requiring multifactor authentication for privileged local and network access and for standard user network access. No exemption is documented in the available evidence.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-crm-3.5.3-1, date:ev-uc4-crm-3.5.3-1:observed_at, date:ev-uc4-crm-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

Implementation of audit record generation cannot be confirmed from current evidence. The available configuration export is outside its validity window as of 2026-11-30, so the system cannot be described as currently implementing the required audit event coverage, audit record content, or retention. Current evidence is needed showing that audit records contain a UTC timestamp, unique user identifier, source address, event type, and outcome, that required event types are logged, and that records are retained for 365 days with the most recent 90 days online and searchable in the SIEM.

*Claims checked: status:3.3.1, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

The system partially implements user accountability in audit records. Available evidence indicates that audit records include a unique user identifier, but the implementation is not sufficient to trace all actions to individual users because one shared account remains present. As a result, the control is not implemented to the tenant standard prohibiting shared or generic interactive accounts and requiring actions to remain attributable to an individual.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-crm-3.3.2-1, date:ev-uc4-crm-3.3.2-1:observed_at, date:ev-uc4-crm-3.3.2-1:valid_until, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: satisfied. The reviewed configuration export shows that privileged accounts are identified and that all 17 privileged accounts use multifactor authentication for both local console access and network access. The same evidence shows 364 nonprivileged accounts and 364 nonprivileged accounts configured for multifactor authentication on network access. This is consistent with the tenant policy passages requiring multifactor authentication for privileged local and network access and for standard user network access. No gap was identified from the available evidence. Additional evidence would be needed only if verification of any exemption record were required.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_accounts_total, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-crm-3.5.3-1, date:ev-uc4-crm-3.5.3-1:observed_at, date:ev-uc4-crm-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2*

### 3.3.1

Assessment result: insufficient evidence. The only available evidence is a configuration export dated 2026-07-03 with a validity end date of 2026-10-01. As of 2026-11-30, that evidence is stale and does not support a current determination regarding audit event coverage, audit record content, or retention. Evidence still needed includes current configuration or operational records showing that required event types are logged, that each audit record contains a UTC timestamp, unique user identifier, source address, event type, and outcome, and that records are retained for 365 days with the most recent 90 days online and searchable in the SIEM.

*Claims checked: status:3.3.1, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: not satisfied. The reviewed configuration export shows that audit records include a unique user identifier and that user identity content is defined. However, one shared account remains present. This prevents full tracing of actions to individual users and does not meet the tenant policy passage prohibiting shared or generic interactive accounts and requiring actions to remain attributable to an individual. The identified gap is the continued existence of one shared account. No additional evidence is needed to establish the weakness; remediation evidence is needed after the shared account is removed or converted to an individually attributable account model.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-crm-3.3.2-1, date:ev-uc4-crm-3.3.2-1:observed_at, date:ev-uc4-crm-3.3.2-1:valid_until, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1*

## Plan of Action and Milestones (POA&M)

- **3.3.2** (due 2026-12-30): One shared account remains in use, preventing full attribution of actions to an individual user and leaving the system out of compliance with the tenant prohibition on shared or generic interactive accounts.
  - Identify the shared account, confirm its business use, and assign a named owner responsible for remediation.
  - Replace the shared account with individually assigned accounts or an alternative access method that preserves individual attribution.
  - Update system configurations and operational procedures to disable or remove the shared account from interactive use.
  - Collect updated audit and account configuration evidence demonstrating that no shared interactive accounts remain and that actions are attributable to individual users.

## Why this package is blocked

- verifier: SSP 3.5.3: The fact sheet includes a policy passage about exemptions but provides no evidence or result about whether exemptions exist or are documented. This sentence states a fact not established by the fact sheet.
- verifier: SAR 3.5.3: The fact sheet does not discuss any need for additional evidence tied to exemption verification. This goes beyond the recorded assessment facts and evidence.
