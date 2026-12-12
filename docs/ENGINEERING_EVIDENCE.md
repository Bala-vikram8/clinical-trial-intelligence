# Independent Engineering Evidence & Evaluation Report

> **Evidence Integrity Statement**: Every metric, confidence interval, error count, test pass record, and security check in this document comes from actual code executed in this workspace against real ClinicalTrials.gov API v2 studies (`139` live ingested studies; `146` total protocols in PostgreSQL including test fixtures) and live `ncbi/MedCPT-*` / `cross-encoder/ms-marco-MiniLM-L-6-v2` models. No metrics, clinical validations, or cloud deployments have been fabricated.

---

## 1. Executive Summary of Evidence Artifacts

| Artifact | Purpose | Verified Outcome |
| --- | --- | --- |
| `results/remediation_test_report.txt` | Full automated `pytest -v` run including live MedCPT + Cross-Encoder integration | **`25 passed in 25.76s`** (`0` failures, `0` skips) |
| `results/security_verification.json` | Automated 13-control security, RBAC, concurrency, fail-closed, & DB trigger verification | **`13/13 checks PASSED`** (`all_passed: true`) |
| `results/benchmark_corrected.json` | Separated 7-configuration (A–G) evaluation on expanded 369-pair dataset | Isolated F1 **`0.8888`**, Complete Top-10 F1 **`0.8205`**, **`0/330`** False Elig., **`0/39`** FNR, **`1.000`** Cit. Valid |
| `results/evaluation_predictions.jsonl` | Row-level prediction trace (`738` records: `369` Config F + `369` Config G) | Full auditability of every TP/FP/FN and `NOT_RETRIEVED` case |
| `results/benchmark_test.json` | Preserved original 30-vignette / 49-pair untouched baseline (pre-remediation) | Preserved intact for transparent historical comparison |
| `results/archive_dev_baseline_v1_unsuccessful.json` | Preserved unsuccessful early MedCPT-Cross-Encoder experiment (`11.7s` latency, `0.357` R@5) | Preserved intact per engineering transparency rule |
| `docs/INDEPENDENT_REVIEW_REMEDIATION.md` | 10-part remediation ledger for all 12 independent code-review findings | All 12 findings reproduced, fixed, regression-tested, & verified |
| `docs/DEPLOYMENT_READINESS.md` | Clean Docker Compose verification, persistence, failure recovery, & Azure Bicep hardening | Clean build/boot/persistence verified; cloud deploy safely blocked without credentials |
| `docs/screenshots/01..05_*.png` | Full-viewport live UI captures from clean Docker stack | 5 screenshots verified visually & committed |

---

## 2. Expanded Independent Evaluation Dataset (`expanded_adjudication_v2.jsonl`)

### 2.1 Label Provenance & Independence Disclosure

- **File**: `evaluation/ground_truth/expanded_adjudication_v2.jsonl`
- **Generator**: `scripts/build_expanded_ground_truth.py`
- **Rule-Engine Independence Guarantee**: `scripts/build_expanded_ground_truth.py` explicitly asserts at runtime that `app.services.eligibility_engine` and `app.services.criterion_parser` are **not imported** (`assert "app.services.eligibility_engine" not in sys.modules`). Expected outcomes were authored directly from raw ClinicalTrials.gov API v2 eligibility text (`data/raw/protocols_raw.json`).
- **Honest Authorship Classification**:
  - `adjudication_source`: `independent_raw_ctgov_criteria_ai_assisted_non_md`
  - `clinician_reviewed`: `false`
  - **Disclosure**: Labels were independently authored from raw protocol text with AI-assisted engineering verification. They have **not** been adjudicated or signed off by a licensed physician, clinical research coordinator (CRC), or IRB panel. Clinical deployment requires clinician-adjudicated gold standards.

### 2.2 Corpus & Challenge Composition

- **Clinical Vignettes (Queries)**: `90` (expanded `3.0×` from original `30`)
- **Patient–Trial Evaluation Pairs**: `369` (expanded `7.5×` from original `49`)
- **Unique Real ClinicalTrials.gov Protocols Covered**: `47` NCT studies across all **8 therapeutic domains**:

| Therapeutic Domain | Vignettes |
| --- | ---: |
| Type 2 Diabetes (`diabetes`) | 22 |
| Chronic Kidney Disease (`ckd`) | 16 |
| Heart Failure (`heart_failure`) | 9 |
| Non-Small Cell Lung Cancer (`nsclc`) | 9 |
| Breast Cancer (`breast_cancer`) | 9 |
| Chronic Obstructive Pulmonary Disease (`copd`) | 9 |
| Asthma (`asthma`) | 8 |
| Rheumatoid Arthritis (`rheumatoid_arthritis`) | 8 |
| **Total** | **90** |

- **Ground-Truth Class Distribution (`369` pairs)**:
  - `POTENTIALLY_ELIGIBLE`: `39` (`10.6%`)
  - `INELIGIBLE`: `224` (`60.7%`)
  - `INSUFFICIENT_EVIDENCE`: `106` (`28.7%`)
- **Explicit Clinical Edge-Case Challenge Tags** (multi-label per pair):
  - `numerical_boundary`: `135` pairs (exact inclusive/strict boundaries, imperial-to-metric BMI conversions)
  - `unsupported_criteria`: `90` pairs (subjective investigator judgment, genomic staging, ophthalmology/follow-up rules)
  - `conflicting_evidence`: `78` pairs (satisfies inclusions while triggering explicit exclusions)
  - `irrelevant_trial_candidate`: `63` pairs (cross-domain distractors)
  - `missing_information`: `43` pairs (missing HbA1c, eGFR, FEV1, LVEF, BMI, or pregnancy status)
  - `compound_criteria`: `41` pairs (multi-clause AND/OR conditions and medications)
  - `clinical_negation`: `27` pairs (`"no history of..."`, `"not receiving..."`, `"without..."`)

---

## 3. Separated 7-Configuration Evaluation Results (Configs A–G)

Run identifier: `benchmark_corrected_expanded_v2_20261212_155216` (`results/benchmark_corrected.json`), executed against `146` PostgreSQL protocols using live `ncbi/MedCPT-Query-Encoder`, `ncbi/MedCPT-Article-Encoder`, and `cross-encoder/ms-marco-MiniLM-L-6-v2` on CPU (`ADAPTIVE_RERANK_MARGIN_THRESHOLD=0.015`).

### 3.1 Retrieval Evaluation Only (Configurations A–E, `n = 90` queries)

> Retrieval configurations A–E strictly report ranking quality and latency/throughput; eligibility metrics are intentionally `null` so retrieval ranking is never conflated with heuristic or deterministic screening.

| Config | Retrieval Mode | Recall@5 (95% CI) | Recall@10 (95% CI) | P@5 (95% CI) | MRR (95% CI) | Rerank Trigger | P50 / P95 (ms) | Throughput (RPS) |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| **A** | BM25 | `0.5963` `[0.517, 0.670]` | `0.7519` `[0.672, 0.820]` | `0.2489` `[0.216, 0.282]` | `0.6385` `[0.550, 0.714]` | `0.0%` | `12.3 / 19.1` | `82.49` |
| **B** | MedCPT Dense | `0.5333` `[0.465, 0.602]` | `0.7481` `[0.674, 0.817]` | `0.2244` `[0.193, 0.256]` | `0.5643` `[0.482, 0.642]` | `0.0%` | `76.8 / 118.7` | `13.55` |
| **C** | **Hybrid RRF** | `0.5537` `[0.485, 0.620]` | **`0.7907`** `[0.724, 0.854]` | `0.2333` `[0.202, 0.262]` | `0.6507` `[0.565, 0.730]` | `0.0%` | **`91.1 / 145.2`** | **`11.72`** |
| **D** | Hybrid + Cross-Encoder | `0.5481` `[0.474, 0.617]` | **`0.7907`** `[0.724, 0.854]` | `0.2289` `[0.198, 0.260]` | **`0.6990`** `[0.616, 0.775]` | `100.0%` | `601.1 / 840.6` | `1.99` |
| **E** | Hybrid + Adaptive Rerank | `0.5574` `[0.485, 0.628]` | **`0.7907`** `[0.724, 0.854]` | `0.2333` `[0.204, 0.264]` | `0.6490` `[0.565, 0.726]` | `64.4%` | `551.1 / 754.0` | `2.57` |

**Cost–Benefit Finding (ADR 0004)**:
- Hybrid RRF (`C`) improves `Recall@10` by `+3.9` percentage points over BM25 (`0.7519 -> 0.7907`) and `+4.3` pp over MedCPT Dense (`0.7481 -> 0.7907`) at `91.1 ms` P50 (`11.72 RPS`).
- Cross-Encoder reranking (`D`) delivers a `+0.0483` MRR lift (`0.6507 -> 0.6990`) on top-1 placement, while achieving identical `Recall@10 = 0.7907` because it reranks the top-10 RRF candidate set, at a `6.6×` P50 latency cost (`601.1 ms`, `1.99 RPS`) on CPU.
- Adaptive Reranking (`E`) skips reranking on `35.6%` of queries (`trigger rate = 64.4%`), improving throughput by `+29%` over unconditional reranking (`2.57 vs 1.99 RPS`) and edging out `Recall@5` (`0.5574 vs 0.5481`), but forfeiting the `+0.048` MRR lift on skipped queries (`MRR = 0.6490`).
- **Operational Policy**: Use **Hybrid RRF (`C`)** as the cost-optimal default for CPU Top-10 batch screening (identical Recall@10 at `91 ms` P50); retain **Cross-Encoder (`D`)** and **Adaptive (`E`)** as opt-in modes for interactive top-1 coordinator search or GPU/ONNX inference.

### 3.2 Eligibility Engine Isolated (`F`) vs Complete End-to-End Pipeline (`G`, `n = 369` pairs)

| Metric | Config F: Isolated Deterministic | Config G: Complete Pipeline (Top-10) | Config G Sensitivity (Top-5 Cutoff) |
| --- | --- | --- | --- |
| **Macro F1 (95% CI)** | **`0.8888`** `[0.8579, 0.9153]` | **`0.8205`** `[0.7865, 0.8510]` | `0.6689` |
| **POTENTIALLY_ELIGIBLE (P / R / F1, n=39)** | `1.000 / 1.000 / 1.000` (`39/39`) | `1.000 / 1.000 / 1.000` (`39/39`) | `1.000 / 0.667 / 0.800` (`26/39`) |
| **INELIGIBLE (P / R / F1, n=224)** | `0.8929 / 0.8929 / 0.8929` (`200/224`) | `0.9012 / 0.6920 / 0.7828` (`155/224`) | — |
| **INSUFFICIENT_EVIDENCE (P / R / F1, n=106)** | `0.7736 / 0.7736 / 0.7736` (`82/106`) | `0.9492 / 0.5283 / 0.6788` (`56/106`) | — |
| **False Eligibility Rate (95% CI)** | **`0.0000`** (`0/330`, `[0.0, 0.0115]`) | **`0.0000`** (`0/330`, `[0.0, 0.0115]`) | **`0.0000`** (`0/330`) |
| **False Negative Rate on Eligible (95% CI)** | **`0.0000`** (`0/39`, `[0.0, 0.0897]`) | **`0.0000`** (`0/39`, `[0.0, 0.0897]`) | **`0.3333`** (`13/39` missed!) |
| **Missed Relevant Trials (Retrieval Cutoff)** | `0` | `96` (`0` eligible) | — |
| **Abstention Accuracy (95% CI)** | `0.8699` `[0.8317, 0.9005]` | `0.8564` `[0.8169, 0.8885]` | — |
| **Abstention Precision / Recall** | `0.7736 / 0.7736` | `0.9492 / 0.5283` | — |
| **Strict Citation Validity** | **`1.0000`** (`369/369`) | **`1.0000`** (`209/209` retrieved) | — |
| **Answer Coverage** | `1.0000` (`369/369`) | `0.7317` (`270/369`) | `0.5420` (`200/369`) |
| **P50 / P95 Latency (ms)** | `2.0 / 11.4` | `551.3 / 733.2` | — |
| **Concurrent Throughput (RPS)** | `229.72` | `2.60` | — |

---

## 4. Transparent Error Analysis (`results/evaluation_predictions.jsonl`)

Rather than tuning the evaluation set to chase artificial `1.0` numbers, all mismatches from the expanded 369-pair benchmark are preserved and categorized:

### 4.1 Isolated Deterministic Engine Errors (Config F: `48 / 369` pairs)

1. **`24` pairs — `INELIGIBLE` predicted as `INSUFFICIENT_EVIDENCE` (Safe Conservative Abstention)**:
   - Tag overlap: `12` `irrelevant_trial_candidate`, `10` `conflicting_evidence`, `5` `clinical_negation`, `1` `numerical_boundary`.
   - **Representative Cases**: `EXP-T2D-01` vs `NCT07390448` (Breast Cancer surgery), `EXP-T2D-02` vs `NCT06767618` (Rheumatoid Arthritis). Because the synthetic diabetes patient chart does not explicitly record `breast_cancer: ABSENT`, the engine refuses to assume undocumented history is negative and routes to `INSUFFICIENT_EVIDENCE` instead of asserting `INELIGIBLE`. Crucially, **zero** of these cases were misclassified as `POTENTIALLY_ELIGIBLE`.
2. **`24` pairs — `INSUFFICIENT_EVIDENCE` predicted as `INELIGIBLE` (Kleene Disqualifier Dominance)**:
   - Tag overlap: `23` `unsupported_criteria`, `7` `missing_information`, `6` `numerical_boundary`, `1` `clinical_negation`, `1` `compound_criteria`.
   - **Representative Cases**: `EXP-T2D-03` / `EXP-T2D-05` / `EXP-T2D-11` vs `NCT01051674`, `EXP-T2D-02` vs `NCT07924618`, `EXP-HF-01` vs `NCT05377190`. Under Kleene three-valued logic, if any structured demographic or parsed exclusion fires alongside an `UNSUPPORTED` criterion, `INELIGIBLE` dominates `INSUFFICIENT_EVIDENCE`. In several real ClinicalTrials.gov free-text paragraphs, a regex exclusion matched a broad keyword in a conditional sentence that required nuanced clinical interpretation.
   - **Planned Improvement**: Introduce context-window scoping for conditional exclusion phrases (e.g., `"unless..."`, `"except if..."`) to route conditional disqualifiers to `UNSUPPORTED` -> Human Review rather than hard `INELIGIBLE`.

### 4.2 Complete End-to-End Pipeline Errors (Config G: Top-10 vs Top-5)

- In Config G (Top-10), `209` pairs were retrieved and evaluated with deterministic citations (`209/209` verified), `61` irrelevant cross-domain distractors (`is_relevant_trial=false, expected=INELIGIBLE`) were properly excluded by retrieval (`270/369 = 73.17%` coverage), and `99` pairs were scored as `NOT_RETRIEVED` (`66` relevant-domain `INELIGIBLE` + `33` `INSUFFICIENT_EVIDENCE`, including `96` marked `is_relevant_trial=true`).
- **Critical Finding on Cutoff Sensitivity**: At Top-10, `0 / 39` `POTENTIALLY_ELIGIBLE` trials were missed (`FNR = 0.000`). At Top-5, `13 / 39 (33.3%)` eligible trials were missed solely due to retrieval rank cutoff (`FNR = 0.3333`, `Macro F1 = 0.6689`). This quantitatively proves why retrieval cutoff evaluation MUST be separated from isolated eligibility testing and why Top-10 is the minimum safe retrieval window.

---

## 5. Historical Baseline (`49` pairs) vs Expanded Corrected Evaluation (`369` pairs)

| Dimension | Original Baseline (`results/benchmark_test.json`) | Expanded Corrected (`results/benchmark_corrected.json`) |
| --- | --- | --- |
| Evaluation Scope | Retrieval + Eligibility mixed in E; heuristic scoring in A–D | Strictly separated: Retrieval (A–E), Isolated Eligibility (F), Complete Pipeline (G) |
| Dataset Size | `30` vignettes / `49` pairs / `20` protocols | `90` vignettes / `369` pairs / `47` protocols |
| Cross-Encoder Latency (CPU P50) | `1,503.7 ms` (`0.86 RPS`) | `601.1 ms` (`1.99 RPS`, `2.5×` faster via concise 500-char spans & top-10 cap); RRF `91.1 ms` (`11.72 RPS`) |
| Missed Eligible Accounting | Not penalized in eligibility F1 | Explicitly penalized as `NOT_RETRIEVED` (`0/39` at Top-10; `13/39` exposed at Top-5) |
| Citation Verification | Substring fallback across any protocol chunk | Exact chunk UUID, protocol version, chunk `[start:end]`, and raw text `[start:end]` (`100%` verified) |
| Macro F1 | `0.9808` (49-pair small test set) | `0.8888` isolated / `0.8205` complete Top-10 (realistic 369-pair stress test) |
| False Eligibility Rate | `0.000` (`0/36`, CI95 up to `9.6%`) | `0.000` (`0/330`, CI95 tightened to `[0.0, 1.15%]`) |

---

## 6. Automated Test Suite & Real-Model Integration Evidence

Executed cleanly in the locked Docker image (`requirements.lock`, Python `3.12.16`, `pytest 9.2.0`):

- **Static Quality**:
  - `ruff check backend tests scripts evaluation`: `All checks passed!`
  - `mypy backend/app --ignore-missing-imports --follow-imports=silent`: `Success: no issues found in 24 source files`
  - `frontend`: `npm ci` (`356` locked packages), `npm run build` (`next build`, `0` errors), `npm run typecheck` (`tsc --noEmit`, `0` errors)
- **Pytest (`results/remediation_test_report.txt`)**: **`25 passed in 25.76s`**
  - `8` unit tests (`test_eligibility_unit.py`): negation, boundaries, imperial BMI, missing labs, unsupported criteria, temporal washout, untrusted input sanitization
  - `8` incident tests covering all `10` documented engineering incidents (`test_incidents.py`)
  - `6` independent-review remediation hardening tests (`test_remediation_hardening.py`): Findings #1, #2, #3, #4, #5, #7, #8
  - `2` API end-to-end versioning, RBAC, audit chain, & rate limiter tests (`test_security_and_api.py`)
  - `1` **real-model end-to-end integration test (`test_real_models_integration.py`)**: loads actual `ncbi/MedCPT-Query-Encoder`, `ncbi/MedCPT-Article-Encoder`, and `cross-encoder/ms-marco-MiniLM-L-6-v2` weights (`768-d` vectors, finite cross-encoder logits, live PostgreSQL+pgvector screening & citation verification)
- **CI Quality Gate (`scripts/run_ci_gate.py`)**: PASSED both Isolated Eligibility (`F1=1.0`, `FalseElig=0/4`, `CitValid=5/5`) and Complete Pipeline (`F1=1.0`, `FalseElig=0/4`, `FNR=0/1`, `CitValid=5/5`).

---

## 7. Security Verification Evidence (`results/security_verification.json`)

All **`13/13`** automated security controls passed against the live clean PostgreSQL + FastAPI backend:

- `SEC-01` (`401`): Unauthenticated API access denied
- `SEC-02` (`403`): Legacy self-assigned role minting (`/api/v1/auth/token`) permanently disabled
- `SEC-03` (`401`): Invalid dev-login credentials rejected
- `SEC-04` (`403`): Role self-escalation (`coordinator` requesting `admin`) blocked
- `SEC-05` (`RuntimeError`): Production startup guard rejects `AUTH_MODE=local_jwt` or `ENABLE_DEV_AUTH=true`
- `SEC-06` (`403`): `X-Role` header spoofing ignored
- `SEC-07` (`403`): Read-only `auditor` write blocked
- `SEC-08`: Full Human Review RBAC, `409` optimistic concurrency lock, `403` claim-ownership anti-hijack, `409` terminal overwrite block, and `admin`-only reopen
- `SEC-09`: XSS & prompt-injection stripping while preserving clinical operators (`<18`, `<= 7.0%`)
- `SEC-10` (`503`): Embedding service outage fails closed
- `SEC-11` (`503`): Audit DB persistence failure rolls back screening run (zero orphaned rows)
- `SEC-12`: Tamper-evident hash chain valid across contiguous sequence numbers + PostgreSQL `trg_audit_events_append_only` trigger blocks both `UPDATE` and `DELETE`
- `SEC-13` (`429`): Sliding-window rate limiter enforced

---

## 8. Dataset & Model Redistribution License Audit

| Asset | Source | Distribution in This Repo | License / Usage Terms |
| --- | --- | --- | --- |
| Clinical trial protocols (`data/raw/protocols_raw.json`, `139` studies) | ClinicalTrials.gov API v2 (U.S. NLM / NIH) | Publicly accessible JSON snapshots included (zero private data) | Public government clinical registry data; NLM Terms permit non-exclusive reuse with attribution and no endorsement claim |
| Synthetic patient cohorts (`data/synthetic_patients/*.jsonl`, `1,200` records) | Generated locally by `scripts/generate_synthetic_patients.py` | Included (100% synthetic, deterministic seeds `202601`/`202699`, zero real PII/PHI) | Original repository artifacts |
| Evaluation datasets (`dev`, `test`, `expanded_adjudication_v2.jsonl`) | Independently authored from public CT.gov text | Included | Original repository artifacts (documented non-MD AI-assisted provenance) |
| `ncbi/MedCPT-Query-Encoder` & `ncbi/MedCPT-Article-Encoder` | NCBI / NIH via HuggingFace Hub | **NOT bundled in Git** (downloaded at runtime into ignored Docker volume `hf_cache`) | Publicly released NIH/NCBI biomedical encoders (verify upstream HuggingFace model card before commercial redistribution) |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | Sentence-Transformers / HuggingFace Hub | **NOT bundled in Git** (downloaded at runtime into ignored Docker volume `hf_cache`) | Apache-2.0 (downloaded dynamically) |

---

## 9. Honest Engineering Readiness Assessment & Remaining Limitations

Rather than awarding an unsupported score, here is an evidence-backed breakdown of verified strengths and remaining engineering gaps:

### Verified Strengths
- **End-to-End Execution & Reproducibility**: Clean Docker Compose build from locked dependencies (`requirements.lock` + `package-lock.json`), fresh migrations (`0001..0004`), live MedCPT embeddings, live browser UI verification across all 5 screenshots, and database persistence verified across restarts.
- **Clinical Safety & Auditability**: `0/330` false eligibility rate (`CI95 [0.0%, 1.15%]`), `100%` strict offset-verified citations (`369/369` isolated, `209/209` retrieved), multi-layer groundedness checks with deterministic fallback, explicit human review state machine with optimistic concurrency, and PostgreSQL trigger-backed tamper-evident audit logging.
- **Rigorous Separated Evaluation**: Clear separation of Retrieval (A–E), Isolated Eligibility (F), and Complete Pipeline (G) across `369` pairs and `47` real studies, exposing real Top-5 cutoff risk (`33.3%` FNR) and CPU reranking trade-offs honestly.

### Remaining Limitations (Openly Documented)
1. **Non-Clinician Ground Truth**: Expanded 369-pair labels are independently authored from raw CT.gov protocols with AI assistance, not double-adjudicated by licensed physicians.
2. **Parser Conditional-Exclusion Nuance**: `24/369` pairs (`INSUFFICIENT_EVIDENCE -> INELIGIBLE`) show where regex exclusions on complex free-text conditional clauses could be refined to route conditional clauses to `UNSUPPORTED`.
3. **Database-Level Append-Only vs WORM Immutability**: PostgreSQL triggers protect against application-role mutation, but true legal/regulatory WORM immutability requires external replication (e.g., Azure Immutable Blob Storage) not yet provisioned.
4. **Cloud Deployment Pending Credentials**: `infra/azure/container-apps.bicep` is hardened for production Entra ID and Key Vault secrets, but live Azure deployment and live Entra ID OIDC token verification require an authorized Azure subscription.
5. **CPU Inference Latency for Cross-Encoder**: Unconditional MiniLM reranking takes `601 ms` P50 on CPU (`1.99 RPS`), so Hybrid RRF (`91 ms`, `11.72 RPS`) is recommended on CPU unless GPU or ONNX INT8 inference is provisioned.
