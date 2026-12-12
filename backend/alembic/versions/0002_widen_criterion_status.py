"""widen criterion_evaluations.status to varchar(48)

Revision ID: 0002_widen_criterion_status
Revises: 0001_initial_schema
Create Date: 2026-12-12
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_widen_criterion_status"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "criterion_evaluations",
        "status",
        existing_type=sa.String(length=24),
        type_=sa.String(length=48),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "criterion_evaluations",
        "status",
        existing_type=sa.String(length=48),
        type_=sa.String(length=24),
        existing_nullable=False,
    )
