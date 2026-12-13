import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import ai_trace, interview
from test_core import H, create
from test_assistant import mock_http, chat_response


@pytest.mark.parametrize('unknown_budget', [False, True])
def test_quick_five_questions_recommendation_and_trace(monkeypatch, tmp_path, unknown_budget):
    skill = 'Тестовая компетенция ' + uuid4().hex
    steps = {
        'Начало': {},
        'Склад': {'industry':'Торговля','process':'Ввод накладных','pain':'Ручной ввод','skills':[skill]},
        'Быстрее': {'goal':'Сократить ручной ввод','route':'adapt','hypotheses':['Может сократить время ввода']},
        'Бюджет': {} if unknown_budget else {'budget_rub':20000},
        'Две недели': {'deadline_days':14},
        'Работаем в 1С': {'constraints':'1С'},
    }
    def upstream(request):
        body = json.loads(request.content)
        messages = body['messages']
        ctx = json.loads(messages[1]['content'].split(': ',1)[1])
        assert ctx['quick_diagnostic'] and skill in ctx['skill_catalog']
        assert 'максимум пять вопросов' in messages[0]['content']
        assert '_trace' not in ctx
        return chat_response(reply='Подтвердите KPI? Назовите ещё данные?', passport=steps.get(messages[-1]['content'], {}))
    mock_http(monkeypatch, upstream)
    monkeypatch.setattr(config,'AI_TRACE_ENABLED',True)
    monkeypatch.setattr(ai_trace,'TRACE_FOLDER',tmp_path)
    with TestClient(app) as buyer, TestClient(app) as seller, TestClient(app) as outsider:
        create(buyer,'customer'); create(seller,'provider'); create(outsider,'customer')
        profile = {'company':'Синтетическая компания','skills':[skill],'industries':['Торговля'],
                   'price_min_rub':10000,'available_days':1,'delivery_days':5}
        assert seller.put('/api/me/provider-profile',headers=H,json=profile).is_success
        chat = buyer.post('/api/chats?quick=true',headers=H).json()
        base = f"/api/chats/{chat['id']}"
        replies = []
        for text in steps:
            response = buyer.post(base+'/messages',headers=H,json={'text':text})
            assert response.is_success,response.text
            replies.append(response.json()['messages'][-1])
        assert [x['text'] for x in replies[:5]] == list(interview.QUICK_TOPICS.values())
        assert replies[-1]['passport_report'] and '?' not in replies[-1]['text']
        state = buyer.get(base+'/state').json()
        assert state['chat']['context']['interview']['outcome'] == 'recommendation'
        assert len(state['chat']['context']['interview']['asked']) == 5
        project = state['project']; assert project['status'] == 'draft'
        assert not project['passport']['kpi'] and not project['passport']['testable_hypotheses']
        endpoint = f"/api/projects/{project['id']}/recommendation"
        assert outsider.get(endpoint).status_code == 404
        assert seller.get(endpoint).status_code == 404
        r = buyer.get(endpoint).json()
        assert r['status'] == ('provisional' if unknown_budget else 'recommended')
        assert r['candidate']['name'] == profile['company']
        assert r['effects'] == ['Может сократить время ввода']
        assert buyer.get('/api/deals').json() == []
        assert buyer.post(base+'/messages',headers=H,json={'text':'Спасибо'}).json()['messages'][-1]['text'].count('?') == 0
        assert buyer.get(base+'/state').json()['chat']['context']['interview']['asked'] == list(interview.QUICK_TOPICS)
    trace = (tmp_path/'dialogues.jsonl').read_text(encoding='utf-8')
    assert 'offline-test' not in trace and 'Authorization' not in trace
    events = [json.loads(line) for line in trace.splitlines()]
    for event in ('upstream_request','upstream_response','parsed_response','visible_reply','recommendation'):
        assert any(x['event']==event for x in events)
    assert any('Подтвердите KPI?' in json.loads(json.loads(x['raw'])['choices'][0]['message']['content'])['reply']
               for x in events if x['event']=='upstream_response')
    assert all('KPI?' not in x['text'] for x in events if x['event']=='visible_reply')


def test_quick_all_unknown_no_match_and_no_sixth(monkeypatch):
    mock_http(monkeypatch, lambda _: chat_response(reply='Ещё вопрос?', passport={}))
    with TestClient(app) as buyer:
        create(buyer,'customer')
        chat = buyer.post('/api/chats?quick=true',headers=H).json(); base = f"/api/chats/{chat['id']}"
        for i in range(7):
            r = buyer.post(base+'/messages',headers=H,json={'text':'Не знаю'})
            assert r.is_success, r.text
            assert r.json()['messages'][-1]['text'].count('?') == (1 if i < 5 else 0)
        p = buyer.get(base+'/state').json()['project']
        rec = buyer.get(f"/api/projects/{p['id']}/recommendation").json()
        assert rec['status']=='no_match' and rec['candidate'] is None


def test_quick_api_error_does_not_consume_question(monkeypatch):
    mock_http(monkeypatch, lambda _: httpx.Response(403,json={'error':'synthetic geo restriction'}))
    with TestClient(app) as buyer:
        create(buyer,'customer'); chat=buyer.post('/api/chats?quick=true',headers=H).json()
        base=f"/api/chats/{chat['id']}"
        assert buyer.post(base+'/messages',headers=H,json={'text':'Тест'}).status_code==503
        assert not buyer.get(base+'/state').json()['chat']['context'].get('interview')
        assert buyer.get(base+'/messages').json()['messages']==[]


def test_quick_complete_first_message():
    state,text,final = interview.quick_advance({'industry':'Розница','process':'Учёт','pain':'Ручной ввод',
        'goal':'Быстрее','budget_rub':0,'deadline_days':7,'constraints':'1С'}, {}, 'Лишний вопрос?')
    assert final and state['asked']==[] and '?' not in text


def test_quick_excludes_overbudget_provider(monkeypatch):
    skill='Синтетическая ниша '+uuid4().hex
    patch={'industry':'Торговля','process':'Учёт','pain':'Ошибки','goal':'Меньше ошибок','skills':[skill],
           'budget_rub':20000,'deadline_days':14,'constraints':'1С','hypotheses':['Может уменьшить ошибки']}
    mock_http(monkeypatch, lambda _: chat_response(reply='Готово', passport=patch))
    with TestClient(app) as buyer, TestClient(app) as seller:
        create(buyer,'customer');create(seller,'provider')
        assert seller.put('/api/me/provider-profile',headers=H,json={'company':'Дорогая компания','skills':[skill],
            'price_min_rub':50000,'available_days':1,'delivery_days':5}).is_success
        cid=buyer.post('/api/chats?quick=true',headers=H).json()['id']; base=f'/api/chats/{cid}'
        assert buyer.post(base+'/messages',headers=H,json={'text':'Полное описание?'}).json()['messages'][-1]['passport_report']
        p=buyer.get(base+'/state').json()['project']
        r=buyer.get(f"/api/projects/{p['id']}/recommendation").json()
        assert r['status']=='no_match' and r['candidate'] is None


def test_trace_is_disabled_in_production(monkeypatch,tmp_path):
    monkeypatch.setattr(config,'AI_TRACE_ENABLED',True)
    monkeypatch.setattr(config,'AI_SYNTHETIC_ONLY_ACK',True)
    monkeypatch.setattr(config,'APP_ENV','production')
    monkeypatch.setattr(ai_trace,'TRACE_FOLDER',tmp_path)
    ai_trace.record('upstream_request', body={'messages':[]})
    assert not list(tmp_path.iterdir())
