"""Run comparative evaluation benchmark (Systems A through E) and persist results."""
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

from evaluation.benchmark import SYSTEMS, evaluate_system  # noqa: E402


def load_adjudication_cases(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            cases.append(json.loads(stripped))
    return cases


def render_markdown_report(payload: dict[str, Any]) -> str:
    lines = [
        "# Benchmark Report: Retrieval & Eligibility Evaluation (Systems A–E)",
        "",
        f"- **Generated At**: {payload['generated_at']}",
        f"- **Dataset Split**: `{payload['dataset_split']}`",
        f"- **Corpus Protocols**: {payload['corpus_protocol_count']}",
        f"- **Evaluation Queries**: {payload['query_count']}",
        f"- **Evaluated Patient-Trial Pairs**: {payload['pair_count']}",
        f"- **Embedding Provider**: `{payload['embedding_provider']}`",
        "",
        "## Metric Formulas",
        "- `Recall@K = |Retrieved_K ∩ Relevant| / |Relevant|`",
        "- `Precision@5 = |Retrieved_5 ∩ Relevant| / 5`",
        "- `MRR = (1/N) * sum(1 / first_relevant_rank)`",
        "- `Eligibility F1 = Macro-F1 across {POTENTIALLY_ELIGIBLE, INELIGIBLE, INSUFFICIENT_EVIDENCE}`",
        "- `False Eligibility Rate = FP(POTENTIALLY_ELIGIBLE) / Count(True != POTENTIALLY_ELIGIBLE)`",
        "- `False Negative Rate = Count(Pred=INELIGIBLE & True=POTENTIALLY_ELIGIBLE) / Count(True=POTENTIALLY_ELIGIBLE)`",
        "",
        "## Comparative Results",
        "",
        "| System | R@5 | R@10 | P@5 | MRR | Elig. P | Elig. R | Elig. F1 | False Elig. Rate | FNR | Abst. P / R | Cit. Valid | Coverage | P50 / P95 (ms) | RPS |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in payload["systems"]:
        lines.append(
            f"| {s['label']} | {s['recall_at_5']:.3f} | {s['recall_at_10']:.3f} | "
            f"{s['precision_at_5']:.3f} | {s['mrr']:.3f} | "
            f"{s['eligibility_precision']:.3f} | {s['eligibility_recall']:.3f} | {s['eligibility_f1']:.3f} | "
            f"{s['false_eligibility_rate']:.3f} ({s['false_eligibility_numerator_denominator']}) | "
            f"{s['false_negative_rate']:.3f} ({s['false_negative_numerator_denominator']}) | "
            f"{s['abstention_precision']:.3f} / {s['abstention_recall']:.3f} | "
            f"{s['citation_validity']:.3f} | {s['answer_coverage']:.3f} | "
            f"{s['p50_latency_ms']:.1f} / {s['p95_latency_ms']:.1f} | {s['concurrent_throughput_rps']:.1f} |"
        )
    lines.extend(["", "## 95% Confidence Intervals", ""])
    for s in payload["systems"]:
        lines.append(
            f"- **{s['label']}**: R@5 CI95={s['recall_at_5_ci95']}, "
            f"MRR CI95={s['mrr_ci95']}, False Elig. Wilson CI95={s['false_eligibility_ci95']}"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "test"
    gt_path = ROOT / "evaluation" / "ground_truth" / f"{split}_adjudication.jsonl"
    if not gt_path.exists():
        raise FileNotFoundError(f"Ground truth file not found: {gt_path}")

    cases = load_adjudication_cases(gt_path)
    pair_count = sum(len(c["pairs"]) for c in cases)
    settings = get_settings()

    with SessionLocal() as db:
        corpus_count = len(db.query(Protocol.id).all())
        sys_results = []
        for sys_cfg in SYSTEMS:
            print(f"Evaluating {sys_cfg.label} on {len(cases)} queries ({pair_count} pairs)...")
            res = evaluate_system(db, sys_cfg=sys_cfg, cases=cases, settings=settings)
            sys_results.append(res)
            print(
                f"  -> R@5={res['recall_at_5']:.3f}, MRR={res['mrr']:.3f}, "
                f"F1={res['eligibility_f1']:.3f}, FalseElig={res['false_eligibility_rate']:.3f}, "
                f"P50={res['p50_latency_ms']:.1f}ms, RPS={res['concurrent_throughput_rps']}"
            )

        payload = {
            "run_name": f"benchmark_{split}_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}",
            "generated_at": datetime.now(UTC).isoformat(),
            "dataset_split": split,
            "corpus_protocol_count": corpus_count,
            "query_count": len(cases),
            "pair_count": pair_count,
            "embedding_provider": settings.embedding_provider,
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
    json_out = results_dir / f"benchmark_{split}.json"
    latest_out = results_dir / "benchmark_latest.json"
    md_out = results_dir / "benchmark_report.md"

    json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    latest_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_out.write_text(render_markdown_report(payload), encoding="utf-8")
    print(f"Saved benchmark artifacts to {latest_out} and {md_out}")


if __name__ == "__main__":
    main()
