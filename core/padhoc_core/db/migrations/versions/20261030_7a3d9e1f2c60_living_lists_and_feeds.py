"""living lists and feeds

Saved list definitions an agent refreshes, snapshots that remember their list, and feed
destinations a platform pulls with a secret address. See ADR 0011.

Revision ID: 7a3d9e1f2c60
Revises: 5c1e7d2a8b40
Create Date: 2026-10-30 12:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = '7a3d9e1f2c60'
down_revision = '5c1e7d2a8b40'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('living_lists',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('slug', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('purpose', sa.String(length=64), nullable=False),
    sa.Column('query', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('destination_id', sa.UUID(), nullable=True),
    sa.Column('ttl_days', sa.Integer(), nullable=True),
    sa.Column('last_snapshot_id', sa.UUID(), nullable=True),
    sa.Column('refreshed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by_token_id', sa.UUID(), nullable=True),
    sa.Column('created_by_user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['created_by_token_id'], ['api_tokens.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['destination_id'], ['destinations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['last_snapshot_id'], ['snapshots.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'slug')
    )
    op.create_index(op.f('ix_living_lists_workspace_id'), 'living_lists', ['workspace_id'], unique=False)
    op.add_column('snapshots', sa.Column('list_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_snapshots_list_id'), 'snapshots', ['list_id'], unique=False)
    op.create_foreign_key(
        'snapshots_list_id_fkey', 'snapshots', 'living_lists', ['list_id'], ['id'], ondelete='SET NULL'
    )
    op.add_column('destinations', sa.Column('feed_secret_hash', sa.String(length=64), nullable=True))
    op.create_unique_constraint('destinations_feed_secret_hash_key', 'destinations', ['feed_secret_hash'])


def downgrade() -> None:
    op.drop_constraint('destinations_feed_secret_hash_key', 'destinations', type_='unique')
    op.drop_column('destinations', 'feed_secret_hash')
    op.drop_constraint('snapshots_list_id_fkey', 'snapshots', type_='foreignkey')
    op.drop_index(op.f('ix_snapshots_list_id'), table_name='snapshots')
    op.drop_column('snapshots', 'list_id')
    op.drop_index(op.f('ix_living_lists_workspace_id'), table_name='living_lists')
    op.drop_table('living_lists')
