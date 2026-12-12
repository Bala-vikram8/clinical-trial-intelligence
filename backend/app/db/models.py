from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Protocol(Base):
    __tablename__ = "protocols"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nct_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    official_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    brief_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    phase: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    study_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sponsor: Mapped[str | None] = mapped_column(Text, nullable=True)
    conditions: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    interventions: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    versions: Mapped[list[ProtocolVersion]] = relationship(
        back_populates="protocol", cascade="all, delete-orphan", order_by="ProtocolVersion.version_number.desc()"
    )


class ProtocolVersion(Base):
    __tablename__ = "protocol_versions"
    __table_args__ = (
        UniqueConstraint("protocol_id", "version_number", name="uq_protocol_version_num"),
        UniqueConstraint("protocol_id", "content_hash", name="uq_protocol_content_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    protocol_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("protocols.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_update_post_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    raw_eligibility_text: Mapped[str] = mapped_column(Text, nullable=False)
    sex: Mapped[str] = mapped_column(String(32), default="ALL", nullable=False)
    minimum_age_years: Mapped[float | None] = mapped_column(Float, nullable=True)
    maximum_age_years: Mapped[float | None] = mapped_column(Float, nullable=True)
    healthy_volunteers: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    protocol: Mapped[Protocol] = relationship(back_populates="versions")
    chunks: Mapped[list[ProtocolChunk]] = relationship(back_populates="protocol_version", cascade="all, delete-orphan")
    criteria: Mapped[list[EligibilityCriterion]] = relationship(back_populates="protocol_version", cascade="all, delete-orphan")


class ProtocolChunk(Base):
    __tablename__ = "protocol_chunks"
    __table_args__ = (
        Index("ix_protocol_chunks_embedding_hnsw", "embedding", postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    protocol_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    nct_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(768), nullable=True)

    protocol_version: Mapped[ProtocolVersion] = relationship(back_populates="chunks")


class EligibilityCriterion(Base):
    __tablename__ = "eligibility_criteria"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    protocol_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("protocol_chunks.id", ondelete="SET NULL"), nullable=True)
    criterion_index: Mapped[int] = mapped_column(Integer, nullable=False)
    polarity: Mapped[str] = mapped_column(String(16), nullable=False)  # INCLUSION | EXCLUSION
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_supported: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    unsupported_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rule_ast: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    parse_confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    protocol_version: Mapped[ProtocolVersion] = relationship(back_populates="criteria")


class SyntheticPatient(Base):
    __tablename__ = "synthetic_patients"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    cohort: Mapped[str] = mapped_column(String(32), default="interactive", nullable=False, index=True)  # dev | test | interactive
    age_years: Mapped[float] = mapped_column(Float, nullable=False)
    sex: Mapped[str] = mapped_column(String(16), nullable=False)
    raw_profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    normalized_profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ScreeningBatch(Base):
    __tablename__ = "screening_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("synthetic_patients.id", ondelete="CASCADE"), nullable=False, index=True)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    retrieval_mode: Mapped[str] = mapped_column(String(32), default="hybrid_rerank_eligibility", nullable=False)
    actor_subject: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    total_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    runs: Mapped[list[ScreeningRun]] = relationship(back_populates="batch", cascade="all, delete-orphan")


class ScreeningRun(Base):
    __tablename__ = "screening_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("screening_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("synthetic_patients.id", ondelete="CASCADE"), nullable=False, index=True)
    protocol_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    nct_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # POTENTIALLY_ELIGIBLE | INELIGIBLE | INSUFFICIENT_EVIDENCE
    bm25_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bm25_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    dense_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dense_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    rrf_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rrf_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    rerank_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rerank_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    matched_inclusion_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_inclusion_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    triggered_exclusion_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unknown_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unsupported_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    missing_checklist: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    citation_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    explanation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    batch: Mapped[ScreeningBatch | None] = relationship(back_populates="runs")
    criterion_evaluations: Mapped[list[CriterionEvaluation]] = relationship(back_populates="screening_run", cascade="all, delete-orphan")
    review_item: Mapped[HumanReviewItem | None] = relationship(back_populates="screening_run", uselist=False, cascade="all, delete-orphan")


class CriterionEvaluation(Base):
    __tablename__ = "criterion_evaluations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    screening_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("screening_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("eligibility_criteria.id", ondelete="SET NULL"), nullable=True)
    polarity: Mapped[str] = mapped_column(String(16), nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    rule_summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(48), nullable=False)  # MET | NOT_MET | UNKNOWN | UNSUPPORTED | NEEDS_CONSENT_VERIFICATION
    patient_evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    citation_chunk_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    citation_protocol_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    citation_char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    citation_char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    citation_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    screening_run: Mapped[ScreeningRun] = relationship(back_populates="criterion_evaluations")


class HumanReviewItem(Base):
    __tablename__ = "human_review_queue"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    screening_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("screening_runs.id", ondelete="CASCADE"), unique=True, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("synthetic_patients.id", ondelete="CASCADE"), nullable=False, index=True)
    nct_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    protocol_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False)
    trigger_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False, index=True)  # PENDING | IN_REVIEW | NEEDS_MORE_DATA | APPROVED_FOR_OUTREACH | DECLINED_INELIGIBLE
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    assigned_role: Mapped[str] = mapped_column(String(64), default="clinician_reviewer", nullable=False)
    claimed_by_subject: Mapped[str | None] = mapped_column(String(128), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_subject: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_history: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    screening_run: Mapped[ScreeningRun] = relationship(back_populates="review_item")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sequence_number: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    hash_version: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_subject: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    http_method: Mapped[str | None] = mapped_column(String(16), nullable=True)
    http_path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)  # SUCCESS | DENIED | FAILED_CLOSED | ERROR
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_name: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_split: Mapped[str] = mapped_column(String(32), nullable=False)
    corpus_protocol_count: Mapped[int] = mapped_column(Integer, nullable=False)
    query_count: Mapped[int] = mapped_column(Integer, nullable=False)
    pair_count: Mapped[int] = mapped_column(Integer, nullable=False)
    results: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
