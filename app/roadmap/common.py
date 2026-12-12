import json
from datetime import timezone
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import config, models as m
from app.roadmap import models as r


def enabled(stage):
    return config.APP_ENV == 'development' and config.BIZIT_LOCAL_DEMO and not config.POLZA_API_KEY and config.DATABASE_URL.startswith('sqlite:') and (
        config.BIZIT_ROADMAP_STAGE >= stage
    )


def require(stage):
    if not enabled(stage):
        fail(404, 'NOT_FOUND', 'Объект не найден')


def fail(status, code, message):
    raise HTTPException(status, {'code': code, 'message': message})


def utc(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat()


def db_now(db):
    return db.scalar(select(func.current_timestamp())).replace(tzinfo=None)


def digest(payload):
    data = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def read_policy(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding='utf-8'))


def lock_project(db, project):
    db.execute(update(m.Chat).where(m.Chat.id == project.chat_id).values(title=m.Chat.title))
    db.refresh(project)


def lock_chat(db, chat_id):
    db.execute(update(m.Chat).where(m.Chat.id == chat_id).values(title=m.Chat.title))


def replay(db, actor, operation, key, payload):
    if not key or len(key) > 128 or not key.isascii() or not all(33 <= ord(c) <= 126 for c in key):
        fail(422, 'IDEMPOTENCY_KEY_REQUIRED', 'Укажите ключ повторного запроса')
    identity = (actor, operation, key)
    fingerprint = digest(payload)
    previous = db.get(r.Command, identity)
    if previous is None:
        try:
            with db.begin_nested():
                previous = r.Command(actor_id=actor, operation=operation, key=key, fingerprint=fingerprint)
                db.add(previous)
        except IntegrityError:
            previous = db.get(r.Command, identity)
            if previous is None:
                raise
    if previous.fingerprint != fingerprint:
        fail(409, 'IDEMPOTENCY_CONFLICT', 'Ключ уже использован для другого запроса')
    return previous


def finish(db, command, result):
    if command is not None:
        command.result = result
    db.commit()
    return result


def event(db, kind, aggregate_id, version, actor, *, key, refs, correlation=None, causation=None, command=None):
    if db.scalar(select(r.Event.id).where(r.Event.business_key == key)):
        return
    db.add(r.Event(
        business_key=key, event_type=kind, aggregate_id=aggregate_id, aggregate_version=version,
        actor_id=actor, correlation_id=correlation or aggregate_id, causation_id=causation or aggregate_id,
        idempotency_key=command or key[:128], fields=refs,
    ))
