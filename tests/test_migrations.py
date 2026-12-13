import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, inspect, select

from app import models
from scripts.copy_sqlite_to_postgres import copy_snapshot

ROOT = Path(__file__).resolve().parents[1]


def alembic(url, *args):
    return subprocess.run([sys.executable, '-m', 'alembic', *args], cwd=ROOT, check=True,
                          env={**os.environ, 'DATABASE_URL':url}, capture_output=True, text=True)


def test_migrations_upgrade_existing_sqlite_with_data(tmp_path):
    pytest.importorskip('alembic')
    url = f'sqlite:///{tmp_path}/upgrade.db'
    alembic(url, 'upgrade', '0001')
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            db.execute(models.User.__table__.insert(), {
                'id':'migration-user','email':'migration@example.test','name':'Тест миграции','password_hash':'unused',
            })
        alembic(url, 'upgrade', 'head')
        alembic(url, 'check')
        assert 'ix_messages_chat_created_id' in {row['name'] for row in inspect(engine).get_indexes('messages')}
        with engine.connect() as db:
            assert db.scalar(select(models.User.name)) == 'Тест миграции'
    finally:
        engine.dispose()


def test_copy_snapshot_keeps_relationships_and_excludes_sessions(tmp_path):
    source = create_engine(f'sqlite:///{tmp_path}/source.db')
    target = create_engine(f'sqlite:///{tmp_path}/target.db')
    metadata = models.Base.metadata
    try:
        metadata.create_all(source)
        metadata.create_all(target)
        user = {'id':'copy-user','email':'copy@example.test','name':'Копия','password_hash':'unused'}
        with source.begin() as db:
            db.execute(models.User.__table__.insert(), user)
            db.execute(models.Chat.__table__.insert(), {
                'id':'copy-chat','owner_id':user['id'],'kind':'diagnostic','title':'Чат','context':{'demo':True},
            })
            db.execute(models.Session.__table__.insert(), {
                'token_hash':'copy-session','user_id':user['id'],'expires':models.now(),
            })
        counts = copy_snapshot(source, target)
        assert counts['users'] == counts['chats'] == 1
        with target.connect() as db:
            assert db.scalar(select(models.Chat.context)) == {'demo':True}
            assert db.scalar(select(models.Session.token_hash)) is None
        with pytest.raises(ValueError, match='Target contains application data'):
            copy_snapshot(source, target)
    finally:
        source.dispose()
        target.dispose()
