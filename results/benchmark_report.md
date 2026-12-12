# Benchmark Report: Retrieval & Eligibility Evaluation (Systems A–E)

- **Generated At**: 2026-12-12T10:57:20.240061+00:00
- **Dataset Split**: `test`
- **Corpus Protocols**: 141
- **Evaluation Queries**: 30
- **Evaluated Patient-Trial Pairs**: 49
- **Embedding Provider**: `medcpt`

## Metric Formulas
- `Recall@K = |Retrieved_K ∩ Relevant| / |Relevant|`
- `Precision@5 = |Retrieved_5 ∩ Relevant| / 5`
- `MRR = (1/N) * sum(1 / first_relevant_rank)`
- `Eligibility F1 = Macro-F1 across {POTENTIALLY_ELIGIBLE, INELIGIBLE, INSUFFICIENT_EVIDENCE}`
- `False Eligibility Rate = FP(POTENTIALLY_ELIGIBLE) / Count(True != POTENTIALLY_ELIGIBLE)`
- `False Negative Rate = Count(Pred=INELIGIBLE & True=POTENTIALLY_ELIGIBLE) / Count(True=POTENTIALLY_ELIGIBLE)`

## Comparative Results

| System | R@5 | R@10 | P@5 | MRR | Elig. P | Elig. R | Elig. F1 | False Elig. Rate | FNR | Abst. P / R | Cit. Valid | Coverage | P50 / P95 (ms) | RPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A. BM25 Retrieval (Lexical Baseline) | 0.750 | 0.900 | 0.213 | 0.596 | 0.333 | 0.474 | 0.365 | 0.528 (19/36) | 0.077 (1/13) | 0.000 / 0.000 | 1.000 | 1.000 | 12.8 / 39.5 | 77.1 |
| B. Dense Semantic Retrieval (MedCPT) | 0.733 | 0.883 | 0.213 | 0.625 | 0.311 | 0.423 | 0.335 | 0.583 (21/36) | 0.231 (3/13) | 0.000 / 0.000 | 1.000 | 1.000 | 158.5 / 371.0 | 9.5 |
| C. Hybrid Retrieval (BM25 + MedCPT RRF) | 0.767 | 0.933 | 0.220 | 0.710 | 0.322 | 0.449 | 0.350 | 0.556 (20/36) | 0.154 (2/13) | 0.000 / 0.000 | 1.000 | 1.000 | 147.7 / 279.7 | 8.6 |
| D. Hybrid RRF + Cross-Encoder Reranking | 0.767 | 0.900 | 0.220 | 0.728 | 0.322 | 0.449 | 0.350 | 0.556 (20/36) | 0.154 (2/13) | 0.000 / 0.000 | 1.000 | 1.000 | 1503.7 / 2236.6 | 0.9 |
| E. Hybrid + Reranking + Deterministic Eligibility | 0.767 | 0.900 | 0.220 | 0.728 | 0.978 | 0.985 | 0.981 | 0.000 (0/36) | 0.000 (0/13) | 0.933 / 1.000 | 1.000 | 1.000 | 1487.8 / 1950.5 | 0.9 |

## 95% Confidence Intervals

- **A. BM25 Retrieval (Lexical Baseline)**: R@5 CI95=(0.6, 0.8667), MRR CI95=(0.4633, 0.7344), False Elig. Wilson CI95=(0.3701, 0.6801)
- **B. Dense Semantic Retrieval (MedCPT)**: R@5 CI95=(0.6, 0.8667), MRR CI95=(0.4833, 0.7611), False Elig. Wilson CI95=(0.422, 0.7286)
- **C. Hybrid Retrieval (BM25 + MedCPT RRF)**: R@5 CI95=(0.6333, 0.8833), MRR CI95=(0.5853, 0.8367), False Elig. Wilson CI95=(0.3958, 0.7046)
- **D. Hybrid RRF + Cross-Encoder Reranking**: R@5 CI95=(0.65, 0.8833), MRR CI95=(0.5897, 0.85), False Elig. Wilson CI95=(0.3958, 0.7046)
- **E. Hybrid + Reranking + Deterministic Eligibility**: R@5 CI95=(0.65, 0.8833), MRR CI95=(0.5897, 0.85), False Elig. Wilson CI95=(0.0, 0.0964)
