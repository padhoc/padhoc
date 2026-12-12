"""account provisioning

Who made an account, and whether its owner has shown the address is theirs. An account a
workspace manager made, with a password the manager chose, is only attached to another
workspace once its owner signed in with an e-mailed link (security audit run 1).

Revision ID: 9d4c2b7e1f35
Revises: 3e9a7c5b1d24
Create Date: 2026-12-13 10:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = '9d4c2b7e1f35'
down_revision = '3e9a7c5b1d24'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('provisioned_by_workspace_id', sa.UUID(), nullable=True))
    op.create_foreign_key(
        'fk_users_provisioned_by_workspace', 'users', 'workspaces',
        ['provisioned_by_workspace_id'], ['id'], ondelete='SET NULL',
    )
    op.add_column('users', sa.Column('email_verified_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'email_verified_at')
    op.drop_constraint('fk_users_provisioned_by_workspace', 'users', type_='foreignkey')
    op.drop_column('users', 'provisioned_by_workspace_id')
