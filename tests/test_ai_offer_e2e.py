"""Full workflow using actual HTTP adapter, mock upstream only; no direct passport injection."""
import json
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from app import models as m
from app.db import SessionLocal
from app.main import app
from test_core import H, create
from test_assistant import mock_http, chat_response


def test_order_intake_accepts_an_order_without_a_manual_passport_or_matching_fields(monkeypatch):
    skill = 'Складской процесс ' + uuid4().hex
    replies = {
        'Помогите со складом': ('Что происходит при сверке?', {'process':'Сверка остатков'}),
        'Сверка долгая': ('Сколько? Когда?', {'pain':'Долго сверяем остатки'}),
        'Хочу быстрее': (None, {'goal':'Быстрее сверять остатки', 'skills':[skill], 'kpi':['Черновое число модели'],
                               'success_check':'Сравним время сверки до и после.'}),
    }

    def upstream(request):
        messages = json.loads(request.content)['messages']
        context = json.loads(messages[1]['content'].split(': ', 1)[1])
        assert context['order_intake'] and skill in context['skill_catalog']
        assert 'один короткий вопрос' in messages[0]['content']
        question, patch = replies[messages[-1]['content']]
        return chat_response(reply='Уточняю', intake_question=question, passport=patch)

    mock_http(monkeypatch, upstream)
    with TestClient(app) as buyer, TestClient(app) as seller, TestClient(app) as outsider:
        create(buyer, 'customer')
        create(seller, 'provider')
        create(outsider, 'customer')
        profile = {'company':'Учебный исполнитель', 'skills':[skill]}
        assert seller.put('/api/me/provider-profile', headers=H, json=profile).is_success
        chat = buyer.post('/api/chats?intake=true', headers=H).json()
        assert chat['context']['order_intake']
        path = '/api/chats/' + chat['id']
        for user_text, expected in zip(replies, (
            'Что происходит при сверке?', 'Какой результат вы хотите получить?',
            'Я собрал заказ. Проверьте, как я понял задачу.',
        )):
            response = buyer.post(path+'/messages', headers=H, json={'text':user_text})
            assert response.is_success, response.text
            assert response.json()['messages'][-1]['text'] == expected

        project = buyer.get(path+'/state').json()['project']
        assert project['passport']['budget_rub'] is None and project['passport']['deadline_days'] is None
        assert not project['passport']['kpi']
        endpoint = '/api/projects/' + project['id']
        assert buyer.get(endpoint+'/recommendation').json()['can_request']
        assert buyer.get('/api/deals').json() == []
        assert outsider.post(endpoint+'/request-offer', headers=H, json={'version':project['version']}).status_code == 404
        order = buyer.post(endpoint+'/request-offer', headers=H, json={'version':project['version']})
        assert order.status_code == 201, order.text
        order = order.json()
        assert order['terms']['order_intake']
        assert order['terms']['passport']['success_check'] == 'Сравним время сверки до и после.'
        assert buyer.post(endpoint+'/request-offer', headers=H, json={'version':project['version']}).json()['id'] == order['id']
        accept = f"/api/deals/{order['id']}/accept"
        consent = {'consent_id':order['terms']['consent_id']}
        assert buyer.post(accept, headers=H, json=consent).status_code == 404
        accepted = seller.post(accept, headers=H, json=consent)
        assert accepted.is_success, accepted.text
        assert accepted.json()['status'] == 'awaiting_customer' and not accepted.json()['chat_id']
        consent = {'consent_id':accepted.json()['terms']['consent_id']}
        assert outsider.post(accept, headers=H, json=consent).status_code == 404
        chat_id = buyer.post(accept, headers=H, json=consent).json()['chat_id']
        assert chat_id and buyer.get('/api/deals').json()[0]['chat_id'] == chat_id
        assert outsider.get(f'/api/chats/{chat_id}/messages').status_code == 404


def test_dialogue_matching_decline_alternative_accept(monkeypatch):
    skill='Синтетическая компетенция '+uuid4().hex
    steps={
        'Помогите подобрать решение':{},
        'Оптовая торговля, вручную вводим документы':{'industry':'Торговля','process':'Ввод документов','pain':'Ручной ввод','skills':[skill]},
        'Меньше ошибок':{'goal':'Меньше ошибок','route':'adapt','hypotheses':['Может снизить число ошибок']},
        '150000 рублей':{'budget_rub':150000},
        'Две недели':{'deadline_days':14},
        'Только учебные данные':{'constraints':'Учебные данные'},
    }
    calls=[]
    def handler(req):
        messages=json.loads(req.content)['messages']
        user_text=messages[-1]['content']; calls.append(user_text)
        context=json.loads(messages[1]['content'].split(': ',1)[1])
        assert skill in context['skill_catalog']
        return chat_response(reply='Компания, которой нет в базе. Ещё вопрос?',passport=steps[user_text])
    mock_http(monkeypatch,handler)
    def checked(r, code=200):
        assert r.status_code==code,r.text
        return r.json()
    with TestClient(app) as buyer, TestClient(app) as seller1, TestClient(app) as seller2, TestClient(app) as outsider:
        create(buyer,'customer'); create(outsider,'customer')
        sellers={}
        for i, client in enumerate((seller1,seller2),1):
            user,email,pw=create(client,'provider')
            name=f'Синтетическая компания {i}'
            assert client.put('/api/me/provider-profile',headers=H,json={'company':name,'skills':[skill], 'industries':['Торговля'],'price_min_rub':50000*i,'available_days':1,'delivery_days':i*3}).is_success
            sellers[user['id']]=(client,email,pw,name)
            assert client.post('/api/auth/logout',headers=H).is_success
        chat=checked(buyer.post('/api/chats?quick=true',headers=H),201)
        path='/api/chats/'+chat['id']
        for text in steps:
            answer=checked(buyer.post(path+'/messages',headers=H,json={'text':text}))
        assert len(calls)==6 and len(answer['context']['interview']['asked'])==5
        p=checked(buyer.get(path+'/state'))['project']
        assert p['passport']['budget_rub']==150000 and p['passport']['deadline_days']==14
        endpoint='/api/projects/'+p['id']; rec=checked(buyer.get(endpoint+'/recommendation'))
        assert rec['can_request'] and rec['status']=='recommended'
        first=rec['candidate']['id']; second=next(uid for uid in sellers if uid!=first)
        assert rec['candidate']['name'] in answer['messages'][-1]['text']
        assert 'которой нет в базе' not in answer['messages'][-1]['text']
        assert checked(buyer.get(path+'/messages'))['messages'][-1]['text']==answer['messages'][-1]['text']
        assert checked(buyer.get('/api/deals'))==[]
        offer=endpoint+'/request-offer'; params={'version':p['version'],'candidate_id':first}
        assert buyer.post(offer,headers=H,json={**params,'candidate_id':second}).status_code==409
        assert checked(buyer.get('/api/deals'))==[]
        deal=checked(buyer.post(offer,headers=H,json=params),201)
        assert deal['provider_id']==first and deal['terms']['provider_name']==rec['candidate']['name']
        assert checked(buyer.post(offer,headers=H,json=params),201)['id']==deal['id']
        assert checked(buyer.get(endpoint+'/recommendation'))['deal']['status']=='invited'
        client,email,pw,name=sellers[first]
        assert checked(client.post('/api/auth/login',headers=H,json={'email':email,'password':pw}))['role']=='provider'
        assert checked(client.get('/api/deals'))[0]['id']==deal['id']
        decline='/api/deals/'+deal['id']+'/decline'; consent={'consent_id':deal['terms']['consent_id']}
        assert outsider.post(decline,headers=H,json=consent).status_code==404
        assert buyer.post(decline,headers=H,json=consent).status_code==404
        assert checked(client.post(decline,headers=H,json=consent))['status']=='declined'
        assert client.post(decline,headers=H,json=consent).status_code==409
        assert checked(buyer.get('/api/deals'))[0]['status']=='declined'
        alternative=checked(buyer.get(endpoint+'/recommendation'))
        assert alternative['can_request'] and alternative['candidate']['id']==second
        assert alternative['closed_offers']==[{'provider_name':name,'status':'declined'}]
        assert buyer.post(offer,headers=H,json=params).status_code==409
        next_deal=checked(buyer.post(offer,headers=H,json={**params,'candidate_id':second}),201)
        other,email,pw,name=sellers[second]
        assert checked(other.post('/api/auth/login',headers=H,json={'email':email,'password':pw}))['role']=='provider'
        assert checked(other.get('/api/deals'))[0]['id']==next_deal['id']
        accept='/api/deals/'+next_deal['id']+'/accept'; consent={'consent_id':next_deal['terms']['consent_id']}
        assert client.post(accept,headers=H,json=consent).status_code==404
        ready=checked(other.post(accept,headers=H,json=consent))
        assert ready['status']=='awaiting_customer' and not ready['chat_id']
        accepted=checked(buyer.post(accept,headers=H,json={'consent_id':ready['terms']['consent_id']}))
        assert accepted['status']=='negotiation' and accepted['chat_id']
        assert other.post(accept,headers=H,json=consent).status_code==409
        result=checked(buyer.get(endpoint+'/recommendation'))
        assert result['candidate']['id']==second and result['deal']['status']=='negotiation'
        joint='/api/chats/'+accepted['chat_id']
        assert checked(buyer.get(joint+'/brief'))['passport']['budget_rub']==150000
        assert checked(other.get(joint+'/brief'))['passport']['deadline_days']==14
        assert outsider.get(joint+'/brief').status_code==404
        assert checked(other.post(joint+'/messages',headers=H,json={'text':'Готовы обсудить условия'}))
        assert checked(buyer.get(joint+'/messages'))['messages'][-1]['text']=='Готовы обсудить условия'
        with SessionLocal() as db:
            obs=list(db.scalars(select(m.DispatchObservation).where(m.DispatchObservation.deal_id.in_([deal['id'],next_deal['id']]))))
            assert {o.kind for o in obs}=={'refused','accepted'} and len(obs)==2
            assert all(len(o.snapshot['features'])==25 for o in obs)
