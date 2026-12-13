import socket
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.schemas import AIResponse, Passport
from app.services import provider_site
from test_core import H, create, mock_model

PASSPORT = {'industry':'Торговля','process':'Обработка накладных','pain':'Длительный ввод',
            'goal':'Быстрая обработка','kpi':['1 минута'],'skills':['OCR'],'budget_rub':20000,'deadline_days':15}
HYPOTHESIS = {'title':'Проверка распознавания','expected_effect':'Ввод в два раза быстрее',
              'test_method':'Замерить время на 20 синтетических накладных','success_threshold':'До минуты на накладную'}
TERMS = {'scope':'Экспорт накладных','price_rub':10000,'duration_days':5,'data_policy':'Учебные данные',
         'usage_rights':'Внутреннее тестирование','acceptance':'Выполнение согласованного KPI',
         'metrics':[{'name':'Время','unit':'мин','target':1,'operator':'lte',
                     'method':'Хронометраж','source':'Синтетические накладные'}]}


def body(response, code=200):
    assert response.status_code == code, response.text
    return response.json()


def test_ai_hypothesis_remains_draft_until_customer_selects(monkeypatch):
    async def fake(kind, context, _history, _text):
        assert kind == 'diagnostic' and context['require_hypothesis']
        return AIResponse(reply='Черновик готов.', passport=Passport(
            **PASSPORT, testable_hypotheses=[HYPOTHESIS], selected_hypothesis=1,
        )), {}
    mock_model(monkeypatch, fake)
    with TestClient(app) as buyer, TestClient(app) as outsider:
        create(buyer, 'customer')
        create(outsider, 'customer')
        chat = body(buyer.post('/api/chats?structured=true', headers=H), 201)
        assert chat['context']['require_hypothesis']
        body(buyer.post(f"/api/chats/{chat['id']}/messages", headers=H, json={'text':'Синтетическая задача'}))
        project = body(buyer.get('/api/projects'))[0]
        endpoint = f"/api/projects/{project['id']}"
        assert project['passport']['selected_hypothesis'] is None
        assert buyer.post(endpoint+'/confirm', headers=H).status_code == 422
        choice = {'version':project['version'], 'number':1}
        assert outsider.post(endpoint+'/hypothesis', headers=H, json=choice).status_code == 404
        selected = body(buyer.post(endpoint+'/hypothesis', headers=H, json=choice))
        assert selected['passport']['selected_hypothesis'] == 1
        assert buyer.post(endpoint+'/hypothesis', headers=H, json=choice).status_code == 409
        confirmed = body(buyer.post(endpoint+f"/confirm?version={selected['version']}", headers=H))
        assert confirmed['status'] == 'confirmed'
        body(outsider.put('/api/me/role', headers=H, json={'role':'provider'}))
        body(outsider.put('/api/me/provider-profile', headers=H, json={
            'skills':['OCR'],'available_days':0,'delivery_days':5,'price_min_rub':1000,
        }))
        seller_id = body(outsider.get('/api/me'))['id']
        invite = body(buyer.post('/api/deals', headers=H, json={
            'project_id':project['id'], 'provider_id':seller_id,
        }), 201)
        accepted = body(outsider.post(f"/api/deals/{invite['id']}/accept", headers=H))
        chat_path = f"/api/chats/{accepted['chat_id']}"
        assert body(outsider.get(chat_path+'/brief'))['selected_hypothesis']['title'] == HYPOTHESIS['title']
        terms = body(outsider.get(chat_path+'/terms'))['passport_draft']
        assert HYPOTHESIS['title'] in terms['scope'] and terms['acceptance'] == HYPOTHESIS['success_threshold']


def setup_paid_deal(buyer, seller, skill):
    chat = body(buyer.post('/api/chats', headers=H), 201)
    project = body(buyer.put(f"/api/chats/{chat['id']}/passport", headers=H, json={**PASSPORT, 'skills':[skill]}))
    endpoint = f"/api/projects/{project['id']}"
    body(buyer.post(endpoint+'/confirm', headers=H))
    body(buyer.post(endpoint+'/publish', headers=H, json={
        'version':project['version'],'title':'Накладные','summary':'Синтетический заказ',
    }))
    notices = body(seller.get('/api/me/notifications'))
    assert any(item['kind'] == 'new_order' and item['project_id'] == project['id'] for item in notices['items'])
    seller_id = body(seller.get('/api/me'))['id']
    invitation = body(buyer.post('/api/deals', headers=H,
                                 json={'provider_id':seller_id,'project_id':project['id']}), 201)
    assert any(item['kind'] == 'invited' and item['project_id'] == project['id']
               for item in body(seller.get('/api/me/notifications'))['items'])
    agreed = body(seller.post(f"/api/deals/{invitation['id']}/accept", headers=H))
    assert agreed['chat_id']
    shared = f"/api/chats/{agreed['chat_id']}"
    body(buyer.post(shared+'/terms', headers=H, json={'base_version':0,'terms':TERMS}), 201)
    body(buyer.post(shared+'/terms/1/approve', headers=H))
    body(seller.post(shared+'/terms/1/approve', headers=H))
    return shared, f"/api/settlements/{agreed['id']}"


@pytest.mark.parametrize('disputed', [False, True])
def test_paid_workflow_requires_partner_confirmation_and_limits_revisions(monkeypatch, disputed):
    with TestClient(app) as buyer, TestClient(app) as seller, TestClient(app) as operator:
        create(buyer, 'customer')
        create(seller, 'provider')
        _, email, _ = create(operator, 'customer')
        monkeypatch.setattr(config, 'SETTLEMENT_OPERATOR_EMAILS', {email})
        monkeypatch.setattr(config, 'SETTLEMENT_CHECKOUT_HOSTS', {'payments.example.test'})
        skill = 'OCR ' + uuid4().hex
        body(seller.put('/api/me/provider-profile', headers=H,
                        json={'skills':[skill],'price_min_rub':10000,'available_days':0,'delivery_days':5}))
        chat, settlement = setup_paid_deal(buyer, seller, skill)
        version = {'terms_version':1}

        assert buyer.post(chat+'/pilot/start', headers=H, json=version).status_code == 409
        assert seller.post(chat+'/settlement', headers=H, json=version).status_code == 403
        assert body(buyer.post(chat+'/settlement', headers=H, json=version), 201)['status'] == 'awaiting_checkout'

        def confirm(action, client=operator, code=200, **extra):
            return body(client.post(settlement, headers=H, json={
                **version, 'action':action, 'reference':uuid4().hex, 'note':'Синтетическая сверка', **extra,
            }), code)

        confirm('checkout', code=422, checkout_url='https://unapproved.example.test/checkout')
        confirm('checkout', checkout_url='https://payments.example.test/checkout')
        assert body(seller.get(chat+'/pilot'))['payment']['checkout_url'] is None
        assert body(buyer.get(chat+'/pilot'))['payment']['checkout_url'].endswith('/checkout')
        confirm('funded', client=buyer, code=403, amount_rub=10000)
        confirm('funded', code=422, amount_rub=9999)
        assert confirm('funded', amount_rub=10000)['status'] == 'funded'
        body(buyer.post(chat+'/pilot/start', headers=H, json=version))

        for revision in range(3):
            submission = body(seller.post(chat+'/pilot/submit',headers=H,json={
                'base_revision':revision,'summary':'Результат',
                'measurements':[{'metric_index':0,'measured_value':1,'basis':'measured','evidence':'Тест'}],
            }))['pilot']['submissions'][0]
            review = {'submission_id':submission['id'], 'decision':'changes', 'comment':'Правки'}
            result = buyer.post(chat+'/pilot/review', headers=H, json=review)
            assert result.status_code == (200 if revision < 2 else 409)

        if disputed:
            state = body(seller.post(chat+'/pilot/dispute', headers=H, json={'reason':'Не согласен с оценкой'}))
            assert state['pilot']['status'] == 'disputed'
            assert state['payment']['status'] == 'disputed'
            assert body(operator.get('/api/settlements'))['items'][0]['dispute_reason']
            confirm('refunded', amount_rub=10000)
            assert body(buyer.get(chat+'/pilot'))['deal_status'] == 'rejected'
        else:
            confirm('released', code=409, amount_rub=10000)
            state = body(buyer.post(chat+'/pilot/review', headers=H, json={
                'submission_id':submission['id'],'decision':'accept','comment':'Принято','evidence_reviewed':True,
            }))
            assert state['payment']['status'] == 'release_pending'
            confirm('released', amount_rub=10000)
        body(buyer.put(chat+'/rating', headers=H, json={'score':5}))
        body(seller.put(chat+'/rating', headers=H, json={'score':4}))
        assert buyer.put(chat+'/rating', headers=H, json={'score':1}).status_code == 409
        assert body(seller.get('/api/me/reputation'))['provider']['score'] == 5
        assert body(buyer.get('/api/me/reputation'))['customer']['score'] == 4


def test_site_metadata_requires_provider_confirmation_and_blocks_private_dns(monkeypatch):
    html = b'<meta property="og:site_name" content="Biz Example"><header><img class="brand-logo" src="/logo.png"></header>'
    from io import BytesIO
    from PIL import Image
    image = BytesIO()
    Image.new('RGB',(16,16)).save(image, format='PNG')
    def fake_fetch(url, limit, allowed_types):
        if url.endswith('/logo.png'):
            return url, 'image/png', image.getvalue()
        return url, 'text/html', html
    monkeypatch.setattr(provider_site, 'fetch', fake_fetch)
    with TestClient(app) as provider, TestClient(app) as outsider:
        create(provider, 'provider')
        create(outsider, 'customer')
        assert outsider.post('/api/me/provider-site/preview', headers=H, json={'url':'https://example.test/'}).status_code == 403
        draft = body(provider.post('/api/me/provider-site/preview', headers=H, json={'url':'https://example.test/'}))
        assert draft['company'] == 'Biz Example' and draft['logo_url']
        assert not body(provider.get('/api/me'))['profile'].get('company')
        assert provider.get(draft['logo_url']).headers['content-type'] == 'image/webp'
        updated = body(provider.put('/api/me/provider-site', headers=H, json={'revision':draft['revision'],'use_logo':True}))
        assert updated['profile']['website_url'] == 'https://example.test/'
        assert updated['profile']['company'] == 'Biz Example'
        assert updated['avatar_url']
        assert provider.get(draft['logo_url']).status_code == 404

    monkeypatch.setattr(socket,'getaddrinfo', lambda *args,**kwargs:[
        (socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443)),
        (socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443)),
    ])
    with pytest.raises(provider_site.SiteError, match='публичный сетевой адрес'):
        provider_site.public_address('example.test')
    with pytest.raises(provider_site.SiteError):
        provider_site.destination('https://host.example:8080/')


def test_decline_records_response_without_adding_a_quality_rating():
    skill = 'Синтетический навык ' + uuid4().hex
    with TestClient(app) as buyer, TestClient(app) as seller, TestClient(app) as outsider:
        create(buyer, 'customer')
        team, _, _ = create(seller, 'provider')
        create(outsider, 'customer')
        body(seller.put('/api/me/provider-profile', headers=H,
                        json={'skills':[skill],'price_min_rub':1000,'available_days':0,'delivery_days':5}))
        chat = body(buyer.post('/api/chats', headers=H), 201)
        project = body(buyer.put(f"/api/chats/{chat['id']}/passport", headers=H, json={**PASSPORT,'skills':[skill]}))
        body(buyer.post(f"/api/projects/{project['id']}/confirm", headers=H))
        invite = body(buyer.post('/api/deals', headers=H, json={'provider_id':team['id'],'project_id':project['id']}), 201)
        inbox = body(seller.get('/api/me/notifications'))
        notice = next(item for item in inbox['items'] if item['project_id'] == project['id'])
        path = f"/api/me/notifications/{notice['id']}/read"
        assert outsider.post(path, headers=H).status_code == 404
        assert body(seller.post(path, headers=H))['read']
        assert body(seller.post(path, headers=H))['read']
        assert body(seller.get('/api/me/notifications?count_only=true'))['unread'] == inbox['unread'] - 1
        assert body(seller.post(f"/api/deals/{invite['id']}/decline", headers=H))['status'] == 'declined'
        score = body(seller.get('/api/me/reputation'))['provider']
        assert score == {'score':None,'reviews':0,'invitation_responses':1,'invitation_acceptance_percent':0}
