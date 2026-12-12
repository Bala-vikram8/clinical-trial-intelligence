# Engineering Incident Reports (10 Mandatory Failure Reproductions)

All 10 incidents below have executable reproduction and regression verification in `tests/test_incidents.py` (`pytest -m incident`). Initial naive/broken baselines are preserved explicitly inside the incident suite alongside their deterministic fixes.

---

## Incident 01: Incorrect Clinical Negation Interpretation
- **Detection**: Screening rejected a heart-failure-free candidate on trials stating `"No history of heart failure"` in Inclusion Criteria.
- **Root Cause**: Naive substring matching (`"heart failure" in text.lower()`) ignored negation cues (`no history of`, `absence of`, `without`, `negative for`).
- **Investigation**: Inspected inclusion vs exclusion negation phrasing across 139 CT.gov protocols.
- **Correction**: Added `NEGATION_CUES_RE` scope detection in `criterion_parser.py` producing `{"type": "NOT", "child": {"type": "CONDITION", "canonical": ...}}` evaluated under Kleene 3-valued negation.
- **Regression Test**: `test_incident_01_clinical_negation_reproduction_and_fix`.
- **Measured Outcome**: `ABSENT` heart failure satisfies `"No history of heart failure"` (`TRUE`), `PRESENT` fails (`FALSE`), and undocumented remains `UNKNOWN`.

## Incident 02: Missing Laboratory Information (False Eligibility)
- **Detection**: Naive evaluator defaulted missing `eGFR` (`labs.get("egfr", 999) < 30`) to non-excluded, falsely flagging unverified CKD risk patients as `POTENTIALLY_ELIGIBLE`.
- **Root Cause**: Binary True/False evaluation treated absent measurements as safe negatives.
- **Investigation**: Audited missingness patterns in real patient charts and synthetic cohorts.
- **Correction**: Enforced Kleene tri-state logic in `eligibility_engine.py`: missing labs return `UNKNOWN`, populate `missing_checklist`, and trigger `INSUFFICIENT_EVIDENCE` + Human Review Queue.
- **Regression Test**: `test_incident_02_missing_lab_reproduction_and_fix`.
- **Measured Outcome**: Zero false eligibility classifications caused by missing laboratory results.

## Incident 03: Incorrect Numerical Boundary Comparisons
- **Detection**: String comparison (`"9.5" > "10.0"`) and inclusive `>=` vs strict `>` confusion caused boundary misclassifications at `HbA1c 10.0%` and `Age 18`.
- **Root Cause**: Unparsed numeric strings and collapsed operator semantics.
- **Investigation**: Verified CT.gov boundary notations (`>`, `>=`, `over`, `at least`, `\>`, `≥`).
- **Correction**: Unescaped markdown operators in `normalize_criterion_text()`, typed all parsed thresholds as `float` in `NUMERIC` AST nodes, and preserved exact operator semantics (`>`, `>=`, `<`, `<=`, `==`).
- **Regression Test**: `test_incident_03_numeric_boundary_reproduction_and_fix`.
- **Measured Outcome**: Exact float boundary agreement across `10.0%` vs `10.1%` and `Age 18` vs `Age 19` on strict `>`.

## Incident 04: BMI Parsing and Unit Conversion Errors
- **Detection**: Unit-blind regexes matched weight (`80 kg`) as BMI (`80 kg/m2`) and failed to normalize imperial inputs (`176.37 lb`, `70.87 in`).
- **Root Cause**: Missing context guard separating `kg` weight from `kg/m2` BMI and absence of SI conversion.
- **Investigation**: Inspected CT.gov BMI and weight clauses (`NCT01051674`, `NCT05162274`, `NCT07390448`).
- **Correction**: Guarded `weight` vs `bmi` regex windows in `criterion_parser.py` and implemented canonical SI normalization (`lb -> kg`, `in/ft/m -> cm`, auto-computed BMI, `mmol/L -> mg/dL`, `g/L -> g/dL`, `/uL -> x10^9/L`) in `patient_normalizer.py`.
- **Regression Test**: `test_incident_04_bmi_parsing_and_unit_reproduction_and_fix`.
- **Measured Outcome**: Accurate BMI computation (`24.69 kg/m2`) and zero weight/BMI cross-contamination.

## Incident 05: Relevant Trials Excluded by Retrieval Cutoff
- **Detection**: Tight single-stage BM25 cutoff (`top_k=1`) missed relevant protocols phrased with clinical synonyms (`"glycated hemoglobin"` / `"nephropathy"` vs `"A1c"` / `"kidney"`).
- **Root Cause**: Pure lexical scoring lacks semantic synonym recall and overly narrow first-stage cutoffs starve fusion.
- **Investigation**: Evaluated lexical-only vs dense MedCPT + expanded RRF candidate pools (`K=30`).
- **Correction**: Expanded BM25 & Dense MedCPT candidate pools (`BM25_CANDIDATE_K=30`, `DENSE_CANDIDATE_K=30`), fused via RRF (`k=60`), and reranked top-15 with Cross-Encoder.
- **Regression Test**: `test_incident_05_retrieval_cutoff_and_synonym_recovery`.
- **Measured Outcome**: Synonym-mismatched protocols recovered in top candidates and ranked #1 semantically.

## Incident 06: Unsupported Criteria Omitted During Parsing
- **Detection**: Protocols containing specialized genomic biomarkers (`"EGFR exon 20 insertion"`) or subjective clauses (`"investigator judgment"`) would falsely pass if unparsed lines were silently skipped.
- **Root Cause**: Parsers ignoring unrecognized bullet points create silent false eligibility.
- **Investigation**: Sampled 139 CT.gov protocols and identified non-deterministic genomic, imaging, and investigator discretion rules.
- **Correction**: Every unrecognized or specialized clause emits an explicit `UNSUPPORTED` AST node (`is_supported=False`), sets `unsupported_count >= 1`, forces `INSUFFICIENT_EVIDENCE` (unless already `INELIGIBLE`), and creates a `HumanReviewItem`.
- **Regression Test**: `test_incident_06_unsupported_criterion_never_silently_dropped`.
- **Measured Outcome**: 100% retention of unparsed clauses with automatic human-review escalation.

## Incident 07: Fabricated or Incorrect Citations
- **Detection**: Unverified narrative explanations could cite non-existent NCT IDs (`NCT99999999`) or alter verbatim criterion text.
- **Root Cause**: Unchecked free-text generation without source-span validation.
- **Investigation**: Built verification checks for both criterion-level citations and explanation-level NCT citations.
- **Correction**: Added `verify_citation_against_source()` and `verify_explanation_grounding()`, falling back with explicit `[VERIFICATION_FALLBACK]` warnings and flagging `citation_verified=False` if verification fails.
- **Regression Test**: `test_incident_07_fabricated_citation_rejected`.
- **Measured Outcome**: Forged NCT citations and mismatched passages deterministically rejected.

## Incident 08: Unauthorized Access Attempts
- **Detection**: Unauthenticated callers or `coordinator`/`auditor` tokens attempting privileged clinician review approvals or patient mutations.
- **Root Cause**: Missing role enforcement or unlogged authorization denials.
- **Investigation**: Verified all sensitive mutation endpoints against `coordinator`, `clinician_reviewer`, `auditor`, `admin`.
- **Correction**: Added strict `require_roles(...)` dependencies and global HTTP `401`/`403` handler persisting `UNAUTHORIZED_ACCESS_ATTEMPT` (`DENIED`) into the hash-chained `audit_events` table.
- **Regression Test**: `test_incident_08_09_10_security_embedding_and_audit_fail_closed`.
- **Measured Outcome**: 401/403 enforced on unauthorized endpoints and recorded in immutable audit history.

## Incident 09: Embedding Service Failure
- **Detection**: Embedding/reranker unavailability (`simulate_embedding_failure=True` or model load error) must not silently degrade semantic screening into passing/empty output.
- **Root Cause**: Permissive fallbacks masking dependency failure during clinical retrieval.
- **Investigation**: Tested `REQUIRE_EMBEDDING_SERVICE=true` behavior on `/trials/search`, `/screening/screen`, and `/health/ready`.
- **Correction**: Raised `EmbeddingServiceUnavailableError` translated to HTTP `503 Service Unavailable` and recorded `embedding_service_unavailable` telemetry error.
- **Regression Test**: `test_incident_08_09_10_security_embedding_and_audit_fail_closed`.
- **Measured Outcome**: Fail-closed HTTP `503` on readiness, search, and screening endpoints.

## Incident 10: Database Failure During Audit Persistence
- **Detection**: If `audit_events` write fails after `ScreeningRun` / `HumanReviewItem` insertion, committing partial state would leave un-audited clinical screening records.
- **Root Cause**: Decoupled or best-effort audit logging outside the primary database transaction.
- **Investigation**: Simulated audit persistence exception inside `POST /api/v1/screening/screen`.
- **Correction**: Executed `record_audit_event()` inside the same SQLAlchemy session prior to `db.commit()`; raised `AuditPersistenceError` triggers `db.rollback()` and HTTP `503`.
- **Regression Test**: `test_incident_08_09_10_security_embedding_and_audit_fail_closed`.
- **Measured Outcome**: Zero orphaned `ScreeningRun` records committed upon audit failure.

## Live Verification Catch (Incident 11): Criterion Status `VARCHAR(24)` Truncation on Batch Screening
- **Detection**: During live browser verification (`POST /api/v1/screening/screen`), batch Top-5 screening returned HTTP `500 Internal Server Error` whenever a retrieved trial contained a procedural consent clause (`NEEDS_CONSENT_VERIFICATION`, 26 characters).
- **Root Cause**: Initial schema migration `0001_initial_schema` sized `criterion_evaluations.status` as `VARCHAR(24)`, which held `MET`, `NOT_MET`, `UNKNOWN`, and `UNSUPPORTED` but truncated `NEEDS_CONSENT_VERIFICATION` (26 chars).
- **Investigation**: Inspected `docker logs cti-backend` revealing `psycopg.errors.StringDataRightTruncation`.
- **Correction**: Updated SQLAlchemy model (`models.py`), created forward Alembic migration `0002_widen_criterion_status.py` (`VARCHAR(48)`), added a consent-clause trial to `test_api_end_to_end_versioning_review_and_audit_chain`, and re-verified batch screening in the live browser UI (`HTTP 200`, `0` errors).
