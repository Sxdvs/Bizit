from sqlalchemy import func, select

from app import models as m


def summary(db, user_id, role):
    average, count = db.execute(select(func.avg(m.DealFeedback.score), func.count()).where(
        m.DealFeedback.subject_id == user_id, m.DealFeedback.subject_role == role,
    )).one()
    result = {'score': round(float(average), 1) if average is not None else None, 'reviews': count}
    if role == 'provider':
        invitations = db.execute(select(m.Deal.status, m.Deal.chat_id, m.Deal.terms).where(
            m.Deal.provider_id == user_id,
        ))
        responded = [status != 'declined' for status, chat, terms in invitations
                     if (chat or status == 'declined') and not terms.get('publication')]
        result['invitation_responses'] = len(responded)
        result['invitation_acceptance_percent'] = round(100 * sum(responded) / len(responded)) if responded else None
    return result



def ratings_by_provider(db, provider_ids):
    result = {}
    for offset in range(0, len(provider_ids), 500):
        rows = db.execute(select(
            m.DealFeedback.subject_id, func.avg(m.DealFeedback.score), func.count(),
        ).where(m.DealFeedback.subject_role == 'provider',
                m.DealFeedback.subject_id.in_(provider_ids[offset:offset+500]))
          .group_by(m.DealFeedback.subject_id))
        result.update({subject: {'score': round(float(average), 1), 'reviews': count}
                       for subject, average, count in rows})
    return result
