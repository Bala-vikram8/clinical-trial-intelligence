from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.telemetry import metrics_registry
from app.db.models import (
    CriterionEvaluation,
    EligibilityCriterion,
    HumanReviewItem,
    Protocol,
    ProtocolChunk,
    ProtocolVersion,
    ScreeningBatch,
    ScreeningRun,
    SyntheticPatient,
)
from app.services.audit import record_audit_event
from app.services.eligibility_engine import screen_patient_against_protocol
from app.services.explainer import generate_grounded_explanation
from app.services.retrieval import trial_retriever


def run_patient_screening(
    db: Session,
    *,
    patient: SyntheticPatient,
    actor_subject: str,
    actor_role: str,
    retrieval_mode: str = "hybrid_rerank",
    top_k: int = 5,
    status_filter: str | None = None,
    condition_filter: str | None = None,
    nct_ids: list[str] | None = None,
    include_explanation: bool = False,
    settings: Settings | None = None,
) -> tuple[ScreeningBatch, list[ScreeningRun]]:
    """Execute Pipeline B end-to-end for one normalized patient against top candidate or explicit NCT trials."""
    cfg = settings or get_settings()
    t_total = time.perf_counter()

    norm_profile = patient.normalized_profile
    query_text = norm_profile.get("query_summary") or f"Patient age {patient.age_years} {patient.sex}"

    batch = ScreeningBatch(
        patient_id=patient.id,
        query_text=query_text,
        retrieval_mode=retrieval_mode,
        actor_subject=actor_subject,
        actor_role=actor_role,
        total_latency_ms=0.0,
    )
    db.add(batch)
    db.flush()

    retrieval_map: dict[str, dict[str, Any]] = {}
    ordered_pv_ids: list[tuple[UUID, str]] = []

    if nct_ids:
        clean_ncts = [n.strip().upper() for n in nct_ids if n.strip()]
        pvs = db.execute(
            select(ProtocolVersion, Protocol.nct_id)
            .join(Protocol, ProtocolVersion.protocol_id == Protocol.id)
            .where(Protocol.nct_id.in_(clean_ncts))
            .where(ProtocolVersion.is_active.is_(True))
        ).all()
        pv_by_nct = {row.nct_id: row.ProtocolVersion for row in pvs}
        for nct in clean_ncts:
            if nct in pv_by_nct:
                ordered_pv_ids.append((pv_by_nct[nct].id, nct))
    else:
        candidates = trial_retriever.search(
            db,
            query=query_text,
            lexical_query=norm_profile.get("lexical_query"),
            mode=retrieval_mode,
            top_k=top_k,
            status_filter=status_filter,
            condition_filter=condition_filter,
            settings=cfg,
        )
        for cand in candidates:
            ordered_pv_ids.append((cand.protocol_version_id, cand.nct_id))
            retrieval_map[cand.nct_id] = {
                "bm25_rank": cand.bm25_rank,
                "bm25_score": cand.bm25_score,
                "dense_rank": cand.dense_rank,
                "dense_score": cand.dense_score,
                "rrf_rank": cand.rrf_rank,
                "rrf_score": cand.rrf_score,
                "rerank_rank": cand.rerank_rank,
                "rerank_score": cand.rerank_score,
            }

    created_runs: list[ScreeningRun] = []

    for pv_id, nct_id in ordered_pv_ids:
        t_trial = time.perf_counter()
        pv = db.execute(select(ProtocolVersion).where(ProtocolVersion.id == pv_id)).scalar_one()
        criteria_rows = (
            db.execute(
                select(EligibilityCriterion)
                .where(EligibilityCriterion.protocol_version_id == pv.id)
                .order_by(EligibilityCriterion.criterion_index.asc())
            )
            .scalars()
            .all()
        )
        chunk_rows = (
            db.execute(
                select(ProtocolChunk)
                .where(ProtocolChunk.protocol_version_id == pv.id)
                .order_by(ProtocolChunk.chunk_index.asc())
            )
            .scalars()
            .all()
        )

        result = screen_patient_against_protocol(
            normalized_patient=norm_profile,
            nct_id=nct_id,
            protocol_version_id=pv.id,
            raw_eligibility_text=pv.raw_eligibility_text,
            sex_constraint=pv.sex,
            min_age_years=pv.minimum_age_years,
            max_age_years=pv.maximum_age_years,
            criteria_rows=criteria_rows,
            chunks_rows=chunk_rows,
        )
        trial_ms = round((time.perf_counter() - t_trial) * 1000.0, 3)
        metrics_registry.record_stage("deterministic_eligibility_eval", trial_ms)

        r_scores = retrieval_map.get(nct_id, {})
        run = ScreeningRun(
            batch_id=batch.id,
            patient_id=patient.id,
            protocol_version_id=pv.id,
            nct_id=nct_id,
            outcome=result.outcome,
            bm25_rank=r_scores.get("bm25_rank"),
            bm25_score=r_scores.get("bm25_score"),
            dense_rank=r_scores.get("dense_rank"),
            dense_score=r_scores.get("dense_score"),
            rrf_rank=r_scores.get("rrf_rank"),
            rrf_score=r_scores.get("rrf_score"),
            rerank_rank=r_scores.get("rerank_rank"),
            rerank_score=r_scores.get("rerank_score"),
            matched_inclusion_count=result.matched_inclusion_count,
            failed_inclusion_count=result.failed_inclusion_count,
            triggered_exclusion_count=result.triggered_exclusion_count,
            unknown_count=result.unknown_count,
            unsupported_count=result.unsupported_count,
            missing_checklist=result.missing_checklist,
            citations=result.citations,
            citation_verified=result.citation_verified,
            requires_human_review=result.requires_human_review,
            latency_ms=trial_ms,
        )
        db.add(run)
        db.flush()

        for ce in result.criterion_results:
            db.add(
                CriterionEvaluation(
                    screening_run_id=run.id,
                    criterion_id=ce.criterion_id,
                    polarity=ce.polarity,
                    raw_text=ce.raw_text,
                    rule_summary=ce.rule_summary,
                    status=ce.status,
                    patient_evidence=ce.patient_evidence,
                    citation_chunk_id=ce.citation_chunk_id,
                    citation_protocol_version_id=ce.citation_protocol_version_id,
                    citation_char_start=ce.citation_char_start,
                    citation_char_end=ce.citation_char_end,
                    citation_verified=ce.citation_verified,
                    reason=ce.reason,
                )
            )
        db.flush()

        if include_explanation:
            db.refresh(run)
            exp_text, exp_provider, _ = generate_grounded_explanation(run, settings=cfg)
            run.explanation_text = exp_text
            run.explanation_provider = exp_provider

        if result.requires_human_review:
            db.add(
                HumanReviewItem(
                    screening_run_id=run.id,
                    patient_id=patient.id,
                    nct_id=nct_id,
                    protocol_version_id=pv.id,
                    trigger_reasons=result.review_reasons,
                    status="PENDING",
                    previous_status=None,
                    version=1,
                    assigned_role="clinician_reviewer",
                    decision_history=[
                        {
                            "event": "QUEUED_FOR_REVIEW",
                            "from_status": None,
                            "to_status": "PENDING",
                            "actor_subject": actor_subject,
                            "actor_role": actor_role,
                            "version": 1,
                            "timestamp": datetime.now(UTC).isoformat(),
                            "notes": "; ".join(result.review_reasons),
                        }
                    ],
                )
            )

        created_runs.append(run)

    total_ms = round((time.perf_counter() - t_total) * 1000.0, 3)
    batch.total_latency_ms = total_ms
    metrics_registry.record_stage("screening_batch_total", total_ms)

    # Fail-closed audit persistence inside the same DB transaction
    record_audit_event(
        db,
        event_type="CANDIDATE_SCREENING_EXECUTED",
        actor_subject=actor_subject,
        actor_role=actor_role,
        resource_type="screening_batch",
        resource_id=str(batch.id),
        outcome="SUCCESS",
        details={
            "patient_code": patient.patient_code,
            "retrieval_mode": retrieval_mode,
            "trials_screened": len(created_runs),
            "outcomes": {r.nct_id: r.outcome for r in created_runs},
            "total_latency_ms": total_ms,
        },
    )
    return batch, created_runs
