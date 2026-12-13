# Clinical Trial Intelligence

**A full stack AI engineering prototype for clinical trial search, eligibility screening and human review.**

[![CI](https://github.com/Bala-vikram8/clinical-trial-intelligence/actions/workflows/ci.yml/badge.svg?branch=engineering_remediation)](https://github.com/Bala-vikram8/clinical-trial-intelligence/actions/workflows/ci.yml)

[Demo](#demo) · [Architecture](#architecture) · [Benchmarks](#benchmarks) · [Reliability](#reliability) · [Quick start](#quick-start) · [Engineering evidence](#engineering-evidence)

## Why this project exists

Clinical trial protocols contain complex inclusion and exclusion criteria. A search engine can retrieve a relevant trial, but relevance alone does not establish eligibility. Missing patient information, ambiguous criteria and incorrect citations can make automated screening unreliable.

Clinical Trial Intelligence separates biomedical retrieval, deterministic eligibility reasoning, source verification and human decision authority. It surfaces the evidence behind each screening result instead of asking an LLM to make a clinical decision.

**Scope:** Independent research and portfolio implementation using public ClinicalTrials.gov records and synthetic patients. Not a Walgreens internal system, a clinically validated screening service or an autonomous enrollment tool.

| Public trial protocols | Synthetic profiles | Labeled evaluation pairs |
| :---: | :---: | :---: |
| **139** across 8 therapeutic domains | **1,200** generated | **369** across 90 vignettes |

## Demo

![Clinical screening workbench](docs/screenshots/01_screening_workbench.png)

**Screen a synthetic patient:** retrieve ranked trials, inspect criterion level findings, identify missing information and verify original protocol passages.

![Criterion evaluation and citations](docs/screenshots/02_criteria_and_citations.png)

Additional views: [Human review queue](docs/screenshots/03_human_review_workflow.png) · [Audit history](docs/screenshots/04_tamper_evident_audit.png) · [Evaluation dashboard](docs/screenshots/05_performance_and_benchmark_a_g.png).

Screenshots come from the documented local Docker demonstration. There is no public hosted application.

## Architecture

```mermaid
flowchart TD
    A["ClinicalTrials.gov API v2"] --> B["Sanitize, version and chunk"]
    B --> C["BM25 and MedCPT embeddings"]
    B --> D["Typed eligibility criteria"]
    C --> DB[("PostgreSQL + pgvector")]
    D --> DB
    UI["Next.js operations console"] --> API["FastAPI + RBAC"]
    API --> N["Normalize synthetic patient profile"]
    N --> R["Hybrid retrieval + RRF"]
    DB --> R
    R --> X["Optional cross encoder reranking"]
    X --> E["Three valued eligibility engine"]
    DB --> E
    E --> V["Verify exact source spans"]
    V --> H["Human review queue"]
    H --> AUD["Tamper evident audit history"]
    V --> API
```

| Layer | Implementation |
| --- | --- |
| Data ingestion | Public API v2, checksums, protocol versioning and structure aware chunking |
| AI retrieval | BM25, MedCPT, 768 dimensional embeddings, pgvector HNSW, reciprocal rank fusion and optional MiniLM reranking |
| Eligibility reasoning | Typed criteria, Kleene three valued logic, numerical and temporal rules, explicit missing and unsupported evidence |
| Application | FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL 16, Next.js 15 and TypeScript |
| Security and reliability | Role based authorization, review state transitions, optimistic concurrency, audit hash chaining and dependency failure handling |
| Engineering operations | Docker Compose, GitHub Actions, locked dependencies, OpenTelemetry and Pytest |

Screening returns `POTENTIALLY_ELIGIBLE`, `INELIGIBLE` or `INSUFFICIENT_EVIDENCE`. Human review remains mandatory for clinical decisions. Optional Azure OpenAI explanations and Entra ID configuration are present; live cloud integrations are not verified.

## Benchmarks

The expanded experiment contains 90 synthetic clinical vignettes and 369 labeled patient and trial pairs across 47 public protocols. The 1,200 generated profiles are a separate data volume, not the evaluation sample. Labels were AI assisted and authored from public criteria without running the evaluated rule engine; no licensed clinician reviewed them.

### Retrieval quality and performance

Reported CPU results from the same expanded benchmark:

| Configuration | Recall@5 | Recall@10 | MRR | P50 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 59.63% | 75.19% | 0.639 | 12.3 ms |
| MedCPT dense | 53.33% | 74.81% | 0.564 | 76.8 ms |
| Hybrid RRF | 55.37% | 79.07% | 0.651 | 91.1 ms |
| Hybrid + cross encoder | 54.81% | 79.07% | 0.699 | 601.1 ms |
| Hybrid + adaptive reranking | 55.74% | 79.07% | 0.649 | 551.1 ms |

**Decision:** Hybrid RRF increased Recall@10 by 3.88 percentage points over BM25, while BM25 was stronger at Recall@5. Full reranking improved MRR but did not improve Recall@10 and cost additional CPU latency. The committed default is adaptive reranking; plain RRF is a lower latency alternative worth evaluating for screening.

### Eligibility evaluation

| Scope | Reported macro F1 |
| --- | ---: |
| Isolated deterministic eligibility | 0.889 |
| Retrieval conditioned eligibility, top 10 | 0.821 |

These are preliminary experimental scores, not clinical accuracy claims. Known evaluator limitations include skipped missing protocol versions, reference label assisted scoring of some unretrieved distractors, and evaluation of labeled pairs rather than every returned candidate. Combined throughput measures retrieval only; neither throughput nor benchmark latency is an API service level objective. Zero observed errors in a finite synthetic sample does not establish zero clinical risk.

[Raw metrics](results/benchmark_corrected.json) · [Pair level predictions](results/evaluation_predictions.jsonl) · [Evaluator source](evaluation/benchmark.py) · [Label provenance](docs/ENGINEERING_EVIDENCE.md)

Earlier benchmarks and unsuccessful experiments are preserved for transparency; they are not directly comparable to the expanded dataset.

## Reliability

| Engineering evidence | Status |
| --- | --- |
| Remote CI | [Successful run at commit 205d4b7](https://github.com/Bala-vikram8/clinical-trial-intelligence/actions/runs/49109660282) |
| Automated tests | [25 reported passing locally](results/remediation_test_report.txt), including real model integration |
| Security verification | [13 reported passing checks](results/security_verification.json) |
| Regression coverage | [Remediation ledger](docs/INDEPENDENT_REVIEW_REMEDIATION.md) covers empty criteria, incorrect citations, authorization, review concurrency and other failures |
| Reproducibility | [Python dependency lock](requirements.lock) and [frontend dependency lock](frontend/package-lock.json) |

The documented database snapshot contains 2,875 chunks including fixtures. Audit records are tamper evident under tested conditions, not immutable against privileged infrastructure administrators. Remote CI evidence is distinct from committed local execution reports.

## Quick start

Requires Git, Docker Desktop or Docker Engine with Compose v2, internet access for dependencies and model downloads, and sufficient memory and disk space for CPU inference. No paid LLM API key is required for deterministic screening.

```bash
git clone https://github.com/Bala-vikram8/clinical-trial-intelligence.git
cd clinical-trial-intelligence
git switch engineering_remediation
cp .env.example .env
```

On Windows PowerShell, use `Copy-Item .env.example .env`. Set `ENABLE_DEV_AUTH=true` in the local environment file only for demonstration persona testing. The Compose stack publishes ports; run it only on a trusted development machine and never expose demo authentication publicly. Do not commit secrets.

```bash
docker compose build backend frontend
docker compose up -d postgres backend frontend
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready
```

After readiness and model initialization:

```bash
docker compose run --rm backend python -u scripts/bootstrap_corpus.py
```

Open [Operations console](http://localhost:3000) and [API documentation](http://localhost:8000/docs). Select a synthetic patient, screen candidates, inspect evidence, exercise an authorized review persona and verify the audit history.

### Reproduce verification

```bash
docker compose exec -T backend sh -c "ruff check backend tests scripts evaluation && mypy backend/app --ignore-missing-imports --follow-imports=silent && pytest -v"
docker compose exec -T backend python scripts/run_ci_gate.py
docker compose exec -T backend python scripts/run_security_verification.py
docker compose exec -T backend python -u scripts/run_benchmarks.py expanded_v2
```

Use a disposable development stack for tests and evaluation: commands can add fixtures or regenerate results. Preserve original benchmark artifacts.

```bash
cd frontend
npm ci
npm run typecheck
npm run build
cd ..
docker compose down
```

## Engineering evidence

| Resource | Purpose |
| --- | --- |
| [Backend](backend/) and [frontend](frontend/) | Application implementation |
| [Evaluation](evaluation/) and [results](results/) | Benchmark harness and raw evidence |
| [Tests](tests/) | Regression, integration and security verification |
| [Architecture guide](docs/ARCHITECTURE_AND_PIPELINE_GUIDE.md) | System and pipeline walkthrough |
| [Architecture decisions](docs/adr/) | Design decisions and tradeoffs |
| [Incident reports](docs/incidents/INCIDENT_REPORTS.md) | Failure reproduction and investigation |
| [Remediation ledger](docs/INDEPENDENT_REVIEW_REMEDIATION.md) | Corrections and verification |
| [Deployment readiness](docs/DEPLOYMENT_READINESS.md) and [Azure infrastructure](infra/azure/) | Infrastructure, secrets and rollback |
| [Project state](PROJECT_STATE.md) | Implementation and verification record |

## Deployment status and remaining work

Local Docker deployment is documented and remote CI has passed. Azure Container Apps infrastructure templates are prepared, but no public cloud deployment or live production identity integration has been verified.

Next steps: independent clinical label adjudication, exhaustive candidate evaluation, complete HTTP API load tests, improved conditional criterion parsing, production identity and least privilege database verification, distributed rate limiting and external immutable audit storage.

## Data and responsible use

Trial data comes from [ClinicalTrials.gov API v2](https://clinicaltrials.gov/data-api/api). Patient records are synthetic. Model weights are downloaded at runtime. Review upstream data and model usage terms before redistribution or commercial use.

This repository demonstrates engineering implementation and experimental evaluation. It does not provide medical advice, establish HIPAA compliance or regulatory clearance, or determine eligibility for real patients.
