from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app import config, models
from app.db import SessionLocal
from app.main import app
from app.services import agreements, oauth, password_reset
from app.services.auth import digest

H = {'X-BizIT-Request': '1'}
ORIGIN = 'http://127.0.0.1:8000'
OLD = 'synthetic-old-password'
NEW = 'synthetic-new-password'
REQUEST = '/api/auth/password-reset/request'
COMPLETE = '/api/auth/password-reset/complete'


@pytest.fixture
def versioned_agreement(tmp_path, monkeypatch):
    file = tmp_path / 'user-agreement.txt'
    file.write_text('Синтетическое соглашение для теста', encoding='utf-8')
    monkeypatch.setattr(agreements, 'DOCUMENT', file)
    return file


@pytest.fixture
def mail(monkeypatch):
    monkeypatch.setattr(config, 'OAUTH_PUBLIC_ORIGIN', ORIGIN)
    monkeypatch.setattr(config, 'SMTP_HOST', 'smtp.example.test')
    monkeypatch.setattr(config, 'SMTP_FROM', 'bizit@example.test')
    monkeypatch.setattr(config, 'SMTP_MODE', 'ssl')
    monkeypatch.setattr(config, 'SMTP_USERNAME', '')
    monkeypatch.setattr(config, 'SMTP_PASSWORD', '')
    messages = []
    monkeypatch.setattr(password_reset, 'deliver', lambda address, token: messages.append((address, token)))
    monkeypatch.setattr(password_reset, 'welcome', lambda email: None)
    return messages


def register(client, email, **extra):
    return client.post('/api/auth/register', headers=H,
                       json={'name':'Тест регистрации', 'email':email, 'password':OLD, 'password_confirmation':OLD, **extra})


def test_current_agreement_is_required_and_recorded(versioned_agreement):
    with TestClient(app) as client:
        agreement = client.get('/api/health').json()['user_agreement']
        assert client.get(agreement['url']).text == versioned_agreement.read_text(encoding='utf-8')
        assert register(client, 'consent@example.test').status_code == 422
        versioned_agreement.write_text('Новая тестовая редакция', encoding='utf-8')
        assert register(client, 'consent@example.test', agreement_version=agreement['version']).status_code == 422
        current = client.get('/api/health').json()['user_agreement']['version']
        response = register(client, 'consent@example.test', agreement_version=current)
        assert response.status_code == 201
        assert response.json()['role'] == 'unselected'
        with SessionLocal() as db:
            accepted = db.get(models.AgreementAcceptance, (response.json()['id'], current))
            assert accepted is not None and accepted.accepted_at <= models.now()
        assert client.put('/api/me/role', headers=H, json={'role':'customer'}).json()['role'] == 'customer'


def test_oauth_new_account_requires_agreement_but_repeat_login_does_not(versioned_agreement, monkeypatch):
    monkeypatch.setattr(config, 'OAUTH_PUBLIC_ORIGIN', ORIGIN)
    monkeypatch.setattr(config, 'YANDEX_CLIENT_ID', 'consent-test')
    monkeypatch.setattr(oauth, 'profile', lambda *args: ('consent-subject', 'Тест OAuth', None))
    with TestClient(app, base_url=ORIGIN) as client:
        path = '/api/auth/oauth/yandex'
        version = client.get('/api/health').json()['user_agreement']['version']

        def open_callback(body=None):
            start = client.post(path+'/start', headers=H, json=body)
            assert start.is_success
            state = parse_qs(urlsplit(start.json()['url']).query)['state'][0]
            return client.get(path+'/callback', params={'state':state, 'code':'test'}, follow_redirects=False)

        assert open_callback().headers['location'] == '/#oauth=agreement_required'
        assert client.get('/api/me').status_code == 401
        assert open_callback({'agreement_version':version}).headers['location'] == '/'
        account = client.get('/api/me').json()
        with SessionLocal() as db:
            assert db.get(models.AgreementAcceptance, (account['id'], version))
        assert client.post('/api/auth/logout', headers=H).is_success
        assert open_callback().headers['location'] == '/'
        assert client.get('/api/me').json()['id'] == account['id']


def test_password_reset_is_single_use_hides_registration_and_revokes_sessions(mail):
    email = 'password-recovery@example.test'
    with TestClient(app, base_url=ORIGIN) as account, TestClient(app, base_url=ORIGIN) as visitor:
        old = register(account, email)
        assert old.status_code == 201
        anonymous = visitor.post(REQUEST, json={'email':'unknown-reset@example.test'}, headers=H)
        refused = visitor.post(REQUEST, json={'email':email})
        assert refused.status_code == 403
        known = visitor.post(REQUEST, json={'email':email}, headers=H)
        assert known.status_code == anonymous.status_code == 202
        assert known.json() == anonymous.json() == {'ok':True}
        assert visitor.post(REQUEST, json={'email':email}, headers=H).status_code == 202
        assert len(mail) == 1
        recipient, token = mail[0]
        assert recipient == email and len(token) == 43
        assert account.post('/api/auth/login', json={'email':email,'password':token}, headers=H).status_code == 401
        assert visitor.post(COMPLETE, json={'email':'wrong@example.test','token':token,'password':NEW,'password_confirmation':NEW}, headers=H).status_code == 422
        assert visitor.post(COMPLETE, json={'email':email,'token':token,'password':NEW,'password_confirmation':OLD}, headers=H).status_code == 422
        with SessionLocal() as db:
            stored = db.get(models.PasswordReset, old.json()['id'])
            assert stored.token_hash == digest(token)
            assert stored.expires - stored.sent_at == password_reset.LINK_LIFETIME
        payload = {'token':token, 'email':email, 'password':NEW, 'password_confirmation':NEW}
        assert visitor.post(COMPLETE, json=payload, headers=H).is_success
        assert visitor.post(COMPLETE, json=payload, headers=H).status_code == 422
        assert visitor.get('/api/me').status_code == account.get('/api/me').status_code == 401
        assert account.post('/api/auth/login', json={'email':email,'password':OLD}, headers=H).status_code == 401
        assert account.post('/api/auth/login', json={'email':email,'password':NEW}, headers=H).is_success


def test_expired_password_reset_and_simultaneous_consumption(mail):
    email = 'password-race@example.test'
    with TestClient(app, base_url=ORIGIN) as client:
        account = register(client, email).json()
        assert client.post(REQUEST, json={'email':email}, headers=H).is_success
        first = mail[-1][1]
        with SessionLocal() as db:
            ticket = db.get(models.PasswordReset, account['id'])
            ticket.expires = ticket.sent_at = models.now() - password_reset.LINK_LIFETIME
            db.commit()
        assert client.post(COMPLETE, json={'token':first,'password':NEW,'password_confirmation':NEW}, headers=H).status_code == 422
        assert client.post(REQUEST, json={'email':email}, headers=H).is_success
        second = mail[-1][1]
        assert first != second

        def reset(_):
            with SessionLocal() as db:
                return password_reset.complete(db, second, NEW)

        with ThreadPoolExecutor(max_workers=2) as executor:
            assert sorted(executor.map(reset, range(2))) == [False, True]


def test_password_reset_does_not_grant_password_login_to_oauth_accounts(mail, monkeypatch):
    email = 'oauth-only-recovery@example.test'
    monkeypatch.setattr(config, 'YANDEX_CLIENT_ID', 'oauth-only-reset')
    monkeypatch.setattr(oauth, 'profile', lambda *args: ('reset-subject', 'Тест OAuth', email))
    with TestClient(app, base_url=ORIGIN) as client:
        path = '/api/auth/oauth/yandex'
        start = client.post(path+'/start', headers=H).json()
        state = parse_qs(urlsplit(start['url']).query)['state'][0]
        assert client.get(path+'/callback', params={'state':state, 'code':'test'},
                          follow_redirects=False).headers['location'] == '/'
        assert client.post(REQUEST, json={'email':email}, headers=H).status_code == 202
        assert mail == []
        with SessionLocal() as db:
            assert db.scalar(select(models.PasswordReset).where(
                models.PasswordReset.user_id == client.get('/api/me').json()['id']
            )) is None


@pytest.mark.parametrize('mode', ['ssl', 'starttls'])
def test_smtp_encrypts_authentication_and_uses_one_envelope_recipient(monkeypatch, mode):
    monkeypatch.setattr(config, 'SMTP_MODE', mode)
    monkeypatch.setattr(config, 'SMTP_HOST', 'smtp.example.test')
    monkeypatch.setattr(config, 'SMTP_FROM', 'bizit@example.test')
    monkeypatch.setattr(config, 'SMTP_USERNAME', 'test-user')
    monkeypatch.setattr(config, 'SMTP_PASSWORD', 'test-only')
    events = []

    class MailConnection:
        def __init__(self, _host, _port, *, timeout, context=None):
            events.append('tls' if context is not None else 'connected')
            assert timeout == 10

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, *, context):
            assert context.check_hostname
            events.append('tls')

        def login(self, _username, _password):
            assert events[-1] == 'tls'
            events.append('login')

        def send_message(self, message, *, from_addr, to_addrs):
            assert events[-1] == 'login'
            assert from_addr == 'bizit@example.test'
            assert to_addrs == ['person@example.test']
            assert 'Временный пароль' in message.get_content() and 'person@example.test' in message.get_content()
            events.append('sent')

    monkeypatch.setattr(password_reset.smtplib, 'SMTP', MailConnection)
    monkeypatch.setattr(password_reset.smtplib, 'SMTP_SSL', MailConnection)
    password_reset.deliver('person@example.test', 'synthetic-temporary-password')
    assert events[-3:] == ['tls','login','sent']


def test_registration_confirmation_and_welcome_notice(monkeypatch):
    monkeypatch.setattr(config, 'SMTP_HOST', 'smtp.example.test')
    monkeypatch.setattr(config, 'SMTP_FROM', 'bizit@example.test')
    monkeypatch.setattr(config, 'SMTP_USERNAME', '')
    monkeypatch.setattr(config, 'SMTP_PASSWORD', '')
    messages = []
    monkeypatch.setattr(password_reset, 'send_mail', lambda *args: messages.append(args))
    email = 'welcome@example.test'
    with TestClient(app) as client:
        missing = client.post('/api/auth/register',headers=H,json={'email':email,'name':'Тест','password':OLD})
        assert missing.status_code == 422 and OLD not in missing.text
        mismatch = register(client,email,password_confirmation=NEW)
        assert mismatch.status_code == 422 and not messages
        assert register(client,email).status_code == 201
        assert len(messages) == 1 and messages[0][0] == email
        assert email in messages[0][2] and OLD not in messages[0][2]
        assert register(client,email).status_code == 409 and len(messages) == 1


def test_reset_mail_failure_does_not_change_password(monkeypatch, mail):
    def failure(*args): raise OSError('synthetic SMTP failure')
    monkeypatch.setattr(password_reset, 'deliver', failure)
    email = 'mail-failure@example.test'
    with TestClient(app) as client:
        user = register(client,email).json()
        assert client.post(REQUEST, json={'email':email},headers=H).status_code == 202
        with SessionLocal() as db:
            assert db.get(models.PasswordReset,user['id']) is None
        assert client.post('/api/auth/login',headers=H,json={'email':email,'password':OLD}).is_success


def test_recovery_needs_no_public_origin_and_can_be_disabled(mail, monkeypatch):
    monkeypatch.setattr(config,'OAUTH_PUBLIC_ORIGIN','')
    with TestClient(app) as client:
        assert client.get('/api/health').json()['password_reset'] is True
        monkeypatch.setattr(config,'SMTP_HOST','')
        assert client.get('/api/health').json()['password_reset'] is False
        assert client.post(REQUEST,json={'email':'person@example.test'},headers=H).status_code == 503
