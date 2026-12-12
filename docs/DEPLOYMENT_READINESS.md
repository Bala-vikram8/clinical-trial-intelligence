# Deployment Readiness & Production Architecture Guide

> **Scope & Cloud Authorization Notice**: This document details the verified clean local Docker Compose deployment, production hardening requirements for Azure Container Apps + PostgreSQL Flexible Server + Microsoft Entra ID, and rollback procedures. **No paid cloud resources were provisioned or deployed** during local verification (`az` CLI and Azure subscription credentials are absent locally, and cloud deployment requires explicit user authorization). Security controls described herein do **not** constitute HIPAA compliance or FDA regulatory certification.

---

## 1. Verified Clean Local Docker Compose Deployment Checklist

Verified on branch `engineering_remediation` from a completely reset PostgreSQL volume (`docker compose down` -> `docker volume rm clinical_trial_intelligence_pgdata` -> `docker compose build backend frontend` -> `docker compose up -d`):

| Verification Area | Verification Method | Verified Result |
| --- | --- | --- |
| **Locked Python Build** | `Dockerfile` (`pip install --no-cache-dir -r requirements.lock`) | `117` pinned packages (`torch==2.15.0+cpu`, `transformers==5.27.1`, `sentence-transformers==6.3.0`) installed cleanly |
| **Locked Frontend Build** | `frontend/Dockerfile` (`npm ci` using committed `frontend/package-lock.json` + `next build`) & host `tsc --noEmit` | `356` locked packages installed; `next build` & `tsc --noEmit` passed with 0 errors |
| **Clean PostgreSQL Migrations** | Startup `alembic -c /app/backend/alembic.ini upgrade head` on empty DB | Applied `0001_initial_schema` -> `0002_widen_criterion_status` -> `0003_review_and_audit_hardening` -> `0004_citation_spans` cleanly |
| **MedCPT & Cross-Encoder Loading** | `GET /health/ready` & `pytest tests/test_real_models_integration.py` | `{"status":"ready","database":"connected","embedding_service":"medcpt_ready:ncbi/MedCPT-Query-Encoder"}` |
| **Protocol Ingestion & Vector Index** | `scripts/bootstrap_corpus.py` | `139` public ClinicalTrials.gov v2 studies ingested with 768-d MedCPT CLS embeddings + pgvector HNSW index + exact character spans |
| **Synthetic Patient Loading** | `scripts/bootstrap_corpus.py` | `1,200` seeded synthetic profiles (`700` dev + `500` untouched test) persisted |
| **Database Persistence Across Restart** | `docker compose restart postgres backend` + SQL row count & `/health/ready` | All protocols, versions, chunks, patients, screening runs, reviews, and audit events persisted intact |
| **Authentication & RBAC Separation** | `scripts/run_security_verification.py` (`SEC-01..SEC-07`) | Legacy `/auth/token` denied (`403`), privilege escalation denied (`403`), prod startup guard active |
| **Human Review State Machine & Locking** | `scripts/run_security_verification.py` (`SEC-08`) | `PENDING -> IN_REVIEW -> APPROVED_FOR_OUTREACH`, stale version `409`, cross-reviewer hijack `403`, terminal overwrite `409`, admin reopen audited |
| **Tamper-Evident Audit Verification** | `GET /api/v1/audit/verify` & `SEC-12` | Monotonic `sequence_number`, SHA-256 chain `VALID`, PostgreSQL trigger `trg_audit_events_append_only` blocks `UPDATE` and `DELETE` |
| **Dependency Failure Recovery (Fail Closed)** | `SEC-10`, `SEC-11`, `test_incident_08_09_10` | Embedding outage -> HTTP `503` on `/health/ready` and `/trials/search`; Audit DB failure -> HTTP `503` + full transaction rollback |
| **Rate Limiting & Untrusted Input Hygiene** | `SEC-09`, `SEC-13` | Prompt injection & XSS stripped while preserving `<18`/`<=7.0%`; HTTP `429` enforced with `Retry-After` |
| **CI/CD Configuration** | `.github/workflows/ci.yml` | Locked installs, `ruff`, `mypy`, `pytest` (unit + integration + security + incident + remediation), `npm ci && typecheck && build`, Config F & G CI quality gates, Docker build + smoke test |

---

## 2. Production Architecture & Azure Container Apps Review (`infra/azure/container-apps.bicep`)

The hardened Bicep template (`infra/azure/container-apps.bicep`) configures:

### A. Production Authentication (Microsoft Entra ID OIDC)
- `APP_ENV=production`, `AUTH_MODE=entra_id`, `ENABLE_DEV_AUTH=false`.
- Backend startup (`Settings.validate_runtime_security()`) **refuses to boot** if `APP_ENV=production` is paired with `AUTH_MODE=local_jwt`, `ENABLE_DEV_AUTH=true`, missing Entra ID OIDC parameters, fault-injection flags, or placeholder secrets.
- App Roles configured in Entra ID Enterprise Application map strictly to backend RBAC roles (`CTI.Coordinator`, `CTI.Reviewer`, `CTI.Auditor`, `CTI.Admin`). JWT signatures are verified strictly via RS256 against the tenant JWKS endpoint with `iss`, `aud`, `exp`, and `iat` validation.
- The frontend queries `GET /api/v1/auth/config` at boot; when `dev_auth_enabled=false`, the demo persona dropdown is completely hidden and replaced with OIDC Bearer token sign-in.

### B. Secrets Management (Azure Key Vault + Managed Identity)
- Both `cti-backend` and `cti-frontend` use **System-Assigned Managed Identities** (`identity: { type: 'SystemAssigned' }`) for passwordless ACR image pulls (`AcrPull`) and Key Vault secret retrieval (`Key Vault Secrets User`).
- Sensitive values (`DATABASE_URL` with `?sslmode=require`, `AUDIT_HMAC_SECRET`, optional `AZURE_OPENAI_API_KEY`) are injected exclusively through Container Apps secret references backed by Azure Key Vault — never embedded in Docker images, Git history, or Bicep outputs.
- Ingress enforces HTTPS-only (`allowInsecure: false`).

### C. PostgreSQL Flexible Server + pgvector Connectivity
- Provision Azure Database for PostgreSQL Flexible Server (PostgreSQL 16) with `azure.extensions = VECTOR,PGCRYPTO` allow-listed.
- Enforce TLS (`require_secure_transport=ON`, `sslmode=require` in `DATABASE_URL`), Private Endpoint / VNet integration between ACA Managed Environment and PostgreSQL, automated geo-redundant backups, and separate least-privilege migration vs runtime DB roles (so runtime DB role lacks `DROP TRIGGER` or DDL rights on `audit_events`).

### D. Tamper-Evident Audit Integrity vs Genuine WORM Immutability
- Inside PostgreSQL, `audit_events` provides **tamper-evident append-only** guarantees via monotonic `sequence_number`, SHA-256 / HMAC-SHA256 `previous_hash -> event_hash` chaining, and `BEFORE UPDATE OR DELETE` trigger `trg_audit_events_append_only`.
- Because a database superuser or infrastructure administrator could still modify PostgreSQL storage outside triggers, **true WORM immutability requires external immutable storage**: configure a scheduled export worker streaming verified `audit_events` batches into **Azure Immutable Blob Storage** (`wormAuditStorageUri`) with a locked time-based retention policy or legal hold.

### E. Monitoring, OpenTelemetry & Alerting
- Backend instruments FastAPI requests via OpenTelemetry (`OTEL_SERVICE_NAME=clinical-trial-intelligence-api`) and exports logs/metrics to Azure Log Analytics (90-day retention) and Application Insights.
- Recommended production alerts:
  - Readiness probe failure (`/health/ready` != 200) -> P1 page (DB or MedCPT failure)
  - `audit_persistence_failure` or `citation_verification_failed` > 0 -> P1 security/clinical integrity alert
  - P95 `/api/v1/screening/screen` latency > 1500 ms -> P2 scaling alert (scale CPU replicas or provision GPU/ONNX inference)
  - Spike in `UNAUTHORIZED_ACCESS_ATTEMPT` (`401`/`403`) or `rate_limit_429` -> security investigation alert

### F. Deployment & Rollback Runbook
See [infra/azure/rollback.md](file:///c:/Users/bablu/OneDrive/Desktop/New%20folder/clinical_trial_intelligence/infra/azure/rollback.md) for exact `az acr build`, `az deployment group create`, digest-pinned revision rollout, and zero-downtime `az containerapp ingress traffic set` instant rollback commands (`activeRevisionsMode: 'Multiple'`).

---

## 3. Production Scaling & Remaining Pre-Production Gaps
1. **CPU Inference Latency**: On CPU, `cross-encoder/ms-marco-MiniLM-L-6-v2` adds ~500–650 ms when triggered; production high-throughput deployments should run MedCPT & Cross-Encoder on GPU or quantized ONNX Runtime behind a dedicated inference pool, or select `DEFAULT_RETRIEVAL_MODE=hybrid_rrf` (`~159 ms` P50) when sub-300 ms CPU latency is prioritized over `+0.048` MRR.
2. **Distributed Rate Limiting**: The in-memory `SlidingWindowRateLimiter` protects single-replica deployments; multi-replica ACA deployments (`minReplicas >= 2`) should front with Azure API Management / Redis-backed rate limiting.
3. **External WORM Export Worker**: `wormAuditStorageUri` is wired in Bicep configuration; implementing the scheduled Azure Blob WORM export job is required before claiming WORM immutability in production.
4. **Clinical & Regulatory Governance**: Independent clinician sign-off on ground truth, institutional IRB/privacy governance, and legal/regulatory assessment are required before any non-synthetic clinical workflow use.
