"""Order and scoring drafts supplied together by the local presentation launcher."""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select

from app import models as m
from app.services import assessment, matching
from app.services.chat_state import lock_chat, member, snapshot_project
from app.services.shared_history import copy_history


def pair(db, key):
    # Both actions lock the same two rows in the same order, even when submitted simultaneously.
    result = []
    for kind in ('diagnostic', 'scoring'):
        cid = db.scalar(select(m.Chat.id).where(m.Chat.kind == kind, m.Chat.context['example'].as_string() == key))
        if not cid:
            raise HTTPException(409, 'Исходный диалог недоступен. Перезапустите показ.')
        lock_chat(db, cid)
        chat = db.get(m.Chat, cid, populate_existing=True)
        if not chat or chat.kind != kind or chat.context.get('example') != key:
            raise HTTPException(409, 'Диалог изменился. Обновите страницу.')
        result.append(chat)
    return result


def confirm(db, user, cid, body):
    source = member(db, user, cid)
    key = source.context.get('example')
    if not key or user.id != source.owner_id:
        raise HTTPException(404, 'Готовая форма не найдена.')
    order, scoring = pair(db, key)
    project = db.scalar(select(m.Project).where(m.Project.chat_id == order.id))
    provider = db.get(m.User, scoring.owner_id)
    if (not project or project.owner_id != order.owner_id or order.owner_id == scoring.owner_id
            or not provider or provider.role != 'provider' or db.get(m.User, order.owner_id).role != 'customer'):
        raise HTTPException(409, 'Проверьте роли участников.')
    profile = scoring.context['provider']
    if (assessment.passport_gaps(project.passport)
            or not all(assessment.provider_completeness(profile)['sections'].values())):
        raise HTTPException(409, 'Проверьте полноту обеих форм.')
    if cid == order.id and user.role == 'customer':
        if not body.share_history or project.version != body.version:
            raise HTTPException(409, 'Проверьте версию заказа и передачу истории.')
        if not order.context.get('confirmed_at'):
            if project.status != 'draft':
                raise HTTPException(409, 'Заказ уже обработан.')
            snapshot_project(db, project)
            project.status = 'confirmed'
            order.context = {**order.context, 'confirmed_at': m.now().isoformat()}
    elif cid == scoring.id and user.role == 'provider':
        if not scoring.context.get('confirmed_at'):
            scoring.context = {**scoring.context, 'confirmed_at': m.now().isoformat()}
            provider.profile = profile
    else:
        raise HTTPException(404, 'Форма недоступна.')
    if not order.context.get('confirmed_at') or not scoring.context.get('confirmed_at'):
        return None
    if db.scalar(select(m.Deal.id).where(m.Deal.project_id == project.id)):
        return None
    if not matching.rank(project.passport, [dict(profile, id=provider.id, name=provider.name)]):
        raise HTTPException(409, 'Навыки, стоимость или сроки не подходят для этого заказа.')
    return project, provider, profile, {
        'order_intake': True, 'example': key, 'passport': project.passport,
        'provider_name': profile['company'], 'scoring_title': scoring.title,
        'submitted_at': order.context['confirmed_at'], 'confirmed_at': scoring.context['confirmed_at'],
    }


def approved_sources(db, deal, project, body):
    if (not body or not body.share_history or project.status != 'confirmed'
            or project.version != deal.terms['version']):
        raise HTTPException(409, 'Проверьте заказ и подтвердите передачу истории.')
    order, scoring = pair(db, deal.terms['example'])
    if (order.owner_id != deal.customer_id or scoring.owner_id != deal.provider_id
            or order.id != project.chat_id or order.context.get('confirmed_at') != deal.terms['submitted_at']
            or scoring.context.get('confirmed_at') != deal.terms['confirmed_at']):
        raise HTTPException(409, 'Исходные формы изменились.')
    return order, scoring


def attach_history(db, deal, project, body):
    order, scoring = approved_sources(db, deal, project, body)
    copy_history(db, deal, order, scoring, customer_until=datetime.fromisoformat(deal.terms['submitted_at']),
                 provider_until=datetime.fromisoformat(deal.terms['confirmed_at']))
