from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.security import Role


class ErrorResponse(BaseModel):
    error: str
    detail: str
    status_code: int


class TokenRequest(BaseModel):
    subject: str = Field(min_length=2, max_length=120, examples=["dr.chen@demo.local"])
    role: Role
    display_name: str | None = Field(default=None, max_length=120)


class DevLoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=120, examples=["dr.patel@demo.local"])
    password: str = Field(min_length=4, max_length=128)
    requested_role: Role | None = None


class DevPersonaInfo(BaseModel):
    username: str
    role: Role
    display_name: str


class AuthConfigResponse(BaseModel):
    app_env: str
    auth_mode: str
    dev_auth_enabled: bool
    entra_configured: bool
    dev_personas: list[DevPersonaInfo] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Role
    subject: str
    auth_provider: str = "dev_local_jwt"
    expires_at: datetime


class PrincipalResponse(BaseModel):
    subject: str
    role: Role
    auth_provider: str
    display_name: str


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str | None = None
    embedding_service: str | None = None
    disclaimer: str = (
        "Independent clinical decision support prototype using synthetic data only. "
        "Does not make final clinical eligibility decisions and is not HIPAA-certified."
    )


class ProtocolIngestRequest(BaseModel):
    nct_ids: list[str] = Field(default_factory=list, max_length=50)
    query_cond: str | None = Field(default=None, max_length=200)
    max_studies: int = Field(default=10, ge=1, le=50)
    raw_study: dict[str, Any] | None = None
    generate_embeddings: bool = True


class ProtocolIngestItem(BaseModel):
    nct_id: str
    version_number: int
    created_new_version: bool
    title: str
    criteria_count: int
    unsupported_count: int


class ProtocolIngestResponse(BaseModel):
    ingested: list[ProtocolIngestItem]
    total_processed: int


class ProtocolSummary(BaseModel):
    id: UUID
    nct_id: str
    title: str
    phase: str | None
    status: str | None
    study_type: str | None
    conditions: list[str]
    active_version_id: UUID | None
    updated_at: datetime


class ProtocolVersionSummary(BaseModel):
    id: UUID
    version_number: int
    content_hash: str
    last_update_post_date: str | None
    retrieved_at: datetime
    sex: str
    minimum_age_years: float | None
    maximum_age_years: float | None
    is_active: bool


class CriterionSchema(BaseModel):
    id: UUID
    criterion_index: int
    polarity: str
    raw_text: str
    normalized_text: str
    is_supported: bool
    unsupported_reason: str | None
    rule_ast: dict[str, Any]
    parse_confidence: float


class ChunkSchema(BaseModel):
    id: UUID
    chunk_index: int
    section_type: str
    text: str
    char_start: int
    char_end: int


class ProtocolDetailResponse(BaseModel):
    protocol: ProtocolSummary
    active_version: ProtocolVersionSummary | None
    raw_eligibility_text: str
    criteria: list[CriterionSchema]
    chunks: list[ChunkSchema]


class MeasurementInput(BaseModel):
    value: float
    unit: str | None = None
    measured_at: str | None = None


class ConditionInput(BaseModel):
    code: str = Field(min_length=1, max_length=100)
    status: Literal["PRESENT", "ABSENT"] = "PRESENT"
    label: str | None = None
    duration_days: float | None = Field(default=None, ge=0)
    days_since_event: float | None = Field(default=None, ge=0)


class MedicationInput(BaseModel):
    code: str = Field(min_length=1, max_length=100)
    status: Literal["PRESENT", "ABSENT"] = "PRESENT"
    label: str | None = None
    duration_days: float | None = Field(default=None, ge=0)
    days_since_last_dose: float | None = Field(default=None, ge=0)


class PatientCreateRequest(BaseModel):
    patient_code: str | None = Field(default=None, max_length=64)
    cohort: Literal["interactive", "dev", "test"] = "interactive"
    age_years: float = Field(ge=0.0, le=120.0)
    sex: Literal["MALE", "FEMALE", "OTHER", "UNKNOWN"]
    vitals: dict[str, MeasurementInput] = Field(default_factory=dict)
    labs: dict[str, MeasurementInput] = Field(default_factory=dict)
    conditions: list[ConditionInput] = Field(default_factory=list)
    medications: list[MedicationInput] = Field(default_factory=list)
    clinical_notes: str = Field(default="", max_length=4000)


class PatientResponse(BaseModel):
    id: UUID
    patient_code: str
    cohort: str
    age_years: float
    sex: str
    raw_profile: dict[str, Any]
    normalized_profile: dict[str, Any]
    created_at: datetime


class TrialSearchRequest(BaseModel):
    query: str | None = Field(default=None, max_length=2000)
    patient_id: UUID | None = None
    mode: Literal["bm25", "dense", "hybrid_rrf", "hybrid_rerank", "hybrid_adaptive"] = "hybrid_adaptive"
    top_k: int = Field(default=10, ge=1, le=50)
    status_filter: str | None = Field(default=None, max_length=64)
    condition_filter: str | None = Field(default=None, max_length=128)


class TrialSearchCandidateSchema(BaseModel):
    nct_id: str
    protocol_id: UUID
    protocol_version_id: UUID
    version_number: int
    title: str
    phase: str | None
    status: str | None
    conditions: list[str]
    best_passage: str
    bm25_rank: int | None
    bm25_score: float | None
    dense_rank: int | None
    dense_score: float | None
    rrf_rank: int | None
    rrf_score: float | None
    rerank_rank: int | None
    rerank_score: float | None
    reranker_invoked: bool = False


class TrialSearchResponse(BaseModel):
    mode: str
    query_used: str
    reranker_invoked: bool = False
    rerank_trigger_reason: str | None = None
    candidates: list[TrialSearchCandidateSchema]


class ScreenRequest(BaseModel):
    patient_id: UUID
    retrieval_mode: Literal["bm25", "dense", "hybrid_rrf", "hybrid_rerank", "hybrid_adaptive"] = "hybrid_adaptive"
    top_k: int = Field(default=5, ge=1, le=20)
    status_filter: str | None = None
    condition_filter: str | None = None
    nct_ids: list[str] | None = None
    include_explanation: bool = True


class CriterionEvaluationSchema(BaseModel):
    id: UUID
    polarity: str
    raw_text: str
    rule_summary: str
    status: str
    patient_evidence: dict[str, Any]
    citation_chunk_id: UUID | None
    citation_protocol_version_id: UUID | None = None
    citation_char_start: int | None = None
    citation_char_end: int | None = None
    citation_verified: bool
    reason: str


class ScreeningRunSummarySchema(BaseModel):
    id: UUID
    batch_id: UUID | None
    patient_id: UUID
    protocol_version_id: UUID
    nct_id: str
    outcome: str
    bm25_rank: int | None
    bm25_score: float | None
    dense_rank: int | None
    dense_score: float | None
    rrf_rank: int | None
    rrf_score: float | None
    rerank_rank: int | None
    rerank_score: float | None
    matched_inclusion_count: int
    failed_inclusion_count: int
    triggered_exclusion_count: int
    unknown_count: int
    unsupported_count: int
    citation_verified: bool
    requires_human_review: bool
    latency_ms: float
    created_at: datetime


class ScreeningRunDetailSchema(ScreeningRunSummarySchema):
    missing_checklist: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    explanation_text: str | None
    explanation_provider: str | None
    criterion_evaluations: list[CriterionEvaluationSchema]


class ScreenResponse(BaseModel):
    batch_id: UUID
    patient_id: UUID
    query_text: str
    retrieval_mode: str
    total_latency_ms: float
    runs: list[ScreeningRunDetailSchema]


class ExplainResponse(BaseModel):
    run_id: UUID
    nct_id: str
    explanation_text: str
    explanation_provider: str
    citation_verified: bool
    groundedness_report: dict[str, Any] = Field(default_factory=dict)


class HumanReviewItemSchema(BaseModel):
    id: UUID
    screening_run_id: UUID
    patient_id: UUID
    nct_id: str
    protocol_version_id: UUID
    trigger_reasons: list[str]
    status: str
    previous_status: str | None = None
    version: int = 1
    assigned_role: str
    claimed_by_subject: str | None = None
    claimed_at: datetime | None = None
    reviewer_subject: str | None
    reviewer_notes: str | None
    decision_history: list[dict[str, Any]] = Field(default_factory=list)
    reviewed_at: datetime | None
    created_at: datetime


class ReviewClaimRequest(BaseModel):
    expected_version: int = Field(ge=1)


class ReviewDecisionRequest(BaseModel):
    decision: Literal["APPROVED_FOR_OUTREACH", "DECLINED_INELIGIBLE", "NEEDS_MORE_DATA"]
    reviewer_notes: str = Field(min_length=5, max_length=2000)
    expected_version: int = Field(ge=1)


class ReviewReopenRequest(BaseModel):
    expected_version: int = Field(ge=1)
    reopen_reason: str = Field(min_length=10, max_length=1000)


class AuditEventSchema(BaseModel):
    id: UUID
    sequence_number: int = 0
    hash_version: int = 2
    event_type: str
    actor_subject: str
    actor_role: str
    resource_type: str
    resource_id: str
    http_method: str | None
    http_path: str | None
    status_code: int | None
    outcome: str
    details: dict[str, Any]
    previous_hash: str
    event_hash: str
    created_at: datetime


class AuditVerifyResponse(BaseModel):
    chain_valid: bool
    event_count: int
    storage_model: str = "tamper_evident_append_only_postgres"
    db_append_only_trigger_active: bool = False
    first_invalid_sequence: int | None = None
    integrity_scope_note: str = ""
