"""One-use recovery credentials and registration notices via TLS SMTP."""
from datetime import timedelta
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
import logging
from secrets import token_urlsafe
import smtplib
import ssl

from argon2 import PasswordHasher
from sqlalchemy import delete, exists, select, update

from app import config, models as m
from app.db import SessionLocal
from app.services.auth import digest

LINK_LIFETIME = timedelta(minutes=30)
RESEND_INTERVAL = timedelta(minutes=2)
log = logging.getLogger('uvicorn.error')


def enabled():
    return bool(not config.BIZIT_LOCAL_DEMO and config.SMTP_HOST and config.SMTP_FROM
                and config.SMTP_MODE in {'ssl', 'starttls'}
                and bool(config.SMTP_USERNAME) == bool(config.SMTP_PASSWORD))


def send_mail(email, subject, content):
    message = EmailMessage()
    sender = Address(addr_spec=config.SMTP_FROM)
    recipient = Address(addr_spec=email)
    message['From'] = sender
    message['To'] = recipient
    message['Subject'] = subject
    message.set_content(content)
    tls = ssl.create_default_context()
    if config.SMTP_MODE == 'ssl':
        connection = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=10, context=tls)
    else:
        connection = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10)
    with connection:
        if config.SMTP_MODE == 'starttls':
            connection.starttls(context=tls)
        if config.SMTP_USERNAME:
            connection.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
        connection.send_message(message, from_addr=sender.addr_spec, to_addrs=[recipient.addr_spec])


def deliver(email, token):
    send_mail(email, 'Временный пароль BizIT',
              f'Электронная почта: {email}\n\nВременный пароль:\n{token}\n\n'
              'На странице входа BizIT откройте «Забыли пароль?» → «Уже есть временный пароль», '
              'введите почту, временный пароль и придумайте новый пароль. '
              'Временный пароль действует 30 минут, используется один раз и не подходит для обычного входа. '
              'Если вы не запрашивали восстановление, ничего не предпринимайте.')


def welcome(email):
    try:
        send_mail(email, 'Регистрация в BizIT',
                  f'Ваш аккаунт BizIT создан.\n\nЭлектронная почта для входа: {email}\n'
                  'Для входа используйте пароль, который вы задали при регистрации. '
                  'Мы не отправляем постоянные пароли по почте. '
                  'Если забыли пароль, запросите временный пароль на странице входа.')
    except (OSError, MessageError, ValueError):
        log.warning('registration_mail_delivery_failed')


def issue(email):
    token = token_urlsafe(32)
    token_hash = digest(token)
    with SessionLocal() as db:
        # Serialize requests for a single account across SQLite/PostgreSQL workers.
        user_id = db.scalar(update(m.User).where(
            m.User.email == email,
            ~exists().where(m.OAuthIdentity.user_id == m.User.id),
        ).values(name=m.User.name).returning(m.User.id))
        if not user_id:
            return
        now = m.now()
        ticket = db.get(m.PasswordReset, user_id)
        if ticket and ticket.sent_at + RESEND_INTERVAL > now:
            return
        if ticket is None:
            ticket = m.PasswordReset(user_id=user_id)
            db.add(ticket)
        ticket.token_hash = token_hash
        ticket.sent_at = now
        ticket.expires = now + LINK_LIFETIME
        db.commit()

    try:
        deliver(email, token)
    except (OSError, MessageError, ValueError):
        log.warning('password_reset_delivery_failed')
        with SessionLocal() as db:
            db.execute(delete(m.PasswordReset).where(m.PasswordReset.token_hash == token_hash))
            db.commit()


def complete(db, token, password, email=None):
    token_hash = digest(token)
    query = select(m.PasswordReset.user_id).where(
        m.PasswordReset.token_hash == token_hash, m.PasswordReset.expires > m.now(),
    )
    if email is not None:
        query = query.join(m.User, m.User.id == m.PasswordReset.user_id).where(m.User.email == email.casefold().strip())
    user_id = db.scalar(query)
    if user_id is None:
        return False

    db.rollback()
    password_hash = PasswordHasher().hash(password)
    locked = db.scalar(update(m.User).where(m.User.id == user_id)
                       .values(name=m.User.name).returning(m.User.id))
    if locked is None:
        return False
    consumed = db.scalar(delete(m.PasswordReset).where(
        m.PasswordReset.user_id == user_id, m.PasswordReset.token_hash == token_hash,
        m.PasswordReset.expires > m.now(),
    ).returning(m.PasswordReset.user_id))
    if consumed is None:
        return False
    db.execute(update(m.User).where(m.User.id == user_id).values(password_hash=password_hash))
    db.execute(delete(m.Session).where(m.Session.user_id == user_id))
    db.commit()
    return True
