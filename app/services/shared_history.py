"""Copy only the two agreed text histories. Future personal messages stay private."""

from fastapi import HTTPException
from sqlalchemy import or_, select

from app import models as m


def copy_history(db, deal, diagnostic, scoring, *, customer_until, provider_until):
    if (not diagnostic or diagnostic.owner_id != deal.customer_id or diagnostic.kind != 'diagnostic'
            or not scoring or scoring.owner_id != deal.provider_id or scoring.kind != 'scoring'
            or deal.customer_id == deal.provider_id or not deal.chat_id):
        raise HTTPException(409, 'Проверьте участников и исходные диалоги.')
    query = select(m.Message).where(
        or_((m.Message.chat_id == diagnostic.id) & (m.Message.created_at <= customer_until),
            (m.Message.chat_id == scoring.id) & (m.Message.created_at <= provider_until)),
        m.Message.role.in_(['user', 'assistant']),
    ).order_by(m.Message.created_at, m.Message.id)
    for message in db.scalars(query):
        customer = message.chat_id == diagnostic.id
        side = 'customer' if customer else 'provider'
        speaker = 'ai' if message.role == 'assistant' else 'user'
        # Archived replies have a separate role. They are never sent to the AI or voiced.
        db.add(m.Message(chat_id=deal.chat_id, author_id=message.author_id,
                         role=f'{side}_{speaker}', text=message.text, created_at=message.created_at))
