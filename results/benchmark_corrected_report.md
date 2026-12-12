# Benchmark Report: Separated Retrieval (A–E), Eligibility (F) & Complete Pipeline (G)

- **Generated At**: 2026-12-12T15:52:16.793264+00:00
- **Dataset Split**: `expanded_v2`
- **Label Provenance**: Independently authored from raw ClinicalTrials.gov API v2 protocol eligibility text with AI-assisted engineering verification; NOT reviewed by a licensed clinician.
- **Corpus Protocols**: 146
- **Evaluation Queries**: 90
- **Evaluated Patient-Trial Pairs**: 369
- **Embedding Provider**: `medcpt`
- **Selected Production Retrieval Mode for Config G**: `hybrid_adaptive`

## Metric Formulas
- `Recall@K = |Retrieved_K ∩ Relevant| / |Relevant|`
- `Precision@5 = |Retrieved_5 ∩ Relevant| / 5`
- `MRR = (1/N) * sum(1 / first_relevant_rank)`
- `Macro F1 = Mean F1 across {POTENTIALLY_ELIGIBLE, INELIGIBLE, INSUFFICIENT_EVIDENCE}`
- `False Eligibility Rate = FP(POTENTIALLY_ELIGIBLE) / Count(True != POTENTIALLY_ELIGIBLE)`
- `False Negative Rate = Count(Pred in {INELIGIBLE, NOT_RETRIEVED} & True == POTENTIALLY_ELIGIBLE) / Count(True == POTENTIALLY_ELIGIBLE)`
- `Abstention Accuracy = (TP_INSUFFICIENT + TN_INSUFFICIENT) / N_pairs`
- `Citation Correctness = Strict(version + chunk + exact char offsets) Verified / Screened Pairs`

## Comparative Results (Configurations A–G)

| Config | Scope | R@5 | R@10 | P@5 | MRR | Macro F1 | False Elig. | FNR (w/ Misses) | Abst. Acc (P/R) | Cit. Valid | Coverage | Rerank Trig. | P50 / P95 (ms) | RPS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A. BM25 (Retrieval Only) | retrieval | 0.596 | 0.752 | 0.249 | 0.638 | N/A | N/A | N/A | N/A | N/A | N/A | 0.000 | 12.3 / 19.1 | 82.5 |
| B. MedCPT Dense Retrieval (Retrieval Only) | retrieval | 0.533 | 0.748 | 0.224 | 0.564 | N/A | N/A | N/A | N/A | N/A | N/A | 0.000 | 76.8 / 118.7 | 13.6 |
| C. Hybrid Retrieval with RRF (Retrieval Only) | retrieval | 0.554 | 0.791 | 0.233 | 0.651 | N/A | N/A | N/A | N/A | N/A | N/A | 0.000 | 91.1 / 145.2 | 11.7 |
| D. Hybrid RRF + Cross-Encoder Reranking (Retrieval Only) | retrieval | 0.548 | 0.791 | 0.229 | 0.699 | N/A | N/A | N/A | N/A | N/A | N/A | 1.000 | 601.1 / 840.6 | 2.0 |
| E. Hybrid RRF + Adaptive Reranking (Retrieval Only) | retrieval | 0.557 | 0.791 | 0.233 | 0.649 | N/A | N/A | N/A | N/A | N/A | N/A | 0.644 | 551.1 / 754.0 | 2.6 |
| F. Deterministic Eligibility Validation (Isolated) | eligibility | N/A | N/A | N/A | N/A | 0.889 | 0.000 (0/330) | 0.000 (0/39) | 0.870 (0.774/0.774) | 1.000 | 1.000 | N/A | 2.0 / 11.4 | 229.7 |
| G. Complete Pipeline (hybrid_adaptive Top-10 + Deterministic) | complete_pipeline | 0.557 | 0.791 | 0.233 | 0.649 | 0.821 | 0.000 (0/330) | 0.000 (0/39) | 0.856 (0.949/0.528) | 1.000 | 0.732 | 0.644 | 551.3 / 733.2 | 2.6 |

## 95% Confidence Intervals

- **A. BM25 (Retrieval Only)**: R@5 CI95=(0.5167, 0.6704), MRR CI95=(0.5502, 0.7142)
- **B. MedCPT Dense Retrieval (Retrieval Only)**: R@5 CI95=(0.4648, 0.6019), MRR CI95=(0.4824, 0.642)
- **C. Hybrid Retrieval with RRF (Retrieval Only)**: R@5 CI95=(0.4852, 0.6204), MRR CI95=(0.5653, 0.7302)
- **D. Hybrid RRF + Cross-Encoder Reranking (Retrieval Only)**: R@5 CI95=(0.4741, 0.6167), MRR CI95=(0.6157, 0.7745)
- **E. Hybrid RRF + Adaptive Reranking (Retrieval Only)**: R@5 CI95=(0.4852, 0.6278), MRR CI95=(0.5652, 0.726)
- **F. Deterministic Eligibility Validation (Isolated)**: Macro F1 CI95=(0.8579, 0.9153), False Elig. Wilson CI95=(0.0, 0.0115), FNR Wilson CI95=(0.0, 0.0897)
- **G. Complete Pipeline (hybrid_adaptive Top-10 + Deterministic)**: R@5 CI95=(0.4852, 0.6278), MRR CI95=(0.5652, 0.726), Macro F1 CI95=(0.7865, 0.851), False Elig. Wilson CI95=(0.0, 0.0115), FNR Wilson CI95=(0.0, 0.0897)
