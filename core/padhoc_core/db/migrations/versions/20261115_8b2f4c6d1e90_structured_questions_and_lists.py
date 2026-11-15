"""structured questions and lists

Questions an agent asked and their protected answers, segments an agent proposed, structured
definitions on snapshots and living lists, the reasoning behind a delivery, and a per-source
switch for agent SQL: on for sources that exist now, off for new ones. See ADR 0013.

Revision ID: 8b2f4c6d1e90
Revises: 7a3d9e1f2c60
Create Date: 2026-11-15 12:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '8b2f4c6d1e90'
down_revision = '7a3d9e1f2c60'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing sources keep taking SQL; the default for new rows is off.
    op.add_column('sources', sa.Column('agent_sql', sa.Boolean(), server_default=sa.text('true'), nullable=False))
    op.alter_column('sources', 'agent_sql', server_default=sa.text('false'))
    op.add_column('snapshots', sa.Column('definition', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('snapshots', sa.Column('description', sa.Text(), nullable=True))
    op.add_column('living_lists', sa.Column('definition', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('deliveries', sa.Column('rationale', sa.Text(), nullable=True))
    op.add_column(
        'deliveries',
        sa.Column('questions', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    )
    op.create_table('questions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('catalog_version_id', sa.UUID(), nullable=True),
    sa.Column('purpose', sa.String(length=64), nullable=False),
    sa.Column('definition', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('answer', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('asof', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_by_token_id', sa.UUID(), nullable=True),
    sa.Column('created_by_user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['catalog_version_id'], ['catalog_versions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_token_id'], ['api_tokens.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'number')
    )
    op.create_index('ix_questions_workspace_created', 'questions', ['workspace_id', 'created_at'], unique=False)
    op.create_table('segment_proposals',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('template_id', sa.UUID(), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=True),
    sa.Column('slug', sa.String(length=63), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('definition', sa.Text(), nullable=False),
    sa.Column('datasets', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('proposed_by_token_id', sa.UUID(), nullable=True),
    sa.Column('decided_by_user_id', sa.UUID(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_comment', sa.Text(), nullable=True),
    sa.Column('catalog_version_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['catalog_version_id'], ['catalog_versions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['proposed_by_token_id'], ['api_tokens.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['template_id'], ['source_templates.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_segment_proposals_workspace_id'), 'segment_proposals', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_segment_proposals_template_id'), 'segment_proposals', ['template_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_segment_proposals_template_id'), table_name='segment_proposals')
    op.drop_index(op.f('ix_segment_proposals_workspace_id'), table_name='segment_proposals')
    op.drop_table('segment_proposals')
    op.drop_index('ix_questions_workspace_created', table_name='questions')
    op.drop_table('questions')
    op.drop_column('deliveries', 'questions')
    op.drop_column('deliveries', 'rationale')
    op.drop_column('living_lists', 'definition')
    op.drop_column('snapshots', 'description')
    op.drop_column('snapshots', 'definition')
    op.drop_column('sources', 'agent_sql')
