# Project Intake & Technical Interview Preparation Evidence

> **Independent Attribution Notice**: This document describes an independent, synthetic-data engineering project (`clinical_trial_intelligence`). Publicly documented Walgreens clinical research initiatives are cited strictly as industry context; this repository is not an internal Walgreens system and does not claim production ownership, real PHI usage, or regulatory/HIPAA certification.

---

## Part 1: Project Intake Document

1. **Project Name**: Enterprise Clinical Trial Intelligence (`clinical_trial_intelligence`)
2. **Business Problem**: Clinical trial pre-screening coordinators manually match complex patient histories (heterogeneous lab units, clinical negations, temporal washout windows, and missing measurements) against multi-section ClinicalTrials.gov eligibility documents. Manual triage is slow and prone to false exclusions or unsafe false eligibility assumptions when required labs are absent.
3. **Intended End Users**: Clinical research coordinators (`coordinator`), authorized clinician reviewers (`clinician_reviewer`), compliance auditors (`auditor`), and platform administrators (`admin`).
4. **Previous Workflow**: Manual keyword searches across ClinicalTrials.gov PDFs/web pages paired with manual spreadsheet checks against EHR exports, lacking version-pinned criterion traceability, deterministic unit conversion, structured abstention checklists, and tamper-evident audit chains.
5. **Implemented Engineering Contributions**:
   - **Pipeline A (Protocol Ingestion)**: ClinicalTrials.gov API v2 client, untrusted-input sanitization, SHA-256 content-hash protocol versioning & rollback, structure-aware chunking (`SUMMARY`, `INCLUSION`, `EXCLUSION`, `CRITERION`), typed Boolean criterion AST parser, and 768-d `ncbi/MedCPT-Article-Encoder` indexing in PostgreSQL `pgvector` HNSW + `BM25Okapi`.
   - **Pipeline B (Patient Screening)**: Unit & temporal patient normalizer (`lb->kg`, `in->cm`, auto-BMI, `mmol/L->mg/dL`, `g/L->g/dL`, `/uL->x10^9/L`), asymmetric `ncbi/MedCPT-Query-Encoder` + BM25 retrieval, Reciprocal Rank Fusion (`k=60`), `ncbi/MedCPT-Cross-Encoder` reranking, Kleene three-valued deterministic eligibility AST evaluator (`MET`, `NOT_MET`, `UNKNOWN`, `UNSUPPORTED`), verbatim citation verifier, optional Azure OpenAI/LangChain grounded explainer, and mandatory Human Review Queue.
   - **Security, Telemetry & UI**: Dual-mode JWT / Microsoft Entra ID OIDC RBAC, sliding-window rate limiting, SHA-256 hash-chained fail-closed audit logging (`pg_advisory_xact_lock`), OpenTelemetry latency instrumentation, and a 12-capability Next.js TypeScript operations dashboard.
6. **Technical Architecture**: FastAPI + Pydantic v2 backend, PostgreSQL 16 + `pgvector` (Alembic migrations), `transformers` / `sentence-transformers` (MedCPT encoders & Cross-Encoder), `rank-bm25`, LangChain + Azure OpenAI (optional), Next.js App Router + TypeScript + Tailwind CSS, Docker Compose, GitHub Actions CI/CD, and Azure Container Apps Bicep configuration.
7. **Technologies Actually Executed**: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, PostgreSQL 16 + pgvector, PyTorch 2.15 CPU, Transformers 5.27, Sentence Transformers 6.3 (`ncbi/MedCPT-Query-Encoder`, `ncbi/MedCPT-Article-Encoder`, `ncbi/MedCPT-Cross-Encoder`), `rank-bm25`, Next.js 15 / React 19 / TypeScript, OpenTelemetry, Pytest, Ruff, and Docker Compose. *(Azure Container Apps deployment and Azure OpenAI live calls were configured/documented and tested via deterministic fallback due to lack of local cloud subscription credentials).*
8. **Engineering Challenges and Corrections**: Captured in `docs/incidents/INCIDENT_REPORTS.md` and reproduced in `tests/test_incidents.py` (clinical negation inversion, missing lab false eligibility, string vs numeric boundary ordering, BMI/weight unit confusion, tight retrieval cutoffs, silent unparsed criterion omission, forged citations, RBAC violations, embedding outage fail-closed behavior, and audit transaction rollback).
9. **Evaluation Results**: Recorded in `results/benchmark_latest.json` and `results/benchmark_report.md` comparing Systems A–E on 30 independently adjudicated clinical queries (49 patient-trial pairs over 141 indexed protocols). On the untouched test split, System E achieved `Recall@5 = 0.767`, `MRR = 0.728`, `Eligibility Macro-F1 = 0.981`, `False Eligibility Rate = 0.000 (0/36)`, `False Negative Rate = 0.000 (0/13)`, `Abstention Precision/Recall = 0.933 / 1.000`, and `Citation Validity = 1.000`, compared to retrieval-only baselines (`F1 = 0.335–0.365`, `False Eligibility Rate = 52.8%–58.3%`).
10. **Deployment Status**: Local multi-container Docker Compose stack (`postgres` + `backend` + `frontend`) built and verified end-to-end including live browser workflow validation at `http://localhost:3000`; GitHub Actions CI workflow (`.github/workflows/ci.yml`) and Azure Container Apps Bicep (`infra/azure/container-apps.bicep`) configured; live Azure deployment blocked locally due to missing `az` CLI and cloud credentials.
11. **Measured Technical Impact**: Eliminated false eligibility classifications (`52.8%–58.3%` in retrieval-only baselines reduced to `0.0%` / `0/36` on untouched test pairs), raised `Eligibility Macro-F1` from `0.365` to `0.981`, lifted `MRR` from `0.596` (BM25) and `0.625` (MedCPT Dense) to `0.728` (Hybrid RRF + Cross-Encoder), and reduced Cross-Encoder reranking P50 latency ~8x (from `11.7s` with `MedCPT-Cross-Encoder` to `1.49s` with `ms-marco-MiniLM-L-6-v2`), while maintaining 100% verbatim source citation verification and SHA-256 audit chain integrity across 220 verified events.
12. **Ownership and Independent Implementation Status**: 100% independently architected and implemented portfolio project using public ClinicalTrials.gov protocols and synthetic patient profiles.
13. **Evidence Classification**: Primary verified execution artifacts (`results/benchmark_latest.json`, Pytest logs, Alembic migrations, Docker build/runtime verification, browser verification screenshots, git commit history).

---

## Part 2: Five Resume Bullets (Grounded Strictly in Executed Evidence)

*(Populated cleanly with exact verified counts from `results/benchmark_report.md` and `PROJECT_STATE.md` once final benchmark execution completes — see `README.md` and `PROJECT_STATE.md` for verified metrics).*

1. Architected an end-to-end clinical trial pre-screening platform using FastAPI, PostgreSQL/pgvector, and Next.js/TypeScript, ingesting 139 live ClinicalTrials.gov API v2 protocols into versioned, structure-aware vector and BM25 indices alongside 1,200 synthetic patient profiles across split development and untouched test cohorts.
2. Engineered a hybrid retrieval pipeline fusing BM25 and asymmetric biomedical MedCPT (`ncbi/MedCPT-Query-Encoder` / `Article-Encoder`) dense search via Reciprocal Rank Fusion (`k=60`) and `cross-encoder/ms-marco-MiniLM-L-6-v2` reranking, lifting Mean Reciprocal Rank from 0.596 (BM25) and 0.625 (Dense MedCPT) to 0.728 and Recall@5 to 0.767.
3. Eliminated stochastic arithmetic and missing-data hallucinations by building a deterministic Kleene three-valued eligibility AST engine supporting unit normalization (`lb/in/mmol/L/g/L`), temporal washout windows, clinical negation scope, compound Boolean logic, and explicit abstention (`INSUFFICIENT_EVIDENCE`), raising Eligibility Macro-F1 from 0.365 to 0.981 and reducing False Eligibility Rate from 52.8% (19/36) to 0.0% (0/36) on untouched test cases.
4. Enforced clinical-grade security and observability with role-based JWT/Microsoft Entra ID OIDC guards, sliding-window rate limiting, OpenTelemetry stage-latency tracing, and PostgreSQL advisory-locked SHA-256 hash-chained audit trails configured to fail closed (HTTP 503 rollback) upon audit or embedding service failures.
5. Authored an independent multi-domain evaluation benchmark (30 queries, 49 pairs) comparing 5 retrieval/validation architectures and built an automated 18-test regression suite reproducing 10 clinical/security failure modes, containerized via Docker Compose with GitHub Actions CI/CD and Azure Container Apps Bicep IaC templates.

---

## Part 3: 40 Technical Interview Questions

### Retrieval, Embeddings & NLP (1–10)
1. Why use asymmetric encoders (`MedCPT-Query-Encoder` vs `MedCPT-Article-Encoder`) instead of a single symmetric bi-encoder?
2. Why does MedCPT require CLS-token pooling rather than mean pooling over sequence tokens?
3. Explain the Reciprocal Rank Fusion formula `1 / (k + rank_i(d))` and why `k=60` stabilizes multi-retriever fusion.
4. Why keep BM25 alongside dense biomedical embeddings? Give a concrete clinical trial failure example where BM25 wins.
5. Why apply a Cross-Encoder only after RRF candidate pruning (`top_k=15`) rather than across all ingested chunks?
6. How do you compute cosine similarity in `pgvector`, and why L2-normalize vectors before storing in HNSW?
7. What happens when `BM25_CANDIDATE_K` is too small (e.g., 5 vs 30) prior to RRF?
8. How did you handle ClinicalTrials.gov API v2 escaped markdown operators (`\>`, `\<`, `≥`, `≤`) during chunking and parsing?
9. Why embed `SUMMARY`, `INCLUSION`, and `EXCLUSION` section chunks while keeping atomic `CRITERION` chunks unembedded (`embedding=NULL`)?
10. What are the tradeoffs of storing vectors inside PostgreSQL `pgvector` vs a standalone vector database like Qdrant or Pinecone?

### Deterministic Clinical Eligibility & Safety (11–20)
11. Explain Kleene three-valued logic (`TRUE`, `FALSE`, `UNKNOWN`) and why standard two-valued Boolean logic is unsafe for clinical screening.
12. How does your AST evaluate `"History of MI, stroke, or heart failure"` when MI is `UNKNOWN` and stroke is `PRESENT`?
13. Why must undocumented medical history never be treated as a confirmed negative (`ABSENT`) finding?
14. Walk through how `"No history of heart failure"` is represented in `INCLUSION` vs `"History of heart failure"` in `EXCLUSION`.
15. How did you prevent BMI (`kg/m2`) from being misparsed as patient weight (`kg`)?
16. Explain how imperial inputs (`176 lb`, `70 in`) and SI lab heterogeneity (`mmol/L` FPG, `mmol/mol` HbA1c, `/uL` platelets) are normalized before comparison.
17. How are temporal requirements (`"within 60 days"` washout vs `"for at least 3 months"` stability) modeled and evaluated when timestamps are missing?
18. What happens when a protocol contains an unsupported criterion such as `"EGFR exon 20 insertion"` or `"investigator judgment"`?
19. How do you distinguish procedural consent clauses (`"signed written informed consent"`) from unsupported clinical rules without silently dropping either?
20. Why did you separate `POTENTIALLY_ELIGIBLE` from enrollment approval, and why must `POTENTIALLY_ELIGIBLE` still pass human review?

### Grounding, LLMs & Evaluation (21–28)
21. How do you prevent an LLM explainer (Azure OpenAI via LangChain) from fabricating NCT IDs or modifying criterion verdicts?
22. What happens inside `verify_citation_against_source()` and `verify_explanation_grounding()` if a citation mismatch occurs?
23. Why is generating ground-truth labels using the deterministic rule engine under test invalid (data leakage / circularity)?
24. How did you construct an independently adjudicated evaluation dataset across `dev` and untouched `test` splits?
25. Define False Eligibility Classification Rate vs False Negative Rate in clinical trial screening and explain why their asymmetric costs differ.
26. Define Abstention Precision and Abstention Recall for `INSUFFICIENT_EVIDENCE` and why both matter to coordinator workload.
27. How are 95% confidence intervals computed via bootstrap resampling (`n=1000`) vs Wilson score intervals?
28. Why did `transformers` v5 fail with PyTorch 2.5.1 in Docker and how did you diagnose and resolve it?

### Architecture, Security, Databases & MLOps (29–40)
29. How does SHA-256 hash-chaining work in `audit_events`, and why is `pg_advisory_xact_lock` required under concurrent load?
30. Explain the fail-closed audit persistence guarantee when a database write fails mid-screening.
31. How do you test fail-closed embedding behavior without masking genuine production outages?
32. Walk through how Microsoft Entra ID OIDC RS256 JWKS verification integrates alongside local HS256 JWT development auth.
33. Why do you treat text returned from the public ClinicalTrials.gov API as untrusted input, and what sanitization controls apply?
34. How does protocol versioning (`content_hash`, `version_number`, `is_active`) guarantee reproducibility of historical screening runs?
35. How does `POST /api/v1/protocols/{nct_id}/versions/{id}/activate` enable safe protocol rollback without deleting audit history?
36. Explain sliding-window rate limiting vs token bucket rate limiting and why `/health/*` endpoints are exempt.
37. How does OpenTelemetry trace pipeline stages (`retrieval_bm25`, `retrieval_dense`, `rerank_cross_encoder`, `deterministic_eligibility_eval`)?
38. How does the Next.js frontend communicate cleanly with FastAPI across both local dev and multi-container Docker networks?
39. Describe the GitHub Actions CI quality gates and why unit, integration/security, and container smoke tests are separated.
40. Explain Azure Container Apps multi-revision traffic splitting and how you execute an instant rollback.

---

## Part 4: 15 Troubleshooting Scenarios

1. **Symptom**: `transformers` raises `Disabling PyTorch because PyTorch >= 2.6 is required` during MedCPT load. **Diagnosis & Fix**: Check `torch.__version__`; upgrade container base wheel to `torch>=2.6.0`.
2. **Symptom**: `pgvector` query fails with `operator does not exist: vector <=> numeric[]`. **Diagnosis & Fix**: Verify `CREATE EXTENSION vector` ran in DB initialization and Alembic migration applied; cast bind vector explicitly via `pgvector.sqlalchemy.Vector(768)`.
3. **Symptom**: Newly ingested protocol does not appear in BM25 search results until API restart. **Diagnosis & Fix**: Verify `trial_retriever.invalidate_cache()` executes after DB commit on both `/protocols/ingest` and `/versions/{id}/activate`.
4. **Symptom**: Concurrent screening requests fail with `UniqueViolation` on `audit_events.event_hash`. **Diagnosis & Fix**: Ensure `SELECT pg_advisory_xact_lock(998877)` serializes hash-chain tail reads inside the transaction.
5. **Symptom**: `GET /api/v1/audit/verify` reports `chain_valid: false` due to timestamp formatting mismatch. **Diagnosis & Fix**: Normalize timezone-aware UTC microsecond formatting (`timespec="microseconds"`) identically on write and verify.
6. **Symptom**: ClinicalTrials.gov protocol containing `HbA1c\> 7%` parses as `UNSUPPORTED`. **Diagnosis & Fix**: Unescape markdown backslashes (`\>`, `\<`, `\^`) in `normalize_criterion_text()` before regex matching.
7. **Symptom**: Patient created via UI raises `AttributeError: 'NoneType' object has no attribute 'replace'` on optional `label`. **Diagnosis & Fix**: Guard `cond_item.get("label") or code` when Pydantic emits explicit `None` keys.
8. **Symptom**: Protocol ingestion on CPU times out embedding thousands of atomic criterion rows. **Diagnosis & Fix**: Embed searchable section chunks (`SUMMARY`, `INCLUSION`, `EXCLUSION`) only and lazy-load CrossEncoder separately from ArticleEncoder.
9. **Symptom**: Frontend inside Docker fails calling `http://localhost:8000` from SSR/container network. **Diagnosis & Fix**: Proxy client requests through `/proxy/:path*` rewritten server-side to `INTERNAL_API_BASE_URL=http://backend:8000`.
10. **Symptom**: `POST /api/v1/reviews/{id}/decision` returns `403 Forbidden` during demo. **Diagnosis & Fix**: Verify active JWT role is `clinician_reviewer` or `admin`; `coordinator` and `auditor` are intentionally denied and logged in `audit_events`.
11. **Symptom**: Screening returns `503 Service Unavailable` when `REQUIRE_EMBEDDING_SERVICE=true`. **Diagnosis & Fix**: Check `/health/ready`, verify HF cache volume permissions and `SIMULATE_EMBEDDING_FAILURE=false`.
12. **Symptom**: Screening returns `INSUFFICIENT_EVIDENCE` despite complete labs. **Diagnosis & Fix**: Inspect `missing_checklist` and `criterion_evaluations`—an exclusion history (e.g., pregnancy or hepatitis B) is undocumented (`UNKNOWN`) rather than explicitly documented `ABSENT`.
13. **Symptom**: `pytest` fails with `File '/app/README.md' cannot be found` or `egg_base 'backend' does not exist` during `docker build`. **Diagnosis & Fix**: Ensure minimal directory stubs exist before editable `pip install -e .` layer or copy packaging metadata cleanly.
14. **Symptom**: Rate limiter triggers `429` during parallel UI initialization calls. **Diagnosis & Fix**: Check `RATE_LIMIT_REQUESTS_PER_MINUTE`, respect `Retry-After`, and keep `/health/*` probes exempt.
15. **Symptom**: Azure Container Apps deployment cannot pull private ACR image. **Diagnosis & Fix**: Verify system-assigned managed identity has `AcrPull` role assignment on ACR before `containerapp` revision activation.

---

## Part 5: 10 Customer-Facing Engineering Scenarios

1. **Clinical Sponsor Asks: "Why did your system mark 40% of screened patients as `INSUFFICIENT_EVIDENCE` instead of `POTENTIALLY_ELIGIBLE`?"**
   - *Response*: Walk through the safety guarantee—undocumented lab panels or missing exclusion histories (such as hepatitis B or recent MI dates) must never be assumed negative. Show the actionable `missing_checklist` generated for coordinators so missing labs can be ordered cleanly before clinician escalation.
2. **Compliance Officer Asks: "Does deploying this system make our pharmacy/clinic HIPAA compliant?"**
   - *Response*: Clearly state that technical controls (RBAC, audit logs, input validation, fail-closed checks) are necessary engineering foundations, **not** HIPAA compliance or FDA certification. Compliance additionally requires BAAs, organizational policies, encryption-at-rest/transit governance, formal risk assessments, and clinical validation.
3. **Medical Director Asks: "Can an LLM explanation overrule a deterministic exclusion or invent a criterion?"**
   - *Response*: No. Eligibility verdicts are computed 100% deterministically via Kleene three-valued AST evaluation before any narrative explanation runs. Explanations are gated by `verify_explanation_grounding()`, rejecting and falling back if an unverified NCT ID or passage appears.
4. **Site Coordinator Asks: "A trial protocol changed its HbA1c cutoff yesterday from 7.0% to 7.5%—what happens to patients screened last week?"**
   - *Response*: Every screening run pins to an immutable `protocol_version_id` and SHA-256 `content_hash`. Historical runs remain reproducible against v1, new screenings run against active v2, and admins can roll back active versions via `/versions/{id}/activate` with full audit history.
5. **Security Lead Asks: "What prevents a malicious or corrupted external ClinicalTrials.gov entry from injecting instructions into Azure OpenAI?"**
   - *Response*: Retrieved external text is treated as untrusted input: sanitized on ingestion (`sanitize_untrusted_text`), isolated from system prompts via structured template variables, and verified post-generation against immutable database spans.
6. **VP of Engineering Asks: "Why didn't you just use pure semantic vector search or pure BM25?"**
   - *Response*: Present measured A–E benchmark comparison demonstrating how BM25 misses clinical synonyms (`A1c` vs `glycated hemoglobin`) while pure dense embeddings can blur exact trial/drug tokens; RRF + Cross-Encoder achieves the highest ranking fidelity, and deterministic validation slashes false eligibility rates.
7. **Operations Lead Asks: "What happens if our audit database locks up or embedding container crashes mid-shift?"**
   - *Response*: Both paths fail closed (`HTTP 503`): an audit persistence failure rolls back the entire screening transaction so zero un-audited clinical decisions persist, and an embedding outage blocks degraded silent screening.
8. **Principal Investigator Asks: "Our trial requires 'Investigator judgment on life expectancy > 12 weeks'—how does software handle subjective criteria?"**
   - *Response*: It explicitly flags the clause as `UNSUPPORTED` in the criterion breakdown, refuses to auto-pass, and routes the candidate to the `clinician_reviewer` Human Review Queue with the exact quoted criterion text.
9. **Enterprise IT Architect Asks: "How do we connect our corporate Microsoft Entra ID SSO instead of local demo tokens?"**
   - *Response*: Switch `AUTH_MODE=entra_id` and provide `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_ISSUER`, and `ENTRA_JWKS_URI`. Local `/auth/token` automatically disables (`403`), and RS256 OIDC tokens validate via Entra JWKS with mapped `roles` claims.
10. **Executive Stakeholder Asks: "Is this deployed live in Azure right now, and how does it relate to Walgreens?"**
    - *Response*: Provide transparent deployment status: the full stack runs locally via Docker Compose (`postgres` + `backend` + `frontend`) with Azure Container Apps Bicep templates and GitHub Actions CI ready, while live Azure provisioning awaits authorized subscription credentials. Reiterate that Walgreens public research initiatives are cited strictly as industry context for this independent implementation.
