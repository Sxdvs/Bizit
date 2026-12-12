import hmac
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import Field, ValidationError
from sqlalchemy import select

from app import config, models as m
from app.db import get_db
from app.roadmap import models as r
from app.roadmap.common import db_now, digest, event, fail, finish, lock_chat, replay, require, utc
from app.roadmap.dispatch import Action, Key
from app.services.auth import get_user

router = APIRouter(prefix='/api')
NEXT = {
    None: {'AWAITING_PROVIDER', 'AUTHORIZED', 'FAILED'},
    'AWAITING_PROVIDER': {'AUTHORIZED', 'FAILED'},
    'AUTHORIZED': {'CAPTURED', 'FAILED'},
    'CAPTURED': {'REFUNDED'},
    'REFUNDED': set(),
    'FAILED': set(),
}


class PaymentEvent(Action):
    event_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    assignment_id: str = Field(min_length=1, max_length=36)
    terms_version: int = Field(ge=1, strict=True)
    customer_id: str = Field(min_length=1, max_length=36)
    amount_minor: int = Field(ge=1, strict=True)
    currency: Literal['RUB']
    sequence: int = Field(ge=1, le=2_147_483_647, strict=True)
    status: Literal['AWAITING_PROVIDER', 'AUTHORIZED', 'CAPTURED', 'REFUNDED', 'FAILED']
    reconciles_event_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,64}$')


class DisputeRequest(Action):
    terms_version: int = Field(ge=1, strict=True)
    pilot_id: str = Field(min_length=1, max_length=36)
    reason_code: Literal['scope', 'quality', 'deadline', 'payment', 'other']
    explanation: str = Field(min_length=1, max_length=1200)
    requested_action: str = Field(min_length=1, max_length=600)
    submission_id: str | None = Field(default=None, max_length=36)


class Resolution(Action):
    decision: Literal['resume', 'recovery_check']
    reason: str = Field(min_length=1, max_length=1200)


class Cancellation(Action):
    reason: str = Field(min_length=1, max_length=1200)


def assignment_deal(db, assignment_id):
    assignment = db.get(r.Assignment, assignment_id)
    return db.get(m.Deal, assignment.id) if assignment else None


def current_terms(db, deal):
    return db.scalar(select(m.DealVersion).where(m.DealVersion.deal_id == deal.id)
                     .order_by(m.DealVersion.version.desc()).limit(1))


def latest_payment(db, deal_id, version):
    return db.scalar(select(r.PaymentObservation).where(
        r.PaymentObservation.assignment_id == deal_id, r.PaymentObservation.terms_version == version,
        r.PaymentObservation.effect == 'APPLIED',
    ).order_by(r.PaymentObservation.sequence.desc()).limit(1))


def active_dispute(db, deal_id):
    dispute = db.get(r.Dispute, deal_id)
    return dispute if dispute and dispute.resolution is None else None


def observe_payment(db, deal, body):
    fingerprint = digest(body.model_dump())
    previous = db.get(r.PaymentObservation, body.event_id)
    if previous:
        if previous.fingerprint != fingerprint:
            fail(409, 'PARTNER_EVENT_CONFLICT', 'Идентификатор события уже занят')
        return {'event_id': previous.event_id, 'effect': previous.effect}
    version = current_terms(db, deal)
    if not version or version.version != body.terms_version or body.customer_id != deal.customer_id or (
        version.content['price_rub'] * 100 != body.amount_minor
    ):
        fail(409, 'PAYMENT_MISMATCH', 'Платёж не соответствует текущим условиям')
    approvals = {x.user_id for x in db.scalars(select(m.DealApproval).where(
        m.DealApproval.deal_id == deal.id, m.DealApproval.version == version.version
    ))}
    if approvals != {deal.customer_id, deal.provider_id}:
        fail(409, 'TERMS_NOT_AGREED', 'Согласуйте условия')
    if body.reconciles_event_id:
        original = db.get(r.PaymentObservation, body.reconciles_event_id)
        if (not original or original.assignment_id != deal.id or original.terms_version != version.version
                or original.effect == 'APPLIED' or body.sequence <= original.sequence):
            fail(409, 'RECONCILIATION_MISMATCH', 'Снимок партнёра не соответствует ожидающему сверки событию')
    last = latest_payment(db, deal.id, version.version)
    state = last.status if last else None
    if last and body.sequence <= last.sequence:
        effect = 'OUT_OF_ORDER'
    elif active_dispute(db, deal.id):
        effect = 'DISPUTED'
    elif (body.status not in NEXT[state] or (body.status == 'CAPTURED' and deal.status != 'accepted')
          or deal.status in ('cancelled', 'recovery_check') and body.status not in ('REFUNDED', 'FAILED')):
        effect = 'RECONCILE'
    else:
        effect = 'APPLIED'
    db.add(r.PaymentObservation(event_id=body.event_id, assignment_id=deal.id, terms_version=version.version,
                                fingerprint=fingerprint, sequence=body.sequence, status=body.status,
                                effect=effect, amount_minor=body.amount_minor, currency=body.currency))
    event(db, 'PaymentStatusObserved', deal.id, version.version, None, key=f'payment:mock:{body.event_id}',
          refs={'provider_event_id': body.event_id, 'currency': body.currency, 'amount_minor': body.amount_minor,
                'provider_state': body.status, 'effect': effect, 'reconciles_event_id': body.reconciles_event_id})
    return {'event_id': body.event_id, 'effect': effect}


@router.post('/payment/webhooks/mock')
async def mock_webhook(request: Request, signature: str = Header('', alias='X-BizIT-Mock-Signature'),
                       db=Depends(get_db)):
    require(6)
    if not config.BIZIT_MOCK_SECRET:
        fail(404, 'NOT_FOUND', 'Объект не найден')
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 8192:
            fail(413, 'REQUEST_TOO_LARGE', 'Запрос слишком большой')
        raw.extend(chunk)
    expected = hmac.new(config.BIZIT_MOCK_SECRET.encode(), raw, sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        fail(401, 'INVALID_SIGNATURE', 'Подпись уведомления недействительна')
    try:
        body = PaymentEvent.model_validate_json(raw)
    except ValidationError:
        fail(422, 'INVALID_PAYMENT_EVENT', 'Формат уведомления недействителен')
    deal = assignment_deal(db, body.assignment_id)
    if not deal:
        fail(404, 'NOT_FOUND', 'Объект не найден')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    return finish(db, None, observe_payment(db, deal, body))


@router.post('/deals/{assignment_id}/mock-authorize')
def simulate_authorization(assignment_id: str, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(6)
    deal = assignment_deal(db, assignment_id)
    if not deal or (u.id, u.role) != (deal.customer_id, 'customer'):
        fail(404, 'NOT_FOUND', 'Сделка не найдена')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    command = replay(db, u.id, 'mock_authorize', key, [assignment_id])
    if command.result is not None:
        return command.result
    version = current_terms(db, deal)
    if not version or deal.status != 'agreed' or not version.content['price_rub']:
        fail(409, 'TERMS_NOT_AGREED', 'Согласуйте платные условия пилота')
    last = latest_payment(db, deal.id, version.version)
    if last and last.status == 'AUTHORIZED':
        return finish(db, command, {'event_id': last.event_id, 'effect': last.effect})
    result = observe_payment(db, deal, PaymentEvent(
        event_id=m.uid(), assignment_id=deal.id, terms_version=version.version, customer_id=u.id,
        amount_minor=version.content['price_rub'] * 100, currency='RUB', status='AUTHORIZED',
        sequence=last.sequence + 1 if last else 1,
    ))
    return finish(db, command, result)


def release(db, deal):
    item = db.get(r.Assignment, deal.id)
    if item and item.released_at is None:
        item.released_at = db_now(db)


@router.post('/deals/{assignment_id}/cancel-assignment')
def cancel_assignment(assignment_id: str, body: Cancellation, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(6)
    deal = assignment_deal(db, assignment_id)
    if not deal or (u.id,u.role) not in ((deal.customer_id,'customer'), (deal.provider_id,'provider')):
        fail(404, 'NOT_FOUND', 'Сделка не найдена')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    command = replay(db, u.id, 'cancel_assignment', key, [assignment_id, body.model_dump()])
    if command.result is not None:
        return command.result
    if deal.status not in ('negotiation', 'agreed'):
        fail(409, 'CANCELLATION_UNAVAILABLE', 'Откройте текущий этап пилота')
    deal.terms = {**deal.terms, 'cancellation_reason': body.reason}
    deal.status = 'cancelled'
    recover(db, deal)
    event(db, 'AssignmentCancelled', deal.id, 1, u.id, key=f'assignment-cancelled:{deal.id}', command=key,
          refs={'state': 'CANCELLED'})
    return finish(db, command, {'state': 'CANCELLED'})


@router.post('/deals/{assignment_id}/close')
def close_assignment(assignment_id: str, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(6)
    deal = assignment_deal(db, assignment_id)
    if not deal or (u.id,u.role) != (deal.customer_id,'customer'):
        fail(404, 'NOT_FOUND', 'Сделка не найдена')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    command = replay(db, u.id, 'close_assignment', key, [assignment_id])
    if command.result is not None:
        return command.result
    if deal.status == 'closed':
        return finish(db, command, {'state': 'CLOSED'})
    if deal.status != 'accepted' or active_dispute(db, deal.id):
        fail(409, 'CLOSURE_NOT_AVAILABLE', 'Завершение доступно после приёмки')
    version = current_terms(db, deal)
    payment = latest_payment(db, deal.id, version.version)
    if version.content['price_rub'] and (not payment or payment.status != 'CAPTURED'):
        fail(409, 'MOCK_RECONCILIATION_REQUIRED', 'Дождитесь сверки тестового платежа')
    deal.status = 'closed'
    event(db, 'AssignmentClosed', deal.id, version.version, u.id, key=f'assignment-closed:{deal.id}',
          command=key, refs={'terms_version': version.version})
    return finish(db, command, {'state': 'CLOSED'})


def recover(db, deal):
    item = db.get(r.Assignment, deal.id)
    search = db.get(r.Dispatch, item.dispatch_id)
    search.state, search.reason = 'NEEDS_CONSENT', 'REPLACEMENT_PERMISSIONS'
    release(db, deal)


@router.post('/deals/{assignment_id}/disputes', status_code=201)
def open_dispute(assignment_id: str, body: DisputeRequest, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(6)
    deal = assignment_deal(db, assignment_id)
    if not deal or (u.id, u.role) not in ((deal.customer_id, 'customer'), (deal.provider_id, 'provider')):
        fail(404, 'NOT_FOUND', 'Сделка не найдена')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    command = replay(db, u.id, 'open_dispute', key, [assignment_id, body.model_dump()])
    if command.result is not None:
        return command.result
    pilot = db.get(m.Pilot, body.pilot_id)
    previous = db.get(r.Dispute, deal.id)
    if (not pilot or pilot.deal_id != deal.id or pilot.terms_version != body.terms_version
            or pilot.status not in ('in_progress', 'review') or previous and previous.resolution is None):
        fail(409, 'DISPUTE_NOT_AVAILABLE', 'Спор можно открыть по действующему пилоту')
    if body.submission_id:
        submission = db.get(m.PilotSubmission, body.submission_id)
        if not submission or submission.pilot_id != pilot.id:
            fail(404, 'NOT_FOUND', 'Материалы не найдены')
    generation = 1
    if previous:
        generation = previous.details.get('generation', 1) + 1
        db.add(r.DisputeArchive(assignment_id=deal.id, generation=generation-1, snapshot=dispute_view(previous)))
    dispute = previous if previous else r.Dispute(assignment_id=deal.id)
    dispute.pilot_id, dispute.terms_version, dispute.opened_by = pilot.id, pilot.terms_version, u.id
    dispute.opened_at, dispute.resolution = db_now(db), None
    dispute.details = {**body.model_dump(), 'prior_status': pilot.status, 'generation': generation}
    if not previous:
        db.add(dispute)
    deal.status = pilot.status = 'disputed'
    event(db, 'DisputeOpened', deal.id, generation, u.id, key=f'dispute:{deal.id}:{generation}', command=key,
          refs={'terms_version': pilot.terms_version, 'pilot_id': pilot.id, 'reason_code': body.reason_code,
                'active_dispute_generation': generation})
    return finish(db, command, {'state': 'DISPUTED'})


def dispute_view(dispute):
    return {'opened_at': utc(dispute.opened_at), 'terms_version': dispute.terms_version,
            'details': dispute.details, 'resolution': dispute.resolution}


def reviewer(user, deal):
    return user.email.casefold() in config.BIZIT_DISPUTE_REVIEWERS and user.id not in (deal.customer_id, deal.provider_id)


@router.get('/dispute-queue')
def dispute_queue(limit: int = Query(20, ge=1, le=50), u=Depends(get_user), db=Depends(get_db)):
    require(6)
    if u.email.casefold() not in config.BIZIT_DISPUTE_REVIEWERS:
        fail(404, 'NOT_FOUND', 'Споры не найдены')
    rows = db.execute(select(r.Dispute, m.Deal).join(m.Deal, r.Dispute.assignment_id == m.Deal.id)
                      .where(m.Deal.customer_id != u.id, m.Deal.provider_id != u.id, m.Deal.status == 'disputed')
                      .order_by(r.Dispute.opened_at, r.Dispute.assignment_id).limit(limit))
    return {'items': [{'assignment_id': deal.id, 'reason_code': dispute.details['reason_code'],
                       'opened_at': utc(dispute.opened_at)} for dispute, deal in rows]}


@router.get('/deals/{assignment_id}/disputes')
def read_dispute(assignment_id: str, u=Depends(get_user), db=Depends(get_db)):
    require(6)
    deal = assignment_deal(db, assignment_id)
    if not deal or (u.id not in (deal.customer_id, deal.provider_id) and not reviewer(u, deal)):
        fail(404, 'NOT_FOUND', 'Спор не найден')
    dispute = db.get(r.Dispute, deal.id)
    if not dispute:
        fail(404, 'NOT_FOUND', 'Спор не найден')
    if reviewer(u, deal):
        lock_chat(db, deal.chat_id)
        db.refresh(dispute)
        generation = dispute.details.get('generation', 1)
        event(db, 'DisputeReviewed', deal.id, generation, u.id, key=f'dispute-read:{deal.id}:{generation}:{u.id}', refs={})
        db.commit()
    earlier = db.scalars(select(r.DisputeArchive).where(r.DisputeArchive.assignment_id == deal.id)
                         .order_by(r.DisputeArchive.generation.desc()))
    return {**dispute_view(dispute), 'history': [row.snapshot for row in earlier]}


@router.post('/deals/{assignment_id}/disputes/resolve')
def resolve(assignment_id: str, body: Resolution, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(6)
    deal = assignment_deal(db, assignment_id)
    if not deal or not reviewer(u, deal):
        fail(404, 'NOT_FOUND', 'Спор не найден')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    command = replay(db, u.id, 'resolve_dispute', key, [assignment_id, body.model_dump()])
    if command.result is not None:
        return command.result
    dispute = active_dispute(db, deal.id)
    if not dispute:
        fail(409, 'DISPUTE_CLOSED', 'Активного спора нет')
    pilot = db.get(m.Pilot, dispute.pilot_id)
    dispute.resolution = {**body.model_dump(), 'actor_id': u.id, 'resolved_at': utc(db_now(db))}
    if body.decision == 'resume':
        deal.status = pilot.status = dispute.details['prior_status']
    else:
        deal.status = pilot.status = 'recovery_check'
        recover(db, deal)
        talent = db.get(m.ActiveTalentPilot, deal.provider_id)
        if talent and talent.pilot_id == pilot.id:
            db.delete(talent)
    generation = dispute.details.get('generation', 1)
    event(db, 'DisputeResolved', deal.id, generation, u.id, key=f'dispute-resolved:{deal.id}:{generation}', command=key,
          refs={'decision': body.decision})
    return finish(db, command, {'state': 'NEEDS_CONSENT' if body.decision == 'recovery_check' else pilot.status})


def stage6_terms(db, deal, content):
    assignment = db.get(r.Assignment, deal.id)
    offer = db.get(r.Offer, assignment.offer_id)
    trace = db.get(r.FeatureSnapshot, offer.snapshot_id).trace
    if (content['price_rub'] * 100 > trace['price_minor'] or content['duration_days'] > trace['duration_days']
            or content['data_mode'] != 'synthetic' or (content['price_rub'] == 0) != (trace['price_minor'] == 0)):
        fail(409, 'TERMS_OUTSIDE_OFFER', 'Проверьте цену, срок и синтетический режим данных')
    run = db.get(m.MatchRun, db.get(r.Dispatch, assignment.dispatch_id).run_id)
    # Pin the agreed criterion ID and measurement plan inside the existing immutable terms version.
    content['checkpoints'] = [{'criterion_id': f'kpi-{i+1}', 'required': True, 'owner': 'provider',
                               'duration_days': content['duration_days'], **metric}
                              for i, metric in enumerate(content['metrics'])]
    content['scope_version'] = run.project_version


def start_requirements(db, deal, version):
    require(6)
    if active_dispute(db, deal.id):
        fail(409, 'DISPUTED', 'Действия по пилоту приостановлены')
    assignment = db.get(r.Assignment, deal.id)
    offer = db.get(r.Offer, assignment.offer_id)
    trace = db.get(r.FeatureSnapshot, offer.snapshot_id).trace
    deadline = datetime.fromisoformat(trace['project_deadline']).replace(tzinfo=None)
    if db_now(db) + timedelta(days=version.content['duration_days']) > deadline:
        fail(409, 'PILOT_DEADLINE', 'Срок пилота выходит за пределы назначения')
    if version.content['price_rub']:
        payment = latest_payment(db, deal.id, version.version)
        if not payment or payment.status != 'AUTHORIZED':
            fail(409, 'MOCK_AUTHORIZATION_REQUIRED', 'Подтвердите тестовую авторизацию по этой версии условий')
