from sqlalchemy import select

from app import models as m
from app.services.auth import digest


def notify(db, user_id, project_id, kind, event):
    notice_id = digest(f'{user_id}:{project_id}:{kind}:{event}')
    if db.get(m.InboxNotice, notice_id) is None:
        db.add(m.InboxNotice(id=notice_id, user_id=user_id, project_id=project_id, kind=kind))


def visible_notices(user_id):
    return select(m.InboxNotice).where(m.InboxNotice.user_id == user_id)


def notice_out(item):
    return {'id': item.id, 'kind': item.kind, 'project_id': item.project_id,
            'created_at': item.created_at.isoformat() + 'Z', 'read': item.read_at is not None}
