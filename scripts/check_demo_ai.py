"""Offline end-to-end hackathon AI check using normal login and deal APIs; use a fresh copy. No external API requests."""
import json
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from app import config
from app.main import app
from app.services import llm, settlements
from scripts.seed_demo import seed

BASE='http://127.0.0.1:8018'
H={'X-BizIT-Request':'1','Origin':BASE}

def check():
    assert settlements.demo_enabled() and llm.configured() and config.POLZA_API_KEY=='offline-demo-test'
    credentials=json.loads(seed().read_text()); password=credentials['password']
    from app.db import SessionLocal
    from app.services.smart_dispatch import learner_state
    def learning():
        with SessionLocal() as db: return learner_state(db)
    calls=[]
    steps={
        'Начало':{},
        'Склад':{'industry':'Торговля','process':'Ввод накладных','pain':'Ручной ввод','skills':['OCR','1C']},
        'Быстрее':{'goal':'Сократить ручной ввод','route':'adapt','hypotheses':['Может сократить время ввода']},
        '150000':{'budget_rub':150000},
        'Две недели':{'deadline_days':14},
        'Работаем в 1С':{'constraints':'1С'},
    }
    def handler(req):
        assert req.url.path.endswith('/chat/completions')
        messages=json.loads(req.content)['messages']
        text=messages[-1]['content']; calls.append(text)
        assert 'максимум пять вопросов' in messages[0]['content']
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'reply':'Уточните данные','passport':steps[text]})}}]})
    original=httpx.AsyncClient
    def body(r,status=200):
        assert r.status_code==status,(r.status_code,r.text);return r.json()
    with patch.object(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw)), TestClient(app,base_url=BASE,client=('127.0.0.1',50000)) as buyer, TestClient(app,base_url=BASE,client=('127.0.0.1',50001)) as seller:
        def login(c,email):return body(c.post('/api/auth/login',headers=H,json={'email':email,'password':password}))
        assert body(buyer.get('/api/health'))['ai_configured']
        assert buyer.get('/demo').status_code==404
        assert buyer.post('/api/demo/login',headers=H,json={}).status_code==404
        assert login(buyer,'customer@example.test')['role']=='customer'
        before=learning()
        chat=body(buyer.post('/api/chats?quick=true',headers=H),201);path='/api/chats/'+chat['id']
        for text in steps: answer=body(buyer.post(path+'/messages',headers=H,json={'text':text}))
        state=body(buyer.get(path+'/state'));p=state['project']
        assert len(state['chat']['context']['interview']['asked'])==5
        rec=body(buyer.get('/api/projects/'+p['id']+'/recommendation'))
        assert rec['status']=='recommended',rec
        assert rec['candidate']['name'] in answer['messages'][-1]['text']
        offer_path='/api/projects/'+p['id']+'/request-offer';params={'version':p['version'],'priority':'balanced','candidate_id':rec['candidate']['id']}
        d=body(buyer.post(offer_path,headers=H,json=params),201)
        assert d['provider_id']==rec['candidate']['id'] and d['terms']['demo_dispatch']
        assert body(buyer.post(offer_path,headers=H,json=params),201)['id']==d['id']
        from app.db import SessionLocal
        from app.models import User
        with SessionLocal() as db: email=db.get(User,d['provider_id']).email
        assert login(seller,email)['role']=='provider'
        assert any(item['id']==d['id'] and item['status']=='invited' for item in body(seller.get('/api/deals')))
        d=body(seller.post('/api/deals/'+d['id']+'/accept',headers=H,json={'consent_id':d['terms']['consent_id']}));path='/api/chats/'+d['chat_id']
        body(buyer.post(path+'/terms',headers=H,json={'base_version':0,'terms':{'scope':'Автоматизация накладных','price_rub':100000,'duration_days':5,'data_policy':'Учебные данные','data_mode':'synthetic','usage_rights':'Учебное использование','acceptance':'Один тест пройден','metrics':[{'name':'Пройденные тесты','unit':'шт.','target':1,'operator':'gte','method':'Выполнить один сценарий','source':'Синтетика'}]}}),201)
        body(buyer.post(path+'/terms/1/approve',headers=H));body(seller.post(path+'/terms/1/approve',headers=H))
        assert body(buyer.post(path+'/settlement',headers=H,json={'terms_version':1}),201)['simulated']
        assert body(seller.get(path+'/pilot'))['payment']['status']=='funded'
        body(buyer.post(path+'/pilot/start',headers=H,json={'terms_version':1}))
        result=body(seller.post(path+'/pilot/submit',headers=H,json={'base_revision':0,'summary':'Демо: тест пройден','measurements':[{'metric_index':0,'measured_value':1,'basis':'measured','evidence':'Синтетический результат'}]}))
        sub=result['pilot']['submissions'][0]
        final=body(buyer.post(path+'/pilot/review',headers=H,json={'submission_id':sub['id'],'decision':'accept','comment':'Демо принято','evidence_reviewed':True}))
        assert final['payment']['status']=='released'
        after=learning()
        assert after['acceptance_labels']==before['acceptance_labels']+1 and after['completion_labels']==before['completion_labels']+1
        assert login(buyer,email)['role']=='provider'
        assert body(buyer.get('/api/me'))['email']==email
        assert login(buyer,'customer@example.test')['role']=='customer'
        return {'result':'PASS','mock_api_calls':len(calls),'questions':5,'provider':email,'visible_reply':answer['messages'][-1]['text'],'payment':final['payment']['status'],'acceptance_delta':1,'completion_delta':1,'account_switch':'PASS'}

if __name__=='__main__': print(json.dumps(check(),ensure_ascii=False,indent=2))
