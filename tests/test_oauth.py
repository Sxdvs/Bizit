import base64
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import oauth

HEADERS = {'X-BizIT-Request': '1'}
ORIGIN = 'http://127.0.0.1:8000'


@pytest.mark.parametrize('provider', ['yandex'])
def test_oauth_registration_login_and_state(monkeypatch, provider):
    monkeypatch.setattr(config, 'OAUTH_PUBLIC_ORIGIN', ORIGIN)
    monkeypatch.setattr(config, 'YANDEX_CLIENT_ID', 'test-yandex')
    monkeypatch.setattr(config, 'VK_CLIENT_ID', '12345')
    original = httpx.Client
    calls = []

    def upstream(request):
        calls.append(str(request.url))
        if request.url.path in ('/token', '/oauth2/auth'):
            form = {**parse_qs(request.url.query.decode()), **parse_qs(request.content.decode())}
            verifier = form['code_verifier'][0]
            assert form['grant_type'] == ['authorization_code']
            assert form['code'] == ['sample-code']
            assert base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=') == challenge
            if provider == 'vk':
                assert form['device_id'] == ['test-device']
                assert form['redirect_uri'] == [ORIGIN + f'/api/auth/oauth/{provider}/callback']
            return httpx.Response(200, json={'access_token': 'mock-token'})
        if provider == 'yandex':
            assert request.headers['Authorization'] == 'OAuth mock-token'
            return httpx.Response(200, json={'id': '123', 'real_name': 'Тест Яндекс'})
        assert parse_qs(request.content.decode())['access_token'] == ['mock-token']
        return httpx.Response(200, json={'user': {'user_id': 123, 'first_name': 'Тест VK'}})

    monkeypatch.setattr(oauth.httpx, 'Client', lambda **kwargs: original(
        transport=httpx.MockTransport(upstream), **kwargs))
    with TestClient(app, base_url=ORIGIN) as client:
        assert set(client.get('/api/health').json()['oauth_providers']) == {'yandex'}
        path = f'/api/auth/oauth/{provider}'
        assert client.post(path+'/start').status_code == 403
        def start():
            started = client.post(path+'/start', headers=HEADERS)
            assert started.status_code == 200
            q = parse_qs(urlsplit(started.json()['url']).query)
            return q['state'][0], q['code_challenge'][0]

        state, challenge = start()
        params = {'code': 'sample-code', 'state': state, 'device_id': 'test-device'}
        with TestClient(app, base_url=ORIGIN) as other:
            miss = other.get(path+'/callback', params=params, follow_redirects=False)
            assert miss.headers['Location'] == '/#oauth=expired'
        assert calls == []
        done = client.get(path+'/callback', params=params, follow_redirects=False)
        assert done.headers['Location'] == '/'
        assert len(calls) == 2
        user = client.get('/api/me').json()
        assert user['role'] == 'unselected'
        assert user['next_step'] == 'documents'
        assert client.get('/api/chats').status_code == 403
        assert client.get('/cabinet/customer',follow_redirects=False).status_code == 303
        versions = {d['kind']:d['version'] for d in client.get('/api/me/documents').json()['required']}
        assert client.post('/api/me/documents',headers=HEADERS,json={'versions':versions}).json()['next_step'] == 'role'
        assert client.put('/api/me/role',headers=HEADERS,json={'role':'provider'}).json()['next_step'] == 'cabinet'
        assert client.get('/api/chats').json() == []
        client.cookies.set('bizit_oauth_' + provider, state, domain='127.0.0.1', path=path+'/callback')
        replay = client.get(path+'/callback', params=params, follow_redirects=False)
        assert replay.headers['Location'] == '/#oauth=expired'
        assert len(calls) == 2
        assert client.post('/api/auth/logout', headers=HEADERS).status_code == 200
        state, challenge = start()
        done = client.get(path+'/callback', params={**params, 'state': state}, follow_redirects=False)
        assert done.headers['Location'] == '/'
        assert client.get('/api/me').json()['id'] == user['id']


def test_oauth_email_does_not_link_existing_account(monkeypatch):
    monkeypatch.setattr(config, 'OAUTH_PUBLIC_ORIGIN', ORIGIN)
    monkeypatch.setattr(config, 'YANDEX_CLIENT_ID', 'test-yandex')
    email = 'existing-oauth-test@example.test'
    monkeypatch.setattr(oauth, 'profile', lambda *args: ('external', 'Внешняя учётная запись', email))
    with TestClient(app, base_url=ORIGIN) as client:
        credential = {'email': email, 'password': 'synthetic-password'}
        assert client.post('/api/auth/register', headers=HEADERS, json={**credential, 'name': 'Местный аккаунт', 'versions': {d['kind']:d['version'] for d in client.get('/api/documents').json()['documents']}}).status_code == 201
        assert client.post('/api/auth/logout', headers=HEADERS).status_code == 200
        start = client.post('/api/auth/oauth/yandex/start', headers=HEADERS)
        state = parse_qs(urlsplit(start.json()['url']).query)['state'][0]
        result = client.get('/api/auth/oauth/yandex/callback', params={'state': state, 'code': 'sample'}, follow_redirects=False)
        assert result.headers['Location'] == '/#oauth=email_exists'
        assert client.get('/api/me').status_code == 401
        assert client.post('/api/auth/login', headers=HEADERS, json=credential).json()['name'] == 'Местный аккаунт'
