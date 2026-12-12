# Independent Code Review Remediation Report (All 12 Findings)

- **Branch**: `engineering_remediation` (branched from preserved baseline `main` at `4d5e3e3`)
- **Verification Environment**: Clean Docker Compose (`pgvector/pgvector:pg16`, Python 3.12 locked via `requirements.lock`, Next.js 15 locked via `frontend/package-lock.json` + `npm ci`)
- **Automated Test Evidence**: `results/remediation_test_report.txt` (`25 passed in 25.76s`, including real `ncbi/MedCPT-*` and `cross-encoder/ms-marco-MiniLM-L-6-v2` integration tests), `results/security_verification.json` (`13/13` passed), `results/benchmark_corrected.json` (90 vignettes, 369 independently adjudicated pairs).

---

## Issue 1: Conflated Retrieval, Deterministic Eligibility, and Complete Pipeline Evaluation

1. **Original Problem**: `evaluation/benchmark.py` evaluated System E eligibility directly over every ground-truth `(patient, nct_id)` pair regardless of whether retrieval actually returned that trial in Top-K, while Systems A–D synthesized eligibility labels using a naive rank-5 heuristic with hardcoded `cit_ok=True`. As a result, missed eligible trials at retrieval did not penalize end-to-end eligibility recall or F1.
2. **Reproduction Evidence**: Inspected `results/benchmark_test.json` (preserved baseline `4d5e3e3`): System E reported `Recall@5=0.7667` and `Recall@10=0.9000` (proving trials were missed by retrieval), yet reported `FNR=0.000 (0/13)` and `Eligibility F1=0.9808`.
3. **Root Cause**: `evaluate_system()` iterated over `case["pairs"]` unconditionally for `use_deterministic_eligibility=True` without gating on `nct_id in retrieved_top_k`.
4. **Engineering Investigation**: Audited retrieval-only vs eligibility-only vs end-to-end screening failure semantics, including cross-domain irrelevant distractors (`is_relevant_trial=False`) vs missed relevant/eligible clinical trials (`NOT_RETRIEVED`).
5. **Correction Implemented**: Refactored `evaluation/benchmark.py` and `scripts/run_benchmarks.py` into 7 explicitly separated configurations (`A–E` retrieval-only with `null` eligibility metrics, `F` isolated deterministic eligibility, `G` complete Top-10 retrieval + eligibility pipeline with Top-5 sensitivity analysis). In Config G, any missed eligible or relevant trial evaluates as `NOT_RETRIEVED`, directly penalizing Recall, Macro F1, FNR, and Answer Coverage. Exported all 738 pair-level predictions to `results/evaluation_predictions.jsonl`.
6. **Files Modified**: `evaluation/benchmark.py`, `scripts/run_benchmarks.py`, `scripts/run_ci_gate.py`, `backend/app/api/routes.py`, `frontend/src/components/ClinicalDashboard.tsx`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_1_complete_pipeline_penalizes_missed_eligible_trial` and `scripts/run_ci_gate.py`.
8. **Actual Execution Results**: Regression test PASSED; live MedCPT benchmark ran all 7 configs (A–G) across 90 vignettes / 369 pairs (`results/benchmark_corrected.json`).
9. **Before and After Measurements**:
   - **Before (`results/benchmark_test.json`, 49 pairs)**: Conflated System E showed `R@5=0.767`, `R@10=0.900`, `Elig F1=0.981`, `FNR=0.000` (retrieval misses hidden).
   - **After (`results/benchmark_corrected.json`, 369 pairs)**: Isolated Eligibility F achieved `Macro F1=0.889` (`P50=2.0 ms`); Complete Pipeline G (Top-10) dropped honestly to `Macro F1=0.821` (`96` relevant pairs missed outside Top-10, `Coverage=0.732`), and Top-5 sensitivity explicitly exposed `13/39 (33.3%)` missed eligible trials (`Macro F1=0.669`).
10. **Remaining Limitations**: Complete-pipeline recall remains bounded by first-stage BM25 + MedCPT recall (`R@10=0.791` across 47 heterogeneous protocols); expanding screening depth beyond Top-10 or adding query-expansion/synonym normalization would improve end-to-end recall at additional compute cost.

---

## Issue 2: Empty Criteria, Missing Supporting Evidence, or Incomplete Parsing Yielding `POTENTIALLY_ELIGIBLE`

1. **Original Problem**: `screen_patient_against_protocol()` initialized `all_citations_ok = all(...) if eval_results else True` and fell through to `POTENTIALLY_ELIGIBLE` whenever `failed_inclusion == 0`, `triggered_exclusion == 0`, `unknown_count == 0`, and `unsupported_count == 0`—even when `criteria_rows` was empty (`[]`), raw eligibility text failed to parse, or zero clinical inclusion criteria were matched.
2. **Reproduction Evidence**: Executed `reproduce_12_findings.py` against baseline `4d5e3e3`: passing `raw_eligibility_text="Inclusion Criteria:\nUnparseable raw block"` and `criteria_rows=[]` produced `outcome="POTENTIALLY_ELIGIBLE"`, `matched_inclusion_count=0`, `citation_verified=True`.
3. **Root Cause**: Default `else: outcome = "POTENTIALLY_ELIGIBLE"` branch lacked positive-evidence and parse-completeness guards.
4. **Engineering Investigation**: Enumerated all failure paths: empty criteria list, non-empty raw eligibility text producing 0 criteria, missing inclusion/exclusion sections despite section headings, low raw-to-parsed character coverage (`<25%`), exclusion-only protocols with zero positive inclusion evidence, and failing criteria with unverified citations.
5. **Correction Implemented**: Added `_check_protocol_parse_completeness()`, `matched_parsed_inclusion >= 1`, `verified_failed_inclusion` / `verified_triggered_exclusion`, and `all_citations_ok = bool(eval_results) and all(...)` in `backend/app/services/eligibility_engine.py`. Empty criteria, incomplete parsing, unverified citations, or zero matched clinical inclusion evidence deterministically return `INSUFFICIENT_EVIDENCE` with explicit `review_reasons` (`EMPTY_CRITERIA_SET`, `INCOMPLETE_PROTOCOL_PARSING`, `MISSING_SUPPORTING_EVIDENCE`) and `requires_human_review=True`.
6. **Files Modified**: `backend/app/services/eligibility_engine.py`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_2_empty_and_incomplete_criteria_never_potentially_eligible` and `NCT99100002` empty-criteria check in `scripts/run_ci_gate.py`.
8. **Actual Execution Results**: All 3 sub-cases (empty criteria, unparsed raw block, exclusion-only protocol) returned `INSUFFICIENT_EVIDENCE` with `requires_human_review=True`.
9. **Before and After Measurements**:
   - **Before**: Empty/unparsed protocol -> `POTENTIALLY_ELIGIBLE` (False Eligibility).
   - **After**: Empty/unparsed/no-inclusion protocol -> `INSUFFICIENT_EVIDENCE`; False Eligibility Rate on 369-pair benchmark = `0.000 (0/330, Wilson CI95 [0.0, 0.0115])`.
10. **Remaining Limitations**: Parse-completeness heuristics (`<25%` character coverage ratio) may conservatively trigger `INCOMPLETE_PROTOCOL_PARSING` on protocols with very long boilerplate notes outside bullet lists; clinicians can still inspect and adjudicate those cases in the Human Review Queue.

---

## Issue 3: Weak Citation Verification Missing Exact Chunk, Version, and Source Offset Validation

1. **Original Problem**: `verify_citation_against_source()` accepted `quoted in chunk_text or quoted in raw_eligibility_text`, allowing a citation pointing to the wrong chunk ID (e.g., `SUMMARY`) or bogus character offsets (`char_start=9999`) to pass as long as the quote appeared anywhere in `raw_eligibility_text`. Chunk text also prefixed `"[INCLUSION] "` rather than storing exact source slices.
2. **Reproduction Evidence**: Executed `reproduce_12_findings.py` against baseline `4d5e3e3`: citing `wrong_chunk_id` ("Totally unrelated summary chunk") with `char_start=9999, char_end=10010` for `"HbA1c >= 7.0%"` returned `True`.
3. **Root Cause**: Fallback to `raw_eligibility_text`, missing `chunk.protocol_version_id` validation, missing offset checks, and non-verbatim `CRITERION` chunk prefixing.
4. **Engineering Investigation**: Traced span offsets from `structure_aware_chunk_protocol()` -> `ProtocolChunk` / `EligibilityCriterion` -> `screen_patient_against_protocol()` -> `CriterionEvaluation` persistence -> API/UI display.
5. **Correction Implemented**:
   - Updated `structure_aware_chunk_protocol()` to trim leading bullets/whitespace while advancing exact indices so `raw_eligibility_text[char_start:char_end] == chunk.text == criterion.raw_text` byte-for-byte.
   - Added `verify_citation_detailed()` enforcing exact `nct_id`, `protocol_version_id`, `chunk.protocol_version_id == protocol_version_id`, `chunk.text[c_start:c_end] == quoted_text`, and `raw_eligibility_text[s_start:s_end] == quoted_text` with `s_start == chunk.char_start + c_start`. Removed the `raw_eligibility_text` cross-chunk fallback.
   - Created Alembic migration `0004_citation_spans.py` adding `citation_protocol_version_id`, `citation_char_start`, and `citation_char_end` to `criterion_evaluations` and rendered `[start:end]` offsets in `ClinicalDashboard.tsx`.
6. **Files Modified**: `backend/app/services/criterion_parser.py`, `backend/app/services/eligibility_engine.py`, `backend/app/services/ingestion.py`, `backend/app/services/screening.py`, `backend/app/db/models.py`, `backend/alembic/versions/0004_citation_spans.py`, `backend/app/schemas/api.py`, `backend/app/api/routes.py`, `scripts/reparse_existing_protocols.py`, `frontend/src/lib/types.ts`, `frontend/src/components/ClinicalDashboard.tsx`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_3_strict_chunk_version_and_offset_citation_verification`.
8. **Actual Execution Results**: Valid exact span passes; wrong chunk fails; shifted offset (`-1`) fails with `source_slice_mismatch`; cross-version chunk fails with `chunk_belongs_to_different_protocol_version`. During testing, the strict verifier also automatically caught an un-reparsed inactive version (`NCT99000020` v2) and failed closed until reparsed.
9. **Before and After Measurements**:
   - **Before**: Wrong chunk + bogus offset `[9999:10010]` accepted (`True`).
   - **After**: Wrong chunk / shifted offset / foreign version rejected (`False`); live 369-pair benchmark achieved `369/369 (1.000)` strict offset-verified citations in Config F and `209/209 (1.000)` in Config G.
10. **Remaining Limitations**: Structured age/sex header checks cite the `SUMMARY` chunk line (`Structured Eligibility Limits: ...`) rather than a free-text eligibility bullet when ClinicalTrials.gov provides age/sex only in structured JSON fields.

---

## Issue 4: Development vs Production Authentication Separation & Self-Assigned Privileged Roles

1. **Original Problem**: `POST /api/v1/auth/token` minted valid HS256 JWTs for any unauthenticated caller requesting any role (`{"subject": "attacker", "role": "admin"}`), with no `ENABLE_DEV_AUTH` opt-in flag and no production startup guard forbidding `local_jwt` or default secrets.
2. **Reproduction Evidence**: Code inspection of `routes.py:102-135` and `reproduce_12_findings.py` confirmed `has_enable_dev_auth_flag=False` and direct unauthenticated `issue_local_jwt(req.subject, req.role)` execution.
3. **Root Cause**: Local demonstration convenience endpoint lacked credential verification, server-bound role lookup, and environment isolation.
4. **Engineering Investigation**: Designed strict separation between production (`APP_ENV=production`, `AUTH_MODE=entra_id`, `ENABLE_DEV_AUTH=false`, RS256 JWKS verification) and opt-in local development (`ENABLE_DEV_AUTH=true`, credentialed server-bound `DEV_PERSONA_DIRECTORY`).
5. **Correction Implemented**:
   - Added `enable_dev_auth: bool = False` (default off) and `Settings.validate_runtime_security()` called in FastAPI `lifespan`, failing startup if `APP_ENV=production` has `auth_mode != "entra_id"`, `enable_dev_auth=True`, missing Entra parameters, fault-injection switches, or placeholder secrets.
   - Retired `POST /api/v1/auth/token` to always return `403 Forbidden`.
   - Added `GET /api/v1/auth/config` and `POST /api/v1/auth/dev-login` authenticating fixed dev personas via SHA-256 constant-time (`hmac.compare_digest`) password verification and rejecting any `requested_role != persona.role` escalation with `403` + tamper-evident audit logging.
   - Updated `ClinicalDashboard.tsx` to read `/auth/config`: hides demo persona selector completely when `dev_auth_enabled=false` and switches to Entra ID Bearer JWT sign-in.
6. **Files Modified**: `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/api/routes.py`, `backend/app/schemas/api.py`, `backend/app/main.py`, `.env.example`, `frontend/src/lib/api.ts`, `frontend/src/lib/types.ts`, `frontend/src/components/ClinicalDashboard.tsx`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_4_dev_vs_prod_auth_separation_and_anti_escalation`, `scripts/run_security_verification.py` (`SEC-01..SEC-07`).
8. **Actual Execution Results**: All 7 auth/RBAC checks passed (`SEC-01..SEC-07`: `/auth/token -> 403`, bad password `-> 401`, coordinator requesting admin `-> 403`, prod startup guard raises `RuntimeError`, `X-Role: admin` spoof `-> 403`).
9. **Before and After Measurements**:
   - **Before**: Unauthenticated caller self-assigned `admin` role -> `200 OK`; no prod boot validation.
   - **After**: Self-assignment blocked (`403`), escalation blocked (`403`), insecure production startup blocked (`RuntimeError`), all denials recorded in `audit_events`.
10. **Remaining Limitations**: Live Microsoft Entra ID OIDC token exchange against an Azure AD tenant was not executed locally (no Entra tenant configured); production frontend integration should pair with MSAL/NextAuth PKCE OIDC flow rather than manual Bearer token paste.

---

## Issue 5: Weak Explanation Groundedness Validation

1. **Original Problem**: `verify_explanation_grounding()` checked only `NCT\d{8}` strings via regex and ignored `verified_quotes` completely. Contradictory eligibility statements, autonomous enrollment claims, and fabricated clinical lab values passed verification.
2. **Reproduction Evidence**: Executed `reproduce_12_findings.py` on baseline `4d5e3e3`: `"Patient is ELIGIBLE and enrolled in NCT00363948 with HbA1c 4.1% and eGFR 140 mL/min."` passed with `ok=True, issues=[]`.
3. **Root Cause**: Single-check NCT regex without outcome-consistency, numeric-evidence, UUID-chunk, or autonomous-claim checks.
4. **Engineering Investigation**: Defined 7 deterministic groundedness invariants applicable to both generative (Azure OpenAI) and deterministic explanations, plus safe deterministic fallback with chunk/offset citations.
5. **Correction Implemented**: Rewrote `verify_explanation_grounding()` and added `generate_grounded_explanation_detailed()` in `backend/app/services/explainer.py` checking: (1) allowed NCT IDs, (2) prohibition on autonomous enrollment/finality claims, (3) outcome consistency against `INELIGIBLE`/`INSUFFICIENT_EVIDENCE`, (4) numeric grounding of cited clinical metrics (`HbA1c`, `eGFR`, `BMI`, `LVEF`, `FEV1`, `ECOG`, `Age`, etc.) against verified evaluation numbers, (5) chunk/version UUID grounding, (6) quote/chunk reference presence for generative outputs, and (7) mandatory clinician-review advisory notice. If Azure OpenAI is unconfigured, errors, or fails any check, the system returns a deterministic evidence summary citing exact chunk IDs and `[start:end]` character spans.
6. **Files Modified**: `backend/app/services/explainer.py`, `backend/app/core/config.py`, `backend/app/schemas/api.py`, `backend/app/api/routes.py`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_5_multi_layer_explanation_groundedness_validation`.
8. **Actual Execution Results**: The exact reproduced hallucination string now fails with 4 distinct violations (autonomous claim, contradictory outcome, ungrounded `HbA1c 4.1`, ungrounded `eGFR 140`); deterministic evidence summary passes all checks and renders in the live UI (`provider: deterministic_evidence_summary`).
9. **Before and After Measurements**:
   - **Before**: Fabricated numeric + contradictory enrollment claim -> `ok=True`.
   - **After**: Rejected (`ok=False`, 4 structured issues); deterministic fallback 100% grounded in verified spans.
10. **Remaining Limitations**: Regex-based numeric/phrase verification cannot catch subtle non-numeric semantic paraphrasing hallucinations from an LLM; therefore deterministic evidence summaries remain the default when Azure OpenAI is unset or strict semantic verification is required.

---

## Issue 6: Cross-Encoder Latency vs Quality Tradeoff & Adaptive Reranking

1. **Original Problem**: Unconditional CPU Cross-Encoder reranking (`rerank_top_k=12`, 900-char passages) inflated P50 latency `10.18x` (`147.7 ms` RRF -> `1503.7 ms` Cross-Encoder; throughput dropped `8.6 -> 0.9 RPS`) while leaving Recall@5 flat (`0.767`) and reducing Recall@10 (`0.933 -> 0.900`).
2. **Reproduction Evidence**: Preserved baseline `results/benchmark_test.json` (`C` P50 `147.68 ms` vs `D` P50 `1503.73 ms`, multiplier `10.18x`).
3. **Root Cause**: Long 900-char passage truncation, unconditional reranking on every query regardless of RRF confidence, and uncalibrated rank depth on CPU.
4. **Engineering Investigation**: Optimized Cross-Encoder inputs (concise `title | conditions | passage[:500]`, `rerank_top_k=10`), implemented `hybrid_adaptive` gating on RRF top-1/top-2 relative margin (`0.015`, calibrated to `rrf_k=60` score spacing), BM25/Dense top-3 rank-1 consensus, and top-5 overlap (`>=2`), and benchmarked Hybrid RRF (C), Conventional Reranking (D), and Adaptive Reranking (E) head-to-head on 90 queries / 369 pairs.
5. **Correction Implemented**: Added `hybrid_adaptive` mode, concise Cross-Encoder passage formatting, telemetry stage tracking (`rerank_adaptive_skipped`, `rerank_cross_encoder`), and `reranker_invoked` / `rerank_trigger_reason` metadata in `retrieval.py`, `routes.py`, and UI. Documented evidence-based retention policy in ADR 0004.
6. **Files Modified**: `backend/app/services/retrieval.py`, `backend/app/core/config.py`, `backend/app/schemas/api.py`, `backend/app/api/routes.py`, `frontend/src/components/ClinicalDashboard.tsx`, `docs/adr/0004-adaptive-reranking-and-remediation-hardening.md`.
7. **Regression Tests**: `tests/test_real_models_integration.py` (tests `hybrid_rrf`, `hybrid_rerank`, and `hybrid_adaptive` on live MedCPT + MiniLM) and full Configs C/D/E benchmark.
8. **Actual Execution Results (`results/benchmark_corrected.json`, 90 queries, live MedCPT + MiniLM on CPU)**:
   - **C. Hybrid RRF**: `R@5=0.554`, `R@10=0.791`, `MRR=0.651`, **`P50=91.1 ms`**, `P95=145.2 ms`, **`11.7 RPS`** (`0%` rerank)
   - **D. Hybrid + Conventional Cross-Encoder**: `R@5=0.548`, `R@10=0.791`, **`MRR=0.699` (+0.048)**, `P50=601.1 ms`, `P95=840.6 ms`, `2.0 RPS` (`100%` rerank)
   - **E. Hybrid + Adaptive Reranking**: **`R@5=0.557`**, `R@10=0.791`, `MRR=0.649`, `P50=551.1 ms`, `P95=754.0 ms`, `2.6 RPS` (`64.4%` rerank — skipped 35.6% of queries)
9. **Before and After Measurements**:
   - Conventional Cross-Encoder P50 dropped **2.5x** (`1503.7 ms -> 601.1 ms`, `0.9 -> 2.0 RPS`).
   - Adaptive Reranking cut P95 further (`840.6 -> 754.0 ms`) and boosted throughput `+30%` (`2.0 -> 2.6 RPS`), while **Hybrid RRF (C)** achieved identical `R@10=0.791` at **6.6x lower latency (`91.1 ms`, `11.7 RPS`)**.
   - **Retention Decision**: Recommend `hybrid_rrf` for high-throughput CPU Top-10 batch screening (identical Top-10 recall, `91 ms`), retaining `hybrid_rerank` / `hybrid_adaptive` strictly for opt-in top-1 clinician search ranking (`+0.048` MRR) or GPU/ONNX inference.
10. **Remaining Limitations**: CPU transformer inference remains ~500 ms per reranked query; sub-200 ms reranked latency requires ONNX INT8 quantization or GPU hosting.

---

## Issue 7: Human Review State Transitions, Concurrency Protection & Overwrite Prevention

1. **Original Problem**: `POST /api/v1/reviews/{review_id}/decision` unconditionally overwrote `item.status` with no state-transition validation, no optimistic lock version, no row locking, and no protection against concurrent clinicians overwriting finalized `APPROVED_FOR_OUTREACH` or `DECLINED_INELIGIBLE` decisions.
2. **Reproduction Evidence**: `reproduce_12_findings.py` confirmed `has_lock_version_column=False`, `has_transition_history=False`, and `routes.py:848` unconditionally assigned `item.status = req.decision`.
3. **Root Cause**: Missing finite-state machine, missing optimistic concurrency token (`version`), and missing `SELECT ... FOR UPDATE` row lock.
4. **Engineering Investigation**: Designed an explicit 5-state clinical review lifecycle (`PENDING`, `IN_REVIEW`, `NEEDS_MORE_DATA`, terminal `APPROVED_FOR_OUTREACH`, terminal `DECLINED_INELIGIBLE`) with claim ownership, optimistic locking, and admin-only audited reopen.
5. **Correction Implemented**:
   - Added Alembic migration `0003_review_and_audit_hardening.py` adding `previous_status`, `version`, `claimed_by_subject`, `claimed_at`, and `decision_history` JSONB to `human_review_queue`.
   - Added `POST /api/v1/reviews/{id}/claim`, hardened `POST /api/v1/reviews/{id}/decision` (mandatory `expected_version`, `with_for_update()`, `409` on version mismatch or terminal overwrite, `403` on cross-reviewer hijack of `IN_REVIEW` item), and added `POST /api/v1/reviews/{id}/reopen` (strictly `Role.ADMIN`, mandatory >=10-char `reopen_reason`).
   - Updated `ClinicalDashboard.tsx` with `v{version}` badges, `IN_REVIEW` filter/badge, `Claim` button, and admin-only `Admin Reopen` button.
6. **Files Modified**: `backend/app/db/models.py`, `backend/alembic/versions/0003_review_and_audit_hardening.py`, `backend/app/schemas/api.py`, `backend/app/api/routes.py`, `backend/app/services/screening.py`, `frontend/src/lib/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/components/StatusBadges.tsx`, `frontend/src/components/ClinicalDashboard.tsx`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_7_and_8_review_state_machine_concurrency_and_tamper_evident_audit`, `scripts/run_security_verification.py` (`SEC-08`).
8. **Actual Execution Results**: Verified exact status codes: `coord=403`, `claim=200 (v1->v2)`, `stale_version=409`, `other_reviewer_hijack=403`, `approve=200 (v2->v3)`, `terminal_overwrite=409`, `reviewer_reopen=403`, `admin_reopen=200 (v3->v4)`. Also verified live `Claim` (`PENDING v1 -> IN_REVIEW v2`) in browser UI (`docs/screenshots/03_human_review_workflow.png`).
9. **Before and After Measurements**:
   - **Before**: Silent overwrite of finalized decisions (`200 OK`), zero concurrency protection.
   - **After**: `100%` of stale/terminal overwrite attempts rejected (`409`) and cross-reviewer hijacks denied (`403`), with full transition audit log.
10. **Remaining Limitations**: Claimed `IN_REVIEW` items do not currently auto-expire on timeout (an `admin` must override/reopen if a reviewer abandons a claimed item).

---

## Issue 8: Audit Integrity Hardening & Accurate "Tamper-Evident" Terminology

1. **Original Problem**: `audit_events` relied on `created_at` ordering without a monotonic sequence column, had no PostgreSQL `BEFORE UPDATE OR DELETE` mutation-prevention trigger, and was described across code, UI, and docs as "immutable" despite residing in a standard mutable PostgreSQL database.
2. **Reproduction Evidence**: `reproduce_12_findings.py` confirmed `"immutable"` terminology in `audit.py`, `main.py`, and `ClinicalDashboard.tsx`, and baseline `0001_initial_schema.py` contained no append-only triggers or `sequence_number`.
3. **Root Cause**: Conflation of cryptographic hash chaining (tamper-evidence) with physical WORM immutability.
4. **Engineering Investigation**: Designed DB-layer append-only trigger enforcement (`cti_prevent_audit_mutation()`), strictly contiguous `sequence_number`, `hash_version` (v2 SHA-256 over full HTTP+sequence payload; v3 optional HMAC-SHA256 via `AUDIT_HMAC_SECRET`), and accurate UI/API/documentation scope disclosures.
5. **Correction Implemented**:
   - Added `sequence_number` (`BIGINT UNIQUE NOT NULL`), `hash_version`, and trigger `trg_audit_events_append_only` (`BEFORE UPDATE OR DELETE`) in `0003_review_and_audit_hardening.py`.
   - Upgraded `audit.py` with `verify_audit_chain_detailed()` verifying contiguous sequence `1..N`, `previous_hash`, hash recomputation, and live `pg_trigger` presence; updated `/api/v1/audit/verify` and `ClinicalDashboard.tsx` to report `Tamper-Evident Hash Chain Integrity: VALID ... (DB Trigger: ACTIVE)` with explicit WORM storage scope note.
6. **Files Modified**: `backend/app/db/models.py`, `backend/alembic/versions/0003_review_and_audit_hardening.py`, `backend/app/services/audit.py`, `backend/app/schemas/api.py`, `backend/app/api/routes.py`, `backend/app/main.py`, `frontend/src/lib/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/components/ClinicalDashboard.tsx`.
7. **Regression Tests**: `tests/test_remediation_hardening.py::test_finding_7_and_8_review_state_machine_concurrency_and_tamper_evident_audit`, `scripts/run_security_verification.py` (`SEC-12`).
8. **Actual Execution Results**: Direct SQL `UPDATE` and `DELETE` on `audit_events` both raised `DatabaseError` from `trg_audit_events_append_only`; `/api/v1/audit/verify` returned `chain_valid=True, db_append_only_trigger_active=True` across 200 live events (`docs/screenshots/04_tamper_evident_audit.png`).
9. **Before and After Measurements**:
   - **Before**: SQL `UPDATE`/`DELETE` succeeded silently until manual hash check; labeled "immutable".
   - **After**: SQL `UPDATE`/`DELETE` blocked at DB trigger layer; accurately classified as tamper-evident append-only PostgreSQL with external Azure Immutable Blob WORM path documented.
10. **Remaining Limitations**: A PostgreSQL superuser can still disable triggers or alter storage directly; genuine WORM immutability requires implementing the external Azure Immutable Blob export job documented in `docs/DEPLOYMENT_READINESS.md`.

---

## Issue 9: Frontend `package-lock.json`, `npm ci`, and Production Build Reproducibility

1. **Original Problem**: `frontend/package-lock.json` was not committed in `main` (`4d5e3e3`), and `frontend/Dockerfile` ran `npm install` rather than deterministic `npm ci`.
2. **Reproduction Evidence**: `frontend/Dockerfile` line 5 executed `RUN npm install` with only `COPY package.json ./`; `git ls-tree main frontend/` had no `package-lock.json`.
3. **Root Cause**: Omitted lockfile during initial frontend scaffold and missing `frontend/.dockerignore` (which also caused a 486 MB context upload error when local `node_modules` existed).
4. **Engineering Investigation**: Verified `frontend/package-lock.json`, created `frontend/.dockerignore`, updated `frontend/Dockerfile` to `COPY package.json package-lock.json ./` + `RUN npm ci`, and updated `.github/workflows/ci.yml` with npm lockfile caching.
5. **Correction Implemented**: Committed `frontend/package-lock.json` and `frontend/.dockerignore`, updated `frontend/Dockerfile`, cleaned stale `.next`, and verified both host and Docker production builds.
6. **Files Modified**: `frontend/package-lock.json`, `frontend/.dockerignore`, `frontend/Dockerfile`, `.gitignore`, `.github/workflows/ci.yml`.
7. **Regression Tests**: Host `npm ci` + `npm run build` + `npm run typecheck`, plus `docker compose build frontend`.
8. **Actual Execution Results**: `npm ci` installed 356 locked packages cleanly; `next build` compiled in `12.1s` with 0 errors; `tsc --noEmit` exited `0`; Docker `frontend` production image built cleanly with ~322 KB context.
9. **Before and After Measurements**:
   - **Before**: Unpinned `npm install`, missing `frontend/.dockerignore` (486 MB build context failure).
   - **After**: Deterministic `npm ci` from committed `package-lock.json`, 322 KB build context, 0 TS/build errors.
10. **Remaining Limitations**: `npm audit` reported 2 transitive dev/build vulnerabilities (1 moderate, 1 high) in upstream ESLint/Next transitive dependencies; periodic lockfile updates via Dependabot are recommended.

---

## Issue 10: Locked Python Dependencies and Reproducible Installation

1. **Original Problem**: `Dockerfile` and `.github/workflows/ci.yml` installed unpinned `"torch>=2.6.0"` and `pip install -e ".[dev]"` directly from `pyproject.toml` ranges, exposing builds to upstream breaking releases.
2. **Reproduction Evidence**: `Dockerfile` lines 20 & 23 ran floating `pip install "torch>=2.6.0"` and `pip install -e ".[dev]"`.
3. **Root Cause**: No frozen transitive lockfile committed in `main`.
4. **Engineering Investigation**: Audited exact transitive versions (`requirements.lock`, 117 pinned wheels including `--extra-index-url https://download.pytorch.org/whl/cpu` and `torch==2.15.0+cpu`, `transformers==5.27.1`, `sentence-transformers==6.3.0`) and removed unnecessary `-e .` wheel build step since `PYTHONPATH=/app/backend` exposes all modules deterministically.
5. **Correction Implemented**: Committed `requirements.lock` and updated `Dockerfile` and `.github/workflows/ci.yml` to execute `pip install --no-cache-dir -r requirements.lock`.
6. **Files Modified**: `requirements.lock`, `Dockerfile`, `.github/workflows/ci.yml`.
7. **Regression Tests**: Full `docker compose build backend` from scratch (`task-748`).
8. **Actual Execution Results**: `Successfully installed` all 117 exact locked packages in `Dockerfile` and booted `cti-backend` healthy cleanly.
9. **Before and After Measurements**:
   - **Before**: Floating version ranges on PyPI & PyTorch CPU index.
   - **After**: 117 exact `==` pinned versions verified in clean container build.
10. **Remaining Limitations**: `requirements.lock` pins exact versions without SHA-256 wheel hashes (`--require-hashes`), which can be added via `pip-compile --generate-hashes` for air-gapped supply-chain hardening.

---

## Issue 11: Expanded Automated Test Suite and CI Evaluation Gates

1. **Original Problem**: Baseline suite had 18 tests and `scripts/run_ci_gate.py` evaluated only 3 pairs without checking empty criteria, complete-pipeline retrieval misses, auth separation, review concurrency, citation offsets, groundedness, or Postgres audit triggers.
2. **Reproduction Evidence**: `results/pytest_report.txt` (18 tests) and baseline `scripts/run_ci_gate.py` (3 pairs).
3. **Root Cause**: Initial vertical slice focused on core eligibility + 10 incidents prior to independent security/concurrency review.
4. **Engineering Investigation**: Mapped every remediation finding (Issues 1–12) to deterministic automated assertions and upgraded CI gates to validate both Config F (isolated eligibility) and Config G (complete pipeline) including an empty-criteria safety protocol (`NCT99100002`) and cross-domain distractor (`NCT99100003`).
5. **Correction Implemented**: Created `tests/test_remediation_hardening.py` (6 comprehensive test functions), `tests/test_real_models_integration.py`, `scripts/run_security_verification.py` (13 controls), expanded `scripts/run_ci_gate.py` (Configs F & G over 5 pairs across 3 protocols), and updated `.github/workflows/ci.yml` and `pyproject.toml`.
6. **Files Modified**: `tests/test_remediation_hardening.py`, `tests/test_real_models_integration.py`, `tests/test_security_and_api.py`, `tests/test_incidents.py`, `tests/conftest.py`, `scripts/run_ci_gate.py`, `scripts/run_security_verification.py`, `.github/workflows/ci.yml`, `pyproject.toml`.
7. **Regression Tests**: Full `pytest -v`, `ruff check`, `mypy`, `scripts/run_ci_gate.py`, and `scripts/run_security_verification.py`.
8. **Actual Execution Results**: `ruff` 0 errors, `mypy` 0 errors across 24 files, `pytest -v` **`25 passed in 25.76s`** (`results/remediation_test_report.txt`), CI gate **PASSED** (`F1=1.0`, `FalseElig=0/4`, `CitValid=5/5` on both F and G), security verification **`13/13` PASSED**.
9. **Before and After Measurements**:
   - **Before**: 18 pytest tests, 3-pair conflated CI gate, 0 real-model tests.
   - **After**: 25 pytest tests (+39% expansion including real MedCPT/Cross-Encoder), 13 executable security checks, separated Config F + Config G CI quality gates.
10. **Remaining Limitations**: Remote GitHub Actions runner execution will trigger upon repository push to GitHub (verified locally inside Docker containers).

---

## Issue 12: Integration Tests Using Actual MedCPT Embeddings and Cross-Encoder Models

1. **Original Problem**: All baseline pytest tests executed exclusively under `EMBEDDING_PROVIDER=deterministic_test`, leaving live HuggingFace `ncbi/MedCPT-Query-Encoder`, `ncbi/MedCPT-Article-Encoder`, and `cross-encoder/ms-marco-MiniLM-L-6-v2` loading, normalization, pgvector cosine indexing, and reranking unverified by `pytest`.
2. **Reproduction Evidence**: `tests/conftest.py` defaulted `EMBEDDING_PROVIDER=deterministic_test` and no `test_real_models_integration.py` existed in `main` (`4d5e3e3`).
3. **Root Cause**: Transformer model loading was skipped in tests to speed up unit checks without adding a dedicated real-model integration marker.
4. **Engineering Investigation**: Registered `@pytest.mark.real_models` in `pyproject.toml` and authored an end-to-end live-model integration test validating 768-d L2-normalized MedCPT embeddings, domain semantic separation (`sim_t2d > sim_nsclc + 0.05`), live Cross-Encoder pairwise ranking (`ce_t2d > ce_nsclc`), live pgvector ingestion, all 3 hybrid retrieval modes (`hybrid_rrf`, `hybrid_rerank`, `hybrid_adaptive`), deterministic eligibility, and exact offset citation persistence.
5. **Correction Implemented**: Added `tests/test_real_models_integration.py` and executed it directly inside `cti-backend` as part of the full 25-test run.
6. **Files Modified**: `tests/test_real_models_integration.py`, `pyproject.toml`.
7. **Regression Tests**: `tests/test_real_models_integration.py::test_real_medcpt_embeddings_and_cross_encoder_end_to_end`.
8. **Actual Execution Results**: **PASSED** as part of `25 passed in 25.76s` (`results/remediation_test_report.txt`), executing actual PyTorch CPU inference on `ncbi/MedCPT-Query-Encoder`, `ncbi/MedCPT-Article-Encoder`, and `cross-encoder/ms-marco-MiniLM-L-6-v2`.
9. **Before and After Measurements**:
   - **Before**: 0 automated pytest integration tests running real biomedical transformer models.
   - **After**: Full end-to-end live MedCPT + Cross-Encoder + pgvector + deterministic screening test verified passing in `pytest`.
10. **Remaining Limitations**: In GitHub Actions `integration-security-eval`, `test_real_models_integration.py` will download ~1.3 GB from HuggingFace Hub unless cached via `actions/cache`; CI separates fast unit/security gates from optional cached real-model jobs accordingly.
