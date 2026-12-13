"""Single-use invitations between a scoring conversation and a registered customer."""
import json
from datetime import datetime
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app import models as m
from app.db import get_db
from app.services import assessment, inbox, interview
from app.services.auth import get_user
from app.services.shared_history import copy_history
from app.services.chat_state import lock_chat, lock_project, member, own_project, snapshot_project

router = APIRouter()


class DirectInvite(BaseModel):
    email: str = Field(max_length=254)
    share_history: bool


class DirectOpen(BaseModel):
    token: str = Field(min_length=32, max_length=32)
    version: int
    share_history: bool


def profile_digest(profile):
    return sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()


@router.put('/api/chats/{cid}/direct-invite')
def direct_invite(cid: str, body: DirectInvite, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    lock_chat(db, cid)
    source = member(db, u, cid)
    if source.kind != 'scoring' or source.owner_id != u.id or u.role != 'provider':
        raise HTTPException(404, 'Анкета не найдена')
    context = dict(source.context)
    context.pop('direct_invite', None)
    if body.share_history:
        db.refresh(u)
        if not (u.profile.get('company') or '').strip() or not all(assessment.provider_completeness(u.profile)['sections'].values()):
            raise HTTPException(422, 'Сохраните команду, отрасли, навыки, портфолио, цену, срок старта и длительность работ.')
        customer = db.scalar(select(m.User).where(m.User.email == body.email.strip().lower(),
                                                  m.User.role == 'customer'))
        if not customer or customer.id == u.id:
            raise HTTPException(422, 'Проверьте почту и роль зарегистрированного заказчика.')
        context['direct_invite'] = dict(customer=customer.id, email=customer.email, token=uuid4().hex,
                                        cutoff=m.now().isoformat(), profile=profile_digest(u.profile))
    source.context = context
    db.commit()
    return {'ok': True}


def direct_sources(customer):
    return select(m.Chat, m.User).join(m.User, m.User.id == m.Chat.owner_id).where(
        m.Chat.kind == 'scoring', m.User.role == 'provider',
        m.Chat.context['direct_invite']['customer'].as_string() == customer.id)


def direct_ready(project, source):
    return (source.kind == 'diagnostic' and source.owner_id == project.owner_id
            and source.context.get('order_intake') and not source.context.get('conflicts')
            and interview.order_ready(project.passport))


def active_order(db, project):
    return db.scalar(select(m.Deal).where(m.Deal.project_id == project.id,
                                         m.Deal.status.not_in(['declined', 'cancelled'])))


@router.get('/api/projects/{pid}/direct')
def direct_candidates(pid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    project = own_project(db, u, pid)
    active = active_order(db, project)
    if active:
        return {'chat_id': active.chat_id, 'pending': not active.chat_id, 'options': []}
    options = []
    if project.status == 'draft' and direct_ready(project, db.get(m.Chat, project.chat_id)):
        for source, provider in db.execute(direct_sources(u)):
            invite = source.context['direct_invite']
            if invite['profile'] == profile_digest(provider.profile):
                options.append(dict(token=invite['token'], name=provider.profile['company'],
                                    skills=provider.profile['skills'], date=invite['cutoff']))
    return {'options': options}


@router.post('/api/projects/{pid}/direct')
def direct_open(pid: str, body: DirectOpen, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    project = own_project(db, u, pid)
    lock_project(db, project)
    source = db.get(m.Chat, project.chat_id)
    if not body.share_history or project.version != body.version or not direct_ready(project, source):
        raise HTTPException(409, 'Проверьте заказ и подтвердите передачу истории.')
    active = active_order(db, project)
    if active:
        if active.terms.get('direct_token') == body.token and active.chat_id:
            return {'chat_id': active.chat_id}
        raise HTTPException(409, 'По заказу уже есть приглашение или чат.')
    query = direct_sources(u).where(m.Chat.context['direct_invite']['token'].as_string() == body.token)
    row = db.execute(query).first()
    if not row:
        raise HTTPException(409, 'Приглашение больше недоступно.')
    scoring, provider = row
    lock_chat(db, scoring.id)
    row = db.execute(query.execution_options(populate_existing=True)).first()
    if not row:
        raise HTTPException(409, 'Приглашение уже использовано или отозвано.')
    scoring, provider = row
    invite = scoring.context['direct_invite']
    if invite['profile'] != profile_digest(provider.profile):
        raise HTTPException(409, 'Исполнитель изменил профиль. Попросите новое приглашение.')
    if project.status != 'draft':
        raise HTTPException(409, 'Создайте новый заказ для прямого чата.')
    previous = db.scalar(select(m.Deal).where(m.Deal.project_id == pid, m.Deal.provider_id == provider.id))
    snapshot_project(db, project)
    project.status = 'confirmed'
    name = provider.profile['company']
    joint = m.Chat(owner_id=u.id, kind='project', title=f"{name[:55]} · {project.passport['goal'][:90]}", context={'merged_history':True})
    db.add(joint)
    db.flush()
    for person in (u, provider):
        db.add(m.ChatMember(chat_id=joint.id, user_id=person.id))
    deal = previous or m.Deal(project_id=pid, customer_id=u.id, provider_id=provider.id)
    deal.chat_id, deal.status = joint.id, 'negotiation'
    deal.terms = dict(version=project.version, provider_name=name, order_intake=True,
                      direct_token=body.token, consent_id=uuid4().hex, passport=project.passport)
    db.add(deal)
    copy_history(db, deal, source, scoring, customer_until=m.now(),
                 provider_until=datetime.fromisoformat(invite['cutoff']))
    profile = provider.profile
    summary = (f"{name} · {', '.join(profile['skills'])}\nОт {profile['price_min_rub']} ₽, "
               f"старт через {profile['available_days']} дн., работы {profile['delivery_days']} дн.")
    for person, text in ((u, '\n'.join(project.passport[k] for k in interview.ORDER_QUESTIONS)),
                         (provider, summary)):
        db.add(m.Message(chat_id=joint.id, author_id=person.id, role='user',
                         text=('Заказ · ' if person is u else 'Анкета · ') + text))
    scoring.context = {k:v for k,v in scoring.context.items() if k != 'direct_invite'}
    inbox.notify(db, provider.id, pid, 'matched', body.token)
    db.commit()
    return {'chat_id': joint.id}
