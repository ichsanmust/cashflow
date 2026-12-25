"""ai_usage.source_hash

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('ai_usage', sa.Column('source_hash', sa.String(length=64), nullable=True))
    op.create_index(op.f('ix_ai_usage_source_hash'), 'ai_usage', ['source_hash'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_ai_usage_source_hash'), table_name='ai_usage')
    op.drop_column('ai_usage', 'source_hash')
