import re
from hashlib import sha256
from threading import Lock
from time import monotonic

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session as DBSession
from app import models
from app.db import get_db

COOKIE = 'bizit_session'


def digest(value):
    return sha256(value.encode()).hexdigest()


def session_cookie(request):
    """Select the tab's HttpOnly cookie. The slot is not a login credential."""
    slot = request.headers.get('x-bizit-tab')
    if not slot and (request.scope['type'] == 'websocket' or request.method == 'GET'):
        slot = request.query_params.get('bizit_tab')
    return cookie_name(slot)


def cookie_name(slot):
    if slot is None:
        return COOKIE  # Existing API clients without browser tabs.
    if not re.fullmatch('[a-f0-9]{32}', slot):
        raise HTTPException(400, 'Некорректный идентификатор вкладки.')
    return COOKIE + '_' + slot


def get_user(request: Request, db: DBSession=Depends(get_db)):
    token = request.cookies.get(session_cookie(request), '')
    session = db.get(models.Session, digest(token)) if token else None
    if not session or session.expires <= models.now():
        raise HTTPException(401, 'Войдите в аккаунт')
    user = db.get(models.User, session.user_id)
    if not user:
        raise HTTPException(401, 'Войдите в аккаунт')
    return user


_lock = Lock()
_attempts = {}
_window_started = monotonic()
WINDOW_SECONDS = 60
MAX_ATTEMPTS = 10
MAX_CLIENTS = 4096


def limit_attempts(address, operation):
    global _window_started
    with _lock:
        now = monotonic()
        if now - _window_started >= WINDOW_SECONDS:
            _attempts.clear()
            _window_started = now
        key = (address, operation)
        count = _attempts.get(key, 0)
        if count >= MAX_ATTEMPTS or (key not in _attempts and len(_attempts) >= MAX_CLIENTS):
            retry_after = max(1, WINDOW_SECONDS - int(now - _window_started))
            raise HTTPException(
                429, 'Слишком много попыток. Попробуйте через минуту.',
                headers={'Retry-After': str(retry_after)},
            )
        _attempts[key] = count + 1
