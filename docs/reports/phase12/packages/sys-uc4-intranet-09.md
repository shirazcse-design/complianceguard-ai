# System package: sys-uc4-intranet-09

State: **PENDING_SIGNOFF** · owner Kwame Mensah · as of 2026-11-30 · synthetic data, drafted by agents, verified by code and a verifier agent.

## System Security Plan (SSP)

### 3.5.3

The system has policy requirements for multifactor authentication covering standard user network access, privileged account access, and exemptions. Current implementation for this system cannot be confirmed because no current configuration export or equivalent technical evidence was provided. The available screenshot is not sufficient to demonstrate that multifactor authentication is enforced for applicable access paths or that any exemption process is implemented as required.

*Claims checked: status:3.5.3, policy:orion-ia-standard:section:2, policy:orion-ia-standard:section:1, policy:orion-ia-standard:section:3*

### 3.3.1

The system implements audit logging consistent with the stated standard. Required event types are defined and logged, audit record content is defined, audit logging is enabled, and retention exceeds the 365-day requirement. Observed retention is 524 days based on the current configuration export.

*Claims checked: status:3.3.1, policy:orion-audit-standard:section:1, policy:orion-audit-standard:section:0, policy:orion-audit-standard:section:2, evidence:ev-uc4-intranet-3.3.1-1, date:ev-uc4-intranet-3.3.1-1:observed_at, date:ev-uc4-intranet-3.3.1-1:valid_until, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:logged_event_types, figure:3.3.1:observed_retention_days*

### 3.3.2

The system implements audit logging that supports user accountability. Audit records include a unique user identifier, user identity content is defined, and no shared interactive accounts were identified in the assessed data. This supports attribution of actions to individual users.

*Claims checked: status:3.3.2, policy:orion-audit-standard:section:4, policy:orion-audit-standard:section:1, evidence:ev-uc4-intranet-3.3.2-1, date:ev-uc4-intranet-3.3.2-1:observed_at, date:ev-uc4-intranet-3.3.2-1:valid_until, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count*

## Security Assessment Report (SAR)

### 3.5.3

Assessment result: insufficient evidence. The available evidence consists of a screenshot dated 2026-11-25, which does not demonstrate that multifactor authentication is enforced for standard user network access, privileged access, or any applicable exemption handling. Additional evidence needed includes a current configuration export or equivalent technical evidence showing enforcement settings for user and administrator access paths, and records demonstrating any approved exemptions where applicable.

*Claims checked: status:3.5.3*

### 3.3.1

Assessment result: satisfied. The configuration export demonstrates that required event types are specified, audit record content is defined, audit logging is enabled, and records are retained for 524 days, which exceeds the 365-day requirement. Evidence reviewed was observed on 2026-11-20 and is valid through 2027-11-20. No gap was identified from the assessed evidence.

*Claims checked: status:3.3.1, evidence:ev-uc4-intranet-3.3.1-1, date:ev-uc4-intranet-3.3.1-1:observed_at, date:ev-uc4-intranet-3.3.1-1:valid_until, figure:3.3.1:logged_event_types_specified, figure:3.3.1:audit_record_content_defined, figure:3.3.1:audit_logging_enabled, figure:3.3.1:observed_retention_days, figure:3.3.1:retention_requirement_days*

### 3.3.2

Assessment result: satisfied. The configuration export shows that user identity content is defined and audit records include a unique user identifier. The assessed data indicates a shared account count of 0, supporting attribution of actions to individual users. Evidence reviewed was observed on 2026-11-20 and is valid through 2027-11-20. No gap was identified from the assessed evidence.

*Claims checked: status:3.3.2, evidence:ev-uc4-intranet-3.3.2-1, date:ev-uc4-intranet-3.3.2-1:observed_at, date:ev-uc4-intranet-3.3.2-1:valid_until, figure:3.3.2:user_identity_content_defined, figure:3.3.2:records_include_unique_user_id, figure:3.3.2:shared_account_count*

## Plan of Action and Milestones (POA&M)

No open weaknesses.

