import math
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from app import models as m
from app.db import SessionLocal
from app.main import app
from app.services import smart_dispatch, settlements
from app.services.dispatch_reference import engine
from test_core import H,create

def test_exact_75_weights_and_unknown_priors():
    assert len(engine.IDS)==25 and all(sum(p.values())==10000 for p in engine.CONFIG['profiles'].values())
    p={'skills':['OCR'],'budget_rub':100,'deadline_days':14}
    profile={'skills':['OCR'],'price_min_rub':70,'available_days':1,'delivery_days':5}
    base=smart_dispatch.snapshot(p,profile)
    fast=smart_dispatch.snapshot(p,profile,'speed')
    assert len(base['features'])==25 and math.isclose(sum(base['weights'].values()),1)
    assert base['features']['portfolio_similarity']==.5 and 'portfolio_similarity' in base['missing_ids']
    assert fast['weights']['delivery_speed']>base['weights']['delivery_speed']
    assert base['commercial_basis']=='indicative_profile_not_binding_quote'


def test_quick_real_offer_consent_and_feedback_without_kpi():
    skill='dispatch-'+uuid4().hex
    with TestClient(app) as buyer, TestClient(app) as provider, TestClient(app) as outsider:
        create(buyer,'customer');create(provider,'provider');create(outsider,'customer')
        assert buyer.get('/demo').status_code==404
        assert buyer.get('/api/demo/learning').status_code==404
        assert not settlements.demo_enabled()
        assert provider.put('/api/me/provider-profile',headers=H,json={'skills':[skill],'price_min_rub':10000,'available_days':1,'delivery_days':5}).is_success
        chat=buyer.post('/api/chats?quick=true',headers=H).json()
        with SessionLocal() as db:
            c=db.get(m.Chat,chat['id']); p=m.Project(owner_id=c.owner_id,chat_id=c.id,passport={'industry':'Торговля','process':'Ручной ввод','pain':'Долго','goal':'Быстрее','skills':[skill],'budget_rub':20000,'deadline_days':14,'requirements':[]},status='draft');db.add(p);db.flush();pid=p.id
            c.context={'quick_diagnostic':True,'interview':{'outcome':'recommendation'}};db.commit()
        endpoint='/api/projects/'+pid+'/request-offer';data={'version':1,'priority':'balanced'}
        assert outsider.post(endpoint,headers=H,json=data).status_code==404
        r=buyer.post(endpoint,headers=H,json=data);assert r.status_code==201,r.text
        deal=r.json();assert deal['status']=='invited'
        assert buyer.post(endpoint,headers=H,json=data).json()['id']==deal['id']
        assert provider.post('/api/deals/'+deal['id']+'/accept',headers=H,json={'consent_id':deal['terms']['consent_id']}).is_success
        with SessionLocal() as db:
            obs=db.scalar(select(m.DispatchObservation).where(m.DispatchObservation.deal_id==deal['id']))
            assert obs.kind=='accepted' and obs.snapshot['provenance']=='registered_profile'
            assert obs.learning_preview['acceptance_labels']>=1 and obs.learning_preview['auto_promote'] is False
            assert len(obs.snapshot['features'])==25
