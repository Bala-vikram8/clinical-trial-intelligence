"""harden human review state transitions/concurrency and tamper-evident audit trail

Revision ID: 0003_review_and_audit_hardening
Revises: 0002_widen_criterion_status
Create Date: 2026-12-12
"""
from __future__ import annotations

from alembic import op

revision = "0003_review_and_audit_hardening"
down_revision = "0002_widen_criterion_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1) Human review queue optimistic locking, claim ownership, and state transition history
    op.execute(
        """
        ALTER TABLE human_review_queue
            ADD COLUMN IF NOT EXISTS previous_status VARCHAR(32),
            ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1,
            ADD COLUMN IF NOT EXISTS claimed_by_subject VARCHAR(128),
            ADD COLUMN IF NOT EXISTS claimed_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS decision_history JSONB NOT NULL DEFAULT '[]'::jsonb;
        """
    )

    # 2) Audit events monotonic sequence number, hash version, and PostgreSQL append-only guard trigger
    op.execute(
        """
        ALTER TABLE audit_events
            ADD COLUMN IF NOT EXISTS sequence_number BIGINT,
            ADD COLUMN IF NOT EXISTS hash_version INTEGER NOT NULL DEFAULT 2;
        """
    )
    # Backfill sequence_number and mark pre-existing rows hash_version=1 if needed
    op.execute(
        """
        WITH ordered AS (
            SELECT id, ROW_NUMBER() OVER (ORDER BY created_at ASC, id ASC) AS seq
            FROM audit_events
            WHERE sequence_number IS NULL
        )
        UPDATE audit_events a
        SET sequence_number = ordered.seq,
            hash_version = 1
        FROM ordered
        WHERE a.id = ordered.id;
        """
    )
    op.execute("ALTER TABLE audit_events ALTER COLUMN sequence_number SET NOT NULL;")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ix_audit_events_sequence_number
        ON audit_events (sequence_number);
        """
    )

    # PostgreSQL append-only guard trigger (provides tamper-evident DB-layer write protection;
    # note: genuine WORM immutability still requires external immutable storage such as Azure Immutable Blob Storage).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION cti_prevent_audit_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only (tamper-evident); UPDATE and DELETE operations are prohibited.';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger
                WHERE tgname = 'trg_audit_events_append_only'
                  AND tgrelid = 'audit_events'::regclass
            ) THEN
                CREATE TRIGGER trg_audit_events_append_only
                BEFORE UPDATE OR DELETE ON audit_events
                FOR EACH ROW
                EXECUTE FUNCTION cti_prevent_audit_mutation();
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_events_append_only ON audit_events;")
    op.execute("DROP FUNCTION IF EXISTS cti_prevent_audit_mutation();")
    op.execute("DROP INDEX IF EXISTS ix_audit_events_sequence_number;")
    op.execute(
        """
        ALTER TABLE audit_events
            DROP COLUMN IF EXISTS hash_version,
            DROP COLUMN IF EXISTS sequence_number;
        """
    )
    op.execute(
        """
        ALTER TABLE human_review_queue
            DROP COLUMN IF EXISTS decision_history,
            DROP COLUMN IF EXISTS claimed_at,
            DROP COLUMN IF EXISTS claimed_by_subject,
            DROP COLUMN IF EXISTS version,
            DROP COLUMN IF EXISTS previous_status;
        """
    )
