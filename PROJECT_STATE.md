# PROJECT_STATE.md — Live Execution & Verification State

> Updated with verified counts, execution logs, benchmark outputs, and deployment blockers.

## Repository Status
- **Location**: `clinical_trial_intelligence/`
- **Git Branch**: `main`

## Verified Corpus & Dataset Quantities
- **ClinicalTrials.gov API v2 Protocols Fetched**: `139` unique studies across 8 therapeutic domains (`data/raw/protocols_raw.json`, `data/processed/protocols_manifest.json`)
- **Total Protocols in PostgreSQL (`pgvector`)**: `142` (`139` live CT.gov + `3` pytest/CI fixture protocols), `143` protocol versions, `2,674` stored chunks
- **Synthetic Patients Generated**: `1,200` (`700` dev seed=`202601` + `500` untouched test seed=`202699` in `data/synthetic_patients/`)
- **Total Synthetic Patients in PostgreSQL**: `1,208` (`1,200` dev/test + `8` interactive/API test profiles)
- **Independent Ground-Truth Evaluation Cases**:
  - `dev_adjudication.jsonl`: `14` clinical vignettes, `26` patient-trial pairs
  - `test_adjudication.jsonl`: `30` clinical vignettes, `49` patient-trial pairs across 20 real CT.gov protocols

## Verification & Benchmark Ledger
- **Lint & Type Check**: `ruff check` (All checks passed), `mypy` (Success: no issues found in 24 source files)
- **Pytest Suite (`results/pytest_report.txt`)**: `18 passed in 5.74s` (8 unit, 10 incident reproductions, API versioning/RBAC/audit-chain/rate-limit tests)
- **CI Quality Gate (`scripts/run_ci_gate.py`)**: PASSED (`F1=1.0`, `FalseElig=0/2`, `CitationValidity=1.0`)
- **Untouched Test Benchmark (`results/benchmark_test.json`, `results/benchmark_report.md`)**:
  - System A (BM25): `R@5=0.750`, `MRR=0.596`, `Elig. F1=0.365`, `FalseElig=0.528 (19/36)`, `P50=12.8ms`, `RPS=77.1`
  - System B (Dense MedCPT): `R@5=0.733`, `MRR=0.625`, `Elig. F1=0.335`, `FalseElig=0.583 (21/36)`, `P50=158.5ms`, `RPS=9.5`
  - System C (Hybrid RRF): `R@5=0.767`, `R@10=0.933`, `MRR=0.710`, `Elig. F1=0.350`, `FalseElig=0.556 (20/36)`, `P50=147.7ms`, `RPS=8.6`
  - System D (Hybrid RRF + Cross-Encoder): `R@5=0.767`, `MRR=0.728`, `Elig. F1=0.350`, `FalseElig=0.556 (20/36)`, `P50=1503.7ms`, `RPS=0.9`
  - System E (Hybrid + Rerank + Deterministic Eligibility): `R@5=0.767`, `MRR=0.728`, **`Elig. F1=0.981`**, **`FalseElig=0.000 (0/36)`**, **`FNR=0.000 (0/13)`**, **`Abst. P/R=0.933/1.000`**, **`CitationValidity=1.000`**, `P50=1487.8ms`
- **Unsuccessful Baseline Preserved**: `results/archive_dev_baseline_v1_unsuccessful.json` (documented `ncbi/MedCPT-Cross-Encoder` 11.7s CPU latency and R@5 degradation to 0.357 prior to MiniLM + stopword-filtered BM25 + HTML regex `<18` fix)
- **Docker Compose Local Deployment**: Verified healthy (`cti-postgres`, `cti-backend` healthy on `:8000`, `cti-frontend` running on `:3000`)
- **Live Browser Verification**: Verified all 5 tabs (`Screening Workbench`, `Human Review`, `Protocols`, `Audit Trail`, `Performance & Evaluation`), interactive synthetic patient creation, direct batch MedCPT+CrossEncoder screening, RBAC 403 logging, and hash-chain verification (`VALID across 220 immutable events`).
- **Azure Container Apps Deployment**: Bicep IaC and rollback guide prepared in `infra/azure/`; **blocked locally** by absence of `az` CLI and authorized Azure subscription credentials.
- **GitHub Actions CI**: Workflow configured in `.github/workflows/ci.yml`; all underlying checks verified locally inside Docker; remote GitHub execution awaits remote repository push.
