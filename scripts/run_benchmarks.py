"""Run comparative evaluation benchmark (Configurations A through G) and persist results.

Preserves original results/benchmark_test.json untouched; writes corrected A-G evaluation outputs
to results/benchmark_corrected.json and results/evaluation_predictions.jsonl.
"""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.models import EvaluationRun, Protocol  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402

from evaluation.benchmark import CONFIGS_A_TO_G, SystemConfig, evaluate_system  # noqa: E402


def load_adjudication_cases(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            cases.append(json.loads(stripped))
    return cases


def _fmt(val: Any, digits: int = 3) -> str:
    if val is None:
        return "N/A"
    if isinstance(val, float):
        return f"{val:.{digits}f}"
    return str(val)


def render_markdown_report(payload: dict[str, Any]) -> str:
    lines = [
        "# Benchmark Report: Separated Retrieval (A–E), Eligibility (F) & Complete Pipeline (G)",
        "",
        f"- **Generated At**: {payload['generated_at']}",
        f"- **Dataset Split**: `{payload['dataset_split']}`",
        f"- **Label Provenance**: {payload.get('label_provenance', 'Independently authored from raw CT.gov protocol text (not clinician-signed)')}",
        f"- **Corpus Protocols**: {payload['corpus_protocol_count']}",
        f"- **Evaluation Queries**: {payload['query_count']}",
        f"- **Evaluated Patient-Trial Pairs**: {payload['pair_count']}",
        f"- **Embedding Provider**: `{payload['embedding_provider']}`",
        f"- **Selected Production Retrieval Mode for Config G**: `{payload.get('complete_pipeline_retrieval_mode', 'hybrid_adaptive')}`",
        "",
        "## Metric Formulas",
        "- `Recall@K = |Retrieved_K ∩ Relevant| / |Relevant|`",
        "- `Precision@5 = |Retrieved_5 ∩ Relevant| / 5`",
        "- `MRR = (1/N) * sum(1 / first_relevant_rank)`",
        "- `Macro F1 = Mean F1 across {POTENTIALLY_ELIGIBLE, INELIGIBLE, INSUFFICIENT_EVIDENCE}`",
        "- `False Eligibility Rate = FP(POTENTIALLY_ELIGIBLE) / Count(True != POTENTIALLY_ELIGIBLE)`",
        "- `False Negative Rate = Count(Pred in {INELIGIBLE, NOT_RETRIEVED} & True == POTENTIALLY_ELIGIBLE) / Count(True == POTENTIALLY_ELIGIBLE)`",
        "- `Abstention Accuracy = (TP_INSUFFICIENT + TN_INSUFFICIENT) / N_pairs`",
        "- `Citation Correctness = Strict(version + chunk + exact char offsets) Verified / Screened Pairs`",
        "",
        "## Comparative Results (Configurations A–G)",
        "",
        "| Config | Scope | R@5 | R@10 | P@5 | MRR | Macro F1 | False Elig. | FNR (w/ Misses) | Abst. Acc (P/R) | Cit. Valid | Coverage | Rerank Trig. | P50 / P95 (ms) | RPS |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in payload["systems"]:
        fe = (
            f"{s['false_eligibility_rate']:.3f} ({s['false_eligibility_numerator_denominator']})"
            if s["false_eligibility_rate"] is not None
            else "N/A"
        )
        fnr = (
            f"{s['false_negative_rate']:.3f} ({s['false_negative_numerator_denominator']})"
            if s["false_negative_rate"] is not None
            else "N/A"
        )
        abst = (
            f"{s['abstention_accuracy']:.3f} ({s['abstention_precision']:.3f}/{s['abstention_recall']:.3f})"
            if s["abstention_accuracy"] is not None
            else "N/A"
        )
        lines.append(
            f"| {s['label']} | {s['eval_scope']} | {_fmt(s['recall_at_5'])} | {_fmt(s['recall_at_10'])} | "
            f"{_fmt(s['precision_at_5'])} | {_fmt(s['mrr'])} | {_fmt(s['eligibility_f1'])} | {fe} | {fnr} | "
            f"{abst} | {_fmt(s['citation_validity'])} | {_fmt(s['answer_coverage'])} | "
            f"{_fmt(s['reranker_trigger_rate'])} | {s['p50_latency_ms']:.1f} / {s['p95_latency_ms']:.1f} | "
            f"{s['concurrent_throughput_rps']:.1f} |"
        )
    lines.extend(["", "## 95% Confidence Intervals", ""])
    for s in payload["systems"]:
        parts = []
        if s.get("recall_at_5_ci95"):
            parts.append(f"R@5 CI95={s['recall_at_5_ci95']}")
        if s.get("mrr_ci95"):
            parts.append(f"MRR CI95={s['mrr_ci95']}")
        if s.get("macro_f1_ci95"):
            parts.append(f"Macro F1 CI95={s['macro_f1_ci95']}")
        if s.get("false_eligibility_ci95"):
            parts.append(f"False Elig. Wilson CI95={s['false_eligibility_ci95']}")
        if s.get("false_negative_ci95"):
            parts.append(f"FNR Wilson CI95={s['false_negative_ci95']}")
        lines.append(f"- **{s['label']}**: {', '.join(parts)}")
    return "\n".join(lines) + "\n"


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "expanded_v2"
    out_prefix = sys.argv[2] if len(sys.argv) > 2 else "benchmark_corrected"
    gt_candidates = [
        ROOT / "evaluation" / "ground_truth" / f"{split}_adjudication.jsonl",
        ROOT / "evaluation" / "ground_truth" / f"{split}.jsonl",
        ROOT / "evaluation" / "ground_truth" / "expanded_adjudication_v2.jsonl" if split == "expanded_v2" else ROOT / "evaluation" / "ground_truth" / f"{split}.jsonl",
    ]
    gt_path = next((p for p in gt_candidates if p.exists()), gt_candidates[0])
    if not gt_path.exists():
        raise FileNotFoundError(f"Ground truth file not found: {gt_path}")

    cases = load_adjudication_cases(gt_path)
    pair_count = sum(len(c["pairs"]) for c in cases)
    settings = get_settings()

    all_predictions: list[dict[str, Any]] = []

    with SessionLocal() as db:
        corpus_count = len(db.query(Protocol.id).all())
        sys_results: list[dict[str, Any]] = []

        # Run A-E first so Config G can be confirmed against measured retrieval tradeoffs
        retrieval_results: dict[str, dict[str, Any]] = {}
        for sys_cfg in CONFIGS_A_TO_G:
            cfg_to_run = sys_cfg
            if sys_cfg.system_id == "G":
                # Choose adaptive reranking if it achieves competitive/better R@10+MRR vs RRF at lower latency than full CE,
                # otherwise select Hybrid RRF directly based on measured cost-quality tradeoff.
                c_res = retrieval_results.get("C", {})
                e_res = retrieval_results.get("E", {})
                best_mode = settings.default_retrieval_mode
                if c_res and e_res:
                    c_r10 = c_res.get("recall_at_10") or 0.0
                    e_r10 = e_res.get("recall_at_10") or 0.0
                    c_mrr = c_res.get("mrr") or 0.0
                    e_mrr = e_res.get("mrr") or 0.0
                    if e_r10 >= c_r10 and e_mrr >= c_mrr:
                        best_mode = "hybrid_adaptive"
                    elif c_r10 > e_r10 + 0.02:
                        best_mode = "hybrid_rrf"
                    else:
                        best_mode = "hybrid_adaptive"
                cfg_to_run = SystemConfig(
                    "G",
                    f"G. Complete Pipeline ({best_mode} Top-10 + Deterministic)",
                    "complete_pipeline",
                    best_mode,
                    10,
                )

            collect = cfg_to_run.eval_scope in {"eligibility", "complete_pipeline"}
            print(f"Evaluating {cfg_to_run.label} on {len(cases)} queries ({pair_count} pairs)...", flush=True)
            res = evaluate_system(db, sys_cfg=cfg_to_run, cases=cases, settings=settings, collect_predictions=collect)
            if collect:
                all_predictions.extend(res.pop("_predictions_trace", []))
            sys_results.append(res)
            if cfg_to_run.eval_scope == "retrieval":
                retrieval_results[cfg_to_run.system_id] = res
            print(
                f"  -> R@5={_fmt(res['recall_at_5'])}, R@10={_fmt(res['recall_at_10'])}, MRR={_fmt(res['mrr'])}, "
                f"F1={_fmt(res['eligibility_f1'])}, FalseElig={_fmt(res['false_eligibility_rate'])}, "
                f"FNR={_fmt(res['false_negative_rate'])}, P50={res['p50_latency_ms']:.1f}ms, RPS={res['concurrent_throughput_rps']}",
                flush=True,
            )

        g_res = next(r for r in sys_results if r["system_id"] == "G")
        payload = {
            "run_name": f"{out_prefix}_{split}_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}",
            "generated_at": datetime.now(UTC).isoformat(),
            "dataset_split": split,
            "dataset_file": str(gt_path.relative_to(ROOT)).replace("\\", "/"),
            "label_provenance": (
                "Independently authored from raw ClinicalTrials.gov API v2 protocol eligibility text "
                "with AI-assisted engineering verification; NOT reviewed by a licensed clinician."
            ),
            "corpus_protocol_count": corpus_count,
            "query_count": len(cases),
            "pair_count": pair_count,
            "embedding_provider": settings.embedding_provider,
            "complete_pipeline_retrieval_mode": g_res["retrieval_mode"],
            "systems": sys_results,
        }

        db.add(
            EvaluationRun(
                run_name=payload["run_name"],
                dataset_split=split,
                corpus_protocol_count=corpus_count,
                query_count=len(cases),
                pair_count=pair_count,
                results=payload,
            )
        )
        db.commit()

    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    json_out = results_dir / f"{out_prefix}.json"
    md_out = results_dir / f"{out_prefix}_report.md"
    preds_out = results_dir / "evaluation_predictions.jsonl"

    json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_out.write_text(render_markdown_report(payload), encoding="utf-8")
    if all_predictions:
        with preds_out.open("w", encoding="utf-8") as f:
            for row in all_predictions:
                f.write(json.dumps(row) + "\n")
    print(f"Saved corrected benchmark to {json_out}, {md_out}, and {preds_out} ({len(all_predictions)} predictions).", flush=True)


if __name__ == "__main__":
    main()
