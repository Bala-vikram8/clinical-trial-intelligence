from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.security import (
    DEV_PERSONA_DIRECTORY,
    AuthenticatedPrincipal,
    Role,
    authenticate_dev_persona,
    get_current_principal,
    issue_local_jwt,
    require_roles,
)
from app.core.telemetry import metrics_registry
from app.db.models import (
    AuditEvent,
    EligibilityCriterion,
    EvaluationRun,
    HumanReviewItem,
    Protocol,
    ProtocolChunk,
    ProtocolVersion,
    ScreeningRun,
    SyntheticPatient,
)
from app.db.session import check_db_connectivity, get_db
from app.schemas.api import (
    AuditEventSchema,
    AuditVerifyResponse,
    AuthConfigResponse,
    ChunkSchema,
    CriterionEvaluationSchema,
    CriterionSchema,
    DevLoginRequest,
    DevPersonaInfo,
    ExplainResponse,
    HealthResponse,
    HumanReviewItemSchema,
    PatientCreateRequest,
    PatientResponse,
    PrincipalResponse,
    ProtocolDetailResponse,
    ProtocolIngestItem,
    ProtocolIngestRequest,
    ProtocolIngestResponse,
    ProtocolSummary,
    ProtocolVersionSummary,
    ReviewClaimRequest,
    ReviewDecisionRequest,
    ReviewReopenRequest,
    ScreeningRunDetailSchema,
    ScreeningRunSummarySchema,
    ScreenRequest,
    ScreenResponse,
    TokenRequest,
    TokenResponse,
    TrialSearchCandidateSchema,
    TrialSearchRequest,
    TrialSearchResponse,
)
from app.services.audit import (
    AuditPersistenceError,
    record_audit_event,
    verify_audit_chain_detailed,
)
from app.services.clinicaltrials_client import ClinicalTrialsClient
from app.services.embeddings import EmbeddingServiceUnavailableError, embedding_service
from app.services.explainer import generate_grounded_explanation_detailed
from app.services.ingestion import ingest_raw_protocol
from app.services.patient_normalizer import normalize_patient_profile
from app.services.retrieval import trial_retriever
from app.services.screening import run_patient_screening

health_router = APIRouter(tags=["Health"])
api_router = APIRouter(prefix="/api/v1")


@health_router.get("/health/live", response_model=HealthResponse)
def health_live(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(status="ok", service=settings.app_name)


@health_router.get("/health/ready", response_model=HealthResponse)
def health_ready(settings: Settings = Depends(get_settings)) -> HealthResponse:
    db_ok = check_db_connectivity()
    emb_ok, emb_msg = embedding_service.is_healthy(settings=settings)
    if not db_ok or (settings.require_embedding_service and not emb_ok):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Readiness failed (db_ok={db_ok}, embedding={emb_msg})",
        )
    return HealthResponse(
        status="ready",
        service=settings.app_name,
        database="connected",
        embedding_service=emb_msg,
    )


# ------------------------------------------------------------------------------
# Authentication & RBAC (Strict Dev vs Production Separation)
# ------------------------------------------------------------------------------
@api_router.get("/auth/config", response_model=AuthConfigResponse, tags=["Auth"])
def get_auth_config(settings: Settings = Depends(get_settings)) -> AuthConfigResponse:
    personas: list[DevPersonaInfo] = []
    if settings.dev_auth_active:
        personas = [
            DevPersonaInfo(username=p.username, role=p.role, display_name=p.display_name)
            for p in DEV_PERSONA_DIRECTORY.values()
        ]
    return AuthConfigResponse(
        app_env=settings.app_env,
        auth_mode=settings.auth_mode,
        dev_auth_enabled=settings.dev_auth_active,
        entra_configured=bool(settings.entra_tenant_id and settings.entra_client_id and settings.entra_jwks_uri),
        dev_personas=personas,
    )


@api_router.post("/auth/dev-login", response_model=TokenResponse, tags=["Auth"])
def dev_persona_login(
    req: DevLoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate a development-only persona using server-bound credentials and fixed RBAC role."""
    principal = authenticate_dev_persona(
        username=req.username,
        password=req.password,
        settings=settings,
        requested_role=req.requested_role,
    )
    token, expires_at = issue_local_jwt(
        principal.subject,
        principal.role,
        principal.display_name,
        settings=settings,
    )
    try:
        record_audit_event(
            db,
            event_type="DEV_AUTH_LOGIN",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="auth_token",
            resource_id=principal.subject,
            outcome="SUCCESS",
            details={"auth_mode": settings.auth_mode, "app_env": settings.app_env},
        )
        db.commit()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return TokenResponse(
        access_token=token,
        role=principal.role,
        subject=principal.subject,
        auth_provider=principal.auth_provider,
        expires_at=expires_at,
    )


@api_router.post("/auth/token", response_model=TokenResponse, tags=["Auth"])
def issue_demo_token_disabled(
    req: TokenRequest,
) -> TokenResponse:
    """Retired self-assigned role minting endpoint (always denied to prevent privilege escalation)."""
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            f"Self-assigned role token issuance ('{req.role.value}') is disabled. "
            "Authenticate via POST /api/v1/auth/dev-login in development or Microsoft Entra ID OIDC in production."
        ),
    )


@api_router.get("/auth/me", response_model=PrincipalResponse, tags=["Auth"])
def whoami(principal: AuthenticatedPrincipal = Depends(get_current_principal)) -> PrincipalResponse:
    return PrincipalResponse(
        subject=principal.subject,
        role=principal.role,
        auth_provider=principal.auth_provider,
        display_name=principal.display_name,
    )


# ------------------------------------------------------------------------------
# Protocol Ingestion & Version Management
# ------------------------------------------------------------------------------
@api_router.post("/protocols/ingest", response_model=ProtocolIngestResponse, tags=["Protocols"])
def ingest_protocols(
    req: ProtocolIngestRequest,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.COORDINATOR, Role.ADMIN)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProtocolIngestResponse:
    studies: list[dict[str, Any]] = []
    client = ClinicalTrialsClient()

    if req.raw_study is not None:
        studies.append(req.raw_study)
    if req.nct_ids:
        for nct in req.nct_ids:
            studies.append(client.fetch_study(nct))
    if req.query_cond:
        studies.extend(client.search_studies(query_cond=req.query_cond, max_studies=req.max_studies))

    if not studies:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide nct_ids, query_cond, or raw_study to ingest.",
        )

    ingested_items: list[ProtocolIngestItem] = []
    try:
        for raw in studies:
            protocol, pv, is_new = ingest_raw_protocol(
                db,
                raw,
                actor_subject=principal.subject,
                actor_role=principal.role.value,
                settings=settings,
                generate_embeddings=req.generate_embeddings,
            )
            crit_rows = db.execute(
                select(EligibilityCriterion).where(EligibilityCriterion.protocol_version_id == pv.id)
            ).scalars().all()
            ingested_items.append(
                ProtocolIngestItem(
                    nct_id=protocol.nct_id,
                    version_number=pv.version_number,
                    created_new_version=is_new,
                    title=protocol.title,
                    criteria_count=len(crit_rows),
                    unsupported_count=sum(1 for c in crit_rows if not c.is_supported),
                )
            )
        db.commit()
        trial_retriever.invalidate_cache()
    except EmbeddingServiceUnavailableError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Ingestion failed: {exc}") from exc

    return ProtocolIngestResponse(ingested=ingested_items, total_processed=len(ingested_items))


@api_router.get("/protocols", response_model=list[ProtocolSummary], tags=["Protocols"])
def list_protocols(
    q: str | None = Query(default=None, max_length=120),
    status_filter: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ProtocolSummary]:
    stmt = select(Protocol)
    if status_filter:
        stmt = stmt.where(Protocol.status == status_filter.upper())
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Protocol.title.ilike(like) | Protocol.nct_id.ilike(like))
    stmt = stmt.order_by(Protocol.updated_at.desc()).limit(limit).offset(offset)
    rows = db.execute(stmt).scalars().all()
    return [
        ProtocolSummary(
            id=p.id,
            nct_id=p.nct_id,
            title=p.title,
            phase=p.phase,
            status=p.status,
            study_type=p.study_type,
            conditions=p.conditions or [],
            active_version_id=p.active_version_id,
            updated_at=p.updated_at,
        )
        for p in rows
    ]


@api_router.get("/protocols/{nct_id}", response_model=ProtocolDetailResponse, tags=["Protocols"])
def get_protocol_detail(
    nct_id: str,
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ProtocolDetailResponse:
    protocol = db.execute(select(Protocol).where(Protocol.nct_id == nct_id.upper())).scalar_one_or_none()
    if protocol is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Protocol {nct_id} not found.")
    pv = None
    if protocol.active_version_id:
        pv = db.execute(select(ProtocolVersion).where(ProtocolVersion.id == protocol.active_version_id)).scalar_one_or_none()
    if pv is None:
        pv = db.execute(
            select(ProtocolVersion).where(ProtocolVersion.protocol_id == protocol.id).order_by(ProtocolVersion.version_number.desc()).limit(1)
        ).scalar_one_or_none()

    criteria = (
        db.execute(
            select(EligibilityCriterion)
            .where(EligibilityCriterion.protocol_version_id == pv.id)
            .order_by(EligibilityCriterion.criterion_index.asc())
        ).scalars().all()
        if pv
        else []
    )
    chunks = (
        db.execute(
            select(ProtocolChunk)
            .where(ProtocolChunk.protocol_version_id == pv.id)
            .order_by(ProtocolChunk.chunk_index.asc())
        ).scalars().all()
        if pv
        else []
    )
    return ProtocolDetailResponse(
        protocol=ProtocolSummary(
            id=protocol.id,
            nct_id=protocol.nct_id,
            title=protocol.title,
            phase=protocol.phase,
            status=protocol.status,
            study_type=protocol.study_type,
            conditions=protocol.conditions or [],
            active_version_id=protocol.active_version_id,
            updated_at=protocol.updated_at,
        ),
        active_version=(
            ProtocolVersionSummary(
                id=pv.id,
                version_number=pv.version_number,
                content_hash=pv.content_hash,
                last_update_post_date=pv.last_update_post_date,
                retrieved_at=pv.retrieved_at,
                sex=pv.sex,
                minimum_age_years=pv.minimum_age_years,
                maximum_age_years=pv.maximum_age_years,
                is_active=pv.is_active,
            )
            if pv
            else None
        ),
        raw_eligibility_text=pv.raw_eligibility_text if pv else "",
        criteria=[
            CriterionSchema(
                id=c.id,
                criterion_index=c.criterion_index,
                polarity=c.polarity,
                raw_text=c.raw_text,
                normalized_text=c.normalized_text,
                is_supported=c.is_supported,
                unsupported_reason=c.unsupported_reason,
                rule_ast=c.rule_ast,
                parse_confidence=c.parse_confidence,
            )
            for c in criteria
        ],
        chunks=[
            ChunkSchema(
                id=ch.id,
                chunk_index=ch.chunk_index,
                section_type=ch.section_type,
                text=ch.text,
                char_start=ch.char_start,
                char_end=ch.char_end,
            )
            for ch in chunks
        ],
    )


@api_router.get("/protocols/{nct_id}/versions", response_model=list[ProtocolVersionSummary], tags=["Protocols"])
def list_protocol_versions(
    nct_id: str,
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ProtocolVersionSummary]:
    protocol = db.execute(select(Protocol).where(Protocol.nct_id == nct_id.upper())).scalar_one_or_none()
    if protocol is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Protocol {nct_id} not found.")
    versions = db.execute(
        select(ProtocolVersion)
        .where(ProtocolVersion.protocol_id == protocol.id)
        .order_by(ProtocolVersion.version_number.desc())
    ).scalars().all()
    return [
        ProtocolVersionSummary(
            id=v.id,
            version_number=v.version_number,
            content_hash=v.content_hash,
            last_update_post_date=v.last_update_post_date,
            retrieved_at=v.retrieved_at,
            sex=v.sex,
            minimum_age_years=v.minimum_age_years,
            maximum_age_years=v.maximum_age_years,
            is_active=v.is_active,
        )
        for v in versions
    ]


@api_router.post(
    "/protocols/{nct_id}/versions/{version_id}/activate",
    response_model=ProtocolVersionSummary,
    tags=["Protocols"],
)
def activate_protocol_version(
    nct_id: str,
    version_id: UUID,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.COORDINATOR, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ProtocolVersionSummary:
    protocol = db.execute(select(Protocol).where(Protocol.nct_id == nct_id.upper())).scalar_one_or_none()
    if protocol is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Protocol {nct_id} not found.")
    target = db.execute(
        select(ProtocolVersion).where(ProtocolVersion.id == version_id, ProtocolVersion.protocol_id == protocol.id)
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Protocol version not found.")

    try:
        db.execute(update(ProtocolVersion).where(ProtocolVersion.protocol_id == protocol.id).values(is_active=False))
        target.is_active = True
        protocol.active_version_id = target.id
        record_audit_event(
            db,
            event_type="PROTOCOL_VERSION_ACTIVATED",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="protocol_version",
            resource_id=f"{protocol.nct_id}:v{target.version_number}",
            outcome="SUCCESS",
            details={"version_id": str(target.id)},
        )
        db.commit()
        trial_retriever.invalidate_cache()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return ProtocolVersionSummary(
        id=target.id,
        version_number=target.version_number,
        content_hash=target.content_hash,
        last_update_post_date=target.last_update_post_date,
        retrieved_at=target.retrieved_at,
        sex=target.sex,
        minimum_age_years=target.minimum_age_years,
        maximum_age_years=target.maximum_age_years,
        is_active=target.is_active,
    )


# ------------------------------------------------------------------------------
# Synthetic Patients
# ------------------------------------------------------------------------------
@api_router.post("/patients", response_model=PatientResponse, status_code=status.HTTP_201_CREATED, tags=["Patients"])
def create_synthetic_patient(
    req: PatientCreateRequest,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.COORDINATOR, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> PatientResponse:
    patient_code = req.patient_code or f"SYN-UI-{uuid.uuid4().hex[:8].upper()}"
    raw_profile = {
        "demographics": {"age_years": req.age_years, "sex": req.sex},
        "vitals": {k: v.model_dump() for k, v in req.vitals.items()},
        "labs": {k: v.model_dump() for k, v in req.labs.items()},
        "conditions": [c.model_dump() for c in req.conditions],
        "medications": [m.model_dump() for m in req.medications],
        "clinical_notes": req.clinical_notes,
    }
    normalized = normalize_patient_profile(raw_profile)
    patient = SyntheticPatient(
        patient_code=patient_code,
        cohort=req.cohort,
        age_years=req.age_years,
        sex=req.sex,
        raw_profile=raw_profile,
        normalized_profile=normalized,
    )
    try:
        db.add(patient)
        db.flush()
        record_audit_event(
            db,
            event_type="SYNTHETIC_PATIENT_CREATED",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="synthetic_patient",
            resource_id=patient.patient_code,
            outcome="SUCCESS",
            details={"cohort": req.cohort, "age_years": req.age_years, "sex": req.sex},
        )
        db.commit()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return PatientResponse(
        id=patient.id,
        patient_code=patient.patient_code,
        cohort=patient.cohort,
        age_years=patient.age_years,
        sex=patient.sex,
        raw_profile=patient.raw_profile,
        normalized_profile=patient.normalized_profile,
        created_at=patient.created_at,
    )


@api_router.get("/patients", response_model=list[PatientResponse], tags=["Patients"])
def list_synthetic_patients(
    cohort: str | None = Query(default=None, max_length=32),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=40, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[PatientResponse]:
    stmt = select(SyntheticPatient)
    if cohort:
        stmt = stmt.where(SyntheticPatient.cohort == cohort)
    if q:
        stmt = stmt.where(SyntheticPatient.patient_code.ilike(f"%{q.strip()}%"))
    stmt = stmt.order_by(SyntheticPatient.created_at.desc()).limit(limit).offset(offset)
    rows = db.execute(stmt).scalars().all()
    return [
        PatientResponse(
            id=p.id,
            patient_code=p.patient_code,
            cohort=p.cohort,
            age_years=p.age_years,
            sex=p.sex,
            raw_profile=p.raw_profile,
            normalized_profile=p.normalized_profile,
            created_at=p.created_at,
        )
        for p in rows
    ]


@api_router.get("/patients/{patient_id}", response_model=PatientResponse, tags=["Patients"])
def get_synthetic_patient(
    patient_id: UUID,
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PatientResponse:
    p = db.execute(select(SyntheticPatient).where(SyntheticPatient.id == patient_id)).scalar_one_or_none()
    if p is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Synthetic patient not found.")
    return PatientResponse(
        id=p.id,
        patient_code=p.patient_code,
        cohort=p.cohort,
        age_years=p.age_years,
        sex=p.sex,
        raw_profile=p.raw_profile,
        normalized_profile=p.normalized_profile,
        created_at=p.created_at,
    )


# ------------------------------------------------------------------------------
# Clinical Trial Retrieval
# ------------------------------------------------------------------------------
@api_router.post("/trials/search", response_model=TrialSearchResponse, tags=["Retrieval"])
def search_trials(
    req: TrialSearchRequest,
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TrialSearchResponse:
    query = req.query
    if not query and req.patient_id:
        patient = db.execute(select(SyntheticPatient).where(SyntheticPatient.id == req.patient_id)).scalar_one_or_none()
        if patient is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found.")
        query = patient.normalized_profile.get("query_summary") or f"age {patient.age_years} {patient.sex}"
    if not query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide query or patient_id.")

    try:
        cands = trial_retriever.search(
            db,
            query=query,
            mode=req.mode,
            top_k=req.top_k,
            status_filter=req.status_filter,
            condition_filter=req.condition_filter,
            settings=settings,
        )
    except EmbeddingServiceUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return TrialSearchResponse(
        mode=req.mode,
        query_used=query,
        reranker_invoked=any(c.reranker_invoked for c in cands),
        rerank_trigger_reason=cands[0].rerank_trigger_reason if cands else None,
        candidates=[
            TrialSearchCandidateSchema(
                nct_id=c.nct_id,
                protocol_id=c.protocol_id,
                protocol_version_id=c.protocol_version_id,
                version_number=c.version_number,
                title=c.title,
                phase=c.phase,
                status=c.status,
                conditions=c.conditions,
                best_passage=c.best_passage[:600],
                bm25_rank=c.bm25_rank,
                bm25_score=c.bm25_score,
                dense_rank=c.dense_rank,
                dense_score=c.dense_score,
                rrf_rank=c.rrf_rank,
                rrf_score=c.rrf_score,
                rerank_rank=c.rerank_rank,
                rerank_score=c.rerank_score,
                reranker_invoked=c.reranker_invoked,
            )
            for c in cands
        ],
    )


# ------------------------------------------------------------------------------
# Candidate Screening & Explanations
# ------------------------------------------------------------------------------
def _serialize_run_detail(run: ScreeningRun) -> ScreeningRunDetailSchema:
    return ScreeningRunDetailSchema(
        id=run.id,
        batch_id=run.batch_id,
        patient_id=run.patient_id,
        protocol_version_id=run.protocol_version_id,
        nct_id=run.nct_id,
        outcome=run.outcome,
        bm25_rank=run.bm25_rank,
        bm25_score=run.bm25_score,
        dense_rank=run.dense_rank,
        dense_score=run.dense_score,
        rrf_rank=run.rrf_rank,
        rrf_score=run.rrf_score,
        rerank_rank=run.rerank_rank,
        rerank_score=run.rerank_score,
        matched_inclusion_count=run.matched_inclusion_count,
        failed_inclusion_count=run.failed_inclusion_count,
        triggered_exclusion_count=run.triggered_exclusion_count,
        unknown_count=run.unknown_count,
        unsupported_count=run.unsupported_count,
        citation_verified=run.citation_verified,
        requires_human_review=run.requires_human_review,
        latency_ms=run.latency_ms,
        created_at=run.created_at,
        missing_checklist=run.missing_checklist or [],
        citations=run.citations or [],
        explanation_text=run.explanation_text,
        explanation_provider=run.explanation_provider,
        criterion_evaluations=[
            CriterionEvaluationSchema(
                id=ce.id,
                polarity=ce.polarity,
                raw_text=ce.raw_text,
                rule_summary=ce.rule_summary,
                status=ce.status,
                patient_evidence=ce.patient_evidence or {},
                citation_chunk_id=ce.citation_chunk_id,
                citation_protocol_version_id=ce.citation_protocol_version_id,
                citation_char_start=ce.citation_char_start,
                citation_char_end=ce.citation_char_end,
                citation_verified=ce.citation_verified,
                reason=ce.reason,
            )
            for ce in (run.criterion_evaluations or [])
        ],
    )


@api_router.post("/screening/screen", response_model=ScreenResponse, tags=["Screening"])
def screen_candidate(
    req: ScreenRequest,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.COORDINATOR, Role.CLINICIAN_REVIEWER, Role.ADMIN)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ScreenResponse:
    patient = db.execute(select(SyntheticPatient).where(SyntheticPatient.id == req.patient_id)).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Synthetic patient not found.")

    try:
        batch, runs = run_patient_screening(
            db,
            patient=patient,
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            retrieval_mode=req.retrieval_mode,
            top_k=req.top_k,
            status_filter=req.status_filter,
            condition_filter=req.condition_filter,
            nct_ids=req.nct_ids,
            include_explanation=req.include_explanation,
            settings=settings,
        )
        db.commit()
    except EmbeddingServiceUnavailableError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    run_ids = [r.id for r in runs]
    refreshed = (
        db.execute(
            select(ScreeningRun)
            .options(selectinload(ScreeningRun.criterion_evaluations))
            .where(ScreeningRun.id.in_(run_ids))
        )
        .scalars()
        .all()
    )
    by_id = {r.id: r for r in refreshed}
    ordered = [by_id[rid] for rid in run_ids if rid in by_id]

    return ScreenResponse(
        batch_id=batch.id,
        patient_id=patient.id,
        query_text=batch.query_text,
        retrieval_mode=batch.retrieval_mode,
        total_latency_ms=batch.total_latency_ms,
        runs=[_serialize_run_detail(r) for r in ordered],
    )


@api_router.get("/screening/runs", response_model=list[ScreeningRunSummarySchema], tags=["Screening"])
def list_screening_runs(
    patient_id: UUID | None = Query(default=None),
    nct_id: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    limit: int = Query(default=40, ge=1, le=200),
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ScreeningRunSummarySchema]:
    stmt = select(ScreeningRun)
    if patient_id:
        stmt = stmt.where(ScreeningRun.patient_id == patient_id)
    if nct_id:
        stmt = stmt.where(ScreeningRun.nct_id == nct_id.upper())
    if outcome:
        stmt = stmt.where(ScreeningRun.outcome == outcome.upper())
    stmt = stmt.order_by(ScreeningRun.created_at.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [
        ScreeningRunSummarySchema(
            id=r.id,
            batch_id=r.batch_id,
            patient_id=r.patient_id,
            protocol_version_id=r.protocol_version_id,
            nct_id=r.nct_id,
            outcome=r.outcome,
            bm25_rank=r.bm25_rank,
            bm25_score=r.bm25_score,
            dense_rank=r.dense_rank,
            dense_score=r.dense_score,
            rrf_rank=r.rrf_rank,
            rrf_score=r.rrf_score,
            rerank_rank=r.rerank_rank,
            rerank_score=r.rerank_score,
            matched_inclusion_count=r.matched_inclusion_count,
            failed_inclusion_count=r.failed_inclusion_count,
            triggered_exclusion_count=r.triggered_exclusion_count,
            unknown_count=r.unknown_count,
            unsupported_count=r.unsupported_count,
            citation_verified=r.citation_verified,
            requires_human_review=r.requires_human_review,
            latency_ms=r.latency_ms,
            created_at=r.created_at,
        )
        for r in rows
    ]


@api_router.get("/screening/runs/{run_id}", response_model=ScreeningRunDetailSchema, tags=["Screening"])
def get_screening_run(
    run_id: UUID,
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ScreeningRunDetailSchema:
    run = db.execute(
        select(ScreeningRun)
        .options(selectinload(ScreeningRun.criterion_evaluations))
        .where(ScreeningRun.id == run_id)
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening run not found.")
    return _serialize_run_detail(run)


@api_router.post("/screening/runs/{run_id}/explain", response_model=ExplainResponse, tags=["Screening"])
def explain_screening_run(
    run_id: UUID,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExplainResponse:
    run = db.execute(
        select(ScreeningRun)
        .options(selectinload(ScreeningRun.criterion_evaluations))
        .where(ScreeningRun.id == run_id)
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening run not found.")

    text, provider, cit_ok, grounded_report = generate_grounded_explanation_detailed(run, settings=settings)
    run.explanation_text = text
    run.explanation_provider = provider
    try:
        record_audit_event(
            db,
            event_type="ELIGIBILITY_EXPLANATION_GENERATED",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="screening_run",
            resource_id=str(run.id),
            outcome="SUCCESS",
            details={
                "provider": provider,
                "citation_verified": cit_ok,
                "groundedness_mode": grounded_report.get("mode"),
            },
        )
        db.commit()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return ExplainResponse(
        run_id=run.id,
        nct_id=run.nct_id,
        explanation_text=text,
        explanation_provider=provider,
        citation_verified=cit_ok,
        groundedness_report=grounded_report,
    )


# ------------------------------------------------------------------------------
# Human Review Queue (Explicit State Machine + Optimistic Concurrency)
# ------------------------------------------------------------------------------
ALLOWED_REVIEW_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"IN_REVIEW", "NEEDS_MORE_DATA", "APPROVED_FOR_OUTREACH", "DECLINED_INELIGIBLE"},
    "IN_REVIEW": {"NEEDS_MORE_DATA", "APPROVED_FOR_OUTREACH", "DECLINED_INELIGIBLE"},
    "NEEDS_MORE_DATA": {"IN_REVIEW", "APPROVED_FOR_OUTREACH", "DECLINED_INELIGIBLE"},
    "APPROVED_FOR_OUTREACH": set(),  # Terminal; requires explicit admin reopen
    "DECLINED_INELIGIBLE": set(),  # Terminal; requires explicit admin reopen
}


def _serialize_review(item: HumanReviewItem) -> HumanReviewItemSchema:
    return HumanReviewItemSchema(
        id=item.id,
        screening_run_id=item.screening_run_id,
        patient_id=item.patient_id,
        nct_id=item.nct_id,
        protocol_version_id=item.protocol_version_id,
        trigger_reasons=item.trigger_reasons or [],
        status=item.status,
        previous_status=item.previous_status,
        version=int(item.version),
        assigned_role=item.assigned_role,
        claimed_by_subject=item.claimed_by_subject,
        claimed_at=item.claimed_at,
        reviewer_subject=item.reviewer_subject,
        reviewer_notes=item.reviewer_notes,
        decision_history=item.decision_history or [],
        reviewed_at=item.reviewed_at,
        created_at=item.created_at,
    )


@api_router.get("/reviews", response_model=list[HumanReviewItemSchema], tags=["Human Review"])
def list_human_reviews(
    status_filter: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[HumanReviewItemSchema]:
    stmt = select(HumanReviewItem)
    if status_filter:
        stmt = stmt.where(HumanReviewItem.status == status_filter.upper())
    stmt = stmt.order_by(HumanReviewItem.created_at.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [_serialize_review(r) for r in rows]


@api_router.post("/reviews/{review_id}/claim", response_model=HumanReviewItemSchema, tags=["Human Review"])
def claim_review_item(
    review_id: UUID,
    req: ReviewClaimRequest,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.CLINICIAN_REVIEWER, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> HumanReviewItemSchema:
    item = (
        db.execute(select(HumanReviewItem).where(HumanReviewItem.id == review_id).with_for_update())
        .scalar_one_or_none()
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review item not found.")

    if int(item.version) != req.expected_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Concurrent modification conflict on review {review_id}: "
                f"expected version {req.expected_version}, current version {item.version}."
            ),
        )

    if item.status == "IN_REVIEW":
        if item.claimed_by_subject == principal.subject:
            return _serialize_review(item)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Review item is already claimed in IN_REVIEW by '{item.claimed_by_subject}'.",
        )

    if "IN_REVIEW" not in ALLOWED_REVIEW_TRANSITIONS.get(item.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot claim review item in terminal status '{item.status}'. Admin reopen is required.",
        )

    now = datetime.now(UTC)
    prior_status = item.status
    next_version = int(item.version) + 1
    history = list(item.decision_history or [])
    history.append(
        {
            "event": "CLAIMED_FOR_REVIEW",
            "from_status": prior_status,
            "to_status": "IN_REVIEW",
            "actor_subject": principal.subject,
            "actor_role": principal.role.value,
            "version": next_version,
            "timestamp": now.isoformat(),
        }
    )

    item.previous_status = prior_status
    item.status = "IN_REVIEW"
    item.claimed_by_subject = principal.subject
    item.claimed_at = now
    item.version = next_version
    item.decision_history = history

    try:
        record_audit_event(
            db,
            event_type="HUMAN_REVIEW_CLAIMED",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="human_review_item",
            resource_id=str(item.id),
            outcome="SUCCESS",
            details={
                "screening_run_id": str(item.screening_run_id),
                "nct_id": item.nct_id,
                "from_status": prior_status,
                "to_status": "IN_REVIEW",
                "version": next_version,
            },
        )
        db.commit()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return _serialize_review(item)


@api_router.post("/reviews/{review_id}/decision", response_model=HumanReviewItemSchema, tags=["Human Review"])
def submit_review_decision(
    review_id: UUID,
    req: ReviewDecisionRequest,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.CLINICIAN_REVIEWER, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> HumanReviewItemSchema:
    item = (
        db.execute(select(HumanReviewItem).where(HumanReviewItem.id == review_id).with_for_update())
        .scalar_one_or_none()
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review item not found.")

    if int(item.version) != req.expected_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Concurrent modification conflict on review {review_id}: "
                f"expected version {req.expected_version}, current version {item.version}."
            ),
        )

    allowed_targets = ALLOWED_REVIEW_TRANSITIONS.get(item.status, set())
    if req.decision not in allowed_targets:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Invalid state transition from '{item.status}' to '{req.decision}'. "
                "Finalized decisions cannot be overwritten without an audited admin reopen."
            ),
        )

    # Protect active reviewer ownership against unauthorized cross-reviewer overwrite
    if (
        item.status == "IN_REVIEW"
        and item.claimed_by_subject
        and item.claimed_by_subject != principal.subject
        and principal.role != Role.ADMIN
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Review item is actively claimed by '{item.claimed_by_subject}'. "
                "Another clinician cannot overwrite this in-progress review."
            ),
        )

    now = datetime.now(UTC)
    prior_status = item.status
    next_version = int(item.version) + 1
    history = list(item.decision_history or [])
    history.append(
        {
            "event": "DECISION_SUBMITTED",
            "from_status": prior_status,
            "to_status": req.decision,
            "actor_subject": principal.subject,
            "actor_role": principal.role.value,
            "version": next_version,
            "timestamp": now.isoformat(),
            "notes": req.reviewer_notes,
        }
    )

    item.previous_status = prior_status
    item.status = req.decision
    item.reviewer_subject = principal.subject
    item.reviewer_notes = req.reviewer_notes
    item.reviewed_at = now
    item.version = next_version
    item.decision_history = history

    try:
        record_audit_event(
            db,
            event_type="HUMAN_REVIEW_DECISION_SUBMITTED",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="human_review_item",
            resource_id=str(item.id),
            outcome="SUCCESS",
            details={
                "screening_run_id": str(item.screening_run_id),
                "nct_id": item.nct_id,
                "from_status": prior_status,
                "decision": req.decision,
                "version": next_version,
                "reviewer_notes": req.reviewer_notes,
            },
        )
        db.commit()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return _serialize_review(item)


@api_router.post("/reviews/{review_id}/reopen", response_model=HumanReviewItemSchema, tags=["Human Review"])
def reopen_finalized_review(
    review_id: UUID,
    req: ReviewReopenRequest,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> HumanReviewItemSchema:
    item = (
        db.execute(select(HumanReviewItem).where(HumanReviewItem.id == review_id).with_for_update())
        .scalar_one_or_none()
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review item not found.")

    if int(item.version) != req.expected_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Concurrent modification conflict on review {review_id}: "
                f"expected version {req.expected_version}, current version {item.version}."
            ),
        )

    if item.status not in {"APPROVED_FOR_OUTREACH", "DECLINED_INELIGIBLE"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only finalized review items can be reopened (current status: '{item.status}').",
        )

    now = datetime.now(UTC)
    prior_status = item.status
    next_version = int(item.version) + 1
    history = list(item.decision_history or [])
    history.append(
        {
            "event": "ADMIN_REOPENED",
            "from_status": prior_status,
            "to_status": "IN_REVIEW",
            "actor_subject": principal.subject,
            "actor_role": principal.role.value,
            "version": next_version,
            "timestamp": now.isoformat(),
            "notes": req.reopen_reason,
        }
    )

    item.previous_status = prior_status
    item.status = "IN_REVIEW"
    item.claimed_by_subject = principal.subject
    item.claimed_at = now
    item.version = next_version
    item.decision_history = history

    try:
        record_audit_event(
            db,
            event_type="HUMAN_REVIEW_ADMIN_REOPENED",
            actor_subject=principal.subject,
            actor_role=principal.role.value,
            resource_type="human_review_item",
            resource_id=str(item.id),
            outcome="SUCCESS",
            details={
                "screening_run_id": str(item.screening_run_id),
                "nct_id": item.nct_id,
                "from_status": prior_status,
                "to_status": "IN_REVIEW",
                "version": next_version,
                "reopen_reason": req.reopen_reason,
            },
        )
        db.commit()
    except AuditPersistenceError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return _serialize_review(item)


# ------------------------------------------------------------------------------
# Tamper-Evident Audit History
# ------------------------------------------------------------------------------
@api_router.get("/audit", response_model=list[AuditEventSchema], tags=["Audit"])
def list_audit_events(
    event_type: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[AuditEventSchema]:
    stmt = select(AuditEvent)
    if event_type:
        stmt = stmt.where(AuditEvent.event_type == event_type.upper())
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome.upper())
    stmt = stmt.order_by(AuditEvent.sequence_number.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [
        AuditEventSchema(
            id=ev.id,
            sequence_number=int(ev.sequence_number),
            hash_version=int(ev.hash_version),
            event_type=ev.event_type,
            actor_subject=ev.actor_subject,
            actor_role=ev.actor_role,
            resource_type=ev.resource_type,
            resource_id=ev.resource_id,
            http_method=ev.http_method,
            http_path=ev.http_path,
            status_code=ev.status_code,
            outcome=ev.outcome,
            details=ev.details or {},
            previous_hash=ev.previous_hash,
            event_hash=ev.event_hash,
            created_at=ev.created_at,
        )
        for ev in rows
    ]


@api_router.get("/audit/verify", response_model=AuditVerifyResponse, tags=["Audit"])
def verify_audit_integrity(
    _: AuthenticatedPrincipal = Depends(require_roles(Role.AUDITOR, Role.CLINICIAN_REVIEWER, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> AuditVerifyResponse:
    res = verify_audit_chain_detailed(db)
    return AuditVerifyResponse(
        chain_valid=res.chain_valid,
        event_count=res.event_count,
        storage_model=res.storage_model,
        db_append_only_trigger_active=res.db_append_only_trigger_active,
        first_invalid_sequence=res.first_invalid_sequence,
        integrity_scope_note=res.integrity_scope_note,
    )


# ------------------------------------------------------------------------------
# Evaluation Results & System Metrics
# ------------------------------------------------------------------------------
@api_router.get("/evaluations", tags=["Evaluation"])
def get_evaluation_results(
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    db_runs = db.execute(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(10)).scalars().all()
    serialized_db = [
        {
            "id": str(r.id),
            "run_name": r.run_name,
            "dataset_split": r.dataset_split,
            "corpus_protocol_count": r.corpus_protocol_count,
            "query_count": r.query_count,
            "pair_count": r.pair_count,
            "results": r.results,
            "created_at": r.created_at.isoformat(),
        }
        for r in db_runs
    ]

    latest_file_data = None
    for candidate_path in [
        Path("/app/results/benchmark_corrected.json"),
        Path("results/benchmark_corrected.json"),
        Path("/app/results/benchmark_latest.json"),
        Path("results/benchmark_latest.json"),
    ]:
        if candidate_path.exists():
            try:
                latest_file_data = json.loads(candidate_path.read_text(encoding="utf-8"))
                break
            except Exception:
                pass

    baseline_file_data = None
    for candidate_path in [
        Path("/app/results/benchmark_test.json"),
        Path("results/benchmark_test.json"),
    ]:
        if candidate_path.exists():
            try:
                baseline_file_data = json.loads(candidate_path.read_text(encoding="utf-8"))
                break
            except Exception:
                pass

    return {
        "latest_benchmark_artifact": latest_file_data,
        "baseline_benchmark_artifact": baseline_file_data,
        "stored_runs": serialized_db,
    }


@api_router.get("/metrics/summary", tags=["Telemetry"])
def get_system_metrics(
    _: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    protocol_count = db.execute(select(func.count(Protocol.id))).scalar_one()
    version_count = db.execute(select(func.count(ProtocolVersion.id))).scalar_one()
    chunk_count = db.execute(select(func.count(ProtocolChunk.id))).scalar_one()
    patient_count = db.execute(select(func.count(SyntheticPatient.id))).scalar_one()
    screening_count = db.execute(select(func.count(ScreeningRun.id))).scalar_one()
    pending_reviews = db.execute(
        select(func.count(HumanReviewItem.id)).where(HumanReviewItem.status == "PENDING")
    ).scalar_one()
    audit_count = db.execute(select(func.count(AuditEvent.id))).scalar_one()
    emb_ok, emb_msg = embedding_service.is_healthy(settings=settings)

    return {
        "telemetry": metrics_registry.summary(),
        "corpus": {
            "protocols": int(protocol_count),
            "protocol_versions": int(version_count),
            "chunks": int(chunk_count),
            "synthetic_patients": int(patient_count),
            "screening_runs": int(screening_count),
            "pending_human_reviews": int(pending_reviews),
            "audit_events": int(audit_count),
        },
        "health": {
            "database_connected": check_db_connectivity(),
            "embedding_healthy": emb_ok,
            "embedding_provider": emb_msg,
        },
    }
