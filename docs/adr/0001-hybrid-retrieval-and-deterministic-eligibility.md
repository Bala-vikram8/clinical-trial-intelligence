# ADR 0001: Hybrid Retrieval Combined with Deterministic Tri-State Eligibility Validation

## Status
Accepted

## Context
Clinical trial matching requires finding relevant candidate protocols from noisy, heterogeneous clinical narratives and evaluating strict clinical inclusion and exclusion rules. Pure lexical search (BM25) misses clinical synonyms (`A1c` vs `glycated hemoglobin`), while pure dense retrieval misses exact trial identifiers, drug names, or numeric thresholds. Furthermore, using an LLM alone to decide eligibility introduces stochastic errors on numerical boundaries, unit conversions, clinical negation, and missing laboratory history.

## Decision
1. Use a two-stage retrieval pipeline combining **BM25** lexical retrieval and **MedCPT** dense semantic retrieval over `pgvector`, fused via **Reciprocal Rank Fusion (RRF, k=60)**, followed by **Transformer Cross-Encoder reranking**.
2. Decouple candidate retrieval from eligibility verification by implementing a **deterministic tri-state eligibility AST engine** (`MET`, `NOT_MET`, `UNKNOWN`, `UNSUPPORTED`) governed by Kleene three-valued Boolean logic.
3. Enforce strict safety invariants: missing data never converts to a confirmed negative finding, and unparsed/unsupported mandatory criteria automatically route to `INSUFFICIENT_EVIDENCE` and the human review queue.

## Consequences
- Increases transparency and auditability: every screening verdict includes criterion-level inputs, normalized units, and verbatim chunk citations.
- Prevents generative hallucinations from affecting eligibility status.
- Requires maintaining synonym mappings and parser test suites as new trial criteria phrasing patterns appear.
