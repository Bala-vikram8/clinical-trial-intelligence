# PROJECT_STATE.md — Live Execution & Verification State

> Updated with verified counts, execution logs, hardened security controls, separated A–G benchmark outputs, live browser captures, and deployment blockers.

## Repository Status
- **Location**: `clinical_trial_intelligence/`
- **Active Branch**: `engineering_remediation` (base `main` preserved untouched at `4d5e3e3`)

## Verified Clean-Environment Corpus & Database Quantities
- **ClinicalTrials.gov API v2 Protocols Fetched**: `139` unique studies across 8 therapeutic domains (`data/raw/protocols_raw.json`, `data/processed/protocols_manifest.json`)
- **Total Protocols in PostgreSQL (`pgvector`, clean volume reset verified across restart)**: `146` (`139` live CT.gov + `7` pytest/real-model/security fixture protocols), `147` protocol versions, `2,875` stored verbatim-offset chunks
- **Synthetic Patients Generated**: `1,200` (`700` dev seed=`202601` + `500` untouched test seed=`202699` in `data/synthetic_patients/`)
- **Total Synthetic Patients in PostgreSQL**: `1,205` (`1,200` dev/test + `5` test/demo records)
- **Tamper-Evident Audit Chain**: `200` sequential SHA-256 hash-chained events (`sequence_number 1..200`), PostgreSQL append-only trigger `trg_audit_events_append_only` **ACTIVE** (`UPDATE` and `DELETE` blocked)
- **Independent Ground-Truth Evaluation Datasets**:
  - `dev_adjudication.jsonl` (preserved): `14` clinical vignettes, `26` patient–trial pairs
  - `test_adjudication.jsonl` (preserved): `30` clinical vignettes, `49` patient–trial pairs across `20` real CT.gov protocols
  - `expanded_adjudication_v2.jsonl` (new Phase 3): **`90` clinical vignettes, `369` patient–trial pairs** across **`47` real CT.gov protocols** and all **8 therapeutic domains** (`clinician_reviewed: false`, independently authored from raw CT.gov text without invoking the eligibility engine)

## Verification & Quality Gate Ledger
- **Locked Dependencies Verified**:
  - Python: `requirements.lock` (`117` exact pins) built cleanly inside Docker `backend` image
  - Node/Frontend: `frontend/package-lock.json` (`356` packages), `npm ci`, `npm run build` (`next build`, `0` errors), `npm run typecheck` (`tsc --noEmit`, `0` errors)
- **Lint & Type Check**:
  - `ruff check backend tests scripts evaluation`: `All checks passed!`
  - `mypy backend/app --ignore-missing-imports --follow-imports=silent`: `Success: no issues found in 24 source files`
- **Pytest Suite (`results/remediation_test_report.txt`)**: **`25 passed in 25.76s`** (`0` failures, `0` skips) — includes unit tests, all 10 incident tests, 6 independent-review remediation hardening tests, API/RBAC/audit/rate-limit tests, and live `ncbi/MedCPT-*` + `cross-encoder/ms-marco-MiniLM-L-6-v2` end-to-end integration test (`tests/test_real_models_integration.py`)
- **CI Quality Gate (`scripts/run_ci_gate.py`)**: **PASSED** (Isolated Eligibility `F1=1.0`, `FalseElig=0/4`, `CitValid=5/5`; Complete Pipeline `F1=1.0`, `FalseElig=0/4`, `FNR=0/1`, `CitValid=5/5`)
- **Security Verification (`results/security_verification.json`)**: **`13/13` checks PASSED** (`SEC-01`..`SEC-13`, including startup prod guard, disabled `/auth/token`, role self-escalation `403`, human-review concurrency `409` & hijack `403`, audit DB trigger enforcement, fail-closed `503` on embedding/audit failure, and `429` rate limit)

## Benchmark Ledger (Preserved Baseline + Expanded Separated A–G)
- **Expanded Corrected Evaluation (`results/benchmark_corrected.json`, `results/evaluation_predictions.jsonl`, `90` queries / `369` pairs, live MedCPT + MiniLM)**:
  - **A. BM25 (Retrieval Only)**: `R@5=0.596`, `R@10=0.752`, `P@5=0.249`, `MRR=0.638`, `P50=12.3 ms`, `RPS=82.5`
  - **B. MedCPT Dense (Retrieval Only)**: `R@5=0.533`, `R@10=0.748`, `P@5=0.224`, `MRR=0.564`, `P50=76.8 ms`, `RPS=13.6`
  - **C. Hybrid RRF (Retrieval Only)**: `R@5=0.554`, `R@10=0.791`, `P@5=0.233`, `MRR=0.651`, `P50=91.1 ms`, `RPS=11.7` *(recommended CPU Top-10 default)*
  - **D. Hybrid + Cross-Encoder (Retrieval Only)**: `R@5=0.548`, `R@10=0.791`, `P@5=0.229`, `MRR=0.699` (`+0.048` vs RRF), `Trigger=100%`, `P50=601.1 ms`, `RPS=2.0`
  - **E. Hybrid + Adaptive Reranking (Retrieval Only)**: `R@5=0.557`, `R@10=0.791`, `P@5=0.233`, `MRR=0.649`, `Trigger=64.4%`, `P50=551.1 ms`, `RPS=2.6`
  - **F. Deterministic Eligibility (Isolated)**: **`Macro F1=0.889`** `CI95[0.858, 0.915]`, `POTENTIALLY_ELIGIBLE F1=1.000 (39/39)`, **`FalseElig=0.000 (0/330)`**, **`FNR=0.000 (0/39)`**, `AbstAcc=0.870`, **`CitValid=1.000 (369/369)`**, `P50=2.0 ms`, `RPS=229.7`
  - **G. Complete Pipeline (`hybrid_adaptive` Top-10 + Deterministic)**: `R@10=0.791`, **`Macro F1=0.821`** `CI95[0.787, 0.851]`, **`FalseElig=0.000 (0/330)`**, **`FNR=0.000 (0/39)`**, `MissedRelevant=96`, **`CitValid=1.000 (209/209)`**, `Coverage=0.732`, `P50=551.3 ms`, `RPS=2.6` *(Top-5 sensitivity exposes `FNR=0.333 (13/39)` and `Macro F1=0.669`)*
- **Preserved Original Baseline (`results/benchmark_test.json`, `30` queries / `49` pairs)**: Preserved untouched for historical comparison (`Elig. F1=0.981`, `P50=1,487.8 ms`).
- **Preserved Unsuccessful Baseline (`results/archive_dev_baseline_v1_unsuccessful.json`)**: Preserved untouched (`MedCPT-Cross-Encoder` `11.7s` latency / `0.357` R@5).

## Deployment, Browser UI & Evidence Status
- **Clean Docker Compose Verification**: Fresh `pgdata` reset, migrations `0001 -> 0004`, live MedCPT loading (`/health/ready` = `medcpt_ready:ncbi/MedCPT-Query-Encoder`), database persistence verified across `docker compose restart postgres backend`.
- **Live Browser Verification & Screenshots**: All 5 application tabs verified end-to-end at `http://localhost:3000` (including interactive screening, verbatim `[start:end]` citations, Human Review `Claim -> Approve/Decline`, tamper-evident audit chain + `DB Trigger: ACTIVE`, and Configs A–G table); 5 screenshots saved in `docs/screenshots/01..05_*.png`.
- **Evidence Documentation**: `docs/INDEPENDENT_REVIEW_REMEDIATION.md`, `docs/DEPLOYMENT_READINESS.md`, `docs/ENGINEERING_EVIDENCE.md`, and `docs/adr/0004-adaptive-reranking-and-remediation-hardening.md` completed.
- **Azure Container Apps Deployment**: Hardened Bicep IaC (`infra/azure/container-apps.bicep`) and rollback runbook prepared; live cloud deployment **not executed** without user authorization and Azure credentials.
- **GitHub Actions CI**: Updated `.github/workflows/ci.yml` (`requirements.lock`, `npm ci`, `tsc --noEmit`, `next build`, `pytest`, dual-scope CI gate, Docker smoke); remote execution awaits push to GitHub.
