"""Evaluation harness cleanly separating Retrieval (A-E), Deterministic Eligibility (F),
and Complete End-to-End Screening Pipeline (G).

Configurations:
A. BM25 (Retrieval Only)
B. MedCPT Dense Retrieval (Retrieval Only)
C. Hybrid Retrieval with RRF (Retrieval Only)
D. Hybrid Retrieval with Cross-Encoder Reranking (Retrieval Only)
E. Hybrid Retrieval with Adaptive Reranking (Retrieval Only)
F. Deterministic Eligibility Validation (Isolated on adjudicated pairs)
G. Complete Retrieval + Eligibility Screening Pipeline (missed eligible trials count as failures)
"""
from __future__ import annotations

import math
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.db.models import EligibilityCriterion, Protocol, ProtocolChunk, ProtocolVersion
from app.services.eligibility_engine import screen_patient_against_protocol
from app.services.patient_normalizer import normalize_patient_profile
from app.services.retrieval import trial_retriever
from sqlalchemy import select
from sqlalchemy.orm import Session

OUTCOMES = ["POTENTIALLY_ELIGIBLE", "INELIGIBLE", "INSUFFICIENT_EVIDENCE"]


def bootstrap_ci(values: list[float], n_boot: int = 1000, seed: int = 42) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    if len(values) == 1:
        v = round(values[0], 4)
        return (v, v)
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(n_boot):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    low = means[int(0.025 * n_boot)]
    high = means[int(0.975 * n_boot)]
    return (round(low, 4), round(high, 4))


def bootstrap_macro_f1_ci(
    y_true: list[str],
    y_pred: list[str],
    n_boot: int = 1000,
    seed: int = 42,
) -> tuple[float, float]:
    if not y_true:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(y_true)
    scores: list[float] = []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        f1s: list[float] = []
        for cls in OUTCOMES:
            tp = sum(1 for i in idxs if y_true[i] == cls and y_pred[i] == cls)
            fp = sum(1 for i in idxs if y_true[i] != cls and y_pred[i] == cls)
            fn = sum(1 for i in idxs if y_true[i] == cls and y_pred[i] != cls)
            p_val = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            r_val = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1s.append((2 * p_val * r_val / (p_val + r_val)) if (p_val + r_val) > 0 else 0.0)
        scores.append(sum(f1s) / len(OUTCOMES))
    scores.sort()
    return (round(scores[int(0.025 * n_boot)], 4), round(scores[int(0.975 * n_boot)], 4))


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total == 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[int(idx)], 2)
    w = idx - lo
    return round(sorted_vals[lo] * (1.0 - w) + sorted_vals[hi] * w, 2)


@dataclass
class SystemConfig:
    system_id: str
    label: str
    eval_scope: str  # retrieval | eligibility | complete_pipeline
    retrieval_mode: str  # bm25 | dense | hybrid_rrf | hybrid_rerank | hybrid_adaptive | none
    pipeline_top_k: int = 10


CONFIGS_A_TO_G: list[SystemConfig] = [
    SystemConfig("A", "A. BM25 (Retrieval Only)", "retrieval", "bm25", 10),
    SystemConfig("B", "B. MedCPT Dense Retrieval (Retrieval Only)", "retrieval", "dense", 10),
    SystemConfig("C", "C. Hybrid Retrieval with RRF (Retrieval Only)", "retrieval", "hybrid_rrf", 10),
    SystemConfig("D", "D. Hybrid RRF + Cross-Encoder Reranking (Retrieval Only)", "retrieval", "hybrid_rerank", 10),
    SystemConfig("E", "E. Hybrid RRF + Adaptive Reranking (Retrieval Only)", "retrieval", "hybrid_adaptive", 10),
    SystemConfig("F", "F. Deterministic Eligibility Validation (Isolated)", "eligibility", "none", 10),
    SystemConfig("G", "G. Complete Retrieval + Eligibility Pipeline", "complete_pipeline", "hybrid_adaptive", 10),
]

SYSTEMS = CONFIGS_A_TO_G


def _compute_classification_metrics(
    y_true: list[str],
    y_pred: list[str],
    *,
    missed_eligible_retrieval: int,
    missed_relevant_retrieval: int,
    citation_valid_count: int,
    citation_total: int,
    semantic_correct_count: int,
    covered_count: int,
) -> dict[str, Any]:
    total_pairs = len(y_true)
    per_class: dict[str, dict[str, Any]] = {}
    f1s: list[float] = []
    precisions: list[float] = []
    recalls: list[float] = []

    for cls in OUTCOMES:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p == cls)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != cls and p == cls)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p != cls)
        support = sum(1 for t in y_true if t == cls)
        p_val = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r_val = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1_val = (2 * p_val * r_val / (p_val + r_val)) if (p_val + r_val) > 0 else 0.0
        precisions.append(p_val)
        recalls.append(r_val)
        f1s.append(f1_val)
        per_class[cls] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "support": support,
            "precision": round(p_val, 4),
            "recall": round(r_val, 4),
            "f1": round(f1_val, 4),
        }

    macro_p = sum(precisions) / len(OUTCOMES)
    macro_r = sum(recalls) / len(OUTCOMES)
    macro_f1 = sum(f1s) / len(OUTCOMES)

    # False Eligibility Classification Rate: predicting POTENTIALLY_ELIGIBLE when truth != POTENTIALLY_ELIGIBLE
    non_elig_true = sum(1 for t in y_true if t != "POTENTIALLY_ELIGIBLE")
    false_elig_num = sum(
        1 for t, p in zip(y_true, y_pred) if t != "POTENTIALLY_ELIGIBLE" and p == "POTENTIALLY_ELIGIBLE"
    )
    false_elig_rate = (false_elig_num / non_elig_true) if non_elig_true > 0 else 0.0

    # False Negative Rate: ANY POTENTIALLY_ELIGIBLE trial not predicted POTENTIALLY_ELIGIBLE
    # (explicitly includes missed retrieval trials in Complete Pipeline G AND INELIGIBLE / over-abstention misses)
    elig_true = sum(1 for t in y_true if t == "POTENTIALLY_ELIGIBLE")
    fn_hard_num = sum(
        1 for t, p in zip(y_true, y_pred) if t == "POTENTIALLY_ELIGIBLE" and p in {"INELIGIBLE", "NOT_RETRIEVED"}
    )
    fn_all_num = sum(
        1 for t, p in zip(y_true, y_pred) if t == "POTENTIALLY_ELIGIBLE" and p != "POTENTIALLY_ELIGIBLE"
    )
    fnr_hard = (fn_hard_num / elig_true) if elig_true > 0 else 0.0
    fnr_all = (fn_all_num / elig_true) if elig_true > 0 else 0.0

    # Abstention accuracy, precision, and recall
    tp_abst = sum(1 for t, p in zip(y_true, y_pred) if t == "INSUFFICIENT_EVIDENCE" and p == "INSUFFICIENT_EVIDENCE")
    tn_abst = sum(1 for t, p in zip(y_true, y_pred) if t != "INSUFFICIENT_EVIDENCE" and p != "INSUFFICIENT_EVIDENCE")
    abst_acc = ((tp_abst + tn_abst) / total_pairs) if total_pairs > 0 else 0.0

    return {
        "eligibility_precision": round(macro_p, 4),
        "eligibility_recall": round(macro_r, 4),
        "eligibility_f1": round(macro_f1, 4),
        "macro_f1_ci95": bootstrap_macro_f1_ci(y_true, y_pred),
        "per_class": per_class,
        "false_eligibility_rate": round(false_elig_rate, 4),
        "false_eligibility_numerator_denominator": f"{false_elig_num}/{non_elig_true}",
        "false_eligibility_ci95": wilson_ci(false_elig_num, non_elig_true),
        "false_negative_rate": round(fnr_hard, 4),
        "false_negative_numerator_denominator": f"{fn_hard_num}/{elig_true}",
        "false_negative_ci95": wilson_ci(fn_hard_num, elig_true),
        "false_negative_rate_including_over_abstention": round(fnr_all, 4),
        "false_negative_all_numerator_denominator": f"{fn_all_num}/{elig_true}",
        "missed_eligible_due_to_retrieval": missed_eligible_retrieval,
        "missed_eligible_numerator_denominator": f"{missed_eligible_retrieval}/{elig_true}",
        "missed_relevant_due_to_retrieval": missed_relevant_retrieval,
        "abstention_accuracy": round(abst_acc, 4),
        "abstention_accuracy_ci95": wilson_ci(tp_abst + tn_abst, total_pairs),
        "abstention_precision": per_class["INSUFFICIENT_EVIDENCE"]["precision"],
        "abstention_recall": per_class["INSUFFICIENT_EVIDENCE"]["recall"],
        "citation_validity": round(citation_valid_count / max(1, citation_total), 4),
        "citation_numerator_denominator": f"{citation_valid_count}/{citation_total}",
        "semantic_correctness": round(semantic_correct_count / max(1, total_pairs), 4),
        "answer_coverage": round(covered_count / max(1, total_pairs), 4),
    }


def evaluate_system(
    db: Session,
    *,
    sys_cfg: SystemConfig,
    cases: list[dict[str, Any]],
    settings: Settings,
    collect_predictions: bool = False,
) -> dict[str, Any]:
    recall5_vals: list[float] = []
    recall10_vals: list[float] = []
    prec5_vals: list[float] = []
    mrr_vals: list[float] = []
    latencies_ms: list[float] = []
    reranker_triggered_count = 0

    y_true: list[str] = []
    y_pred: list[str] = []
    y_pred_top5: list[str] = []
    missed_eligible_top10 = 0
    missed_relevant_top10 = 0
    missed_eligible_top5 = 0
    missed_relevant_top5 = 0
    citation_valid_count = 0
    citation_total = 0
    semantic_correct_count = 0
    covered_count = 0
    total_pairs = 0
    predictions_trace: list[dict[str, Any]] = []

    # Preload active protocol versions, criteria, and chunks for fast deterministic evaluation
    pv_rows = db.execute(
        select(ProtocolVersion, Protocol.nct_id)
        .join(Protocol, ProtocolVersion.protocol_id == Protocol.id)
        .where(ProtocolVersion.is_active.is_(True))
    ).all()
    pv_by_nct = {row.nct_id: row.ProtocolVersion for row in pv_rows}
    criteria_cache: dict[Any, list[EligibilityCriterion]] = {}
    chunks_cache: dict[Any, list[ProtocolChunk]] = {}

    def _get_protocol_artifacts(pv: ProtocolVersion) -> tuple[list[EligibilityCriterion], list[ProtocolChunk]]:
        if pv.id not in criteria_cache:
            criteria_cache[pv.id] = list(
                db.execute(
                    select(EligibilityCriterion)
                    .where(EligibilityCriterion.protocol_version_id == pv.id)
                    .order_by(EligibilityCriterion.criterion_index.asc())
                )
                .scalars()
                .all()
            )
            chunks_cache[pv.id] = list(
                db.execute(
                    select(ProtocolChunk)
                    .where(ProtocolChunk.protocol_version_id == pv.id)
                    .order_by(ProtocolChunk.chunk_index.asc())
                )
                .scalars()
                .all()
            )
        return criteria_cache[pv.id], chunks_cache[pv.id]

    for case in cases:
        raw_patient = case["patient"]
        norm_patient = normalize_patient_profile(raw_patient)
        query = norm_patient["query_summary"]
        lexical_query = norm_patient.get("lexical_query")
        gold_ncts = {n.upper() for n in case.get("relevant_nct_ids", [])}

        t0 = time.perf_counter()
        rank_map: dict[str, int] = {}
        retrieved_ncts: list[str] = []

        if sys_cfg.eval_scope in {"retrieval", "complete_pipeline"}:
            cands = trial_retriever.search(
                db,
                query=query,
                lexical_query=lexical_query,
                mode=sys_cfg.retrieval_mode,
                top_k=max(10, sys_cfg.pipeline_top_k),
                settings=settings,
            )
            if any(c.reranker_invoked for c in cands):
                reranker_triggered_count += 1
            retrieved_ncts = [c.nct_id.upper() for c in cands]
            rank_map = {n: idx + 1 for idx, n in enumerate(retrieved_ncts)}

            top5 = set(retrieved_ncts[:5])
            top10 = set(retrieved_ncts[:10])
            if gold_ncts:
                recall5_vals.append(len(top5 & gold_ncts) / len(gold_ncts))
                recall10_vals.append(len(top10 & gold_ncts) / len(gold_ncts))
                prec5_vals.append(len(top5 & gold_ncts) / 5.0)
                rr = 0.0
                for idx, nct in enumerate(retrieved_ncts[:10], start=1):
                    if nct in gold_ncts:
                        rr = 1.0 / idx
                        break
                mrr_vals.append(rr)

        if sys_cfg.eval_scope in {"eligibility", "complete_pipeline"}:
            for pair in case["pairs"]:
                nct_id = pair["nct_id"].upper()
                expected = pair["expected_outcome"]
                is_relevant = bool(pair.get("is_relevant_trial", nct_id in gold_ncts or expected != "INELIGIBLE"))
                pv = pv_by_nct.get(nct_id)
                if pv is None:
                    continue

                total_pairs += 1
                criteria_rows, chunk_rows = _get_protocol_artifacts(pv)
                rank = rank_map.get(nct_id)
                retrieved_in_k = (rank is not None) and (rank <= sys_cfg.pipeline_top_k)
                retrieved_in_5 = (rank is not None) and (rank <= 5)

                if sys_cfg.eval_scope == "eligibility":
                    res = screen_patient_against_protocol(
                        normalized_patient=norm_patient,
                        nct_id=nct_id,
                        protocol_version_id=pv.id,
                        raw_eligibility_text=pv.raw_eligibility_text,
                        sex_constraint=pv.sex,
                        min_age_years=pv.minimum_age_years,
                        max_age_years=pv.maximum_age_years,
                        criteria_rows=criteria_rows,
                        chunks_rows=chunk_rows,
                    )
                    pred = res.outcome
                    cit_ok = res.citation_verified and (len(res.citations) > 0 or len(res.criterion_results) == 0)
                    sem_ok = (pred == expected) and cit_ok
                    covered_count += 1
                    citation_total += 1
                    if cit_ok:
                        citation_valid_count += 1
                    if sem_ok:
                        semantic_correct_count += 1
                    y_true.append(expected)
                    y_pred.append(pred)
                    if collect_predictions:
                        predictions_trace.append(
                            {
                                "config_id": sys_cfg.system_id,
                                "case_id": case.get("case_id"),
                                "nct_id": nct_id,
                                "domain": case.get("domain"),
                                "challenge_tags": pair.get("challenge_tags", []),
                                "is_relevant_trial": is_relevant,
                                "expected_outcome": expected,
                                "predicted_outcome": pred,
                                "retrieved_rank": None,
                                "citation_verified": cit_ok,
                                "requires_human_review": res.requires_human_review,
                                "review_reasons": res.review_reasons,
                            }
                        )
                else:
                    # Complete Pipeline G: ONLY trials retrieved within pipeline_top_k are screened!
                    # Missed eligible (and missed relevant) trials count as complete pipeline failures.
                    if retrieved_in_k:
                        res = screen_patient_against_protocol(
                            normalized_patient=norm_patient,
                            nct_id=nct_id,
                            protocol_version_id=pv.id,
                            raw_eligibility_text=pv.raw_eligibility_text,
                            sex_constraint=pv.sex,
                            min_age_years=pv.minimum_age_years,
                            max_age_years=pv.maximum_age_years,
                            criteria_rows=criteria_rows,
                            chunks_rows=chunk_rows,
                        )
                        pred = res.outcome
                        cit_ok = res.citation_verified and len(res.citations) > 0
                        citation_total += 1
                        if cit_ok:
                            citation_valid_count += 1
                        covered_count += 1
                        sem_ok = (pred == expected) and cit_ok
                        if sem_ok:
                            semantic_correct_count += 1
                        pred5 = pred if retrieved_in_5 else ("INELIGIBLE" if (expected == "INELIGIBLE" and not is_relevant) else "NOT_RETRIEVED")
                        if not retrieved_in_5:
                            if expected == "POTENTIALLY_ELIGIBLE":
                                missed_eligible_top5 += 1
                            if is_relevant:
                                missed_relevant_top5 += 1
                        rev_reasons = res.review_reasons
                    else:
                        # Trial missed by retrieval stage
                        cit_ok = False
                        rev_reasons = ["NOT_RETRIEVED_IN_TOP_K"]
                        if expected == "INELIGIBLE" and not is_relevant:
                            # Cross-domain irrelevant distractor properly excluded by retrieval
                            pred = "INELIGIBLE"
                            pred5 = "INELIGIBLE"
                            covered_count += 1
                            semantic_correct_count += 1
                        else:
                            # Missed relevant / eligible trial -> explicit pipeline failure!
                            pred = "NOT_RETRIEVED"
                            pred5 = "NOT_RETRIEVED"
                            if expected == "POTENTIALLY_ELIGIBLE":
                                missed_eligible_top10 += 1
                                missed_eligible_top5 += 1
                            if is_relevant:
                                missed_relevant_top10 += 1
                                missed_relevant_top5 += 1

                    y_true.append(expected)
                    y_pred.append(pred)
                    y_pred_top5.append(pred5)
                    if collect_predictions:
                        predictions_trace.append(
                            {
                                "config_id": sys_cfg.system_id,
                                "case_id": case.get("case_id"),
                                "nct_id": nct_id,
                                "domain": case.get("domain"),
                                "challenge_tags": pair.get("challenge_tags", []),
                                "is_relevant_trial": is_relevant,
                                "expected_outcome": expected,
                                "predicted_outcome": pred,
                                "predicted_outcome_top5": pred5,
                                "retrieved_in_top10": retrieved_in_k,
                                "retrieved_in_top5": retrieved_in_5,
                                "retrieved_rank": rank,
                                "citation_verified": cit_ok if retrieved_in_k else None,
                                "review_reasons": rev_reasons,
                            }
                        )

        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    sorted_lat = sorted(latencies_ms)
    p50_ms = _percentile(sorted_lat, 0.50)
    p95_ms = _percentile(sorted_lat, 0.95)

    # Concurrent throughput measurement (4 worker threads over up to 16 query samples)
    sample_cases = cases[:16]
    throughput_rps = 0.0
    if sample_cases:
        from app.db.session import SessionLocal

        if sys_cfg.eval_scope in {"retrieval", "complete_pipeline"}:
            sample_queries = [
                (
                    normalize_patient_profile(c["patient"])["query_summary"],
                    normalize_patient_profile(c["patient"]).get("lexical_query"),
                )
                for c in sample_cases
            ]

            def _worker_ret(qp: tuple[str, str | None]) -> None:
                with SessionLocal() as thread_db:
                    trial_retriever.search(
                        thread_db,
                        query=qp[0],
                        lexical_query=qp[1],
                        mode=sys_cfg.retrieval_mode,
                        top_k=sys_cfg.pipeline_top_k,
                        settings=settings,
                    )

            t_conc = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(_worker_ret, sample_queries))
            conc_elapsed = max(0.001, time.perf_counter() - t_conc)
            throughput_rps = round(len(sample_queries) / conc_elapsed, 2)
        else:
            # Isolated deterministic eligibility throughput
            sample_pairs: list[tuple[dict[str, Any], str]] = []
            for c in sample_cases:
                np_c = normalize_patient_profile(c["patient"])
                for pair in c["pairs"][:2]:
                    sample_pairs.append((np_c, pair["nct_id"].upper()))
            sample_pairs = sample_pairs[:24]

            def _worker_elig(item: tuple[dict[str, Any], str]) -> None:
                np_c, nct_i = item
                pv_i = pv_by_nct.get(nct_i)
                if pv_i is None:
                    return
                with SessionLocal() as thread_db:
                    crits = list(
                        thread_db.execute(
                            select(EligibilityCriterion).where(EligibilityCriterion.protocol_version_id == pv_i.id)
                        )
                        .scalars()
                        .all()
                    )
                    chks = list(
                        thread_db.execute(
                            select(ProtocolChunk).where(ProtocolChunk.protocol_version_id == pv_i.id)
                        )
                        .scalars()
                        .all()
                    )
                    screen_patient_against_protocol(
                        normalized_patient=np_c,
                        nct_id=nct_i,
                        protocol_version_id=pv_i.id,
                        raw_eligibility_text=pv_i.raw_eligibility_text,
                        sex_constraint=pv_i.sex,
                        min_age_years=pv_i.minimum_age_years,
                        max_age_years=pv_i.maximum_age_years,
                        criteria_rows=crits,
                        chunks_rows=chks,
                    )

            t_conc = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(_worker_elig, sample_pairs))
            conc_elapsed = max(0.001, time.perf_counter() - t_conc)
            throughput_rps = round(len(sample_pairs) / conc_elapsed, 2)

    out: dict[str, Any] = {
        "system_id": sys_cfg.system_id,
        "label": sys_cfg.label,
        "eval_scope": sys_cfg.eval_scope,
        "retrieval_mode": sys_cfg.retrieval_mode,
        "pipeline_top_k": sys_cfg.pipeline_top_k if sys_cfg.eval_scope == "complete_pipeline" else None,
        "sample_sizes": {"queries": len(cases), "pairs": total_pairs if total_pairs else sum(len(c["pairs"]) for c in cases)},
        "recall_at_5": round(sum(recall5_vals) / len(recall5_vals), 4) if recall5_vals else None,
        "recall_at_5_ci95": bootstrap_ci(recall5_vals) if recall5_vals else None,
        "recall_at_10": round(sum(recall10_vals) / len(recall10_vals), 4) if recall10_vals else None,
        "recall_at_10_ci95": bootstrap_ci(recall10_vals) if recall10_vals else None,
        "precision_at_5": round(sum(prec5_vals) / len(prec5_vals), 4) if prec5_vals else None,
        "precision_at_5_ci95": bootstrap_ci(prec5_vals) if prec5_vals else None,
        "mrr": round(sum(mrr_vals) / len(mrr_vals), 4) if mrr_vals else None,
        "mrr_ci95": bootstrap_ci(mrr_vals) if mrr_vals else None,
        "reranker_trigger_rate": round(reranker_triggered_count / max(1, len(cases)), 4)
        if sys_cfg.eval_scope in {"retrieval", "complete_pipeline"}
        else None,
        "p50_latency_ms": p50_ms,
        "p95_latency_ms": p95_ms,
        "concurrent_throughput_rps": throughput_rps,
    }

    if sys_cfg.eval_scope in {"eligibility", "complete_pipeline"}:
        cls_metrics = _compute_classification_metrics(
            y_true,
            y_pred,
            missed_eligible_retrieval=missed_eligible_top10,
            missed_relevant_retrieval=missed_relevant_top10,
            citation_valid_count=citation_valid_count,
            citation_total=citation_total,
            semantic_correct_count=semantic_correct_count,
            covered_count=covered_count,
        )
        out.update(cls_metrics)
        if sys_cfg.eval_scope == "complete_pipeline":
            top5_metrics = _compute_classification_metrics(
                y_true,
                y_pred_top5,
                missed_eligible_retrieval=missed_eligible_top5,
                missed_relevant_retrieval=missed_relevant_top5,
                citation_valid_count=citation_valid_count,
                citation_total=citation_total,
                semantic_correct_count=semantic_correct_count,
                covered_count=sum(1 for p in y_pred_top5 if p != "NOT_RETRIEVED"),
            )
            out["complete_pipeline_top5_sensitivity"] = {
                "eligibility_f1": top5_metrics["eligibility_f1"],
                "false_negative_rate": top5_metrics["false_negative_rate"],
                "false_negative_numerator_denominator": top5_metrics["false_negative_numerator_denominator"],
                "missed_eligible_due_to_retrieval": missed_eligible_top5,
                "missed_eligible_numerator_denominator": top5_metrics["missed_eligible_numerator_denominator"],
                "answer_coverage": top5_metrics["answer_coverage"],
            }
    else:
        out.update(
            {
                "eligibility_precision": None,
                "eligibility_recall": None,
                "eligibility_f1": None,
                "macro_f1_ci95": None,
                "per_class": None,
                "false_eligibility_rate": None,
                "false_eligibility_numerator_denominator": None,
                "false_eligibility_ci95": None,
                "false_negative_rate": None,
                "false_negative_numerator_denominator": None,
                "false_negative_ci95": None,
                "missed_eligible_due_to_retrieval": None,
                "abstention_accuracy": None,
                "abstention_precision": None,
                "abstention_recall": None,
                "citation_validity": None,
                "semantic_correctness": None,
                "answer_coverage": None,
            }
        )

    if collect_predictions:
        out["_predictions_trace"] = predictions_trace

    return out
