# Clinical Trial Intelligence

**Biomedical search, evidence verification and human review for clinical trial prescreening.**

An independent, full stack healthcare AI prototype that retrieves relevant clinical trials for synthetic patient profiles, evaluates documented eligibility criteria, and presents traceable evidence for human review. The system combines neural retrieval with deterministic decision logic rather than delegating eligibility decisions to a language model.

[![CI](https://github.com/Bala-vikram8/clinical-trial-intelligence/actions/workflows/ci.yml/badge.svg?branch=engineering_remediation)](https://github.com/Bala-vikram8/clinical-trial-intelligence/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688)
![Next.js](https://img.shields.io/badge/Next.js-15-111111)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED)

[Architecture](#architecture) · [Demo](#demo) · [Evaluation](#evaluation) · [Run locally](#run-locally) · [Engineering evidence](#engineering-evidence)

> **Scope:** Research and engineering demonstration only. Uses public ClinicalTrials.gov records and synthetic patients. This is not an internal Walgreens system, a clinically validated screening tool, or an autonomous enrollment system. No real patient data, HIPAA compliance claim, or regulatory clearance.

## The problem

Clinical trial protocols contain heterogeneous inclusion and exclusion criteria, numerical thresholds, temporal restrictions and clinical terminology. Search relevance is not the same as eligibility: a highly ranked trial may still be unsuitable, and missing clinical evidence cannot establish that a criterion is met.

This prototype separates candidate discovery, deterministic screening, evidence provenance and human decision authority.

| Capability | Implementation |
| --- | --- |
| Protocol ingestion | ClinicalTrials.gov API v2, sanitization, checksums, protocol versions and structure aware chunks |
| Candidate retrieval | BM25, 768 dimensional MedCPT embeddings, pgvector HNSW, reciprocal rank fusion and optional MiniLM cross encoder |
| Eligibility reasoning | Typed criterion trees and Kleene three valued logic, numerical and temporal checks, missing information handling |
| Evidence integrity | Exact protocol version, chunk and source character offsets for citations |
| Human review | Explicit review states, role based permissions, optimistic concurrency and decision history |
| Reliability | Fail closed dependency handling, database protected audit records, structured telemetry and regression tests |

## Demo

The following captures are from the documented local Docker deployment; they are not a hosted clinical service.

![Clinical Trial Intelligence screening workbench](docs/screenshots/01_screening_workbench.png)

**Review a candidate:** inspect the criterion level findings, verify the source text and identify information requiring follow up.

![Criterion evaluation and source citations](docs/screenshots/02_criteria_and_citations.png)

Additional screens: [Human review](docs/screenshots/03_human_review_workflow.png) · [Audit trail](docs/screenshots/04_tamper_evident_audit.png) · [Evaluation dashboard](docs/screenshots/05_performance_and_benchmark_a_g.png)

## Architecture

```mermaid
flowchart TD
    A["ClinicalTrials.gov API v2"] --> B["Sanitize, version and chunk protocols"]
    B --> C["BM25 index and MedCPT embeddings"]
    B --> D["Typed eligibility criteria"]
    C --> DB[("PostgreSQL + pgvector")]
    D --> DB
    U["Next.js operations console"] --> API["FastAPI + RBAC"]
    API --> N["Normalize synthetic patient profile"]
    N --> R["Hybrid retrieval + RRF"]
    DB --> R
    R --> X["Optional cross encoder reranking"]
    X --> E["Three valued eligibility engine"]
    DB --> E
    E --> V["Exact citation verification"]
    V --> H["Human review queue"]
    H --> AUD["Tamper evident audit history"]
    V --> API
```

The screening engine returns `POTENTIALLY_ELIGIBLE`, `INELIGIBLE` or `INSUFFICIENT_EVIDENCE`. Unsupported criteria and missing evidence are surfaced for review. Final clinical and enrollment decisions are outside the application's authority.

**Technology:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL 16, pgvector, Sentence Transformers, MedCPT, rank-bm25, Next.js 15, TypeScript, Docker Compose, GitHub Actions, OpenTelemetry and Pytest. Azure OpenAI explanations and Entra ID integration are configurable; live cloud identity and deployment have not been verified.

## Evaluation

### Experimental scale

| Evidence | Count |
| --- | ---: |
| Unique public trial protocols | 139 |
| Therapeutic domains | 8 |
| Indexed chunks in documented database snapshot (includes fixtures) | 2,875 |
| Generated synthetic patient profiles | 1,200 |
| Expanded evaluation vignettes | 90 |
| Labeled patient and trial pairs | 369 |
| Public protocols represented in expanded labels | 47 |

The generated patient population is not the evaluation population. The 369 pairs use AI assisted labels authored from public protocol criteria without running the rule engine under test; they have not been reviewed by licensed clinicians.

### Retrieval benchmark

Reported CPU results from the same expanded 90 query benchmark, rounded for readability:

| Retrieval configuration | Recall@5 | Recall@10 | MRR | Median latency |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 59.63% | 75.19% | 0.639 | 12.3 ms |
| MedCPT dense | 53.33% | 74.81% | 0.564 | 76.8 ms |
| Hybrid RRF | 55.37% | 79.07% | 0.651 | 91.1 ms |
| Hybrid + cross encoder | 54.81% | 79.07% | 0.699 | 601.1 ms |
| Hybrid + adaptive reranking | 55.74% | 79.07% | 0.649 | 551.1 ms |

**Engineering tradeoff:** Hybrid RRF improved Recall@10 by 3.88 percentage points over BM25, while BM25 remained stronger at Recall@5. Full cross encoder reranking improved MRR but added substantial CPU latency without improving Recall@10. RRF is a reasonable lower latency configuration to evaluate for candidate screening; the committed default is adaptive reranking.

### Eligibility benchmark

The benchmark reports isolated deterministic evaluation separately from retrieval conditioned screening.

| Scope | Reported macro F1 |
| --- | ---: |
| Isolated eligibility engine | 0.889 |
| Retrieval conditioned screening, top 10 | 0.821 |

These eligibility scores are **preliminary experimental results**, not clinical accuracy claims. The evaluator still skips missing protocol versions, uses reference relevance labels when scoring some unretrieved distractors, and screens labeled pairs rather than exhaustively scoring every returned candidate. The concurrent throughput routine for the combined configuration measures retrieval only, not complete API execution. Do not interpret its throughput or latency as a production service level objective. Zero observed false eligibility in a finite synthetic test does not establish zero clinical risk.

[Raw benchmark JSON](results/benchmark_corrected.json) · [Pair level predictions](results/evaluation_predictions.jsonl) · [Evaluation implementation](evaluation/benchmark.py) · [Label provenance and evidence](docs/ENGINEERING_EVIDENCE.md)

The original smaller benchmark and unsuccessful early experiments are retained for transparency; their scores are not directly comparable to this expanded evaluation.

## Reliability and verification

| Verification | Evidence |
| --- | --- |
| Remote GitHub Actions | All four jobs passed at commit [78e425f](https://github.com/Bala-vikram8/clinical-trial-intelligence/actions/runs/49042230602): lint and unit, frontend, integration/security/evaluation, container build and smoke |
| Local automated test report | [25 passing tests](results/remediation_test_report.txt), including a real MedCPT and cross encoder integration test |
| Local security verification | [13 passing checks](results/security_verification.json) |
| Incident and remediation records | [Engineering remediation ledger](docs/INDEPENDENT_REVIEW_REMEDIATION.md) |
| Reproducible dependencies | [Python lock](requirements.lock) and [frontend lock](frontend/package-lock.json) |

Local test results are committed execution reports; the linked GitHub run is separate remote CI evidence. The audit chain and database trigger make records tamper evident under the tested conditions, not immutable against privileged infrastructure administrators.

## Run locally

Prerequisites: Git, Docker Engine or Docker Desktop with Compose v2, internet access for dependency and model downloads, and sufficient disk space and memory for CPU model inference. No paid LLM API key is required for the deterministic demonstration.

```bash
git clone https://github.com/Bala-vikram8/clinical-trial-intelligence.git
cd clinical-trial-intelligence
git switch engineering_remediation
cp .env.example .env
```

On Windows PowerShell, use `Copy-Item .env.example .env` in place of `cp` if needed. In the copied environment file set `ENABLE_DEV_AUTH=true` for local persona testing only. Keep the stack on a trusted development machine: the current Compose configuration publishes ports, and development persona authentication must not be exposed publicly. Never commit the environment file.

```bash
docker compose build backend frontend
docker compose up -d postgres backend frontend
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready
```

Wait for readiness and model initialization, then load the corpus:

```bash
docker compose run --rm backend python -u scripts/bootstrap_corpus.py
```

Open **http://localhost:3000** for the operations console and **http://localhost:8000/docs** for the API documentation.

Select a synthetic patient, run screening, inspect criterion evidence, and use an authorized demonstration persona to exercise the review queue. Inspect the audit and evaluation tabs.

### Reproduce tests and benchmarks

```bash
docker compose exec -T backend sh -c "ruff check backend tests scripts evaluation && mypy backend/app --ignore-missing-imports --follow-imports=silent && pytest -v"
docker compose exec -T backend python scripts/run_ci_gate.py
docker compose exec -T backend python scripts/run_security_verification.py
docker compose exec -T backend python -u scripts/run_benchmarks.py expanded_v2
```

Run the test and evaluation commands on a disposable local development stack; they may add fixture data and regenerate results. Preserve original benchmark artifacts when comparing new experiments.

For frontend checks:

```bash
cd frontend
npm ci
npm run typecheck
npm run build
```

Stop the local services with `docker compose down`.

## Engineering evidence

| Location | Purpose |
| --- | --- |
| [backend/](backend/) | API, data models, retrieval, eligibility engine, review and audit |
| [frontend/](frontend/) | Interactive operations console |
| [evaluation/](evaluation/) | Ranking and eligibility evaluation |
| [tests/](tests/) | Unit, integration, security and regression tests |
| [results/](results/) | Raw measurements and execution reports |
| [Architecture guide](docs/ARCHITECTURE_AND_PIPELINE_GUIDE.md) | Design and implementation walkthrough |
| [Architecture decisions](docs/adr/) | Technical tradeoffs and decisions |
| [Incident reports](docs/incidents/INCIDENT_REPORTS.md) | Failure reproduction and remediation |
| [Deployment readiness](docs/DEPLOYMENT_READINESS.md) | Infrastructure requirements and rollback |
| [Azure infrastructure](infra/azure/) | Bicep configuration and deployment runbook |
| [Project state](PROJECT_STATE.md) | Implementation and verification ledger |

## Deployment and next steps

**Available:** source code, documented local Docker deployment, remote CI evidence, demo screenshots and Azure infrastructure templates.

**Not deployed:** public cloud application, live production identity integration and real clinical workflows.

Remaining work: independently adjudicated clinical labels; strict accounting for all missing and unreturned evaluation cases; a complete API load test; improved conditional criterion parsing; and production identity, database privilege, distributed rate limiting and external immutable audit storage verification.

## Data and responsible use

Trial data originates from [ClinicalTrials.gov API v2](https://clinicaltrials.gov/data-api/api). Patient profiles are synthetic. Model weights are downloaded at runtime and are not committed. Review upstream data and model usage terms before redistribution or commercial use. This portfolio implementation demonstrates engineering design and evaluation, not medical advice or eligibility determination for actual patients.
