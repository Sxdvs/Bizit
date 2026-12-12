"""Versioned documents. Publication is explicit; development text is synthetic."""
import json
from datetime import datetime
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from app import config, models as m

TITLES = {'terms': 'Пользовательское соглашение BizIT', 'privacy': 'Согласие на обработку персональных данных'}


def lock(db):
    # A shared publication/acceptance lock, including SQLite (write transaction).
    db.execute(update(m.LegalRegistry).where(m.LegalRegistry.id == 1).values(id=1))


def initialize(db):
    if not db.get(m.LegalRegistry, 1):
        db.add(m.LegalRegistry(id=1))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    lock(db)
    if config.LEGAL_DOCUMENTS_FILE:
        rows = json.loads(Path(config.LEGAL_DOCUMENTS_FILE).read_text(encoding='utf-8'))
    elif config.APP_ENV == 'development' or config.BIZIT_LOCAL_DEMO:
        rows = [dict(kind=k, version='demo-1', effective_at='2026-01-01T00:00:00',
                     text='ТЕСТОВАЯ РЕДАКЦИЯ. '+title+'. Только для синтетических данных. Не является юридическим документом.') for k,title in TITLES.items()]
    else:
        rows = []
    for row in rows:
        kind, version, text = row['kind'], row['version'], row['text']
        import re
        if kind not in TITLES or not re.fullmatch(r'[A-Za-z0-9._-]{1,64}', version) or not text.strip():
            raise ValueError('Invalid legal document')
        date = datetime.fromisoformat(row['effective_at'])
        if date.tzinfo is not None:
            raise ValueError('Use UTC without offset in publication manifest')
        old = db.get(m.LegalDocument, (kind, version))
        if old:
            if old.text != text or old.effective_at != date:
                raise ValueError('Published version is immutable')
        else:
            if db.scalar(select(m.LegalDocument.version).where(m.LegalDocument.kind==kind, m.LegalDocument.effective_at==date)):
                raise ValueError('Two versions of one document cannot have the same effective date')
            db.add(m.LegalDocument(kind=kind, version=version, effective_at=date, text=text))
            db.flush()
    db.commit()


def current(db):
    result = {}
    for row in db.scalars(select(m.LegalDocument).where(m.LegalDocument.effective_at <= m.now()).order_by(m.LegalDocument.effective_at.desc(), m.LegalDocument.version.desc())):
        if row.version.startswith('demo-') and config.APP_ENV != 'development' and not config.BIZIT_LOCAL_DEMO:
            continue
        result.setdefault(row.kind, row)
    return result


def out(row):
    return dict(kind=row.kind, title=TITLES[row.kind], version=row.version, effective_at=row.effective_at.isoformat()+'Z', url=f'/documents/{row.kind}/{row.version}')


def status(db, user=None):
    docs = current(db)
    accepted = list(db.scalars(select(m.LegalAcceptance).where(m.LegalAcceptance.user_id == user.id))) if user else []
    keys = {(a.kind,a.version) for a in accepted}
    return dict(available=len(docs)==len(TITLES), documents=[out(d) for d in docs.values()],
                required=[out(d) for d in docs.values() if (d.kind,d.version) not in keys],
                accepted=[dict(**out(db.get(m.LegalDocument,(a.kind,a.version))), accepted_at=a.accepted_at.isoformat()+'Z') for a in accepted])


def step(db,user):
    state = status(db,user)
    if not state['available'] or state['required']: return 'documents'
    return 'role' if user.role not in ('customer','provider') else 'cabinet'


def require_ready(db,user,role=True):
    stage = step(db,user)
    if stage == 'documents' or (role and stage != 'cabinet'):
        raise HTTPException(403, 'Подтвердите документы BizIT и выберите роль', headers={'X-BizIT-Next-Step': stage})


def accept(db,user,versions):
    lock(db)
    state = status(db,user)
    if not state['available']:
        raise HTTPException(503,'Документы ещё не опубликованы')
    current_versions = {d['kind']:d['version'] for d in state['documents']}
    required = {d['kind']:d['version'] for d in state['required']}
    if any(current_versions.get(k)!=v for k,v in versions.items()):
        raise HTTPException(409,'Редакция изменилась. Откройте актуальные документы и подтвердите заново.', headers={'X-BizIT-Documents-Changed':'1'})
    if any(versions.get(k)!=v for k,v in required.items()):
        raise HTTPException(422,'Подтвердите каждый обязательный документ отдельно')
    for k,v in required.items():
        db.add(m.LegalAcceptance(user_id=user.id,kind=k,version=v,accepted_at=m.now()))
    db.flush()
