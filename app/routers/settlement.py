from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models as m, schemas as s
from app.db import get_db
from app.routers import deals
from app.services import inbox, settlements
from app.services.auth import get_user
from app.services.chat_state import lock_chat

router = APIRouter()


@router.post('/api/chats/{cid}/settlement', status_code=201)
def request_settlement(cid: str, body: s.SettlementRequest, user: m.User = Depends(get_user),
                       db: Session = Depends(get_db)):
    deal = deals.chat_deal(db, user, cid, write=True)
    if user.id != deal.customer_id:
        raise HTTPException(403, 'Оплату оформляет заказчик.')
    if not settlements.enabled():
        raise HTTPException(503, 'Для платных пилотов ещё не подключён платёжный процесс.')
    previous = db.get(m.PilotSettlement, deal.id)
    if previous and previous.status != 'cancelled':
        if previous.terms_version != body.terms_version:
            raise HTTPException(409, 'Платёж привязан к другой версии условий.')
        return settlements.public_state(previous, 'customer')
    current = deals.deal_versions(db, deal)
    if deal.status != 'agreed' or not current or body.terms_version != current[0].version:
        raise HTTPException(409, 'Обе стороны должны подтвердить действующую версию условий.')
    amount = current[0].content['price_rub']
    if not amount:
        raise HTTPException(409, 'Бесплатный пилот не требует оплаты.')
    payment = previous or m.PilotSettlement(deal_id=deal.id)
    payment.price_rub, payment.terms_version = amount, body.terms_version
    payment.status, payment.checkout_url, payment.payment_reference = 'awaiting_checkout', None, None
    if previous is None:
        db.add(payment)
    settlements.event(db, payment, user.id, 'requested')
    if settlements.demo_enabled():
        payment.status = 'funded'
        payment.payment_reference = 'DEMO-'+uuid4().hex
        settlements.event(db,payment,user.id,'funded',payment.payment_reference,'DEMO: no real funds')
        inbox.notify(db,deal.provider_id,deal.project_id,'payment_funded',payment.payment_reference)
    db.commit()
    return settlements.public_state(payment, 'customer')


def require_operator(user):
    if not settlements.operator(user):
        raise HTTPException(403, 'Доступно только платёжному оператору.')


@router.get('/api/settlements')
def queue(offset: int = Query(0, ge=0), user: m.User = Depends(get_user), db: Session = Depends(get_db)):
    require_operator(user)
    rows = db.execute(select(m.PilotSettlement, m.Deal, m.PilotDispute.reason)
                      .select_from(m.PilotSettlement).join(m.Deal, m.Deal.id == m.PilotSettlement.deal_id)
                      .outerjoin(m.Pilot, m.Pilot.deal_id == m.Deal.id)
                      .outerjoin(m.PilotDispute, m.PilotDispute.pilot_id == m.Pilot.id)
                      .order_by(m.PilotSettlement.status.in_(settlements.RESOLVED), m.Deal.id)
                      .offset(offset).limit(31)).all()
    return {'items': [{**settlements.public_state(payment, 'customer'),
                       'deal_id': deal.id, 'deal_status': deal.status,
                       'payment_reference': payment.payment_reference, 'dispute_reason': dispute_reason}
                      for payment, deal, dispute_reason in rows[:30]], 'has_more': len(rows) > 30}


@router.post('/api/settlements/{deal_id}')
def update_settlement(deal_id: str, body: s.SettlementUpdate, user: m.User = Depends(get_user),
                      db: Session = Depends(get_db)):
    require_operator(user)
    deal = db.get(m.Deal, deal_id)
    if deal is None or not deal.chat_id:
        raise HTTPException(404, 'Сделка не найдена.')
    if user.id in (deal.customer_id, deal.provider_id):
        raise HTTPException(403, 'Участник сделки не подтверждает её оплату как оператор.')
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    payment = db.get(m.PilotSettlement, deal.id, populate_existing=True)
    if payment is None or body.terms_version != payment.terms_version:
        raise HTTPException(409, 'Платёж этой версии не найден.')
    existing = db.scalar(select(m.SettlementEvent).where(m.SettlementEvent.reference == body.reference))
    if existing is not None:
        if (existing.deal_id, existing.terms_version, existing.action) == (deal.id, payment.terms_version, body.action):
            return settlements.public_state(payment, 'customer')
        raise HTTPException(409, 'Эта операция партнёра уже учтена.')

    allowed = {
        'checkout': {'awaiting_checkout'}, 'funded': {'awaiting_payment'},
        'released': {'release_pending', 'disputed'}, 'refunded': {'disputed'},
        'cancelled': {'awaiting_checkout', 'awaiting_payment'},
    }
    if payment.status not in allowed[body.action]:
        raise HTTPException(409, 'Операция недоступна на текущем этапе оплаты.')
    if body.action in ('funded','released','refunded') and body.amount_rub != payment.price_rub:
        raise HTTPException(422, 'Сумма должна совпадать с согласованной ценой пилота.')
    if body.action == 'checkout':
        payment.checkout_url = settlements.checkout_url(body.checkout_url)
    if body.action == 'funded':
        payment.payment_reference = body.reference
    if deal.status == 'disputed' and body.action in ('released', 'refunded'):
        pilot = deals.require_pilot(db, deal)
        deal.status = pilot.status = 'accepted' if body.action == 'released' else 'rejected'
        deals.release_talent_slot(db, deal, pilot)
    payment.status = {'checkout':'awaiting_payment'}.get(body.action, body.action)
    settlements.event(db, payment, user.id, body.action, body.reference, body.note)
    for recipient in (deal.customer_id, deal.provider_id):
        inbox.notify(db, recipient, deal.project_id, 'payment_'+payment.status, body.reference)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, 'Эта операция партнёра уже учтена.') from error
    return settlements.public_state(payment, 'customer')
