# PLANS.md — Implementation Plan

## Phase 1: Vertical Slice & Core Data Model
- [x] Initialize repository structure and governance docs (`AGENTS.md`, `PLANS.md`, `PROJECT_STATE.md`, ADRs).
- [x] Configure `compose.yaml` with `pgvector/pgvector:pg16`, FastAPI backend (`Dockerfile`), and Next.js frontend.
- [x] Implement SQLAlchemy models + Alembic migrations:
  - `protocols`, `protocol_versions`, `protocol_chunks`, `eligibility_criteria` (with pgvector `vector(768)` column + HNSW index)
  - `synthetic_patients`, `screening_runs`, `criterion_evaluations`, `human_review_queue`, `audit_events`, `evaluation_runs`
- [x] Implement auth/RBAC (Microsoft Entra ID OIDC/JWKS verification when configured + local RS256/HS256 signed JWT token issuer with `coordinator`, `clinician_reviewer`, `auditor`, `admin` roles), rate limiting, and fail-closed audit logging.

## Phase 2: Pipeline A (Ingestion) & Data Acquisition
- [x] Implement `ClinicalTrials.gov API v2` client with retries, checksum versioning, and untrusted input sanitization.
- [x] Implement structure-aware chunker (Inclusion, Exclusion, Study Summary, Criterion-level chunks with character offsets).
- [x] Implement deterministic clinical criterion parser (inclusion/exclusion split, compound Boolean AST `AND`/`OR`/`NOT`, numeric bounds, unit conversion, temporal windows, clinical negation, explicit `UNSUPPORTED` tagging).
- [x] Fetch >= 100 real clinical trial protocols across Oncology, Cardiometabolic/T2D, Cardiovascular/Heart Failure, Respiratory, and Autoimmune domains (139 unique studies fetched, 142 stored with fixtures).
- [x] Build documented seeded synthetic patient generator producing >= 1,000 profiles split cleanly into `dev` and untouched `test` cohorts with realistic unit variance, missingness, and temporal history (700 `dev` + 500 `test` = 1,200 generated; 1,208 in Postgres with interactive/test fixtures).

## Phase 3: Pipeline B (Retrieval, Reranking, Screening & Explanations)
- [x] Implement BM25 lexical index (`rank-bm25`), Dense MedCPT retrieval (`ncbi/MedCPT-Query-Encoder` & `ncbi/MedCPT-Article-Encoder` over pgvector cosine distance), Reciprocal Rank Fusion (`k=60`), and Cross-Encoder reranking (`cross-encoder/ms-marco-MiniLM-L-6-v2` verified after benchmarking `ncbi/MedCPT-Cross-Encoder`).
- [x] Implement deterministic eligibility evaluator with unit normalization, temporal evaluation, negation scope, missingness -> `UNKNOWN`, and compound Boolean truth tables.
- [x] Implement evidence verifier checking every citation against stored protocol chunks & versions.
- [x] Implement optional Azure OpenAI + LangChain grounded explainer with deterministic grounded fallback and strict citation verification.
- [x] Implement OpenTelemetry instrumentation + live latency/throughput/health metrics API.

## Phase 4: Frontend Operations Dashboard (Next.js + TypeScript)
- [x] Implement complete interactive UI covering all 12 capabilities:
  1. Synthetic patient selection & creation
  2. Patient profile summary (raw + normalized values, missing field indicators)
  3. Clinical trial search & protocol ingestion trigger
  4. Ranked trial candidates (BM25 / Dense / RRF / Rerank scores)
  5. Eligibility status indicators (`POTENTIALLY_ELIGIBLE`, `INELIGIBLE`, `INSUFFICIENT_EVIDENCE`)
  6. Criterion-by-criterion evaluation matrix
  7. Verified source citations with verbatim protocol excerpts
  8. Missing information checklist
  9. Human review queue & RBAC-protected decision workflow
  10. Immutable audit history explorer
  11. System performance & OpenTelemetry metrics dashboard
  12. Evaluation comparison & benchmark results dashboard

## Phase 5: Independent Benchmark, Incident Reproduction & Verification
- [x] Author independent ground-truth evaluation sets (`dev` and untouched `test`) directly from raw ClinicalTrials.gov criteria.
- [x] Run end-to-end evaluation comparing Modes A–E (BM25, Dense, Hybrid RRF, Hybrid+Rerank, Hybrid+Rerank+Deterministic Eligibility) with bootstrap 95% CIs, latency P50/P95, throughput, abstention & citation metrics.
- [x] Implement and run tests reproducing all 10 mandatory engineering failure modes + regressions (plus live Incident 11 discovered during browser verification).
- [x] Verify full Pytest suite (unit, integration, security, regression), Docker Compose build & runtime, and live UI verification via browser subagent.
- [x] Finalize Stages 1–7 engineering documentation, ADRs, incident reports, and project intake/interview evidence.

## Phase 6: Cloud Deployment Readiness (Local Blocker Documented)
- [x] Author Azure Container Apps Bicep IaC (`infra/azure/container-apps.bicep`), secret/Key Vault wiring, rollback runbook (`infra/azure/rollback.md`), and GitHub Actions CI (`/.github/workflows/ci.yml`).
- [ ] Live cloud deployment to Azure Container Apps (Blocked locally: no `az` CLI, `gh` CLI, Azure subscription credentials, or remote GitHub repository configured in this environment).
