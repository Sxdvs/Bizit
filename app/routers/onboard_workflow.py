from datetime import timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import models as m, schemas as s
from app.db import get_db
from app.routers import accounts, deals
from app.services import auth, file_queue, inbox, provider_site, reputation

router = APIRouter()


@router.get('/api/me/notifications')
def notifications(user: m.User = Depends(auth.get_user), db: Session = Depends(get_db), count_only: bool = False, offset: int = Query(0, ge=0)):
    query = inbox.visible_notices(user.id)
    items = [] if count_only else db.scalars(
        query.order_by(m.InboxNotice.created_at.desc(), m.InboxNotice.id).offset(offset).limit(31)
    ).all()
    unread = db.scalar(select(func.count()).select_from(m.InboxNotice).where(
        m.InboxNotice.user_id == user.id, m.InboxNotice.read_at.is_(None),
    ))
    return {'items': [inbox.notice_out(item) for item in items[:30]], 'unread': unread, 'has_more': len(items) > 30}


@router.post('/api/me/notifications/{notice_id}/read')
def read_notice(notice_id: str, user: m.User = Depends(auth.get_user), db: Session = Depends(get_db)):
    notice = db.scalar(inbox.visible_notices(user.id).where(m.InboxNotice.id == notice_id))
    if notice is None:
        raise HTTPException(404, 'Уведомление не найдено.')
    if notice.read_at is None:
        notice.read_at = m.now()
        db.commit()
    return inbox.notice_out(notice)


@router.get('/api/me/reputation')
def own_reputation(user: m.User = Depends(auth.get_user), db: Session = Depends(get_db)):
    return {role: reputation.summary(db, user.id, role) for role in ('customer', 'provider')}


@router.get('/api/chats/{cid}/rating')
def rating(cid: str, user: m.User = Depends(auth.get_user), db: Session = Depends(get_db)):
    deal = deals.chat_deal(db, user, cid)
    feedback = db.get(m.DealFeedback, (deal.id, user.id))
    return {'can_rate': deal.status in ('accepted','commercial','rejected','cancelled') and
                        deals.active_pilot(db, deal) is not None, 'submitted': feedback.score if feedback else None}


@router.put('/api/chats/{cid}/rating')
def rate(cid: str, body: s.DealRating, user: m.User = Depends(auth.get_user), db: Session = Depends(get_db)):
    deal = deals.chat_deal(db, user, cid, write=True)
    if deal.status not in ('accepted','commercial','rejected','cancelled') or deals.active_pilot(db, deal) is None:
        raise HTTPException(409, 'Оценка доступна после завершения пилота.')
    existing = db.get(m.DealFeedback, (deal.id, user.id))
    if existing is not None:
        if existing.score != body.score:
            raise HTTPException(409, 'Оценка уже сохранена.')
        return {'can_rate': True, 'submitted': existing.score}
    customer = user.id == deal.customer_id
    db.add(m.DealFeedback(deal_id=deal.id, author_id=user.id,
                         subject_id=deal.provider_id if customer else deal.customer_id,
                         subject_role='provider' if customer else 'customer', score=body.score))
    db.commit()
    return {'can_rate': True, 'submitted': body.score}


def require_provider(user):
    if user.role != 'provider':
        raise HTTPException(403, 'Выберите роль исполнителя.')


def lock_provider(db, user_id):
    db.execute(update(m.User).where(m.User.id == user_id).values(name=m.User.name))
    user = db.get(m.User, user_id, populate_existing=True)
    if user is None:
        raise HTTPException(401, 'Войдите в аккаунт.')
    require_provider(user)
    return user


@router.post('/api/me/provider-site/preview')
async def site_preview(body: s.ProviderSiteRequest, request: Request,
                       user: m.User = Depends(auth.get_user), db: Session = Depends(get_db)):
    require_provider(user)
    auth.limit_attempts(request.client.host if request.client else '', 'provider-site')
    user_id = user.id
    db.rollback()
    try:
        site_url, company, logo = await file_queue.for_request(request).run(provider_site.preview, body.url)
    except provider_site.SiteError as error:
        raise HTTPException(422, str(error)) from error
    lock_provider(db, user_id)
    draft = db.get(m.ProviderSiteDraft, user_id)
    if draft is None:
        draft = m.ProviderSiteDraft(user_id=user_id)
        db.add(draft)
    draft.revision, draft.site_url, draft.company, draft.logo = str(uuid4()), site_url, company, logo
    draft.expires = m.now() + timedelta(minutes=30)
    db.commit()
    return {'revision': draft.revision, 'site_url': draft.site_url, 'company': draft.company,
            'logo_url': '/api/me/provider-site/logo?v='+draft.revision if draft.logo else None}


@router.get('/api/me/provider-site/logo')
def site_logo(v: str, user: m.User = Depends(auth.get_user), db: Session = Depends(get_db)):
    require_provider(user)
    draft = db.get(m.ProviderSiteDraft, user.id)
    if draft is None or draft.revision != v or draft.expires <= m.now() or draft.logo is None:
        raise HTTPException(404, 'Логотип не найден.')
    return Response(content=draft.logo, media_type='image/webp')


@router.put('/api/me/provider-site')
def confirm_site(body: s.ProviderSiteConfirm, user: m.User = Depends(auth.get_user),
                 db: Session = Depends(get_db)):
    require_provider(user)
    user = lock_provider(db, user.id)
    draft = db.get(m.ProviderSiteDraft, user.id)
    if draft is None or draft.revision != str(body.revision) or draft.expires <= m.now():
        raise HTTPException(409, 'Запросите свежий предпросмотр сайта.')
    values = {**user.profile, 'website_url': draft.site_url}
    if body.use_company and draft.company:
        values['company'] = draft.company
    user.profile = s.ProviderProfile.model_validate(values).model_dump()
    if body.use_logo and draft.logo:
        avatar = db.get(m.UserAvatar, user.id)
        if avatar is None:
            avatar = m.UserAvatar(user_id=user.id)
            db.add(avatar)
        avatar.pixels, avatar.revision = draft.logo, str(uuid4())
    db.delete(draft)
    db.commit()
    return accounts.public_user(user, db)
