"""approval rules

Approvals record which rule approved them and the facts it checked, or per rule which condition
failed when a person has to decide. See ADR 0010.

Revision ID: 5c1e7d2a8b40
Revises: 4b8f2c1a9d70
Create Date: 2026-10-30 09:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '5c1e7d2a8b40'
down_revision = '4b8f2c1a9d70'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'approvals',
        sa.Column(
            'rule_check',
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.create_index(
        'ix_approvals_destination_auto_decided',
        'approvals',
        ['destination_id', 'auto', 'decided_at'],
    )


def downgrade() -> None:
    op.drop_index('ix_approvals_destination_auto_decided', table_name='approvals')
    op.drop_column('approvals', 'rule_check')
