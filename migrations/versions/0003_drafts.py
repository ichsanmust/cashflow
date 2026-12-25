"""drafts

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('drafts',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('chat_id', sa.BigInteger(), nullable=False),
    sa.Column('source_message_id', sa.BigInteger(), nullable=False),
    sa.Column('card_message_id', sa.BigInteger(), nullable=True),
    sa.Column('file_id', sa.String(length=255), nullable=True),
    sa.Column('caption', sa.String(length=255), nullable=True),
    sa.Column('source_hash', sa.String(length=64), nullable=True),
    sa.Column('problem', sa.String(length=1000), nullable=True),
    sa.Column('undelivered', sa.Boolean(), nullable=False),
    sa.Column('edit_message_id', sa.BigInteger(), nullable=True),
    sa.Column('editing', sa.String(length=16), nullable=True),
    sa.Column('tx_type', sa.String(length=3), nullable=True),
    sa.Column('occurred_ts', sa.BigInteger(), nullable=True),
    sa.Column('description', sa.String(length=255), nullable=True),
    sa.Column('amount', sa.BigInteger(), nullable=True),
    sa.Column('deduction', sa.BigInteger(), nullable=False),
    sa.Column('deduction_note', sa.String(length=255), nullable=True),
    sa.Column('printed_total', sa.BigInteger(), nullable=True),
    sa.Column('time_guessed', sa.Boolean(), nullable=False),
    sa.Column('created_ts', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('chat_id', 'source_message_id')
    )
    op.create_index(op.f('ix_drafts_status'), 'drafts', ['status'], unique=False)
    op.create_index(op.f('ix_drafts_created_ts'), 'drafts', ['created_ts'], unique=False)


def downgrade() -> None:
    op.drop_table('drafts')
