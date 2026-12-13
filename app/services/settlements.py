"""Record partner-side payment confirmations. No card data or money resides in BizIT."""
from urllib.parse import urlsplit

from fastapi import HTTPException

from app import config, models as m

RESOLVED = {'released', 'refunded', 'cancelled'}


def operator(user):
    return not config.BIZIT_LOCAL_DEMO and user.email.casefold() in config.SETTLEMENT_OPERATOR_EMAILS


def demo_database():
    from pathlib import Path
    from app.db import engine
    target = Path(__file__).resolve().parents[2] / '.local' / 'demo.db'
    return (engine.url.get_backend_name() == 'sqlite' and engine.url.database is not None
            and Path(engine.url.database).resolve() == target.resolve())


def demo_enabled():
    return config.BIZIT_LOCAL_DEMO and config.APP_ENV == 'development' and demo_database() and (not config.POLZA_API_KEY or (config.BIZIT_DEMO_AI and config.AI_SYNTHETIC_ONLY_ACK))


def enabled():
    return demo_enabled() or bool(not config.BIZIT_LOCAL_DEMO and config.SETTLEMENT_OPERATOR_EMAILS and config.SETTLEMENT_CHECKOUT_HOSTS)


def public_state(payment, viewer):
    if payment is None:
        return None
    return {'status':payment.status, 'terms_version':payment.terms_version, 'price_rub':payment.price_rub,
            'simulated': demo_enabled(), 'checkout_url': payment.checkout_url if viewer == 'customer' and payment.status == 'awaiting_payment' else None}


def event(db, payment, actor_id, action, reference=None, note=None):
    db.add(m.SettlementEvent(deal_id=payment.deal_id, terms_version=payment.terms_version,
                             actor_id=actor_id, action=action, reference=reference, note=note))


def checkout_url(url):
    try:
        parts = urlsplit(url or '')
        if (parts.scheme == 'https' and parts.hostname in config.SETTLEMENT_CHECKOUT_HOSTS
                and not (parts.username or parts.password or parts.fragment)
                and parts.port in (None, 443) and not any(ch.isspace() or ch == '\\' for ch in url)):
            return url
    except ValueError:
        pass
    raise HTTPException(422, 'Укажите HTTPS-ссылку настроенного платёжного партнёра.')
