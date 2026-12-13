from datetime import datetime

import httpx
from fastapi.testclient import TestClient

from app import models
from app.db import SessionLocal
from app.main import app
from app.services import ai_http
from test_core import H, create


def test_history_pages_are_ordered_and_scoped_to_the_current_chat():
    with TestClient(app) as owner, TestClient(app) as outsider:
        user, _, _ = create(owner, 'customer')
        create(outsider, 'customer')
        first = owner.post('/api/chats', headers=H).json()['id']
        second = owner.post('/api/chats', headers=H).json()['id']
        ids = [f'{first[:20]}-{i:04}' for i in range(7)]
        other_id = f'{second[:20]}-0000'
        with SessionLocal() as db:
            for index, identifier in enumerate(ids + [other_id]):
                db.add(models.Message(
                    id=identifier, chat_id=first if index < len(ids) else second,
                    author_id=user['id'], role='user', text=str(index),
                    created_at=datetime(2026, 1, 1),
                ))
            db.commit()

        endpoint = f'/api/chats/{first}/messages'

        def page(**params):
            response = owner.get(endpoint, params=params)
            assert response.status_code == 200
            assert response.headers['Cache-Control'] == 'no-store'
            data = response.json()
            return [msg['id'] for msg in data['messages']], data.get('has_more')

        assert page() == (ids, None)
        assert page(limit=3) == (ids[-3:], True)
        assert page(limit=3, before=ids[-3]) == (ids[1:4], True)
        assert page(limit=3, before=ids[1]) == (ids[:1], False)
        assert page(limit=3, after=ids[1]) == (ids[2:5], True)
        assert page(limit=3, after=ids[-1]) == ([], False)
        assert page(limit=3, after='') == (ids[:3], True)
        assert owner.get(endpoint, params={'before':other_id}).status_code == 404
        assert owner.get(endpoint, params={'after':other_id}).status_code == 404
        assert owner.get(endpoint, params={'limit':101}).status_code == 422
        assert owner.get(endpoint, params={'before':ids[-1], 'after':''}).status_code == 422
        assert outsider.get(endpoint, params={'limit':3, 'after':ids[0]}).status_code == 404
        assert outsider.get(f'/api/chats/{first}/state').status_code == 404


def test_static_compression_and_cache_keep_ranges_and_private_headers():
    with TestClient(app) as client:
        asset = '/static/style.css'
        plain = client.get(asset, headers={'Accept-Encoding':'identity'})
        compressed = client.get(asset, headers={'Accept-Encoding':'gzip'})
        assert compressed.content == plain.content
        assert compressed.headers['Content-Encoding'] == 'gzip'
        assert 'Accept-Encoding' in compressed.headers['Vary']
        assert compressed.headers['Cache-Control'] == 'public, max-age=3600'
        assert int(compressed.headers['Content-Length']) < len(plain.content)
        cached = client.get(asset, headers={'If-None-Match':plain.headers['ETag']})
        assert cached.status_code == 304
        assert cached.headers['Cache-Control'] == compressed.headers['Cache-Control']

        part = client.get(asset, headers={'Range':'bytes=0-31', 'Accept-Encoding':'gzip'})
        assert part.status_code == 206 and part.content == plain.content[:32]
        assert 'Content-Encoding' not in part.headers
        assert client.get('/').headers['Cache-Control'] == 'no-cache'
        private = client.get('/api/health')
        assert private.headers['Cache-Control'] == 'no-store'
        assert 'Content-Encoding' not in private.headers
        assert "frame-ancestors 'none'" in compressed.headers['Content-Security-Policy']


def test_ai_pool_is_shared_within_lifespan_and_does_not_save_cookies(monkeypatch):
    from app import config
    from test_assistant import chat_response

    seen = []
    clients = []
    original = httpx.AsyncClient

    def upstream(request):
        seen.append(request)
        response = chat_response(reply='Офлайн-проверка')
        response.headers['Set-Cookie'] = 'upstream=ignore; Path=/'
        return response

    def new_client(**kwargs):
        client = original(transport=httpx.MockTransport(upstream), **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(ai_http.httpx, 'AsyncClient', new_client)
    monkeypatch.setattr(config, 'POLZA_API_KEY', 'offline')
    monkeypatch.setattr(config, 'AI_SYNTHETIC_ONLY_ACK', True)
    with TestClient(app) as client:
        create(client, 'customer')
        chat = client.post('/api/chats', headers=H).json()['id']
        for text in ['Первое сообщение', 'Второе сообщение']:
            assert client.post(f'/api/chats/{chat}/messages', headers=H, json={'text':text}).status_code == 200
        assert len(clients) == 1
        assert not clients[0].is_closed
    assert clients[0].is_closed
    assert len(seen) == 2 and all('Cookie' not in request.headers for request in seen)


def test_project_notifications_use_origin_and_membership_and_keep_http_compatible(monkeypatch):
    from app import config
    from app.routers import chat_updates
    from starlette.websockets import WebSocketDisconnect
    import pytest

    monkeypatch.setattr(config, 'PROJECT_WEBSOCKET', True)
    monkeypatch.setattr(chat_updates, 'find_spec', lambda _: object())
    with TestClient(app) as customer, TestClient(app) as provider, TestClient(app) as outsider:
        buyer, _, _ = create(customer, 'customer')
        seller, _, _ = create(provider, 'provider')
        create(outsider, 'customer')
        with SessionLocal() as db:
            diagnostic = models.Chat(owner_id=buyer['id'], kind='diagnostic', title='Диагностика', context={})
            shared = models.Chat(owner_id=buyer['id'], kind='project', title='Проект', context={})
            db.add_all([diagnostic, shared])
            db.flush()
            cid = shared.id
            project = models.Project(owner_id=buyer['id'], chat_id=diagnostic.id, passport={}, status='confirmed')
            db.add(project)
            db.add_all([models.ChatMember(chat_id=cid,user_id=user['id']) for user in (buyer, seller)])
            db.flush()
            db.add(models.Deal(
                project_id=project.id,customer_id=buyer['id'],provider_id=seller['id'],chat_id=cid,
                status='negotiation',terms={'version':1, 'passport':{}},
            ))
            db.commit()
        path = f'/api/chats/{cid}'
        origin = {'Origin':'http://testserver'}
        with pytest.raises(WebSocketDisconnect), customer.websocket_connect(path+'/updates', headers={'Origin':'https://elsewhere.test'}):
            pytest.fail('A different origin opened the project socket')
        with pytest.raises(WebSocketDisconnect), outsider.websocket_connect(path+'/updates', headers=origin):
            pytest.fail('A non-member opened the project socket')
        with customer.websocket_connect(path+'/updates', headers=origin) as socket:
            assert provider.post(path+'/messages', headers=H, json={'text':'Новое сообщение'}).is_success
            assert socket.receive_text() == 'refresh'
            batch = customer.get(path+'/messages', params={'limit':50, 'include_panels':True}).json()
            assert batch['messages'][0]['text'] == 'Новое сообщение'
            assert batch['panels'] == {key:customer.get(path+'/'+key).json() for key in ('brief','terms','pilot')}
        monkeypatch.setattr(config, 'TIMEWEB_WSGI', True)
        assert not customer.get('/api/health').json()['project_websocket']


def test_matching_shortlist_keeps_rank_and_exclusion_reasons():
    from app.services import matching, matching_criteria

    passport = {'skills':['1С'],'budget_rub':20000,'deadline_days':15}
    provider = dict(name='Команда', available_days=1,delivery_days=4,price_min_rub=10000,skills=['1c'])
    profiles = [
        dict(provider, id='a'),
        dict(provider, id='b', price_min_rub=30000),
        dict(provider, id='c', delivery_days=None),
        dict(provider, id='d', competencies=[{'name':'1С','level':0}]),
    ]
    baseline = matching.evaluate(passport, profiles)
    enriched = []
    result = matching.evaluate(passport, profiles, enrich=lambda rows: enriched.extend(row['id'] for row in rows),
                               summarize_excluded=True)
    assert enriched == ['a', 'c']
    for group in ('top', 'needs_clarification'):
        assert result[group] == baseline[group]
    assert result['excluded'] == [
        {key:row[key] for key in ('id', 'filters', 'failed')} for row in baseline['excluded']
    ]
    criteria = matching_criteria.snapshot()
    assert len({item['id'] for item in criteria['criteria']}) == 25
    assert {item['group'] for item in criteria['criteria']} == set(matching.WEIGHTS['balanced'])


def test_file_queue_limits_pending_work_and_recovers():
    import asyncio
    from threading import Event

    import pytest
    from fastapi import HTTPException

    from app.services.file_queue import FileQueue

    async def verify():
        release, started = Event(), Event()
        queue = FileQueue(workers=1, waiting=1)

        def work():
            started.set()
            assert release.wait(5)
            return 'complete'

        first = asyncio.create_task(queue.run(work))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            waiting = asyncio.create_task(queue.run(lambda: 'too late'))
            await asyncio.sleep(0)
            with pytest.raises(HTTPException) as busy:
                await queue.run(lambda: 'unexpected')
            assert busy.value.status_code == 503
            assert busy.value.headers['Retry-After'] == '2'
            waiting.cancel()
            await asyncio.gather(waiting, return_exceptions=True)
            release.set()
            assert await first == 'complete'
            assert await queue.run(lambda: 'next') == 'next'
        finally:
            release.set()
            await asyncio.gather(first, return_exceptions=True)
            await queue.close()

    asyncio.run(verify())


def test_explicit_chat_model_routes_match_usage_and_requests(monkeypatch):
    from app import config, models
    from app.services import ai_routes
    from sqlalchemy import select
    from test_assistant import chat_response, mock_http
    import json

    requested_models = []

    def upstream(request):
        requested_models.append(json.loads(request.content)['model'])
        return chat_response(reply='Проверка маршрута')

    mock_http(monkeypatch, upstream)
    monkeypatch.setattr(config, 'POLZA_MODEL', 'test/default')
    monkeypatch.setattr(config, 'POLZA_DIAGNOSTIC_MODEL', 'test/diagnostic')
    monkeypatch.setattr(config, 'POLZA_SCORING_MODEL', '')
    assert ai_routes.chat_model('scoring') == 'test/default'
    monkeypatch.setattr(config, 'POLZA_SCORING_MODEL', 'test/scoring')

    for role, expected in [('customer','test/diagnostic'),('provider','test/scoring')]:
        with TestClient(app) as client:
            account, _, _ = create(client, role)
            cid = client.post('/api/chats', headers=H).json()['id']
            result = client.post(f'/api/chats/{cid}/messages', headers=H, json={'text':'Синтетическая проверка'})
            assert result.is_success
            assert requested_models[-1] == expected
            with SessionLocal() as db:
                row = db.scalar(select(models.AIUsage).where(models.AIUsage.user_id == account['id']))
                assert row.model == expected and row.status == 'ok'
