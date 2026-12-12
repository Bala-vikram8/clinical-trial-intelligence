# ADR 0004: Empirical Retrieval Strategy, Strict Evidence Spans, Auth Separation, and Tamper-Evident Audit Hardening

## Status
Accepted (Branch: `engineering_remediation`)

## Context
An independent technical review of the initial `main` baseline (`4d5e3e3`) identified 12 architectural, security, evaluation, and reproducibility gaps:
1. Retrieval evaluation and deterministic eligibility evaluation were conflated in `evaluation/benchmark.py` (missed eligible trials at retrieval did not penalize end-to-end screening F1/FNR).
2. Empty criteria sets or incomplete parsing could fall through to `POTENTIALLY_ELIGIBLE`.
3. Citation verification did not enforce exact chunk membership, protocol version ownership, or character-offset slice agreement.
4. `POST /api/v1/auth/token` permitted unauthenticated self-assignment of privileged roles (`admin`, `clinician_reviewer`) without environment separation.
5. `verify_explanation_grounding` checked only NCT IDs and missed fabricated clinical values or outcome contradictions.
6. Unconditional CPU Cross-Encoder reranking (`1503.7 ms` P50, `0.9 RPS`) imposed a `10x` latency tax over Hybrid RRF (`147.7 ms` P50).
7. Human review decisions lacked explicit state transitions, optimistic locking, claim ownership, and terminal overwrite protection.
8. Local PostgreSQL hash-chained `audit_events` rows lacked DB-layer append-only triggers and were inaccurately described as "immutable".
9. Frontend and Python builds lacked committed lockfiles (`package-lock.json` + `npm ci`, `requirements.lock`).
10. Automated tests did not include live MedCPT/Cross-Encoder integration tests or expanded CI gates.

## Decisions
1. **Separated Evaluation Architecture (Configs A–G)**: Decoupled Retrieval-Only (A–E), Isolated Deterministic Eligibility (F), and Complete End-to-End Screening Pipeline (G), explicitly counting unretrieved eligible/relevant trials as Complete Pipeline failures and persisting 738 prediction traces in `results/evaluation_predictions.jsonl`.
2. **Evidence-Based Retrieval & Reranking Policy**:
   - Benchmarked BM25 (A), MedCPT Dense (B), Hybrid RRF (C), Conventional Cross-Encoder (D, 500-char passages, `top_k=10`), and Adaptive Reranking (E, `margin=0.015`, `overlap>=2`, `top_k=8`) on the expanded 90-vignette / 369-pair dataset:
     - **Hybrid RRF (C)**: `R@10=0.791`, `MRR=0.651`, `P50=91.1 ms`, `11.7 RPS`.
     - **Conventional Cross-Encoder (D)**: `R@10=0.791`, `MRR=0.699` (`+0.048` over RRF), `P50=601.1 ms` (`2.5x` faster than baseline `1503.7 ms`, still `6.6x` slower than RRF), `2.0 RPS`.
     - **Adaptive Reranking (E)**: `R@5=0.557`, `R@10=0.791`, `MRR=0.649`, `64.4%` trigger rate, `P50=551.1 ms`, `2.6 RPS`.
   - **Decision**: Because Top-10 deterministic screening evaluates all 10 retrieved candidates regardless of rank-1 vs rank-2 ordering, **Hybrid RRF (`hybrid_rrf`, 91 ms P50, 11.7 RPS) is recommended for CPU batch screening**, while **Cross-Encoder (`hybrid_rerank`) and Adaptive Reranking (`hybrid_adaptive`) are retained as explicit selectable modes** for interactive top-1 clinician search (where `+0.048` MRR justifies ~600 ms latency) or GPU/ONNX deployments. Furthermore, Top-10 screening depth is mandatory over Top-5 because Top-5 sensitivity caused `13/39 (33.3%)` missed eligible trials (`Macro F1=0.669`) vs `0/39 (0.0%)` at Top-10 (`Macro F1=0.821`).
3. **Fail-Closed Eligibility & Exact Offset Citations**: Require `>= 1` verified clinical inclusion criterion, complete protocol parsing, and exact byte/character slice agreement (`chunk.text[c_start:c_end] == raw_eligibility_text[s_start:s_end] == quoted_text`) before permitting `POTENTIALLY_ELIGIBLE`.
4. **Strict Dev vs Production Authentication**: Retire `/api/v1/auth/token` (`403`), require server-bound dev persona credentials on `/api/v1/auth/dev-login` gated by `ENABLE_DEV_AUTH=true` and `APP_ENV != production`, and fail fast at startup if `APP_ENV=production` lacks Entra ID OIDC.
5. **Human Review State Machine & Optimistic Concurrency**: Enforce `PENDING -> IN_REVIEW -> {NEEDS_MORE_DATA | APPROVED_FOR_OUTREACH | DECLINED_INELIGIBLE}` with row locking (`FOR UPDATE`), mandatory `expected_version`, cross-reviewer claim protection (`403`), terminal overwrite blocking (`409`), and admin-only audited reopen.
6. **Tamper-Evident Audit Integrity**: Add monotonic `sequence_number`, `hash_version` (SHA-256 + optional HMAC-SHA256), and PostgreSQL `BEFORE UPDATE OR DELETE` trigger `trg_audit_events_append_only`, describing storage accurately as **tamper-evident append-only** until replicated to external WORM storage (Azure Immutable Blob Storage).

## Consequences
- Eliminates silent eligibility inflation, self-assigned admin tokens, review race conditions, and floating dependency builds.
- Preserves honest, realistic evaluation metrics showing both isolated parser accuracy (`0.889` F1) and true complete-pipeline retrieval impact (`0.821` F1 at Top-10, `0.669` at Top-5).
