"""padhoc views schema default

The product was renamed from Sealpod to Padhoc. New templates default to a views schema
named ``padhoc``; existing templates keep the schema they were created with.

Revision ID: daa0cea29807
Revises: d7030ac4dea8
Create Date: 2026-10-27 21:30:00.000000
"""
from __future__ import annotations

from alembic import op

revision = 'daa0cea29807'
down_revision = 'd7030ac4dea8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column('source_templates', 'views_schema', server_default='padhoc')


def downgrade() -> None:
    op.alter_column('source_templates', 'views_schema', server_default='sealpod')
