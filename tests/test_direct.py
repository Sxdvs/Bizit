from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from app import models as m
from app.main import app
from app.db import SessionLocal
from test_core import H, create


def test_private_direct_chat():
    with TestClient(app) as a, TestClient(app) as b, TestClient(app) as other:
        customer, email, _ = create(a, 'customer')
        provider, *_ = create(b, 'provider')
        create(other, 'customer')
        order = a.post('/api/chats?intake=true', headers=H).json()['id']
        scoring = b.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{scoring}/direct-invite'
        share = dict(email=email, share_history=True)
        assert b.put(path, headers=H, json=share).status_code == 422
        profile = dict(company='Склад', industries=['Торговля'], skills=['1С'], evidence=['Проект'],
                       available_days=1, delivery_days=5, price_min_rub=1000)
        assert b.put('/api/me/provider-profile', headers=H, json=profile).is_success
        with SessionLocal() as db:
            for chat, user in [(order, customer), (scoring, provider)]:
                db.add(m.Message(chat_id=chat, author_id=user['id'], role='user', text=user['id']))
                db.add(m.Message(chat_id=chat, role='assistant', text='Ответ'))
            db.commit()
        assert b.put(path, headers=H, json=share).is_success
        assert other.put(path, headers=H, json=share).status_code == 404
        passport = f'/api/chats/{order}/passport'
        p = a.put(passport, headers=H, json={'process':'Склад'}).json()
        direct = '/api/projects/'+p['id']+'/direct'
        assert not a.get(direct).json()['options']
        p = a.put(passport, headers=H, json=dict(process='Склад', pain='Медленно', goal='Ускорить')).json()
        token = a.get(direct).json()['options'][0]['token']
        body = dict(version=p['version'], token=token, share_history=True)
        assert other.post(direct, headers=H, json=body).status_code == 404
        assert b.put(path, headers=H, json=dict(share,share_history=False)).is_success
        assert a.post(direct, headers=H, json=body).status_code == 409
        assert b.put(path, headers=H, json=share).is_success
        body['token'] = a.get(direct).json()['options'][0]['token']
        with SessionLocal() as db:
            db.add(m.Message(chat_id=scoring, role='assistant', text='Приватное'))
            db.commit()
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: a.post(direct, headers=H, json=body), range(2)))
        assert responses[0].json() == responses[1].json()
        joint = responses[0].json()['chat_id']
        messages = '/api/chats/'+joint+'/messages'
        for client in (a,b):
            history = client.get(messages+'?limit=50&include_panels=true').json()['messages']
            assert len(history) == 6 and all('Приватное' not in x['text'] for x in history)
            assert sum(x['mine'] for x in history) == 2
        for sender, reader in [(a,b),(b,a)]:
            assert sender.post(messages, headers=H, json={'text':'Привет'}).is_success
            assert reader.get(messages).json()['messages'][-1]['text'] == 'Привет'
        assert other.get(messages).status_code == 404
        assert other.post(messages, headers=H, json={'text':'Нет'}).status_code == 404
        assert b.get(f'/api/chats/{order}/messages').status_code == 404
        assert a.get(f'/api/chats/{scoring}/messages').status_code == 404
