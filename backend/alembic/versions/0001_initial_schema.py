"""initial schema with pgvector

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-12
"""
from __future__ import annotations

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    op.create_table(
        "protocols",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("nct_id", sa.String(length=32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("official_title", sa.Text(), nullable=True),
        sa.Column("brief_summary", sa.Text(), nullable=True),
        sa.Column("phase", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=True),
        sa.Column("study_type", sa.String(length=64), nullable=True),
        sa.Column("sponsor", sa.Text(), nullable=True),
        sa.Column("conditions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("interventions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("active_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_protocols_nct_id", "protocols", ["nct_id"], unique=True)
    op.create_index("ix_protocols_status", "protocols", ["status"], unique=False)

    op.create_table(
        "protocol_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("protocol_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("protocols.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("last_update_post_date", sa.String(length=32), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("raw_eligibility_text", sa.Text(), nullable=False),
        sa.Column("sex", sa.String(length=32), nullable=False),
        sa.Column("minimum_age_years", sa.Float(), nullable=True),
        sa.Column("maximum_age_years", sa.Float(), nullable=True),
        sa.Column("healthy_volunteers", sa.Boolean(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("protocol_id", "version_number", name="uq_protocol_version_num"),
        sa.UniqueConstraint("protocol_id", "content_hash", name="uq_protocol_content_hash"),
    )
    op.create_index("ix_protocol_versions_protocol_id", "protocol_versions", ["protocol_id"], unique=False)

    op.create_table(
        "protocol_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("protocol_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nct_id", sa.String(length=32), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("section_type", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(768), nullable=True),
    )
    op.create_index("ix_protocol_chunks_protocol_version_id", "protocol_chunks", ["protocol_version_id"], unique=False)
    op.create_index("ix_protocol_chunks_nct_id", "protocol_chunks", ["nct_id"], unique=False)
    op.create_index("ix_protocol_chunks_section_type", "protocol_chunks", ["section_type"], unique=False)
    op.execute(
        "CREATE INDEX ix_protocol_chunks_embedding_hnsw ON protocol_chunks USING hnsw (embedding vector_cosine_ops)"
    )

    op.create_table(
        "eligibility_criteria",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("protocol_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("protocol_chunks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criterion_index", sa.Integer(), nullable=False),
        sa.Column("polarity", sa.String(length=16), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("is_supported", sa.Boolean(), nullable=False),
        sa.Column("unsupported_reason", sa.Text(), nullable=True),
        sa.Column("rule_ast", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("parse_confidence", sa.Float(), nullable=False),
    )
    op.create_index("ix_eligibility_criteria_protocol_version_id", "eligibility_criteria", ["protocol_version_id"], unique=False)

    op.create_table(
        "synthetic_patients",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_code", sa.String(length=64), nullable=False),
        sa.Column("cohort", sa.String(length=32), nullable=False),
        sa.Column("age_years", sa.Float(), nullable=False),
        sa.Column("sex", sa.String(length=16), nullable=False),
        sa.Column("raw_profile", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("normalized_profile", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_synthetic_patients_patient_code", "synthetic_patients", ["patient_code"], unique=True)
    op.create_index("ix_synthetic_patients_cohort", "synthetic_patients", ["cohort"], unique=False)

    op.create_table(
        "screening_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("synthetic_patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("retrieval_mode", sa.String(length=32), nullable=False),
        sa.Column("actor_subject", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("total_latency_ms", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_screening_batches_patient_id", "screening_batches", ["patient_id"], unique=False)

    op.create_table(
        "screening_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("screening_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("synthetic_patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("protocol_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nct_id", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("bm25_rank", sa.Integer(), nullable=True),
        sa.Column("bm25_score", sa.Float(), nullable=True),
        sa.Column("dense_rank", sa.Integer(), nullable=True),
        sa.Column("dense_score", sa.Float(), nullable=True),
        sa.Column("rrf_rank", sa.Integer(), nullable=True),
        sa.Column("rrf_score", sa.Float(), nullable=True),
        sa.Column("rerank_rank", sa.Integer(), nullable=True),
        sa.Column("rerank_score", sa.Float(), nullable=True),
        sa.Column("matched_inclusion_count", sa.Integer(), nullable=False),
        sa.Column("failed_inclusion_count", sa.Integer(), nullable=False),
        sa.Column("triggered_exclusion_count", sa.Integer(), nullable=False),
        sa.Column("unknown_count", sa.Integer(), nullable=False),
        sa.Column("unsupported_count", sa.Integer(), nullable=False),
        sa.Column("missing_checklist", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("citations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("citation_verified", sa.Boolean(), nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("explanation_text", sa.Text(), nullable=True),
        sa.Column("explanation_provider", sa.String(length=64), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_screening_runs_batch_id", "screening_runs", ["batch_id"], unique=False)
    op.create_index("ix_screening_runs_patient_id", "screening_runs", ["patient_id"], unique=False)
    op.create_index("ix_screening_runs_protocol_version_id", "screening_runs", ["protocol_version_id"], unique=False)
    op.create_index("ix_screening_runs_nct_id", "screening_runs", ["nct_id"], unique=False)
    op.create_index("ix_screening_runs_outcome", "screening_runs", ["outcome"], unique=False)

    op.create_table(
        "criterion_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("screening_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("screening_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("criterion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("eligibility_criteria.id", ondelete="SET NULL"), nullable=True),
        sa.Column("polarity", sa.String(length=16), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("rule_summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("patient_evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("citation_chunk_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("citation_verified", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
    )
    op.create_index("ix_criterion_evaluations_screening_run_id", "criterion_evaluations", ["screening_run_id"], unique=False)

    op.create_table(
        "human_review_queue",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("screening_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("screening_runs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("synthetic_patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nct_id", sa.String(length=32), nullable=False),
        sa.Column("protocol_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("protocol_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("trigger_reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("assigned_role", sa.String(length=64), nullable=False),
        sa.Column("reviewer_subject", sa.String(length=128), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_human_review_queue_patient_id", "human_review_queue", ["patient_id"], unique=False)
    op.create_index("ix_human_review_queue_nct_id", "human_review_queue", ["nct_id"], unique=False)
    op.create_index("ix_human_review_queue_status", "human_review_queue", ["status"], unique=False)

    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor_subject", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=False),
        sa.Column("http_method", sa.String(length=16), nullable=True),
        sa.Column("http_path", sa.String(length=256), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("previous_hash", sa.String(length=64), nullable=False),
        sa.Column("event_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_event_type", "audit_events", ["event_type"], unique=False)
    op.create_index("ix_audit_events_actor_subject", "audit_events", ["actor_subject"], unique=False)
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"], unique=False)

    op.create_table(
        "evaluation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_name", sa.String(length=128), nullable=False),
        sa.Column("dataset_split", sa.String(length=32), nullable=False),
        sa.Column("corpus_protocol_count", sa.Integer(), nullable=False),
        sa.Column("query_count", sa.Integer(), nullable=False),
        sa.Column("pair_count", sa.Integer(), nullable=False),
        sa.Column("results", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("evaluation_runs")
    op.drop_table("audit_events")
    op.drop_table("human_review_queue")
    op.drop_table("criterion_evaluations")
    op.drop_table("screening_runs")
    op.drop_table("screening_batches")
    op.drop_table("synthetic_patients")
    op.drop_table("eligibility_criteria")
    op.drop_table("protocol_chunks")
    op.drop_table("protocol_versions")
    op.drop_table("protocols")
