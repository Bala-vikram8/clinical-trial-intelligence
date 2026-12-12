# Enterprise Clinical Trial Intelligence — Complete Technical & Architectural Documentation

> **Independence & Clinical Safety Statement**: This repository is an independent clinical decision support (CDS) engineering implementation built on public ClinicalTrials.gov API v2 protocols and synthetic patient profiles. Publicly documented Walgreens clinical research initiatives are used solely as industry/business context; this system is **not** a Walgreens internal system, does **not** make autonomous eligibility or enrollment decisions, and makes **no** claim of HIPAA certification or FDA SaMD regulatory clearance.

---

## Stage 1: Business Problem

Clinical trial recruitment bottlenecks represent one of the highest-cost delays in drug development and retail-adjacent clinical research operations. Across large multi-site healthcare networks and retail pharmacy clinical trial networks (contextualized via publicly documented Walgreens clinical research initiatives), screening coordinators manually read multi-page protocol inclusion/exclusion documents against fragmented patient charts containing heterogeneous laboratory units, inconsistent abbreviations, missing labs, and negation phrasing.

Key operational pain points:
1. **Manual Chart-to-Protocol Review Bottleneck**: Coordinators spend significant time checking basic numeric cutoffs (HbA1c, eGFR, LVEF, FEV1, BMI) across dozens of competing trials.
2. **Silent False-Eligibility Risks**: Naive keyword or LLM-based matching frequently ignores clinical negation (`"No history of heart failure"`), converts undocumented history into confirmed negatives, or drops complex genomic/investigator-judgment criteria.
3. **Lack of Verifiable Auditability**: Clinical outreach requires traceability to exact protocol versions and verbatim eligibility passages, plus mandatory human clinician approval before patient contact.

---

## Stage 2: Customer Discovery & Requirements

### Intended End Users
- **Clinical Research Coordinators (`coordinator`)**: Ingest/refresh protocols, create or select normalized patient summaries, run trial search and pre-screening, and assemble missing laboratory checklists.
- **Authorized Clinician Reviewers (`clinician_reviewer`)**: Inspect criterion-by-criterion evaluations, verify source citations, resolve `INSUFFICIENT_EVIDENCE` / `UNSUPPORTED` flags, and approve/decline candidates for clinical outreach.
- **Compliance & Quality Auditors (`auditor`)**: Inspect immutable hash-chained audit logs, verify chain integrity, and review RBAC access-denial events (strictly read-only).
- **Platform Administrators (`admin`)**: Manage protocol versions, ingestion, and operational configuration.

### Core Functional & Safety Requirements
- Three explicit screening verdicts: `POTENTIALLY_ELIGIBLE`, `INELIGIBLE`, `INSUFFICIENT_EVIDENCE`.
- Tri-state logic (`MET`, `NOT_MET`, `UNKNOWN`) ensuring undocumented history never converts to a negative finding.
- Explicit retention of unparsed/unsupported criteria triggering human review rather than silent omission.
- Fail-closed behavior on missing evidence, embedding service outages (`503`), and audit persistence failures (`503` with transaction rollback).

---

## Stage 3: Architecture & Technical Concepts

### End-to-End System Architecture

```mermaid
flowchart LR
    subgraph PipelineA["Pipeline A: Protocol Ingestion"]
        CT["ClinicalTrials.gov API v2"] --> SAN["Untrusted Input Sanitizer & Checksum"]
        SAN --> CHUNK["Structure-Aware Chunker"]
        CHUNK --> AST["Deterministic Criterion AST Parser"]
        CHUNK --> ENC_A["MedCPT Article Encoder (768-d CLS)"]
        AST --> PG[("PostgreSQL 16 + pgvector")]
        ENC_A --> PG
    end

    subgraph PipelineB["Pipeline B: Candidate Screening"]
        UI["Next.js Operations Console"] --> AUTH["JWT / Entra ID OIDC + RBAC + Rate Limiter"]
        AUTH --> NORM["Patient Unit & Temporal Normalizer"]
        NORM --> QENC["MedCPT Query Encoder"]
        NORM --> BM25["BM25 Lexical Index"]
        QENC --> VEC["pgvector HNSW Cosine"]
        BM25 --> RRF["Reciprocal Rank Fusion (k=60)"]
        VEC --> RRF
        RRF --> CE["Cross-Encoder Reranker"]
        CE --> DET["Kleene Tri-State Deterministic Engine"]
        DET --> VER["Citation & Evidence Verifier"]
        VER --> HRQ["Human Review Queue"]
        VER --> AUD["Hash-Chained Audit Log (Fail-Closed)"]
        VER --> EXP["Optional Azure OpenAI / Deterministic Explainer"]
    end
```

### Database Entity-Relationship Diagram

```mermaid
erDiagram
    PROTOCOLS ||--o{ PROTOCOL_VERSIONS : has
    PROTOCOL_VERSIONS ||--o{ PROTOCOL_CHUNKS : contains
    PROTOCOL_VERSIONS ||--o{ ELIGIBILITY_CRITERIA : parses
    SYNTHETIC_PATIENTS ||--o{ SCREENING_BATCHES : initiates
    SCREENING_BATCHES ||--o{ SCREENING_RUNS : groups
    PROTOCOL_VERSIONS ||--o{ SCREENING_RUNS : pins
    SCREENING_RUNS ||--o{ CRITERION_EVALUATIONS : details
    SCREENING_RUNS ||--o| HUMAN_REVIEW_QUEUE : routes
```

### Technical Concepts Reference (Definition, Purpose, Internals, Implementation, Failure Modes, Troubleshooting, Alternatives)

#### 1. FastAPI + Pydantic v2 Contracts
- **Definition**: Asynchronous/threaded Python ASGI web framework coupled with Rust-backed Pydantic v2 schema validation.
- **Purpose**: Enforces typed request/response contracts, bounds checks, and OpenAPI schema generation for all clinical and audit APIs.
- **Internal Workings**: Starlette handles ASGI routing/middleware while Pydantic compiles validation schemas at import time.
- **Implementation**: `backend/app/schemas/api.py`, `backend/app/api/routes.py`, `backend/app/main.py`.
- **Failure Modes**: Unhandled exceptions leaking stack traces; `Depends(...)` misconfiguration; `None` values inside optional nested fields.
- **Troubleshooting**: Inspect `/openapi.json`, verify HTTP 422 payload validation errors, check `structured_http_exception_handler`.
- **Alternatives**: Django REST Framework (heavier ORM coupling), Litestar (smaller ecosystem).

#### 2. PostgreSQL 16 + pgvector (HNSW Cosine Index)
- **Definition**: Relational ACID database extended with native vector storage and Hierarchical Navigable Small World (HNSW) approximate nearest-neighbor indexing.
- **Purpose**: Stores relational protocol versions, criterion ASTs, audit chains, and 768-d protocol chunk embeddings in one transactional boundary.
- **Internal Workings**: `vector_cosine_ops` normalizes dot-product angular distance across multi-layer proximity graphs (`<=>` operator).
- **Implementation**: `backend/app/db/models.py`, `backend/alembic/versions/0001_initial_schema.py`, `backend/app/services/retrieval.py`.
- **Failure Modes**: Missing `CREATE EXTENSION vector`, dimension mismatch (e.g., 384 vs 768), transactional lock contention on audit chain.
- **Troubleshooting**: Run `SELECT * FROM pg_extension WHERE extname = 'vector';`, inspect `alembic current`, check `/health/ready`.
- **Alternatives**: Dedicated vector DB (Qdrant/Milvus) — rejected to avoid dual-store transactional drift between vectors and pinned protocol versions.

#### 3. MedCPT Asymmetric Biomedical Encoders
- **Definition**: Contrastive PubMed-trained dual encoders (`ncbi/MedCPT-Query-Encoder` and `ncbi/MedCPT-Article-Encoder`, 768-dim) optimized for clinical query-to-document asymmetry.
- **Purpose**: Bridges medical terminology gaps (`"A1c"` vs `"glycated hemoglobin"`, `"heart attack"` vs `"myocardial infarction"`).
- **Internal Workings**: Encodes patient clinical summaries via Query Encoder CLS pooling + L2 norm, and protocol passages via Article Encoder CLS pooling + L2 norm.
- **Implementation**: `backend/app/services/embeddings.py`.
- **Failure Modes**: PyTorch `< 2.6` blocked by `transformers` v5; inadvertent mean pooling instead of CLS pooling; model load timeout.
- **Troubleshooting**: Verify `torch >= 2.6.0`, inspect `/api/v1/metrics/summary` `embedding_provider`, verify `HF_HOME` cache volume permissions.
- **Alternatives**: `BAAI/bge-small-en-v1.5` (smaller, less biomedical domain alignment), `pritamdeka/S-PubMedBert-MS-MARCO` (symmetric encoder).

#### 4. BM25 Lexical Retrieval (`rank-bm25`)
- **Definition**: Probabilistic bag-of-words TF-IDF ranking with document length normalization (`BM25Okapi`).
- **Purpose**: Preserves exact lexical recall for NCT IDs, drug names (`semaglutide`, `docetaxel`, `abatacept`), and exact biomarkers.
- **Internal Workings**: Scores query terms inversely by corpus document frequency and saturates term frequency (`k1=1.5, b=0.75`).
- **Implementation**: `backend/app/services/retrieval.py` (`_bm25_search`).
- **Failure Modes**: Stale in-memory index after protocol ingestion or version rollback; vocabulary mismatch on synonyms.
- **Troubleshooting**: Ensure `trial_retriever.invalidate_cache()` fires after ingestion/activation; expand candidate pool (`BM25_CANDIDATE_K=30`).
- **Alternatives**: PostgreSQL `tsvector` GIN full-text search.

#### 5. Reciprocal Rank Fusion (RRF)
- **Definition**: Rank-aggregation formula `RRF(d) = sum_i 1 / (k + rank_i(d))` with `k=60`.
- **Purpose**: Combines uncalibrated BM25 scores and cosine similarities cleanly without score-scale normalization drift.
- **Internal Workings**: Rewards trials appearing consistently near the top of both lexical and MedCPT rankings while suppressing single-rank outliers.
- **Implementation**: `backend/app/services/retrieval.py` (`search`).
- **Failure Modes**: Narrow candidate cutoffs (`K=5`) dropping relevant trials before fusion.
- **Troubleshooting**: Increase `BM25_CANDIDATE_K` and `DENSE_CANDIDATE_K` (`>= 30`).
- **Alternatives**: Linear weighted score fusion (sensitive to uncalibrated BM25 variance).

#### 6. Transformer Cross-Encoder Reranking
- **Definition**: Joint sequence-pair classifier (`ncbi/MedCPT-Cross-Encoder`) computing full self-attention across `(patient_query, protocol_passage)`.
- **Purpose**: Refines top-15 RRF candidates where interaction between diagnosis, medications, and age/lab context determines relevance.
- **Internal Workings**: Concatenates `[CLS] query [SEP] passage [SEP]` and emits a scalar relevance logit.
- **Implementation**: `backend/app/services/embeddings.py` (`rerank`), `backend/app/services/retrieval.py`.
- **Failure Modes**: CPU latency explosion if applied to all 139+ protocols instead of top-K RRF pool (`RERANK_TOP_K=15`).
- **Troubleshooting**: Monitor `rerank_cross_encoder` P95 latency in `/api/v1/metrics/summary`.
- **Alternatives**: Bi-encoder cosine alone (faster, lower Precision@5) or LLM reranking (higher latency/cost).

#### 7. Deterministic Kleene Tri-State Eligibility Engine
- **Definition**: Typed Abstract Syntax Tree (`NUMERIC`, `CONDITION`, `MEDICATION`, `SEX`, `AND`, `OR`, `NOT`, `UNSUPPORTED`, `PROCEDURAL_CONSENT`) evaluated over normalized patient data using Kleene 3-valued truth (`TRUE`, `FALSE`, `UNKNOWN`).
- **Purpose**: Eliminates stochastic LLM arithmetic, unit conversion, negation, and missing-data errors.
- **Internal Workings**: Parses ClinicalTrials.gov markdown-escaped text (`\>`, `\<`, `≥`, `≤`), normalizes imperial/SI units (`lb->kg`, `in->cm`, `mmol/L->mg/dL`, `/uL->x10^9/L`), evaluates negation scope, and refuses to collapse `UNKNOWN` to `FALSE`.
- **Implementation**: `backend/app/services/criterion_parser.py`, `backend/app/services/patient_normalizer.py`, `backend/app/services/eligibility_engine.py`.
- **Failure Modes**: Escaped CT.gov markdown (`\>`); BMI `kg/m2` confused with weight `kg`; string ordering `"9.5" > "10.0"`; dropping unparsed clauses.
- **Troubleshooting**: Run `pytest -m incident`; inspect `rule_ast` in `GET /api/v1/protocols/{nct_id}`.
- **Alternatives**: Pure LLM prompting (non-deterministic, fails numeric/abstention gates).

#### 8. Grounded Explanation & Strict Evidence Verification
- **Definition**: Citation-bound rationale generation (Azure OpenAI via LangChain when configured, deterministic grounded template otherwise) gated by verbatim chunk/NCT verification.
- **Purpose**: Provides readable clinician summaries without permitting fabricated NCT IDs or unsupported clinical claims.
- **Internal Workings**: Checks every cited `nct_id`, `protocol_version_id`, `chunk_id`, and `quoted_text` against immutable DB rows (`verify_citation_against_source` and `verify_explanation_grounding`).
- **Implementation**: `backend/app/services/explainer.py`, `backend/app/services/eligibility_engine.py`.
- **Failure Modes**: Hallucinated NCT references or stale protocol version quotes.
- **Troubleshooting**: Inspect `citation_verified` flag and `explanation_provider` fallback marker.
- **Alternatives**: Unguarded RAG synthesis (unsafe for clinical workflows).

#### 9. Entra ID OIDC / JWT RBAC & Hash-Chained Fail-Closed Audit
- **Definition**: Role-based bearer authorization (`coordinator`, `clinician_reviewer`, `auditor`, `admin`) combined with SHA-256 hash-chained `audit_events` committed inside business transactions.
- **Purpose**: Enforces least privilege, prevents un-audited screening outputs, and enables tamper detection (`GET /api/v1/audit/verify`).
- **Internal Workings**: Uses PostgreSQL advisory transaction lock `pg_advisory_xact_lock(998877)` to serialize `previous_hash -> event_hash` deterministically under concurrency.
- **Implementation**: `backend/app/core/security.py`, `backend/app/services/audit.py`.
- **Failure Modes**: Concurrent race causing duplicate `event_hash`; audit DB outage leaving un-audited clinical rows if not rolled back.
- **Troubleshooting**: Call `/api/v1/audit/verify`; inspect `UNAUTHORIZED_ACCESS_ATTEMPT` audit logs.
- **Alternatives**: Async fire-and-forget log queues (violates fail-closed audit invariant).

#### 10. OpenTelemetry Instrumentation
- **Definition**: Vendor-neutral distributed tracing and stage-latency telemetry (`opentelemetry-api`, `opentelemetry-sdk`, `FastAPIInstrumentor`).
- **Purpose**: Tracks P50/P95 latency across BM25, MedCPT dense, RRF, Cross-Encoder, and Deterministic Eligibility stages plus live RPS.
- **Internal Workings**: Middleware and stage timers record spans and populate thread-safe rolling percentiles in `MetricsRegistry`.
- **Implementation**: `backend/app/core/telemetry.py`, `backend/app/main.py`.
- **Failure Modes**: Missing OTLP collector endpoint crashing startup if not optional.
- **Troubleshooting**: Verify `OTEL_EXPORTER_OTLP_ENDPOINT` optionality and inspect `/api/v1/metrics/summary`.
- **Alternatives**: Prometheus client exposition only.

---

## Stage 4: API & Implementation Reference

| Method | Endpoint | Roles Allowed | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live`, `/health/ready` | Public | Liveness and DB + MedCPT readiness probes |
| `POST` | `/api/v1/auth/token` | Public (local_jwt only) | Issue signed RBAC demo JWT |
| `POST` | `/api/v1/protocols/ingest` | `coordinator`, `admin` | Fetch/ingest ClinicalTrials.gov v2 study & embed |
| `GET` | `/api/v1/protocols/{nct_id}/versions` | Authenticated | List immutable protocol versions |
| `POST` | `/api/v1/protocols/{nct_id}/versions/{vid}/activate` | `coordinator`, `admin` | Rollback/switch active protocol version |
| `POST` | `/api/v1/patients` | `coordinator`, `admin` | Create & normalize synthetic patient profile |
| `POST` | `/api/v1/trials/search` | Authenticated | Retrieval across `bm25`, `dense`, `hybrid_rrf`, `hybrid_rerank` |
| `POST` | `/api/v1/screening/screen` | `coordinator`, `clinician_reviewer`, `admin` | Run Pipeline B + deterministic validation + audit |
| `POST` | `/api/v1/screening/runs/{id}/explain` | Authenticated | Grounded explanation + citation verification |
| `POST` | `/api/v1/reviews/{id}/decision` | `clinician_reviewer`, `admin` | Clinician approval/decline/request-labs decision |
| `GET` | `/api/v1/audit`, `/api/v1/audit/verify` | Authenticated (`verify`: `auditor`, `clinician_reviewer`, `admin`) | Explore audit logs & verify SHA-256 hash chain |
| `GET` | `/api/v1/metrics/summary`, `/api/v1/evaluations` | Authenticated | Live OpenTelemetry stats & benchmark artifacts |

---

## Stage 5–7: Evaluation, Deployment & Operations Summary
See `results/benchmark_report.md`, `docs/incidents/INCIDENT_REPORTS.md`, `infra/azure/rollback.md`, and `docs/PROJECT_INTAKE_AND_INTERVIEW_PREP.md` for verified metrics, all 10 incident reproductions, deployment status, and interview/operations documentation.
