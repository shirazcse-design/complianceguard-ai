# System package: sys-uc4-hr-portal-01

State: **BLOCKED** · owner Kwame Mensah · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system identifies privileged and nonprivileged accounts and enforces multifactor authentication for network access for both populations. However, the control is not fully implemented for privileged access because local console multifactor authentication is enabled for only 6 of 8 privileged accounts. The Orion Identification and Authentication Standard requires multifactor authentication for both local console and network access for all privileged accounts. The provided materials do not show a documented exemption for the two privileged accounts without local multifactor authentication.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_identified, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-hr-portal-3.5.3-1, date:ev-uc4-hr-portal-3.5.3-1:observed_at, date:ev-uc4-hr-portal-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:3*

### 3.3.1

The system defines required audit event types, defines audit record content, enables audit logging, and retains records beyond the system's configured requirement based on the available configuration export. Logged event types include logon, logoff, privilege use, account management, and policy change. Reviewer notes indicate that the system's configured retention requirement is 180 days, while the Orion Audit Logging Standard states 365 days; this requires reviewer determination and the control should not be presented as meeting the tenant standard on that point.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:observed_retention_days, evidence:ev-uc4-hr-portal-3.3.1-1, date:ev-uc4-hr-portal-3.3.1-1:observed_at, date:ev-uc4-hr-portal-3.3.1-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:2*

### 3.3.2

Implementation of this control cannot be determined from the available materials. A policy document is present, but there is no current configuration export or other implementation evidence demonstrating how the system records unique user identifiers, prevents shared or generic interactive account use, or maps service accounts to named owners. Additional technical evidence is needed to describe implementation.

*Claims checked: status:3.3.2, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1, policy:orion-ia-standard:section:2*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: NOT SATISFIED. The system identifies privileged accounts and enforces multifactor authentication for network access for all privileged and nonprivileged accounts observed. The gap is that only 6 of 8 privileged accounts have multifactor authentication for local console access. This leaves 2 privileged accounts without the local multifactor authentication required by the Orion Identification and Authentication Standard. The reviewed configuration export was observed on 2026-11-18 and is valid until 2027-11-18. No evidence was provided showing an approved exemption with written CISO approval, risk register entry, named owner, compensating controls, and duration within 90 days for the two accounts lacking local multifactor authentication.

*Claims checked: status:3.5.3, figure:3.5.3:privileged_accounts_total, figure:3.5.3:privileged_local_mfa_count, figure:3.5.3:privileged_network_mfa_count, figure:3.5.3:nonprivileged_network_mfa_count, evidence:ev-uc4-hr-portal-3.5.3-1, date:ev-uc4-hr-portal-3.5.3-1:observed_at, date:ev-uc4-hr-portal-3.5.3-1:valid_until, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

Assessment result: SATISFIED. The reviewed configuration export shows that required event types are specified, audit record content is defined, audit logging is enabled, and records contain the defined content. Logged event types include logon, logoff, privilege use, account management, and policy change. Observed retention is 360 days, while the configured retention requirement is 180 days. Reviewer note: The system's configured retention requirement (180 days) is below the Orion Audit Logging Standard's 365 days (orion-audit-standard:section:2). The assessment used the system's requirement; a reviewer must decide which applies. Because of this reviewer note, this assessment does not present the control as meeting the tenant standard on the retention point. Additional clarification is needed on whether the tenant standard's 365-day retention requirement applies to this system and, if so, whether configuration must be updated.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-hr-portal-3.3.1-1, date:ev-uc4-hr-portal-3.3.1-1:observed_at, date:ev-uc4-hr-portal-3.3.1-1:valid_until, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: INSUFFICIENT EVIDENCE. The available material is a policy document, but it does not demonstrate implementation on this system. There is no current configuration export or other technical evidence showing that audit records contain unique user identifiers, that shared or generic interactive accounts are prohibited in practice, or that each service account is mapped to a named owner. Evidence still needed includes a current configuration export, account inventory, logging configuration, and service account ownership records sufficient to verify implementation.

*Claims checked: status:3.3.2, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1, policy:orion-ia-standard:section:2*

## Plan of Action and Milestones (POA&M)

- **3.5.3** (due 2026-12-30): Two of eight privileged accounts do not have multifactor authentication enabled for local console access, leaving privileged local access not fully protected as required.
  - Identify the two privileged accounts without local console MFA and confirm whether they are still required for operational use.
  - Enable phishing-resistant MFA for local console access on both identified privileged accounts and verify successful enforcement in configuration.
  - If either account cannot immediately support MFA, obtain written CISO-approved time-bound exemption, record it in the risk register with named owner and compensating controls, and track expiration within 90 days.
  - Re-run and retain a current configuration export showing 8 of 8 privileged accounts protected by local and network MFA.

## Why this package is blocked

- verifier: SAR 3.3.2: The fact sheet states only that additional technical evidence is needed and specifically notes no current configuration export; it does not mention account inventory, logging configuration, or service account ownership records as required evidence, so this goes beyond the facts.
