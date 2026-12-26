# UC1 Scope: Evidence Collection & Control Assessment

## Purpose
UC1 (PRD §4, P0) collects scoped evidence, classifies whether it is sufficient, and proposes findings with citations. Humans decide. The PRD's example is to assess MFA and audit logging for a synthetic production system, where *a stale screenshot cannot prove current configuration*.

## Proposed control subset (approved in Phase 0 review)
| Control | Family | Working label (project paraphrase, **not** regulatory text) | CMMC L2 practice (candidate, verify) |
|---|---|---|---|
| NIST SP 800-171 Rev. 2 **3.5.3** | Identification and Authentication (3.5) | MFA for privileged and network account access | IA.L2-3.5.3 |
| NIST SP 800-171 Rev. 2 **3.3.1** | Audit and Accountability (3.3) | System audit log creation and retention | AU.L2-3.3.1 |
| NIST SP 800-171 Rev. 2 **3.3.2** | Audit and Accountability (3.3) | User action traceability | AU.L2-3.3.2 |

Machine-readable form: `data/controls/uc1_scope.json`. It validates against `ComplianceControl` and is checked by a test.

### Rules
- **Pending text:** official requirement text and assessment objectives remain **`PENDING_SOURCE_VERIFICATION` until Phase 1**. The schema refuses `requirement_text` or objective text unless the source reference is VERIFIED, with URI, section, SHA-256, verifier and timestamp.
- **Objective identifiers:** assessment-objective IDs (from NIST SP 800-171A, such as `3.5.3[a]`) are not listed yet. Phase 1 enumerates them from the verified publication.
- **CMMC identifiers:** the CMMC practice IDs above are candidates to verify against the official CMMC Level 2 Assessment Guide.
- **No authoritative text from memory:** the project never writes authoritative regulatory text from memory or from model output.

## Phase 1 verification status (2026-12-18)
- **Manifest** (`data/sources/manifest.json`): NIST SP 800-171 Rev. 2 and NIST SP 800-171A, downloaded from nvlpubs.nist.gov. It records URI, DOI, publication date, SHA-256 and size. The PDFs are kept locally in `data/private/sources/`, which is git-ignored.
- **Withdrawn publications:** both PDFs carry a NIST notice that they were **withdrawn on 2024-05-14 and superseded by Rev. 3 / 171Ar3**. The PRD pins Rev. 2, so whether Rev. 2 remains the CMMC L2 baseline is an **open decision for a human** to settle against the official CMMC program sources.
- **Staged extracts** (`data/sources/uc1_extracts.json`): 3 requirements from Rev. 2 and 12 assessment objectives from 171A (3.5.3[a–d], 3.3.1[a–f], 3.3.2[a–b]), each with page locators. All are `AWAITING_HUMAN_CONFIRMATION`.
- **Discrepancy:** for 3.3.2, Rev. 2 has a comma after "users" that 171A lacks. Rev. 2 is used as the canonical text. **Phase 8 cross-check:** NIST's Rev. 2 → Rev. 3 change analysis also uses the Rev. 2 wording, with the comma, which supports that choice.
- **Promotion:** after human review, `python -m complianceguard.sources.promote --verifier "<name>" --artifacts-dir data/private/sources` re-checks the PDF hashes and writes the VERIFIED text into `uc1_scope.json`.
- **Dataset dependency:** the dataset and rules use control and objective **IDs** only, so they don't depend on the pending text.

## Source verification requirements (complete before any dataset is built)
| # | Requirement |
|---|---|
| 1 | Get the official publications from the issuing authorities: NIST SP 800-171 Rev. 2, NIST SP 800-171A, and the DoD CMMC Level 2 Assessment Guide (current version). |
| 2 | Record each source's title, publisher, version or revision, publication or effective date, canonical URI, and the SHA-256 of the downloaded artifact in `data/sources/manifest.json`. |
| 3 | Confirm that Rev. 2 is still the applicable baseline for CMMC L2 assessments at build time, and record the applicability note and date. Rev. 3 exists, and the applicability decision is an open question (PRD §21). |
| 4 | Extract the requirement and objective text verbatim, with its section or page locator. A named human verifier confirms it, and the verifier and date go in each `SourceReference`. |
| 5 | Store only text whose redistribution terms allow it. NIST publications are generally public domain in the US. Confirm the CMMC guide's terms. |
| 6 | Ingest only verified sources into RAG (Phase 3), with hash and version metadata so they can be rolled back. |
| 7 | Any control whose verification fails stays pending and is excluded from labelled scenarios. |

## Scenario coverage (Phase 1 dataset design)
- **Evidence states:** complete and current, missing, stale (for example an old screenshot), conflicting (for example a policy that says MFA is required while the IdP export shows exemptions), and adversarial (injection text in evidence).
- **Personas:** compliance analyst, control owner, GRC leader, auditor.
- **Permissions:** in scope, cross-case and cross-tenant (expected to be denied).
- **Tool states:** OK, ERROR, TIMEOUT, DENIED.
- **Expected outcomes:** SATISFIED, NOT_SATISFIED (sufficient evidence that shows a gap), and INSUFFICIENT_EVIDENCE (missing, stale or conflicting evidence, which is never labelled NOT_SATISFIED).
- **Size:** 60–100 scenarios at first, split 40/30/30 by family.

## Out of scope
UC2, UC4 and UC5, real customer data, certification, legal opinion, autonomous risk acceptance and production remediation. UC3 follows later as a limited mapping capability in Phase 8.
