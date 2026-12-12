from fastapi.testclient import TestClient
from app.main import app
from app.db import SessionLocal
from app.models import Project
from test_core import H, create
from stage2_support import invoice_fixture, confirm_project, ACK
from test_assistant import mock_http, chat_response


def test_stage2_sources_and_confirmation_revision():
    with TestClient(app) as a, TestClient(app) as b:
        create(a,'customer'); create(b,'customer')
        assert a.get('/api/projects').json() == []
        cid=a.post('/api/chats',headers=H).json()['id']; path=f'/api/chats/{cid}/passport'
        original, = a.get('/api/projects').json()
        assert original['chat_id'] == cid and original['version'] == 0
        assert set(original['passport_sections']) == {'task','requirements','metrics','hypotheses','recommendation'}
        assert not any(original['passport_sections'].values())
        p=invoice_fixture()
        for invalid in ('unknown_id','wrong_url'):
            bad=invoice_fixture(); ref=bad['hypotheses'][0]['source_refs'][0]
            if invalid=='unknown_id': ref['company_id']='KUB-999'
            else: ref['url']='https://example.test/not-a-card'
            assert a.put(path,headers=H,json=bad).status_code==422
        r=a.put(path+'?version=0',headers=H,json=p); assert r.status_code==200,r.text
        project=r.json(); endpoint=f"/api/projects/{project['id']}"; v=project['version']; confirm=endpoint+f'/confirm?version={v}'
        assert project['id'] == original['id']
        assert project['status']=='draft' and not project['confirmation_gaps']
        assert all(project['passport_sections'].values())
        assert a.get(endpoint+'/matches').status_code==409
        assert a.post(endpoint+'/confirm',headers=H,json=ACK).status_code==409
        assert a.post(confirm,headers=H).status_code==422
        assert a.post(confirm,headers=H,json={**ACK,'acknowledged':False}).status_code==422
        assert b.post(confirm,headers=H,json=ACK).status_code==404
        result=confirm_project(a,project); assert result.status_code==200,result.text
        decision=result.json()['passport']['decision']; assert decision['hypothesis_id']=='H1' and decision['version']==v
        assert confirm_project(a,project).json()['passport']['decision']==decision
        assert confirm_project(a,project,'H4').status_code==409
        draft=a.post(endpoint+'/revise',headers=H,json={'version':v}).json()
        assert draft['passport']['decision'] is None and draft['version']==v+1
        assert a.get(endpoint+'/matches').status_code==409
        assert confirm_project(a,project).status_code==409
        assert a.put(endpoint+f'?version={v}',headers=H,json=p).status_code==409
        p['goal']='Уточнённая цель'
        edited=a.put(endpoint+f'?version={v+1}',headers=H,json=p).json()
        result=confirm_project(a,edited,'H4'); assert result.status_code==200,result.text
        history=a.get(endpoint+'/versions').json()
        assert [x['passport']['decision']['hypothesis_id'] for x in history]==['H4','H1']


def test_stage2_invalid_model_source_leaves_new_passport_empty(monkeypatch):
    p=invoice_fixture(); p['hypotheses'][0]['source_refs'][0]['url']='https://example.test/fake'
    mock_http(monkeypatch,lambda request:chat_response(reply='draft',passport=p))
    with TestClient(app) as a:
        create(a,'customer'); cid=a.post('/api/chats',headers=H).json()['id']
        original = a.get('/api/projects').json()
        path=f'/api/chats/{cid}/messages'
        result=a.post(path,headers=H,json={'text':'Синтетическая задача накладных'})
        assert result.status_code==503,result.text
        assert len(original) == 1 and not any(original[0]['passport_sections'].values())
        assert a.get('/api/projects').json() == original
        assert a.get(path).json()['messages']==[]
        with SessionLocal() as db:
            db.delete(db.get(Project, original[0]['id']))
            db.commit()
        assert a.put(f'/api/chats/{cid}/passport',headers=H,json={'goal':'Заполнить старый чат'}).status_code == 409
        result=a.post(path,headers=H,json={'text':'Синтетическое продолжение старого диалога'})
        assert result.status_code == 200,result.text
        assert a.get('/api/projects').json() == []


def test_stage2_unanswered_four_turns(monkeypatch):
    mock_http(monkeypatch,lambda request:chat_response(reply='Недостаточно данных'))
    with TestClient(app) as a:
        create(a,'customer'); cid=a.post('/api/chats',headers=H).json()['id']; path=f'/api/chats/{cid}/messages'
        for i in range(5):
            r=a.post(path,headers=H,json={'text':f'Пока не знаю {i}'})
            assert r.status_code==200,r.text
            assert r.json()['messages'][-1]['text'].count('?')==(1 if i<4 else 0)
        project=a.get('/api/projects').json()[0]
        assert project['status']=='draft' and project['passport']['budget_rub'] is None
        assert project['passport']['hypotheses']==[] and project['confirmation_gaps']
        assert confirm_project(a,project).status_code==422


def test_stage2_concurrent_decisions_and_relogin():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    with TestClient(app) as a, TestClient(app) as b:
        _, email, password = create(a, 'customer')
        assert b.post('/api/auth/login', headers=H, json={'email': email, 'password': password}).status_code == 200
        cid = a.post('/api/chats', headers=H).json()['id']
        response = a.put(f'/api/chats/{cid}/passport?version=0', headers=H, json=invoice_fixture())
        assert response.status_code == 200, response.text
        project = response.json()
        barrier = Barrier(2)
        def attempt(client, selected):
            barrier.wait(timeout=10)
            result = confirm_project(client, project, selected)
            return result.status_code, selected
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt, a, 'H1'), pool.submit(attempt, b, 'H4')]
            results = [f.result(timeout=30) for f in futures]
        assert sorted(code for code, _ in results) == [200, 409], results
        winner = next(selected for code, selected in results if code == 200)
        pid = project['id']
        assert a.post('/api/auth/logout', headers=H).status_code == 200
        assert a.post('/api/auth/login', headers=H, json={'email': email, 'password': password}).status_code == 200
        saved = a.get('/api/projects').json()[0]
        assert saved['status'] == 'confirmed' and saved['passport']['decision']['hypothesis_id'] == winner
        history = a.get(f'/api/projects/{pid}/versions').json()
        assert len(history) == 1 and history[0]['passport']['decision'] == saved['passport']['decision']


def test_stage2_legacy_confirmation_and_revision():
    from app.db import SessionLocal
    from app.models import Project, ProjectVersion
    with TestClient(app) as a:
        create(a, 'customer')
        cid = a.post('/api/chats', headers=H).json()['id']
        legacy = {'industry': 'Торговля', 'process': 'Учёт', 'pain': 'Ручной ввод', 'goal': 'Скорость',
                  'skills': ['1С'], 'kpi': ['Сокращение времени'], 'hypotheses': ['Старое предложение v2.1']}
        p = a.put(f'/api/chats/{cid}/passport?version=0', headers=H, json=legacy).json()
        # Seed the shape written by v2.1, not a decision fabricated by the new API.
        with SessionLocal() as db:
            row = db.get(Project, p['id']); row.passport = legacy; row.status = 'confirmed'
            db.add(ProjectVersion(project_id=row.id, version=row.version, passport=legacy)); db.commit()
        saved = a.get('/api/projects').json()[0]
        assert saved['status'] == 'confirmed' and saved['passport']['legacy_hypotheses'] == legacy['hypotheses']
        assert a.get(f"/api/projects/{p['id']}/matches").status_code == 200
        new = a.post(f"/api/projects/{p['id']}/revise", headers=H, json={'version': p['version']})
        assert new.status_code == 200, new.text
        draft = new.json()
        assert draft['passport']['decision'] is None and draft['confirmation_gaps']
        assert confirm_project(a, draft).status_code == 422
        assert a.get(f"/api/projects/{p['id']}/matches").status_code == 409
        history = a.get(f"/api/projects/{p['id']}/versions").json()
        assert history[0]['passport']['legacy_hypotheses'] == legacy['hypotheses']
