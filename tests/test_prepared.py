from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.db import SessionLocal
from app.main import app
from app.services import llm
from scripts.direct_demo import seed
from test_core import H, create


@pytest.fixture
def tabs():
    with TestClient(app) as shared:
        password = uuid4().hex
        with SessionLocal() as db:
            seed(db, password)
            users = db.scalars(select(m.User).where(m.User.email.in_(
                ['customer@example.test', 'provider@example.test']))).all()
            # Each test has distinct logins in the suite's shared temporary DB.
            for user in users:
                user.email = user.role+password+'@example.test'
            db.commit()
        headers = []
        for role in ['customer','provider']:
            header = {**H, 'X-BizIT-Tab':uuid4().hex}
            response = shared.post('/api/auth/login', headers=header,
                                   json={'email':role+password+'@example.test','password':password})
            assert response.is_success and 'HttpOnly' in response.headers['set-cookie']
            headers.append(header)
        yield shared, *headers


def test_tab_scopes(tabs):
    client, a, b = tabs
    assert client.get('/api/me',headers=a).json()['role'] == 'customer'
    assert client.get('/api/me',headers=b).json()['role'] == 'provider'
    assert client.get('/api/me').status_code == 401
    assert client.get('/api/me',headers={'X-BizIT-Tab':'invalid'}).status_code == 400
    assert client.post('/api/auth/logout',headers=b).is_success
    assert client.get('/api/me',headers=b).status_code == 401
    assert client.get('/api/me',headers=a).json()['role'] == 'customer'


def test_prepared_pairs(tabs, monkeypatch):
    client, a, b = tabs
    monkeypatch.setattr(llm,'respond',lambda *args,**kwargs: pytest.fail('project message was sent to AI'))
    orders = client.get('/api/chats',headers=a).json()
    profiles = client.get('/api/chats',headers=b).json()
    assert len(orders) == len(profiles) == 2
    assert all(chat['profile_completeness']['filled'] == 4 for chat in profiles)
    assert not client.get('/api/deals', headers=a).json()
    with TestClient(app) as third:
        create(third, 'provider')
        for index, (order, profile) in enumerate(zip(orders, profiles)):
            assert order['context']['example'] == profile['context']['example']
            o = '/api/chats/'+order['id']
            s = '/api/chats/'+profile['id']
            assert not client.get(o+'/state',headers=a).json()['project']['confirmation_gaps']
            assert client.get(o+'/messages',headers=b).status_code == 404
            assert client.get(s+'/messages',headers=a).status_code == 404
            assert client.post(o+'/confirm-prepared',headers=b,json={}).status_code == 404
            assert client.post(o+'/confirm-prepared',headers=a,json={'version':1}).status_code == 409
            def submit():
                return client.post(o+'/confirm-prepared',headers=a,json=dict(version=1, share_history=True))
            def skills():
                return client.post(s+'/confirm-prepared',headers=b,json={})
            first, second = (submit,skills) if not index else (skills,submit)
            assert first().is_success
            assert len(client.get('/api/deals',headers=b).json()) == index
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: second(),range(2)))
            assert all(x.is_success for x in results)
            assert submit().is_success and skills().is_success
            entries = client.get('/api/deals',headers=b).json()
            assert len(entries) == index+1
            deal, = (d for d in entries if d['status']=='invited')
            notices = client.get('/api/me/notifications',headers=b).json()['items']
            assert sum(n['kind']=='matching_order' for n in notices) == index+1
            accept = '/api/deals/'+deal['id']+'/accept'
            assert not deal['chat_id']
            consent = dict(consent_id=deal['terms']['consent_id'],share_history=True)
            assert third.post(accept,headers=H,json=consent).status_code == 404
            assert client.post(accept,headers=a,json=consent).status_code == 404
            assert client.post(accept,headers=b,json=dict(consent,share_history=False)).status_code == 409
            assert client.post(accept,headers=b,json=dict(consent,consent_id='stale')).status_code == 409
            pending = client.post(accept,headers=b,json=consent).json()
            assert pending['status'] == 'awaiting_customer' and not pending['chat_id']
            assert 'provider_offer' in pending['terms']
            assert pending['terms']['provider_offer']['skills'] == profile['context']['provider']['skills']
            assert any(n['kind'] == 'provider_ready' for n in client.get('/api/me/notifications',headers=a).json()['items'])
            assert client.post(accept,headers=a,json=consent).status_code == 409
            consent['consent_id'] = pending['terms']['consent_id']
            assert client.post(accept,headers=b,json=consent).status_code == 404
            assert client.post(accept,headers=a,json=dict(consent,share_history=False)).status_code == 409
            assert third.post(accept,headers=H,json=consent).status_code == 404
            for actor in (a,b):
                assert sum(c['kind']=='project' for c in client.get('/api/chats',headers=actor).json()) == index
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: client.post(accept,headers=a,json=consent),range(2)))
            assert sorted(r.status_code for r in results) == [200,409]
            chat = next(r.json()['chat_id'] for r in results if r.is_success)
            for action in ('accept','decline','cancel'):
                result = client.post('/api/deals/'+deal['id']+'/'+action,headers=a,json=consent)
                assert result.status_code == 409
            current = next(d for d in client.get('/api/deals',headers=a).json() if d['id'] == deal['id'])
            assert current['status'] == 'negotiation' and current['chat_id'] == chat
            path = '/api/chats/'+chat+'/messages'
            original = client.get(o+'/messages',headers=a).json()['messages'] + client.get(s+'/messages',headers=b).json()['messages']
            assert len(original) == 8
            for person in (a,b):
                merged = client.get(path,headers=person).json()['messages']
                assert [m['text'] for m in merged] == [m['text'] for m in original]
                assert sum(m['mine'] for m in merged) == 2
            for person in (a,b):
                assert len(client.post(path,headers=person,json={'text':'OK'}).json()['messages']) == 1
            assert len(client.get(path,headers=a).json()['messages']) == 10
            assert third.get(path).status_code == 404


def pending_choice(tabs):
    client, a, b = tabs
    for actor, data in [(a,dict(version=1, share_history=True)), (b,{})]:
        source = client.get('/api/chats',headers=actor).json()[0]
        assert client.post('/api/chats/'+source['id']+'/confirm-prepared',headers=actor,json=data).is_success
    deal, = client.get('/api/deals',headers=b).json()
    path = '/api/deals/'+deal['id']
    initial = dict(consent_id=deal['terms']['consent_id'],share_history=True)
    ready = client.post(path+'/accept',headers=b,json=initial).json()
    consent = dict(consent_id=ready['terms']['consent_id'],share_history=True)
    return path, initial, consent


def test_customer_declines_provider_without_sharing_history(tabs):
    client, a, b = tabs
    path, initial, consent = pending_choice(tabs)
    assert client.post(path+'/decline',headers=b,json=consent).status_code == 404
    assert client.post(path+'/decline',headers=a,json=initial).status_code == 409
    assert client.post(path+'/decline',headers=a).status_code == 409
    result = client.post(path+'/decline',headers=a,json=consent).json()
    assert result['status']=='declined' and result['terms']['customer_declined'] and not result['chat_id']
    assert client.post(path+'/accept',headers=a,json=consent).status_code == 409
    assert client.post(path+'/decline',headers=a,json=consent).status_code == 409
    for actor in (a,b):
        chats = client.get('/api/chats',headers=actor).json()
        assert len(chats)==2 and all(c['kind'] != 'project' for c in chats)
    notices = client.get('/api/me/notifications',headers=b).json()['items']
    assert sum(n['kind']=='provider_declined' for n in notices) == 1


def test_concurrent_customer_decisions_have_one_outcome(tabs):
    client, customer, provider = tabs
    path, _, consent = pending_choice(tabs)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda action: client.post(
            path+'/'+action, headers=customer, json=consent), ['accept', 'decline']))
    assert sorted(result.status_code for result in results) == [200, 409]
    accepted = results[0].is_success
    for participant in (customer, provider):
        deal, = client.get('/api/deals', headers=participant).json()
        assert deal['status'] == ('negotiation' if accepted else 'declined')
        projects = [chat['id'] for chat in client.get('/api/chats', headers=participant).json()
                    if chat['kind'] == 'project']
        assert projects == ([deal['chat_id']] if accepted else [])
    notices = client.get('/api/me/notifications', headers=provider).json()['items']
    outcomes = [n['kind'] for n in notices if n['kind'] in ('matched', 'provider_declined')]
    assert outcomes == ['matched' if accepted else 'provider_declined']
