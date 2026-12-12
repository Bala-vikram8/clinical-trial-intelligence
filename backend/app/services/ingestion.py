from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.telemetry import metrics_registry
from app.db.models import EligibilityCriterion, Protocol, ProtocolChunk, ProtocolVersion
from app.services.audit import record_audit_event
from app.services.clinicaltrials_client import extract_protocol_metadata
from app.services.criterion_parser import structure_aware_chunk_protocol
from app.services.embeddings import embedding_service


def ingest_raw_protocol(
    db: Session,
    raw_study: dict[str, Any],
    *,
    actor_subject: str,
    actor_role: str,
    settings: Settings | None = None,
    generate_embeddings: bool = True,
) -> tuple[Protocol, ProtocolVersion, bool]:
    """Ingest a single raw ClinicalTrials.gov v2 study payload into PostgreSQL + pgvector.

    Returns (protocol, protocol_version, created_new_version).
    """
    cfg = settings or get_settings()
    meta = extract_protocol_metadata(raw_study)
    nct_id = meta["nct_id"]
    if not nct_id:
        raise ValueError("Raw study missing identificationModule.nctId.")

    protocol = db.execute(select(Protocol).where(Protocol.nct_id == nct_id)).scalar_one_or_none()
    if protocol is None:
        protocol = Protocol(
            nct_id=nct_id,
            title=meta["title"],
            official_title=meta["official_title"],
            brief_summary=meta["brief_summary"],
            phase=meta["phase"],
            status=meta["status"],
            study_type=meta["study_type"],
            sponsor=meta["sponsor"],
            conditions=meta["conditions"],
            interventions=meta["interventions"],
        )
        db.add(protocol)
        db.flush()
    else:
        protocol.title = meta["title"]
        protocol.official_title = meta["official_title"]
        protocol.brief_summary = meta["brief_summary"]
        protocol.phase = meta["phase"]
        protocol.status = meta["status"]
        protocol.study_type = meta["study_type"]
        protocol.sponsor = meta["sponsor"]
        protocol.conditions = meta["conditions"]
        protocol.interventions = meta["interventions"]

    existing_same_hash = db.execute(
        select(ProtocolVersion).where(
            ProtocolVersion.protocol_id == protocol.id,
            ProtocolVersion.content_hash == meta["content_hash"],
        )
    ).scalar_one_or_none()
    if existing_same_hash is not None:
        return protocol, existing_same_hash, False

    max_ver = (
        db.execute(
            select(ProtocolVersion.version_number)
            .where(ProtocolVersion.protocol_id == protocol.id)
            .order_by(ProtocolVersion.version_number.desc())
            .limit(1)
        ).scalar_one_or_none()
        or 0
    )
    next_ver = int(max_ver) + 1

    # Deactivate prior versions
    db.execute(
        update(ProtocolVersion)
        .where(ProtocolVersion.protocol_id == protocol.id)
        .values(is_active=False)
    )

    pv = ProtocolVersion(
        protocol_id=protocol.id,
        version_number=next_ver,
        content_hash=meta["content_hash"],
        last_update_post_date=meta["last_update_post_date"],
        retrieved_at=meta["retrieved_at"],
        raw_payload=raw_study,
        raw_eligibility_text=meta["raw_eligibility_text"],
        sex=meta["sex"],
        minimum_age_years=meta["minimum_age_years"],
        maximum_age_years=meta["maximum_age_years"],
        healthy_volunteers=meta["healthy_volunteers"],
        is_active=True,
    )
    db.add(pv)
    db.flush()

    protocol.active_version_id = pv.id

    chunk_specs, crit_specs = structure_aware_chunk_protocol(
        nct_id=nct_id,
        title=meta["title"],
        brief_summary=meta["brief_summary"],
        conditions=meta["conditions"],
        interventions=meta["interventions"],
        raw_eligibility_text=meta["raw_eligibility_text"],
        sex=meta["sex"],
        minimum_age_years=meta["minimum_age_years"],
        maximum_age_years=meta["maximum_age_years"],
    )

    embeddings: list[list[float] | None] = [None for _ in chunk_specs]
    if generate_embeddings and chunk_specs:
        searchable_indices = [
            i for i, c in enumerate(chunk_specs) if c.section_type in {"SUMMARY", "INCLUSION", "EXCLUSION"}
        ]
        if searchable_indices:
            vecs = embedding_service.embed_articles(
                [chunk_specs[i].text for i in searchable_indices], settings=cfg
            )
            for i, vec in zip(searchable_indices, vecs):
                embeddings[i] = vec

    chunk_models: list[ProtocolChunk] = []
    chunk_by_span: dict[tuple[int, int], UUID] = {}
    for spec, emb in zip(chunk_specs, embeddings):
        cm = ProtocolChunk(
            protocol_version_id=pv.id,
            nct_id=nct_id,
            chunk_index=spec.chunk_index,
            section_type=spec.section_type,
            text=spec.text,
            char_start=spec.char_start,
            char_end=spec.char_end,
            embedding=emb,
        )
        db.add(cm)
        chunk_models.append(cm)
    db.flush()

    for cm in chunk_models:
        if cm.section_type == "CRITERION":
            chunk_by_span[(cm.char_start, cm.char_end)] = cm.id

    summary_chunk_id = chunk_models[0].id if chunk_models else None

    for cspec in crit_specs:
        linked_chunk_id = chunk_by_span.get((cspec.char_start, cspec.char_end), summary_chunk_id)
        db.add(
            EligibilityCriterion(
                protocol_version_id=pv.id,
                chunk_id=linked_chunk_id,
                criterion_index=cspec.criterion_index,
                polarity=cspec.polarity,
                raw_text=cspec.raw_text,
                normalized_text=cspec.normalized_text,
                char_start=cspec.char_start,
                char_end=cspec.char_end,
                is_supported=cspec.is_supported,
                unsupported_reason=cspec.unsupported_reason,
                rule_ast=cspec.rule_ast,
                parse_confidence=cspec.parse_confidence,
            )
        )

    record_audit_event(
        db,
        event_type="PROTOCOL_VERSION_INGESTED",
        actor_subject=actor_subject,
        actor_role=actor_role,
        resource_type="protocol_version",
        resource_id=f"{nct_id}:v{next_ver}",
        outcome="SUCCESS",
        details={
            "nct_id": nct_id,
            "version_number": next_ver,
            "content_hash": meta["content_hash"],
            "chunk_count": len(chunk_models),
            "criteria_count": len(crit_specs),
            "unsupported_criteria_count": sum(1 for c in crit_specs if not c.is_supported),
        },
    )
    metrics_registry.record_stage("protocol_ingest_chunks", float(len(chunk_models)))
    return protocol, pv, True
