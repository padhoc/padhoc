"""approval keys

A connected app passes on what its people decided, with an approval key (ADR 0017). The approval
keeps the key, its name at the time and the person as the app named them.

Revision ID: 2c8e5f7a1b46
Revises: 9d4c2b7e1f35
Create Date: 2026-12-16 12:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = '2c8e5f7a1b46'
down_revision = '9d4c2b7e1f35'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('approvals', sa.Column('decided_by_token_id', sa.UUID(), nullable=True))
    op.create_foreign_key(
        'fk_approvals_decided_by_token', 'approvals', 'api_tokens',
        ['decided_by_token_id'], ['id'], ondelete='SET NULL',
    )
    op.add_column('approvals', sa.Column('decided_via', sa.String(length=200), nullable=True))
    op.add_column('approvals', sa.Column('decided_by_ref', sa.String(length=200), nullable=True))
    op.add_column('approvals', sa.Column('decided_by_name', sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column('approvals', 'decided_by_name')
    op.drop_column('approvals', 'decided_by_ref')
    op.drop_column('approvals', 'decided_via')
    op.drop_constraint('fk_approvals_decided_by_token', 'approvals', type_='foreignkey')
    op.drop_column('approvals', 'decided_by_token_id')
