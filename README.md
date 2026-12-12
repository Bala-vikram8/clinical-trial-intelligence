# Enterprise Clinical Trial Intelligence

> **Independent Decision Support Disclaimer**: This repository is an independent clinical decision support (CDS) engineering implementation built on public ClinicalTrials.gov API v2 studies and synthetic patient profiles. Publicly documented Walgreens clinical research initiatives are referenced strictly as industry/business context. This system is **not** a Walgreens internal system, **never** makes autonomous clinical eligibility or enrollment determinations, and makes **no** claim of HIPAA compliance or FDA regulatory certification.

---

## 1. Overview & Architecture

Enterprise Clinical Trial Intelligence implements two end-to-end pipelines for clinical trial candidate pre-screening:

1. **Pipeline A — Protocol Ingestion**:
   `ClinicalTrials.gov API v2 → Untrusted Input Sanitization → Raw JSON Snapshot & Checksum Versioning → Structure-Aware Chunking (SUMMARY, INCLUSION, EXCLUSION, CRITERION) → Deterministic Eligibility AST Parsing → MedCPT Article Encoding (768-d CLS) → PostgreSQL 16 + pgvector HNSW Index + BM25Okapi Index`
2. **Pipeline B — Candidate Screening**:
   `Synthetic Patient Submission → JWT / Entra ID OIDC RBAC → Unit & Temporal Normalization → MedCPT Query Encoding + Stopword-Filtered BM25 → Weighted Reciprocal Rank Fusion (k=60) → Cross-Encoder Reranking → Kleene Three-Valued Deterministic Eligibility Engine → Verbatim Citation Verification → Human Review Queue → SHA-256 Hash-Chained Audit Log (Fail-Closed)`

### Core Clinical Safety Invariants
- **Three Screening Outcomes**: `POTENTIALLY_ELIGIBLE`, `INELIGIBLE`, `INSUFFICIENT_EVIDENCE`.
- **Never Treat Undocumented History as Negative**: Missing labs (`eGFR`, `HbA1c`, `FEV1`, `LVEF`, `BMI`) or undocumented conditions evaluate to `UNKNOWN` and escalate to `INSUFFICIENT_EVIDENCE` with an actionable Missing Information Checklist.
- **No Silent Criterion Omission**: Unparsed clinical rules or subjective criteria (`"investigator judgment"`, specialized genomic markers) emit explicit `UNSUPPORTED` AST nodes and force human clinician review.
- **Fail-Closed Operations**: Missing/corrupted citations, embedding service outages, or audit database write failures roll back mutations and return HTTP `503`.

---

## 2. Repository Layout

```text
clinical_trial_intelligence/
├── AGENTS.md                       # Engineering & clinical safety invariants
├── PLANS.md                        # Phased implementation checklist
├── PROJECT_STATE.md                # Verified corpus, test, and benchmark state
├── README.md                       # Setup, reproduction, and verified results
├── Dockerfile                      # Python 3.12 + CPU PyTorch + FastAPI image
├── compose.yaml                    # Multi-container stack (postgres, backend, frontend)
├── pyproject.toml                  # Python dependencies, ruff, and pytest configuration
├── .env.example                    # Environment configuration template (no secrets)
├── .github/workflows/ci.yml        # GitHub Actions CI/CD pipeline
├── backend/
│   ├── alembic.ini                 # Alembic configuration
│   ├── alembic/versions/           # Schema migrations (0001 initial + 0002 status widen)
│   └── app/
│       ├── api/routes.py           # FastAPI v1 endpoints + health probes
│       ├── core/                   # Config, JWT/Entra RBAC, rate limiter, OpenTelemetry
│       ├── db/                     # SQLAlchemy 2.0 + pgvector models & session
│       ├── schemas/                # Typed Pydantic v2 contracts
│       └── services/               # Ingestion, MedCPT, BM25/RRF, AST parser, engine, audit, explainer
├── frontend/
│   ├── Dockerfile                  # Next.js 15 TypeScript production image
│   └── src/                        # 12-capability clinical operations console
├── data/
│   ├── raw/                        # Raw ClinicalTrials.gov v2 JSON snapshots
│   ├── processed/                  # Protocol corpus manifest
│   └── synthetic_patients/         # Seeded 700 dev + 500 untouched test profiles
├── evaluation/
│   ├── benchmark.py                # Systems A–E evaluation harness + bootstrap/Wilson CIs
│   └── ground_truth/               # Independently adjudicated dev & test JSONL sets
├── infra/azure/                    # Azure Container Apps Bicep IaC & rollback runbook
├── docs/
│   ├── ARCHITECTURE_AND_PIPELINE_GUIDE.md
│   ├── PROJECT_INTAKE_AND_INTERVIEW_PREP.md
│   ├── adr/                        # Architecture Decision Records (0001–0003)
│   └── incidents/INCIDENT_REPORTS.md
├── scripts/                        # Protocol fetch, patient gen, bootstrap, benchmarks, CI gate
├── results/                        # Raw benchmark JSON/Markdown & Pytest execution logs
└── tests/                          # Unit, integration, security, and 10 incident tests
```

---

## 3. Verified Reproducible Quick Start (Docker Compose)

### Prerequisites
- Docker Engine & Docker Compose v2 (`docker compose`)
- `.env` copied from `.env.example` (no external paid API keys required; optional `AZURE_OPENAI_*` and `ENTRA_*` variables default gracefully to grounded deterministic templates and local signed JWT RBAC).

### 1) Configure Environment & Start Containers
```bash
cp .env.example .env
docker compose build backend frontend
docker compose up -d postgres backend frontend
```

Verify health probes:
```bash
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready
```

### 2) Ingest Real Protocols & Load Synthetic Patients
```bash
# Optional: re-fetch fresh studies from ClinicalTrials.gov API v2
docker compose run --rm backend python scripts/fetch_protocols.py
docker compose run --rm backend python scripts/generate_synthetic_patients.py

# Ingest 139 protocols with MedCPT embeddings + load 1,200 synthetic patients
docker compose run --rm backend python -u scripts/bootstrap_corpus.py
```

### 3) Run Linting, Type Checks, Tests & Benchmarks
```bash
# Lint, static types, and full Pytest suite (unit, security, integration, 10 incidents)
docker compose run --rm -e EMBEDDING_PROVIDER=deterministic_test -e REQUIRE_EMBEDDING_SERVICE=false \
  backend sh -c "ruff check backend tests scripts evaluation && mypy backend/app --ignore-missing-imports --follow-imports=silent && pytest -v"

# Run full Systems A-E benchmark on untouched test split with live MedCPT & Cross-Encoder
docker compose run --rm -e EMBEDDING_PROVIDER=medcpt -e REQUIRE_EMBEDDING_SERVICE=true \
  backend python -u scripts/run_benchmarks.py test
```

### 4) Open the Operations Console
Navigate to `http://localhost:3000`:
1. Switch RBAC role in the top banner (`clinician_reviewer`, `coordinator`, `auditor`, `admin`).
2. Select a synthetic patient or click **New Patient** (as `coordinator`/`admin`) to test unit conversion (`lb`/`in` -> `kg/m²`) and missing-lab controls.
3. Click **Screen Patient** to execute Hybrid RRF + Cross-Encoder + Deterministic Validation, inspect Criterion-by-Criterion evidence, verified citations, and Missing Information Checklist.
4. Review and resolve flagged runs in **Human Review** (enforces `clinician_reviewer`/`admin` RBAC), inspect **Audit Trail** + **Verify Hash Chain**, and view **Performance & Evaluation** dashboards.

---

## 4. Verified Experimental Results (Untouched Test Split)

- **Corpus Acquired**: **139** real unique ClinicalTrials.gov API v2 protocols across 8 domains (Type 2 Diabetes, Heart Failure, NSCLC, Breast Cancer, COPD, Asthma, Rheumatoid Arthritis, CKD) + 3 test fixtures (`142` total in Postgres); **1,200** synthetic patient profiles (`700` dev / `500` untouched test) + 8 interactive/test records.
- **Evaluation Set**: **30** independently adjudicated clinical vignettes (**49** patient-trial pairs) across 20 real ClinicalTrials.gov NCT protocols (`evaluation/ground_truth/test_adjudication.jsonl`), authored directly from raw protocol criteria without invoking the rule engine.

| System | Recall@5 | Recall@10 | P@5 | MRR | Elig. F1 | False Elig. Rate | FNR | Abst. P / R | Cit. Valid | P50 / P95 (ms) | RPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A. BM25 (Lexical Baseline) | 0.750 | 0.900 | 0.213 | 0.596 | 0.365 | 0.528 (19/36) | 0.077 (1/13) | 0.000 / 0.000 | 1.000 | 12.8 / 39.5 | 77.1 |
| B. Dense Semantic (MedCPT) | 0.733 | 0.883 | 0.213 | 0.625 | 0.335 | 0.583 (21/36) | 0.231 (3/13) | 0.000 / 0.000 | 1.000 | 158.5 / 371.0 | 9.5 |
| C. Hybrid RRF (BM25 + MedCPT) | 0.767 | 0.933 | 0.220 | 0.710 | 0.350 | 0.556 (20/36) | 0.154 (2/13) | 0.000 / 0.000 | 1.000 | 147.7 / 279.7 | 8.6 |
| D. Hybrid RRF + Cross-Encoder | 0.767 | 0.900 | 0.220 | 0.728 | 0.350 | 0.556 (20/36) | 0.154 (2/13) | 0.000 / 0.000 | 1.000 | 1503.7 / 2236.6 | 0.9 |
| **E. Hybrid + Rerank + Deterministic** | **0.767** | **0.900** | **0.220** | **0.728** | **0.981** | **0.000 (0/36)** | **0.000 (0/13)** | **0.933 / 1.000** | **1.000** | 1487.8 / 1950.5 | 0.9 |

---

## 5. Deployment Status & Remaining Limitations

- **Local Docker Compose**: Built, migrated, and verified end-to-end (`postgres` + `backend` + `frontend`) including live browser interaction at `http://localhost:3000`.
- **CI/CD**: Configured in `.github/workflows/ci.yml`; local gates (`ruff`, `mypy`, `pytest`, `run_ci_gate.py`, container build/smoke) executed locally; remote GitHub Actions trigger awaits repository push.
- **Azure Container Apps**: Bicep template (`infra/azure/container-apps.bicep`) and rollback runbook (`infra/azure/rollback.md`) prepared; live Azure deployment was **not executed** because local Azure CLI (`az`) and cloud subscription credentials are absent.
- **Known Limitations**:
  1. **Cross-Encoder CPU Latency**: On CPU (`cross-encoder/ms-marco-MiniLM-L-6-v2`), reranking adds ~1.3s P50 latency compared to Hybrid RRF alone (~148ms P50); GPU inference or ONNX quantization is recommended for sub-300ms reranked SLAs.
  2. **Deterministic Parser Coverage**: Specialized clinical grading systems (e.g., NYHA class narrative details, DFU Wagner staging, genomic exon mutations, ASA scores) intentionally route to `UNSUPPORTED` -> Human Review rather than using risky heuristic guesses.
  3. **Synthea Alternative**: Synthetic patient cohorts use a documented deterministic generator aligned to FHIR clinical dimensions rather than executing a live Java Synthea runtime.
  4. **No Regulatory Certification**: Security controls do not establish HIPAA compliance or clinical device clearance.
