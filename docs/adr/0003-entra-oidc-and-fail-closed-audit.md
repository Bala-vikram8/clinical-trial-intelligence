# ADR 0003: Microsoft Entra ID OIDC Support, RBAC, and Fail-Closed Hash-Chained Audit Persistence

## Status
Accepted

## Context
Healthcare trial screening platforms handle sensitive workflows requiring strict role segregation (`coordinator`, `clinician_reviewer`, `auditor`, `admin`), immutable accountability, and zero silent authorization or logging bypasses. Local development and CI/CD environments also need deterministic execution without live Entra ID tenants.

## Decision
1. Implement dual-mode JWT authentication (`AUTH_MODE=entra_id` validating RS256 OIDC tokens via Entra ID JWKS and `audience`/`issuer` claims; `AUTH_MODE=local_jwt` issuing signed RBAC bearer tokens for local/CI demonstration).
2. Enforce route-level and action-level RBAC guards: only `clinician_reviewer` or `admin` may resolve items in the human review queue; `auditor` is strictly read-only on operational/audit views.
3. Persist every auth denial, ingestion, screening batch/run, citation failure, and review decision to an append-only `audit_events` table chained via SHA-256 `previous_hash` -> `event_hash` within the same database transaction, failing closed (HTTP `503`) if audit persistence fails.

## Consequences
- Guarantees no un-audited screening verdict or review approval can commit.
- Clearly separates authentication/audit controls from regulatory claims (no HIPAA/FDA compliance claim).
