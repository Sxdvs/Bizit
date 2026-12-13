"""The published text determines the version accepted at registration."""
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException

from app import models

DOCUMENT = Path(__file__).resolve().parents[2] / 'legal' / 'user-agreement.txt'
URL = '/api/auth/user-agreement'


def published():
    try:
        text = DOCUMENT.read_text(encoding='utf-8')
    except FileNotFoundError:
        return None
    if not text.strip():
        return None
    return sha256(text.encode()).hexdigest(), text


def version_for_registration(accepted):
    document = published()
    if document is None:
        return None
    if accepted != document[0]:
        raise HTTPException(422, 'Примите действующую версию пользовательского соглашения.')
    return document[0]


def record(db, user_id, version):
    if version is not None:
        db.add(models.AgreementAcceptance(user_id=user_id, version=version))
