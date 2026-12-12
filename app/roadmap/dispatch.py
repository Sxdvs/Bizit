from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update

from app import models as m
from app.db import SessionLocal, get_db
from app.roadmap import matching, models as r
from app.roadmap.common import db_now, event, fail, finish, lock_project, replay, require, utc
from app.services.auth import get_user

router = APIRouter(prefix='/api')
Key = Annotated[str | None, Header(alias='Idempotency-Key')]
TTL = {'economy': 60, 'balanced': 30, 'urgent': 10}


class Action(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class DispatchRequest(Action):
    passport_version: int = Field(ge=1, strict=True)
    dispatch_mode: Literal['sequential'] = 'sequential'
    scope: str = Field(min_length=1, max_length=600)
    search_until: AwareDatetime
    consent: Literal[True]

    @model_validator(mode='before')
    @classmethod
    def require_explicit_action(cls, body):
        if isinstance(body, dict) and body.get('consent') is not True:
            raise ValueError('Дайте явное согласие на раскрытие описания')
        return body


class OfferDecision(Action):
    offer_version: int = Field(ge=1, strict=True)
    quote_version: int = Field(ge=1, strict=True)


def snapshots(db, search):
    return db.scalars(select(r.FeatureSnapshot).where(
        r.FeatureSnapshot.run_id == search.run_id, r.FeatureSnapshot.eligible_rank <= 3,
    ).order_by(r.FeatureSnapshot.eligible_rank)).all()


def inbox_view(offer, search, candidate):
    quote = candidate.trace
    return {'id': offer.id, 'version': offer.version, 'state': offer.state,
            'scope': search.scope, 'expires_at': utc(offer.expires_at),
            'quote_version': candidate.quote_version, 'price_minor': quote['price_minor'],
            'currency': quote['currency'], 'duration_days': quote['duration_days']}


def search_view(db, search):
    offers = db.scalars(select(r.Offer).where(r.Offer.dispatch_id == search.id).order_by(r.Offer.expires_at, r.Offer.id))
    return {'id': search.id, 'generation': search.generation, 'state': search.state, 'reason': search.reason,
            'search_until': utc(search.search_until),
            'offers': [{'id': o.id, 'provider_id': o.provider_id, 'state': o.state, 'expires_at': utc(o.expires_at)}
                       for o in offers]}


def mark(offer, state):
    offer.state = state
    offer.version += 1


def mature(db, offer, value, now):
    if offer.delivered_at and offer.delivered_at <= now and db.get(r.Outcome, ('acceptance', offer.id)) is None:
        db.add(r.Outcome(head='acceptance', entity_id=offer.id, snapshot_id=offer.snapshot_id,
                         value=value, outcome_at=now))
        event(db, 'OutcomeLabelMatured', offer.id, offer.version, None, key=f'label:acceptance:{offer.id}',
              refs={'head': 'acceptance', 'feature_snapshot_id': offer.snapshot_id, 'outcome_at_utc': utc(now)})


def advance(db, project, search, now):
    if search.state != 'SEARCHING':
        return
    run = db.get(m.MatchRun, search.run_id)
    offers = db.scalars(select(r.Offer).where(r.Offer.dispatch_id == search.id)).all()
    if project.version != run.project_version or project.status != 'confirmed':
        search.state, search.reason = 'UNFULFILLED', 'PASSPORT_CHANGED'
        for offer in offers:
            if offer.state == 'PENDING':
                mark(offer, 'STALE')
        return
    for offer in offers:
        if offer.state == 'PENDING':
            reason = matching.revalidate(db, project, db.get(r.FeatureSnapshot, offer.snapshot_id), now)
            if reason == 'STALE':
                mark(offer, reason)
            elif offer.expires_at <= now:
                mark(offer, 'EXPIRED')
                if reason is None:
                    mature(db, offer, 0, offer.expires_at)
            elif reason:
                mark(offer, reason)
            else:
                return
    if search.search_until <= now:
        search.state, search.reason = 'UNFULFILLED', 'WINDOW_EXPIRED'
        return
    if datetime.fromisoformat(run.result['view']['valid_until']).replace(tzinfo=None) <= now:
        search.reason = 'MATCH_EXPIRED'
        return
    attempted = {o.snapshot_id for o in offers}
    for candidate in snapshots(db, search):
        if candidate.id in attempted or matching.revalidate(db, project, candidate, now):
            continue
        mix = candidate.trace['mix']
        mode = max(('balanced', 'economy', 'urgent'), key=mix.get)
        quote = matching.current_quote(db, project.id, candidate.provider_id)
        provider = matching.current_profile(db, candidate.provider_id)
        expiry = min(search.search_until, now + timedelta(minutes=TTL[mode]), quote.valid_until, provider.available_until)
        offer = r.Offer(id=m.uid(), dispatch_id=search.id, snapshot_id=candidate.id, provider_id=candidate.provider_id,
                        state='PENDING', version=1, expires_at=expiry)
        db.add(offer)
        search.reason = None
        event(db, 'OfferCreated', offer.id, 1, project.owner_id, key=f'offer:{offer.id}', correlation=search.id,
              causation=search.run_id, refs={'run_id': search.run_id, 'quote_version': candidate.quote_version,
                                           'generation': search.generation, 'expires_at': utc(expiry)})
        return
    search.reason = 'POOL_EXHAUSTED'


@router.post('/match-runs/{run_id}/dispatch', status_code=201)
def start(run_id: str, body: DispatchRequest, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(5)
    run = db.get(m.MatchRun, run_id)
    project = db.get(m.Project, run.project_id) if run and run.result.get('pipeline') == 'smart' else None
    if not project or (project.owner_id, u.role) != (u.id, 'customer'):
        fail(404, 'NOT_FOUND', 'Подбор не найден')
    lock_project(db, project)
    command = replay(db, u.id, 'dispatch', key, [run_id, body.model_dump(mode='json')])
    if command.result is not None:
        return command.result
    _, _, deadline = matching.ready_passport(db, project, body.passport_version)
    now = db_now(db)
    until = body.search_until.astimezone(timezone.utc).replace(tzinfo=None)
    valid = datetime.fromisoformat(run.result['view']['valid_until']).replace(tzinfo=None)
    if run.project_version != project.version or valid <= now or run.result['view']['state'] != 'READY':
        fail(409, 'MATCH_STALE', 'Выполните актуальный подбор')
    if not now < until <= min(deadline, now + timedelta(hours=24)):
        fail(422, 'SEARCH_WINDOW', 'Выберите окно поиска до 24 часов в пределах срока проекта')
    last = db.scalar(select(r.Dispatch).where(r.Dispatch.project_id == project.id)
                     .order_by(r.Dispatch.generation.desc()).limit(1))
    if last:
        advance(db, project, last, now)
        if last.state != 'UNFULFILLED':
            fail(409, 'SEARCH_ALREADY_ACTIVE', 'Откройте текущий поиск или назначение')
        if last.run_id == run.id:
            fail(409, 'MATCH_STALE', 'Перед новым поиском повторите подбор')
    search = r.Dispatch(id=m.uid(), project_id=project.id, run_id=run.id, generation=last.generation + 1 if last else 1,
                        scope=body.scope, search_until=until, state='SEARCHING')
    db.add(search)
    db.flush()
    event(db, 'SearchStarted', search.id, search.generation, u.id, key=f'search:{search.id}', command=key,
          causation=run.id, refs={'run_id': run.id, 'search_until': utc(until), 'started_at': utc(now)})
    advance(db, project, search, now)
    db.flush()
    return finish(db, command, search_view(db, search))


@router.get('/match-runs/{run_id}/dispatch')
def search_status(run_id: str, u=Depends(get_user), db=Depends(get_db)):
    require(5)
    search = db.scalar(select(r.Dispatch).join(m.Project, r.Dispatch.project_id == m.Project.id)
                       .where(r.Dispatch.run_id == run_id, m.Project.owner_id == u.id)
                       .order_by(r.Dispatch.generation.desc()).limit(1))
    if not search or u.role != 'customer':
        fail(404, 'NOT_FOUND', 'Поиск не найден')
    return search_view(db, search)


@router.post('/match-runs/{run_id}/dispatch/cancel')
def cancel_search(run_id: str, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(5)
    search = db.scalar(select(r.Dispatch).join(m.Project, r.Dispatch.project_id == m.Project.id)
                       .where(r.Dispatch.run_id == run_id, m.Project.owner_id == u.id)
                       .order_by(r.Dispatch.generation.desc()).limit(1))
    if not search or u.role != 'customer':
        fail(404, 'NOT_FOUND', 'Поиск не найден')
    project = db.get(m.Project, search.project_id)
    lock_project(db, project)
    db.refresh(search)
    command = replay(db, u.id, 'cancel_search', key, [run_id])
    if command.result is not None:
        return command.result
    if search.state != 'SEARCHING' and search.reason != 'OWNER_CANCELLED':
        fail(409, 'SEARCH_CLOSED', 'Этот поиск уже завершён')
    search.state, search.reason = 'UNFULFILLED', 'OWNER_CANCELLED'
    for offer in db.scalars(select(r.Offer).where(r.Offer.dispatch_id == search.id, r.Offer.state == 'PENDING')):
        mark(offer, 'STALE')
    event(db, 'SearchCancelled', search.id, search.generation, u.id, key=f'search-cancelled:{search.id}',
          command=key, refs={'run_id': run_id, 'generation': search.generation})
    return finish(db, command, search_view(db, search))


@router.get('/provider/offers')
def inbox(limit: int = Query(20, ge=1, le=50), cursor: str | None = Query(None, max_length=36),
          pending: bool = False, u=Depends(get_user), db=Depends(get_db)):
    require(5)
    if u.role != 'provider':
        fail(404, 'NOT_FOUND', 'Предложения не найдены')
    stmt = select(r.Offer, r.Dispatch, r.FeatureSnapshot).join(r.Dispatch).join(r.FeatureSnapshot).where(
        r.Offer.provider_id == u.id, r.Offer.delivered_at.is_not(None))
    if pending:
        stmt = stmt.where(r.Offer.state == 'PENDING', r.Offer.expires_at > db_now(db))
    if cursor:
        stmt = stmt.where(r.Offer.id > cursor)
    items = list(db.execute(stmt.order_by(r.Offer.id).limit(limit + 1)))
    page = [inbox_view(*row) for row in items[:limit]]
    return {'items': page, 'cursor': page[-1]['id'] if len(items) > limit else None}


def assignment(db, provider, project, offer, search, candidate):
    deal = m.Deal(id=m.uid(), project_id=project.id, provider_id=provider.id, customer_id=project.owner_id,
                  status='negotiation', terms={'version': project.version, 'smart_offer_id': offer.id,
                                               'passport': {'goal': search.scope}})
    chat = m.Chat(id=m.uid(), owner_id=project.owner_id, kind='project', title='Проектный чат', context={})
    db.add(chat)
    db.flush()
    deal.chat_id = chat.id
    db.add(deal)
    db.flush()
    db.add_all(m.ChatMember(chat_id=chat.id, user_id=uid) for uid in (project.owner_id, provider.id))
    db.add(r.Assignment(id=deal.id, dispatch_id=search.id, offer_id=offer.id, provider_id=provider.id))
    mark(offer, 'WON')
    search.state, search.reason = 'ASSIGNED', None
    for other in db.scalars(select(r.Offer).where(r.Offer.dispatch_id == search.id, r.Offer.id != offer.id,
                                                  r.Offer.state == 'PENDING')):
        mark(other, 'LOST_RACE')
    event(db, 'AssignmentAccepted', deal.id, search.generation, provider.id,
          key=f'assignment:{search.id}', correlation=search.id, causation=offer.id,
          refs={'offer_id': offer.id, 'generation': search.generation, 'executor_id': provider.id,
                'feature_snapshot_id': candidate.id})
    return {'id': deal.id, 'chat_id': chat.id, 'state': 'WON'}


@router.post('/offers/{offer_id}/accept')
def accept(offer_id: str, body: OfferDecision, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    return respond(db, u, offer_id, body, key, True)


@router.post('/offers/{offer_id}/decline')
def decline(offer_id: str, body: OfferDecision, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    return respond(db, u, offer_id, body, key, False)


def respond(db, u, offer_id, body, key, accept):
    require(5)
    offer = db.get(r.Offer, offer_id)
    if not offer or offer.provider_id != u.id or u.role != 'provider' or offer.delivered_at is None:
        fail(404, 'NOT_FOUND', 'Предложение не найдено')
    search = db.get(r.Dispatch, offer.dispatch_id)
    project = db.get(m.Project, search.project_id)
    lock_project(db, project)
    db.refresh(offer)
    db.refresh(search)
    candidate = db.get(r.FeatureSnapshot, offer.snapshot_id)
    command = replay(db, u.id, 'offer_accept' if accept else 'offer_decline', key, [offer.id, body.model_dump()])
    if command.result is not None:
        return command.result
    if body.quote_version != candidate.quote_version or body.offer_version != offer.version:
        fail(409, 'OFFER_VERSION', 'Обновите предложение')
    if offer.state != 'PENDING' or search.state != 'SEARCHING':
        fail(409, 'OFFER_CLOSED', 'Предложение закрыто')
    now = db_now(db)
    if now >= min(offer.expires_at, search.search_until):
        fail(409, 'OFFER_EXPIRED', 'Срок предложения истёк')
    db.execute(update(m.User).where(m.User.id == u.id).values(name=m.User.name))
    now = db_now(db)
    if now >= min(offer.expires_at, search.search_until):
        fail(409, 'OFFER_EXPIRED', 'Срок предложения истёк')
    stale = matching.revalidate(db, project, candidate, now)
    if stale:
        fail(409, stale, 'Котировка, профиль или доступность изменились')
    if accept:
        prior = db.scalar(select(m.Deal.id).where(m.Deal.project_id == project.id, m.Deal.provider_id == u.id))
        if prior:
            fail(409, 'ASSIGNMENT_EXISTS', 'Стороны уже открыли проектный чат')
        result = assignment(db, u, project, offer, search, candidate)
    else:
        mark(offer, 'REFUSED')
        advance(db, project, search, now)
        result = {'id': offer.id, 'state': offer.state}
    mature(db, offer, int(accept), now)
    return finish(db, command, result)


def scheduled_searches(db):
    now = db_now(db)
    keys = []
    for search in db.scalars(select(r.Dispatch).where(r.Dispatch.state == 'SEARCHING')):
        run = db.get(m.MatchRun, search.run_id)
        project = db.get(m.Project, search.project_id)
        chat = db.get(m.Chat, project.chat_id)
        began = db.scalar(select(r.Event).where(r.Event.business_key == f'search:{search.id}'))
        opened = datetime.fromisoformat(began.fields['started_at']).replace(tzinfo=None) if began else run.created_at
        window = (search.search_until - opened).total_seconds()
        waiting = matching.clip((now - opened).total_seconds() / window) if window > 0 else 1.0
        best = next((candidate for candidate in snapshots(db, search)
                     if not matching.revalidate(db, project, candidate, now)), None)
        trace = best.trace if best else None
        economic = trace['values']['pay_per_effort'] if trace and 'pay_per_effort' not in trace['missing'] else 0.0
        keys.append((matching.order_key(economic, waiting, run.result['view']['mix']['urgent'],
                                        trace['score'] if trace else 0.0, chat.created_at, project.id), search.id))
    return [search_id for _, search_id in sorted(keys)]


def sweep_once():
    """Persist expiry/next offer and consume the in-app notification outbox after restart."""
    with SessionLocal() as db:
        ids = scheduled_searches(db)
    for search_id in ids:
        with SessionLocal() as db:
            search = db.get(r.Dispatch, search_id)
            project = db.get(m.Project, search.project_id)
            lock_project(db, project)
            db.refresh(search)
            advance(db, project, search, db_now(db))
            db.commit()
    with SessionLocal() as db:
        events = db.scalars(select(r.Event).where(r.Event.event_type == 'OfferCreated',
                            r.Event.consumed_at.is_(None)).order_by(r.Event.occurred_at, r.Event.id).limit(100))
        for item in events:
            now = db_now(db)
            db.execute(update(r.Offer).where(r.Offer.id == item.aggregate_id, r.Offer.state == 'PENDING',
                       r.Offer.expires_at > now, r.Offer.delivered_at.is_(None)).values(delivered_at=now))
            db.execute(update(r.Event).where(r.Event.id == item.id, r.Event.consumed_at.is_(None))
                       .values(consumed_at=now))
        db.commit()
