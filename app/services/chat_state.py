from __future__ import annotations

import json

from fastapi import HTTPException
from sqlalchemy import update

from app import models as m
from app.services import assessment
from app.services.auth import digest


def visible_chat_kinds(role):
    private_kind = {'customer': 'diagnostic', 'provider': 'scoring'}.get(role)
    return ('project', private_kind) if private_kind else ('project',)


def member(db,u,cid):
    c=db.get(m.Chat,cid)
    if (not c or c.kind not in visible_chat_kinds(u.role)
        or (c.kind != 'project' and c.owner_id != u.id)
        or not db.get(m.ChatMember, (cid, u.id))):
        raise HTTPException(404, 'Чат не найден')
    return c


def chat_out(c):
    data = {'id':c.id,'title':c.title,'kind':c.kind,
            'context':{key: value for key, value in c.context.items() if key not in ('conversation','shared_diagnostic')}}
    if c.kind == 'scoring':
        data['profile_completeness'] = assessment.provider_completeness(c.context.get('provider', {}))
    return data


def project_out(p):
    return {'id':p.id,'chat_id':p.chat_id,'passport':p.passport,'version':p.version,'status':p.status,
            'confirmation_gaps':assessment.passport_gaps(p.passport) if p.status == 'draft' else []}


def publication_out(publication, project):
    preview = {key: project.passport.get(key) for key in ('industry','skills','budget_rub','deadline_days')}
    publication_id = digest(json.dumps(
        [project.id, publication.version, publication.created_at.isoformat(), publication.title, publication.summary],
        ensure_ascii=False,
    ))
    return {
        'project_id':project.id, 'version':publication.version, 'publication_id':publication_id, 'title':publication.title,
        'summary':publication.summary, **preview,
    }


def withdraw_publication(db, project):
    published = db.get(m.ProjectPublication, project.id)
    if published:
        db.delete(published)
        db.execute(update(m.Deal).where(
            m.Deal.project_id == project.id, m.Deal.status == 'applied'
        ).values(status='cancelled'))


def own_project(db,u,pid):
    p=db.get(m.Project,pid)
    if not p or p.owner_id!=u.id or u.role!='customer': raise HTTPException(404,'Задача не найдена')
    return p


def lock_chat(db, cid):
    db.execute(update(m.Chat).where(m.Chat.id == cid).values(title=m.Chat.title))


def lock_project(db, project):
    lock_chat(db, project.chat_id)
    db.refresh(project)


def snapshot_project(db, project):
    key = (project.id, project.version)
    if not db.get(m.ProjectVersion, key):
        db.add(m.ProjectVersion(project_id=project.id, version=project.version, passport=project.passport))


async def read_attachment(request,limit):
    data = bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk) > limit:
            raise HTTPException(413,'Размер файла превышает лимит')
        data.extend(chunk)
    if not data:
        raise HTTPException(422,'Выберите непустой файл')
    return bytes(data)
