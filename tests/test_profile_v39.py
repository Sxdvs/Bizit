from fastapi.testclient import TestClient
from app.main import app
from app import config, models as m
from app.db import engine
from sqlalchemy.orm import Session
from app.services import company_info as ci
from test_core import H, create
import pytest

@pytest.mark.parametrize('role',['customer','provider'])
def test_fns_removed_but_company_lookup_and_save_work(monkeypatch,role):
    monkeypatch.setattr(config,'DADATA_API_KEY','mock')
    called=[]
    def lookup(inn):
        called.append(inn)
        return {'inn':inn,'company':'Тест','ogrn':'1027700132195'}
    monkeypatch.setattr(ci,'dadata',lookup)
    assert not hasattr(ci,'fns_public')
    with TestClient(app) as c:
        create(c,role)
        r=c.post('/api/me/company/preview',headers=H,json={'inn':'7707083893','region':'77','fns':True})
        assert r.status_code==422 and called==[]
        r=c.post('/api/me/company/preview',headers=H,json={'inn':'7707083893','region':'77'})
        assert r.is_success,r.text
        d=r.json(); assert d['sources']['company']=='DaData' and called==['7707083893']
        r=c.put('/api/me/company',headers=H,json={'details':d['details'],'revision':d['revision']})
        assert r.is_success,r.text
        assert c.get('/api/me/company').json()['details']['region']=='77'
        assert c.get('/api/me').json()['role']==role
        assert c.get('/api/me').json()['profile']['company']=='Тест'


def test_historical_company_data_preserved_and_old_preview_rejected():
    from datetime import timedelta
    with TestClient(app) as c:
        create(c,'customer');uid=c.get('/api/me').json()['id']
        details={'inn':'7707083893','region':'77','legal_name':'Сохранённые реквизиты'}
        src={k:'ФНС · публичный поиск' for k in details}
        with Session(engine) as db:
            db.add(m.CompanyIdentity(user_id=uid,role='customer',details=details,sources=src,
                draft={'revision':'old','expires':(m.now()+timedelta(minutes=30)).isoformat(),'details':details,'sources':src}));db.commit()
        assert c.get('/api/me/company').json()['details']==details
        assert c.put('/api/me/company',headers=H,json={'details':details,'revision':'old'}).status_code==409
        assert c.put('/api/me/company',headers=H,json={'details':details}).is_success
        assert c.get('/api/me/company').json()['sources']['legal_name']==src['legal_name']
