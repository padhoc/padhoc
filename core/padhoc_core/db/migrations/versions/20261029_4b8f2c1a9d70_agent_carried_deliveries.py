"""agent-carried deliveries

Renditions (a snapshot rendered into a destination's format before approval), single-use
delivery grants that an agent redeems in its sandbox, and destinations an agent can propose
for an admin to activate. See ADR 0009.

Revision ID: 4b8f2c1a9d70
Revises: daa0cea29807
Create Date: 2026-10-29 12:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '4b8f2c1a9d70'
down_revision = 'daa0cea29807'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('renditions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('snapshot_id', sa.UUID(), nullable=False),
    sa.Column('delivery_id', sa.UUID(), nullable=False),
    sa.Column('destination_id', sa.UUID(), nullable=False),
    sa.Column('recipe', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('recipe_sha256', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('files', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('header', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('row_count', sa.BigInteger(), nullable=True),
    sa.Column('skipped_count', sa.BigInteger(), nullable=True),
    sa.Column('manifest', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('fingerprint', sa.String(length=80), nullable=True),
    sa.Column('signature', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('context', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('sealed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('data_deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['delivery_id'], ['deliveries.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['destination_id'], ['destinations.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_renditions_delivery_id'), 'renditions', ['delivery_id'], unique=False)
    op.create_index(op.f('ix_renditions_snapshot_id'), 'renditions', ['snapshot_id'], unique=False)
    op.create_index(op.f('ix_renditions_workspace_id'), 'renditions', ['workspace_id'], unique=False)

    op.add_column('destinations', sa.Column('state', sa.String(length=20), server_default='active', nullable=False))
    op.add_column('destinations', sa.Column('proposed_by_token_id', sa.UUID(), nullable=True))
    op.add_column('destinations', sa.Column('proposal_note', sa.Text(), nullable=True))
    op.add_column('destinations', sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        'destinations_proposed_by_token_id_fkey', 'destinations', 'api_tokens',
        ['proposed_by_token_id'], ['id'], ondelete='SET NULL',
    )

    op.add_column('approvals', sa.Column('rendition_id', sa.UUID(), nullable=True))
    op.create_foreign_key(
        'approvals_rendition_id_fkey', 'approvals', 'renditions',
        ['rendition_id'], ['id'], ondelete='SET NULL',
    )

    op.add_column('grants', sa.Column('kind', sa.String(length=16), server_default='pull', nullable=False))
    op.add_column('grants', sa.Column('secret_hash', sa.String(length=64), nullable=True))
    op.add_column('grants', sa.Column('rendition_id', sa.UUID(), nullable=True))
    op.add_column('grants', sa.Column('redeemed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('grants', sa.Column('redeemed_ip', sa.String(length=64), nullable=True))
    op.add_column('grants', sa.Column('redeemed_user_agent', sa.String(length=300), nullable=True))
    op.add_column('grants', sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint('grants_secret_hash_key', 'grants', ['secret_hash'])
    op.create_foreign_key(
        'grants_rendition_id_fkey', 'grants', 'renditions',
        ['rendition_id'], ['id'], ondelete='SET NULL',
    )


def downgrade() -> None:
    op.drop_constraint('grants_rendition_id_fkey', 'grants', type_='foreignkey')
    op.drop_constraint('grants_secret_hash_key', 'grants', type_='unique')
    for column in ('revoked_at', 'redeemed_user_agent', 'redeemed_ip', 'redeemed_at', 'rendition_id', 'secret_hash', 'kind'):
        op.drop_column('grants', column)

    op.drop_constraint('approvals_rendition_id_fkey', 'approvals', type_='foreignkey')
    op.drop_column('approvals', 'rendition_id')

    op.drop_constraint('destinations_proposed_by_token_id_fkey', 'destinations', type_='foreignkey')
    for column in ('activated_at', 'proposal_note', 'proposed_by_token_id', 'state'):
        op.drop_column('destinations', column)

    op.drop_index(op.f('ix_renditions_workspace_id'), table_name='renditions')
    op.drop_index(op.f('ix_renditions_snapshot_id'), table_name='renditions')
    op.drop_index(op.f('ix_renditions_delivery_id'), table_name='renditions')
    op.drop_table('renditions')
