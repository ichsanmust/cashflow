"""transactions

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('transactions',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('tx_type', sa.String(length=3), nullable=False),
    sa.Column('occurred_ts', sa.BigInteger(), nullable=False),
    sa.Column('description', sa.String(length=255), nullable=False),
    sa.Column('amount', sa.BigInteger(), nullable=False),
    sa.Column('deduction', sa.BigInteger(), nullable=False),
    sa.Column('deduction_note', sa.String(length=255), nullable=True),
    sa.Column('draft_id', sa.Integer(), nullable=True),
    sa.Column('source_hash', sa.String(length=64), nullable=True),
    sa.Column('created_ts', sa.BigInteger(), nullable=False),
    sa.Column('updated_ts', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('draft_id')
    )
    op.create_index(op.f('ix_transactions_occurred_ts'), 'transactions', ['occurred_ts'], unique=False)
    op.create_index(op.f('ix_transactions_source_hash'), 'transactions', ['source_hash'], unique=False)


def downgrade() -> None:
    op.drop_table('transactions')
