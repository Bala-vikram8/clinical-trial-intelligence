"""add exact citation version and character span columns to criterion_evaluations

Revision ID: 0004_citation_spans
Revises: 0003_review_and_audit_hardening
Create Date: 2026-12-12
"""
from __future__ import annotations

from alembic import op

revision = "0004_citation_spans"
down_revision = "0003_review_and_audit_hardening"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE criterion_evaluations
            ADD COLUMN IF NOT EXISTS citation_protocol_version_id UUID,
            ADD COLUMN IF NOT EXISTS citation_char_start INTEGER,
            ADD COLUMN IF NOT EXISTS citation_char_end INTEGER;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE criterion_evaluations
            DROP COLUMN IF EXISTS citation_char_end,
            DROP COLUMN IF EXISTS citation_char_start,
            DROP COLUMN IF EXISTS citation_protocol_version_id;
        """
    )
