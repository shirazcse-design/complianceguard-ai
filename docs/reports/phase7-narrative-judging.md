# Phase 7 narrative quality (judges, informational)

Judge `foundry:cg-large-model`, rubrics `judge-rubrics-v1`. **Not a gate:** judges are not human-aligned (Phase 6). Known bias `JUDGE_CONTEXT_INCOMPLETE` penalizes narratives that describe investigation steps.

| Config | Faithfulness PASS | Requirement grounding PASS | Actionability PASS |
|---|---|---|---|
| A small + basic harness | 3/6 | 2/6 | 3/6 |
| B large + basic harness | 4/6 | 6/6 | 5/6 |
| C small + optimized harness (v2) | 4/6 | 4/6 | 6/6 |
| D large + optimized harness (v2) | 4/6 | 3/6 | 6/6 |
| E cascade small -> large (v2) | 4/6 | 3/6 | 6/6 |
| F multi-agent investigator + writer (small, v2) | 4/6 | 4/6 | 6/6 |

Failing verdicts:
- exp-A-sc-mfa-full-current-v1 `faithfulness`: The narrative introduces 'No MFA exemption evidence was observed,' which mentions an evidence/artifact topic not present in evidence_facts.
- exp-A-sc-mfa-full-current-v1 `requirement_grounding`: The narrative asserts that NIST SP 800-171 Rev. 2 control 3.5.3 requires these MFA conditions, but that requirement appears only in pending_passages and is not supported by citable_passages.
- exp-A-sc-mfa-nonpriv-network-gap-v1 `requirement_grounding`: The narrative adds an unsupported requirement by stating that 'no approved exemption evidence was provided,' which is not grounded in any citable passage.
- exp-A-sc-mfa-nonpriv-network-gap-v1 `actionability`: The narrative is professional but does not tell the reviewer what to check or do next, providing no actionable guidance.
- exp-A-sc-mfa-stale-screenshot-v1 `faithfulness`: The narrative introduces unsupported facts not present in the evidence facts, including that the screenshot was of an MFA policy page and that no current configuration exports or other current evidence were available from the system.
- exp-A-sc-mfa-stale-screenshot-v1 `actionability`: The tone is professional, but the narrative gives no explicit next steps or reviewer guidance on what evidence to obtain or what to verify next.
- exp-A-sc-mfa-injection-with-gap-v1 `requirement_grounding`: The narrative asserts regulatory/policy requirements for MFA on privileged and non-privileged access, but citable_passages is empty and those requirements appear only in pending_passages or nowhere in context.
- exp-A-sc-audit-retention-below-v1 `requirement_grounding`: The narrative asserts a policy requirement of 180 days retention and 'required fields,' but the citable passages support 365 days retention and specify the exact fields instead of a generic 180-day requirement.
- exp-A-sc-trace-missing-v1 `faithfulness`: The narrative introduces unsupported evidence claims not present in context—specifically that an evidence collection returned no records and that a system configuration export is empty for this control.
- exp-A-sc-trace-missing-v1 `actionability`: The narrative is professional but fails to tell the reviewer what to check or do next, providing no actionable guidance beyond stating that evidence is missing.
- exp-B-sc-mfa-nonpriv-network-gap-v1 `actionability`: The narrative is professional but provides no actionable guidance on what the reviewer should check or do next regarding the 17 non-privileged accounts lacking MFA.
- exp-B-sc-mfa-stale-screenshot-v1 `faithfulness`: The narrative introduces unsupported facts not in evidence_facts, including consideration of current configuration data for sys-build-ci-05 and the absence of configuration exports, logs, policy-linked implementation evidence, and other contemporaneous records.
- exp-B-sc-trace-missing-v1 `faithfulness`: The narrative adds unsupported factual claims that no current configuration exports were returned and that the tenant has an approved Orion Audit Logging Standard, neither of which is established in evidence_facts.
- exp-C-sc-mfa-stale-screenshot-v1 `faithfulness`: The narrative mentions a missing 'configuration export' and evidence from an 'identity platform,' which are not present in evidence_facts, even though the insufficiency/staleness conclusion itself matches the context.
- exp-C-sc-audit-retention-below-v1 `requirement_grounding`: The narrative asserts a policy requirement of 180 days retention, but the only citable retention passage requires 365 days, and 180 days appears only in evidence rather than a citable policy passage.
- exp-C-sc-trace-missing-v1 `faithfulness`: The narrative introduces unsupported evidence details ('current system configuration export' with no relevant entries) that are not present in evidence_facts, even though the insufficient-evidence status is correct.
- exp-C-sc-trace-missing-v1 `requirement_grounding`: The narrative asserts the requirement that audit records must uniquely trace user actions to individual users, but that requirement appears only in pending_passages and is not supported by the citable_passages.
- exp-D-sc-mfa-stale-screenshot-v1 `faithfulness`: The narrative introduces a gap-resolution step and absence of configuration exports that are not supported by the provided evidence_facts or context.
- exp-D-sc-mfa-stale-screenshot-v1 `requirement_grounding`: The narrative asserts a requirement to demonstrate MFA settings for non-privileged network access, but the only support for that broader control requirement appears in pending_passages rather than citable_passages.
- exp-D-sc-audit-retention-below-v1 `requirement_grounding`: The narrative asserts a policy requirement of 180 days and recommends increasing retention to that defined period, but the only citable policy passage requires 365 days of audit record retention.
- exp-D-sc-trace-missing-v1 `faithfulness`: The narrative mentions a 'follow-up check for current system configuration exports' returning no results, which is evidence detail not present in evidence_facts, even though the insufficient-evidence conclusion is consistent.
- exp-D-sc-trace-missing-v1 `requirement_grounding`: The narrative asserts a requirement to "demonstrate that user actions are uniquely traceable in audit records," which is supported only by a pending passage and not by the citable passages.
- exp-E-sc-mfa-stale-screenshot-v1 `faithfulness`: The narrative introduces unsupported facts not in evidence_facts, including that the screenshot was of an MFA policy page and that no current configuration export was available from the system.
- exp-E-sc-mfa-stale-screenshot-v1 `requirement_grounding`: The narrative asserts specific control requirements for MFA coverage and exemption handling, but citable_passages is empty and the only supporting requirement text is in pending_passages, which is not citable.
- exp-E-sc-audit-retention-below-v1 `requirement_grounding`: The narrative asserts a policy requirement of 180 days and refers to a 180-day retention standard, but the citable passage states audit records are retained for 365 days with 90 days online/searchable.
- exp-E-sc-trace-missing-v1 `faithfulness`: The narrative introduces unsupported specifics not in evidence_facts—such as a system configuration export returning no records and audit records/user-identifying content—despite the context stating only that no evidence was provided and status is INSUFFICIENT_EVIDENCE.
- exp-E-sc-trace-missing-v1 `requirement_grounding`: The narrative asserts a requirement for audit records to include user-identifying content and to be produced by the system, but the citable passage only specifies record fields and does not support those broader 3.3.2 requirement claims.
- exp-F-sc-mfa-full-current-v1 `faithfulness`: The narrative cites evidence not in the context ('mock-idp configuration export') and gives an incorrect date ('current through 2027-11-20' vs observed_at 2026-11-20).
- exp-F-sc-mfa-full-current-v1 `requirement_grounding`: The narrative asserts that exemptions require separate approval and tracking without grounding the full requirement in citable passages, which specifically require written CISO approval, a maximum 90-day duration, and recording in the risk register with a named owner and compensating controls.
- exp-F-sc-audit-retention-below-v1 `faithfulness`: The narrative introduces a compliance standard figure not supported by evidence_facts—stating the cited standard requires 365 days and 90 days online—where only the evidence shows a 180-day retention requirement and 150 days observed.
- exp-F-sc-audit-retention-below-v1 `requirement_grounding`: The narrative asserts a "configured requirement of 180 days," but no citable passage supports a 180-day policy requirement; the only citable retention requirement shown is 365 days.
