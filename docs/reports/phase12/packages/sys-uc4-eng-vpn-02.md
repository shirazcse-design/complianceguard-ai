# System package: sys-uc4-eng-vpn-02

State: **PENDING_SIGNOFF** · owner Sofia Alvarez · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

Multifactor authentication requirements for remote and network access are defined in the listed policy passages. The policy states that standard user accounts must complete multifactor authentication for all network access, including VPN, and that privileged accounts must use multifactor authentication for both local console and network access using only phishing-resistant authenticators. The policy also defines conditions for any exemption. No implementation evidence was provided for this system, so the current implementation of multifactor authentication, any privileged account authenticator type, and any approved exemption process cannot be confirmed.

*Claims checked: status:3.5.3, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

The system defines required audit event types and audit record content, and audit logging is enabled. Recorded event types include logon, logoff, privilege use, account management, and policy change. Audit records are defined to contain the required content. However, retention is not implemented to the observed requirement level: the configured retention requirement is 180 days and observed retention is 150 days. The listed policy passage requires audit records to be retained for 365 days, with the most recent 90 days online and searchable, and reviewer notes indicate a reviewer must decide which retention requirement applies. Based on the available evidence, retention is not fully implemented to the assessed requirement and the control is not satisfied.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-eng-vpn-3.3.1-1, date:ev-uc4-eng-vpn-3.3.1-1:observed_at, date:ev-uc4-eng-vpn-3.3.1-1:valid_until, policy:orion-audit-standard:section:2*

### 3.3.2

The system's audit records are configured to include a unique user identifier, and the defined audit record content includes user identity information. The available evidence also shows zero shared interactive accounts. Based on the observed configuration, actions can be traced to unique user identities in audit records as required by the listed policy passages.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-eng-vpn-3.3.2-1, date:ev-uc4-eng-vpn-3.3.2-1:observed_at, date:ev-uc4-eng-vpn-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: insufficient evidence. The listed policy passages require multifactor authentication for standard user network access, including VPN, require phishing-resistant multifactor authentication for privileged administrator sign-in, and define conditions for any exemption. No evidence was provided to show the system's current remote access authentication configuration, the authenticator type used for privileged access, or whether any exemption exists. Evidence still needed includes authentication configuration for VPN and other network access paths, settings or records showing the authenticator methods used by privileged accounts, and any written exemption approval and compensating controls if an exemption is in place.

*Claims checked: status:3.5.3, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

Assessment result: not satisfied. The available configuration evidence shows that required audit event types are specified, audit record content is defined, audit logging is enabled, and records contain the defined content. Logged events include logon, logoff, privilege use, account management, and policy change. The assessed gap is retention: the configured retention requirement is 180 days and observed retention is 150 days, which is below the defined 180 days used in the assessment. The listed policy passage states that audit records are retained for 365 days, with the most recent 90 days online and searchable in the SIEM. Reviewer note: the system's configured retention requirement of 180 days is below the Orion Audit Logging Standard's 365 days in orion-audit-standard:section:2, the assessment used the system's requirement, and a reviewer must decide which applies. Because of that reviewer note, this control is not presented as meeting the tenant standard. Additional evidence that would help close the remaining questions includes authoritative retention settings and records confirming whether 365-day retention and 90-day online searchable retention are implemented.

*Claims checked: status:3.3.1, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:records_contain_defined_content, figure:3.3.1:retention_requirement_days, figure:3.3.1:observed_retention_days, evidence:ev-uc4-eng-vpn-3.3.1-1, date:ev-uc4-eng-vpn-3.3.1-1:observed_at, date:ev-uc4-eng-vpn-3.3.1-1:valid_until, policy:orion-audit-standard:section:2*

### 3.3.2

Assessment result: satisfied. The available configuration evidence shows that audit record content includes user identity information, audit records include a unique user identifier, and the shared account count is zero. These observations support attribution of actions to unique users in audit records, consistent with the listed policy passages requiring unique user identifiers in audit records and prohibiting shared or generic interactive accounts.

*Claims checked: status:3.3.2, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count, evidence:ev-uc4-eng-vpn-3.3.2-1, date:ev-uc4-eng-vpn-3.3.2-1:observed_at, date:ev-uc4-eng-vpn-3.3.2-1:valid_until, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:4*

## Plan of Action and Milestones (POA&M)

- **3.3.1** (due 2026-12-30): Audit log retention is inadequate. The configured retention requirement is 180 days and observed retention is 150 days, which is below the assessed requirement and below the listed tenant audit logging retention policy passage of 365 days.
  - Confirm the authoritative retention requirement for this system and document whether the tenant standard of 365 days applies.
  - Update SIEM and archive retention settings to enforce the approved retention period and ensure at least the most recent 90 days remain online and searchable if the tenant standard applies.
  - Validate retained audit data after configuration changes and collect evidence showing actual retention duration and searchability.
  - Obtain reviewer disposition on the retention standard conflict and update system documentation accordingly.
