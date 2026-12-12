# Enterprise Clinical Trial Intelligence

> **Independent Clinical Decision Support Disclaimer**: This repository is an independent clinical decision support (CDS) engineering implementation built on public ClinicalTrials.gov API v2 studies and synthetic patient profiles. Publicly documented Walgreens clinical research initiatives are referenced strictly as industry/business context. This system is **not** a Walgreens internal system, **never** makes autonomous clinical eligibility or enrollment determinations, and makes **no** claim of HIPAA compliance or FDA regulatory certification.

---

## 1. Overview & System Architecture

**Enterprise Clinical Trial Intelligence** is a full-stack healthcare AI screening platform that pairs hybrid biomedical retrieval (**BM25 + MedCPT + RRF + optional Cross-Encoder / Adaptive Reranking**) with a **Kleene three-valued deterministic clinical eligibility engine**, **exact character-offset citation verification**, **optimistic-concurrency human clinician review**, and **PostgreSQL trigger-backed tamper-evident audit logging**.

```mermaid
flowchart LR
    subgraph PA["Pipeline A: Protocol Ingestion"]
        CT["ClinicalTrials.gov API v2"] --> SAN["Untrusted Text Sanitizer"]
        SAN --> VER["Checksum Versioning & Exact Chunk Slicing"]
        VER --> AST["Deterministic Eligibility AST Parser"]
        VER --> MEDA["MedCPT Article Encoder (768-d)"]
        AST --> PG["PostgreSQL 16 + pgvector HNSW & BM25"]
        MEDA --> PG
    end

    subgraph PB["Pipeline B: Candidate Screening"]
        PAT["Synthetic Patient Profile"] --> AUTH["Entra ID OIDC / Dev Persona RBAC"]
        AUTH --> NORM["Unit & Temporal Normalization"]
        NORM --> RET["BM25 + MedCPT Query + Weighted RRF"]
        RET --> RER["Optional Cross-Encoder / Adaptive Rerank"]
        RER --> ENG["Kleene 3-Valued Eligibility Engine"]
        ENG --> CIT["Exact Chunk/Version/Offset Citation Verifier"]
        CIT --> EXP["Multi-Layer Groundedness & Deterministic Fallback"]
        EXP --> REV["Human Review Queue (State Machine + Concurrency Lock)"]
        REV --> AUD["Tamper-Evident SHA-256 Audit Log (DB Trigger + Fail-Closed)"]
    end
```

### Core Clinical Safety & Security Guarantees
- **Three Screening Outcomes**: `POTENTIALLY_ELIGIBLE`, `INELIGIBLE`, `INSUFFICIENT_EVIDENCE`.
- **No False Eligibility from Empty/Incomplete Parsing**: Protocols with empty criteria, missing supporting chunks, exclusion-only matches, or unparsed clinical lines can never return `POTENTIALLY_ELIGIBLE` (always route to `INSUFFICIENT_EVIDENCE` + Human Review).
- **Never Treat Undocumented History as Negative**: Missing labs (`eGFR`, `HbA1c`, `FEV1`, `LVEF`, `BMI`) or undocumented conditions evaluate to `UNKNOWN`, generating an actionable Missing Information Checklist.
- **Exact Verbatim Citation Provenance**: Every citation verifies exact `nct_id`, `protocol_version_id`, `chunk_id`, `chunk.text[c_start:c_end]`, and `raw_eligibility_text[s_start:s_end]`.
- **Fail-Closed Operations**: Production startup fails fast if `AUTH_MODE != "entra_id"` or `ENABLE_DEV_AUTH=true`; embedding outages or audit persistence failures roll back mutations and return HTTP `503`.
- **Tamper-Evident Audit Storage**: Monotonic `sequence_number`, SHA-256/HMAC-SHA256 hash chaining, and PostgreSQL trigger `trg_audit_events_append_only` blocking `UPDATE`/`DELETE`. *(Documented accurately as tamper-evident append-only, not WORM-immutable until replicated to external WORM storage.)*

---

## 2. Live Operations Console Walkthrough (Screenshots)

Captured directly from a clean Docker Compose deployment (`http://localhost:3000`, `146` protocols, `1,205` synthetic patients, live `ncbi/MedCPT-*`):

### 1) Screening Workbench & Hybrid Retrieval Mode Selection
![Screening Workbench](docs/screenshots/01_screening_workbench.png)

### 2) Criterion-by-Criterion Evaluation, Missing Info Checklist & Exact `[start:end]` Citations
![Criterion Evaluation and Citations](docs/screenshots/02_criteria_and_citations.png)

### 3) Human Review Queue (Explicit State Machine, `Claim`, Optimistic Concurrency `v{n}`, Admin Reopen)
![Human Review Workflow](docs/screenshots/03_human_review_workflow.png)

### 4) Tamper-Evident Audit Trail (`DB Trigger: ACTIVE` & WORM Immutability Disclosure)
![Tamper-Evident Audit Trail](docs/screenshots/04_tamper_evident_audit.png)

### 5) Performance & Separated Evaluation Dashboard (Configs A–G, 369 Independent Pairs)
![Performance and Evaluation Dashboard](docs/screenshots/05_performance_and_benchmark_a_g.png)

---

## 3. Verified Reproducible Quick Start (Clean Environment)

### Prerequisites
- Docker Engine & Docker Compose v2 (`docker compose`)
- No paid external API keys are required for local verification (optional `AZURE_OPENAI_*` and `ENTRA_*` variables default gracefully to grounded deterministic evidence summaries and local dev persona auth when `ENABLE_DEV_AUTH=true`).

### 1) Configure Local Environment & Build Locked Containers
```bash
cp .env.example .env
# For local development only (production startup guard rejects local_jwt & ENABLE_DEV_AUTH=true):
# Set ENABLE_DEV_AUTH=true in .env

docker compose build backend frontend
docker compose up -d postgres backend frontend
```

Verify liveness and readiness (waits until `ncbi/MedCPT-Query-Encoder` is warm):
```bash
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready
```

### 2) Load Real Protocols (MedCPT Embeddings) & Synthetic Patients
```bash
# Ingest 139 real ClinicalTrials.gov v2 studies with MedCPT embeddings + 1,200 synthetic patients
docker compose run --rm backend python -u scripts/bootstrap_corpus.py
```

### 3) Run Linting, Type Checking, Automated Tests (incl. Real MedCPT) & Security Verification
```bash
# Python lint, mypy, and full 25-test suite (including live MedCPT + Cross-Encoder integration)
docker compose exec -T backend sh -c \
  "ruff check backend tests scripts evaluation && mypy backend/app --ignore-missing-imports --follow-imports=silent && pytest -v"

# Dual-scope CI quality gate (Isolated Eligibility + Complete Pipeline)
docker compose exec -T backend python scripts/run_ci_gate.py

# 13-control live security, RBAC, concurrency, fail-closed, & DB trigger verification
docker compose exec -T backend python scripts/run_security_verification.py

# Frontend locked install, production build, and strict TypeScript check
cd frontend && npm ci && npm run build && npm run typecheck
```

### 4) Reproduce the Separated 7-Configuration Benchmark (Configs A–G)
```bash
# Run on expanded 90-vignette / 369-pair independent dataset with live MedCPT & MiniLM
docker compose exec -T backend python -u scripts/run_benchmarks.py expanded_v2
```

### 5) Open the Clinical Operations Console
Open `http://localhost:3000`, switch between server-validated development personas (`clinician_reviewer`, `coordinator`, `auditor`, `admin`), screen synthetic patients using `hybrid_rrf`, `hybrid_adaptive`, or `hybrid_rerank`, verify `[start:end]` citations, exercise the `Claim -> Approve/Decline` review workflow, verify the tamper-evident audit chain, and inspect Configs A–G metrics.

---

## 4. Verified Experimental Results (`results/benchmark_corrected.json`)

- **Expanded Independent Evaluation Set**: `90` clinical vignettes, **`369` patient–trial pairs** across **`47` real ClinicalTrials.gov NCT protocols** and all **8 therapeutic domains** (`evaluation/ground_truth/expanded_adjudication_v2.jsonl`).
- **Provenance Disclosure**: Independently authored directly from raw ClinicalTrials.gov protocol text without importing or executing the eligibility engine (`AI-assisted engineering verification; NOT reviewed by a licensed clinician`). Original 49-pair test results remain preserved in `results/benchmark_test.json`.

### Retrieval Evaluation Only (Configs A–E, `n = 90` queries, `146` protocols)

| Config | Mode | Recall@5 (95% CI) | Recall@10 (95% CI) | P@5 | MRR (95% CI) | Rerank Trigger | P50 / P95 (ms) | RPS |
| --- | --- | --- | --- | ---: | --- | ---: | ---: | ---: |
| **A** | BM25 | `0.596` `[0.517, 0.670]` | `0.752` `[0.672, 0.820]` | `0.249` | `0.638` `[0.550, 0.714]` | `0%` | `12.3 / 19.1` | `82.5` |
| **B** | MedCPT Dense | `0.533` `[0.465, 0.602]` | `0.748` `[0.674, 0.817]` | `0.224` | `0.564` `[0.482, 0.642]` | `0%` | `76.8 / 118.7` | `13.6` |
| **C** | **Hybrid RRF** *(CPU Default)* | `0.554` `[0.485, 0.620]` | **`0.791`** `[0.724, 0.854]` | `0.233` | `0.651` `[0.565, 0.730]` | `0%` | **`91.1 / 145.2`** | **`11.7`** |
| **D** | Hybrid + Cross-Encoder | `0.548` `[0.474, 0.617]` | **`0.791`** `[0.724, 0.854]` | `0.229` | **`0.699`** `[0.616, 0.775]` | `100%` | `601.1 / 840.6` | `2.0` |
| **E** | Hybrid + Adaptive Rerank | `0.557` `[0.485, 0.628]` | **`0.791`** `[0.724, 0.854]` | `0.233` | `0.649` `[0.565, 0.726]` | `64.4%` | `551.1 / 754.0` | `2.6` |

### Eligibility Validation & Complete Pipeline Evaluation (Configs F & G, `n = 369` pairs)

| Config | Scope | Macro F1 (95% CI) | Eligible F1 | False Elig. Rate (95% CI) | FNR on Eligible | Abst. Acc. | Strict Cit. Valid | Coverage | P50 (ms) | RPS |
| --- | --- | --- | ---: | --- | --- | ---: | --- | ---: | ---: | ---: |
| **F** | Isolated Deterministic | **`0.889`** `[0.858, 0.915]` | `1.000` (`39/39`) | **`0.000`** (`0/330`, `[0, 1.15%]`) | **`0.000`** (`0/39`) | `0.870` | **`1.000`** (`369/369`) | `1.000` | `2.0` | `229.7` |
| **G** | Complete Pipeline (Top-10) | **`0.821`** `[0.787, 0.851]` | `1.000` (`39/39`) | **`0.000`** (`0/330`, `[0, 1.15%]`) | **`0.000`** (`0/39`) | `0.856` | **`1.000`** (`209/209`) | `0.732` | `551.3` | `2.6` |
| *G (Top-5)* | *Cutoff Sensitivity Check* | *`0.669`* | *`0.800` (`26/39`)* | *`0.000` (`0/330`)* | *`0.333` (`13/39` missed)* | *—* | *—* | *`0.542`* | *—* | *—* |

---

## 5. Repository Organization & Key Documentation

| Path | Description |
| --- | --- |
| `backend/` | FastAPI + SQLAlchemy 2.0 + Alembic (`0001..0004`) + pgvector + MedCPT + deterministic AST engine |
| `frontend/` | Next.js 15 TypeScript clinical operations dashboard (`package-lock.json` locked) |
| `requirements.lock` | Locked Python runtime & ML dependencies (`117` exact pins) |
| `evaluation/` & `results/` | Separated A–G benchmark harness, independent ground truth, raw JSON/JSONL outputs, test & security logs |
| `infra/azure/` | Hardened Azure Container Apps Bicep IaC (Entra ID, Key Vault, Managed Identity, WORM URI) & rollback runbook |
| `docs/INDEPENDENT_REVIEW_REMEDIATION.md` | Full 10-part remediation ledger for all 12 independent review findings |
| `docs/ENGINEERING_EVIDENCE.md` | Evaluation methodology, error analysis, license audit, & honest engineering assessment |
| `docs/DEPLOYMENT_READINESS.md` | Clean Docker verification, persistence, failure recovery, & Azure deployment checklist |
| `docs/adr/0001..0004` | Architecture Decision Records (including ADR 0004 on Adaptive Reranking & Remediation) |
| `docs/incidents/INCIDENT_REPORTS.md` | 10 reproduced & fixed clinical/security/infrastructure engineering incidents |
| `docs/ARCHITECTURE_AND_PIPELINE_GUIDE.md` | 7-stage system architecture, database schema, & technical concept reference |
| `docs/PROJECT_INTAKE_AND_INTERVIEW_PREP.md` | Project intake, evidence-backed resume bullets, 40 technical questions, & troubleshooting scenarios |

---

## 6. Dataset & Model Redistribution Notice

- **ClinicalTrials.gov Protocols (`data/raw/protocols_raw.json`)**: Publicly available U.S. NLM ClinicalTrials.gov API v2 records; zero private records or patient identifiers.
- **Synthetic Patients (`data/synthetic_patients/`)**: 100% synthetic profiles generated deterministically (`scripts/generate_synthetic_patients.py`) with zero real PII/PHI.
- **ML Models (`ncbi/MedCPT-*`, `cross-encoder/ms-marco-MiniLM-L-6-v2`)**: Downloaded dynamically at runtime into an ignored Docker cache volume (`hf_cache`); **no model weights or caches are committed to Git**.

---

## 7. Deployment Status & Known Limitations

- **Local Docker Compose**: Verified end-to-end from a clean volume reset (`postgres` + `backend` + `frontend`), `25/25` pytest passing (including live MedCPT), `13/13` security controls passing, and persistence verified across container restarts.
- **Azure Container Apps**: Hardened Bicep template (`infra/azure/container-apps.bicep`) and production checklist (`docs/DEPLOYMENT_READINESS.md`) are ready; **paid cloud deployment has not been executed** pending user authorization and Azure credentials.
- **Remaining Limitations**:
  1. Expanded 369-pair evaluation labels are independently authored with AI-assisted verification and have not been signed off by a licensed clinician.
  2. `24/369` isolated pairs show conservative regex disqualifier firing on complex conditional free-text exclusions; context-aware conditional clause scoping is the top parser follow-up.
  3. PostgreSQL append-only triggers provide tamper-evident storage, not legal WORM immutability until external WORM replication (e.g., Azure Immutable Blob) is connected.
  4. On CPU, Cross-Encoder reranking adds `~510 ms` P50 over Hybrid RRF (`601 ms` vs `91 ms`), so Hybrid RRF is recommended for CPU Top-10 screening unless GPU/ONNX acceleration is enabled.
  5. Security engineering controls do not constitute HIPAA compliance or regulatory clearance.
