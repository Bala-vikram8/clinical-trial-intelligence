# ADR 0002: Biomedical Embeddings with MedCPT Asymmetric Encoders and Cross-Encoder Reranking

## Status
Accepted

## Context
General-domain embedding models underperform on biomedical abbreviations (`eGFR`, `HbA1c`, `LVEF`, `NSCLC`, `HFpEF`), medication classes (`GLP-1 RA`, `SGLT2i`), and trial eligibility phrasing. At the same time, cross-encoder scoring across 100+ multi-chunk protocols per patient is computationally prohibitive without a fast bi-encoder + lexical first stage.

## Decision
1. Adopt **MedCPT** (`ncbi/MedCPT-Query-Encoder` for patient clinical summaries/queries and `ncbi/MedCPT-Article-Encoder` for protocol chunks) using CLS-token pooling and L2 normalization with 768-dimensional vectors stored in PostgreSQL `pgvector` with an HNSW cosine index.
2. Apply **Cross-Encoder reranking** (`ncbi/MedCPT-Cross-Encoder`) over the top-K RRF fused candidate pool (`K=15`) to refine trial-patient relevance ordering before deterministic validation.
3. Support deterministic model fallback verification only during explicit offline unit tests; in runtime/production screening (`REQUIRE_EMBEDDING_SERVICE=true`), embedding service failure fails closed with HTTP `503`.

## Consequences
- Preserves biomedical domain alignment while keeping query latency bounded via precomputed protocol chunk embeddings.
- Requires ~1.3 GB container memory headroom when both encoders and cross-encoder are loaded on CPU.
