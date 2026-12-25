"""ai_connections: beberapa koneksi AI; koneksi lama di tabel settings dipindah menjadi koneksi pertama

Revision ID: 0005
Revises: 0004
"""
import json
from urllib.parse import urlsplit

from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

OLD = ('ai_kind', 'ai_base_url', 'ai_model', 'ai_api_key')


def upgrade() -> None:
    conns = op.create_table('ai_connections',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('base_url', sa.String(length=255), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=False),
    sa.Column('thinking', sa.String(length=8), nullable=False),
    sa.Column('api_key_enc', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    settings = sa.table('settings', sa.column('key', sa.String), sa.column('value', sa.Text))
    db = op.get_bind()
    rows = db.execute(sa.select(settings.c.key, settings.c.value).where(settings.c.key.in_(OLD)))
    old = {k: json.loads(v) for k, v in rows}
    url, model, key = old.get('ai_base_url'), old.get('ai_model'), old.get('ai_api_key')
    if url and model and key:   # key sudah terenkripsi dan disalin apa adanya
        host = urlsplit(url).hostname or 'AI'
        label = {'nano-gpt.com': 'NanoGPT', 'api.deepinfra.com': 'DeepInfra', 'api.anthropic.com': 'Claude'}.get(host, host)
        db.execute(sa.insert(conns).values(
            id=1, name=f"{label} - {model.rsplit('/', 1)[-1]}"[:60], kind=old.get('ai_kind') or 'openai', base_url=url,
            model=model, thinking='auto', api_key_enc=key))
        db.execute(sa.insert(settings).values(key='ai_connection_id', value='1'))
    db.execute(sa.delete(settings).where(settings.c.key.in_(OLD)))


def downgrade() -> None:
    settings = sa.table('settings', sa.column('key', sa.String), sa.column('value', sa.Text))
    conns = sa.table('ai_connections', *(sa.column(c) for c in ('id', 'kind', 'base_url', 'model', 'api_key_enc')))
    db = op.get_bind()
    active = db.scalar(sa.select(settings.c.value).where(settings.c.key == 'ai_connection_id'))
    c = active and db.execute(sa.select(conns).where(conns.c.id == json.loads(active))).first()
    if c:   # versi lama hanya mengenal satu koneksi: yang sedang dipakai
        for key, value in zip(OLD, (c.kind, c.base_url, c.model, c.api_key_enc)):
            db.execute(sa.insert(settings).values(key=key, value=json.dumps(value)))
    db.execute(sa.delete(settings).where(settings.c.key == 'ai_connection_id'))
    op.drop_table('ai_connections')
