"""stored files

Files in the metadata database for installs without a bucket (PADHOC_STORAGE=postgres, ADR
0014). Parquet and gzip are compressed already, so the data column skips TOAST compression,
which also lets downloads read it in slices.

Revision ID: 3e9a7c5b1d24
Revises: 8b2f4c6d1e90
Create Date: 2026-11-15 18:00:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = '3e9a7c5b1d24'
down_revision = '8b2f4c6d1e90'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('stored_files',
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('content_type', sa.String(length=200), nullable=False),
    sa.Column('size', sa.BigInteger(), nullable=False),
    sa.Column('data', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    op.execute('ALTER TABLE stored_files ALTER COLUMN data SET STORAGE EXTERNAL')


def downgrade() -> None:
    op.drop_table('stored_files')
