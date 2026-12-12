from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
from datetime import timedelta
from decimal import Decimal
import hmac
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import config, models as m
from app.db import SessionLocal
from app.main import app
from app.roadmap import dispatch, matching, models as r, reputation
from app.roadmap.common import digest, utc
from app.schemas import Passport
from stage2_support import confirm_project, invoice_fixture
from test_core import H, create


def seed_smart(db, users, example):
    customer = users['customer']
    requirements = [
        {'title': 'Импорт из XLSX', 'category': 'integration', 'priority': 'must', 'capability': 'xlsx',
         'acceptance': 'Черновик успешно создаётся из тестовой XLSX без автопроведения'},
        {'title': 'Извлечение метаданных', 'category': 'functional', 'priority': 'should', 'capability': 'ocr'},
    ]
    passport = Passport.model_validate({
        **example, 'hypotheses': [{**h, 'source_refs': []} for h in example['hypotheses']],
        'requirements': requirements,
    }).model_dump()
    chat = m.Chat(owner_id=customer.id, kind='diagnostic', title='Smart Matching · накладные',
                  context={'passport': passport})
    db.add(chat)
    db.flush()
    project = m.Project(owner_id=customer.id, chat_id=chat.id, passport=passport, status='draft')
    db.add_all([project, m.ChatMember(chat_id=chat.id, user_id=customer.id)])
    db.flush()
    db.add(r.SmartProject(project_id=project.id))
    db.flush()
    observed = m.now() - timedelta(seconds=2)
    valid = observed + timedelta(days=7)
    for slug, price, skills in [
        ('documentlab', 7_000_000, {'1c': 3, 'обработка документов': 3, 'ocr': 3}),
        ('autoflow', 8_500_000, {'1c': 3, 'обработка документов': 3}),
        ('neurostart', 7_500_000, {'1c': 3}),
    ]:
        user = users[slug]
        db.add(r.ProfileVersion(
            provider_id=user.id, version=1, profile_hash=digest(user.profile), source='synthetic-stage4',
            observed_at=observed, available_until=valid, capacity=1, opt_in=True,
            checks={'skills': skills, 'integrations': ['xlsx'], 'access_allowed': True, 'blocked': False},
        ))
        db.flush()
        db.add(r.QuoteVersion(
            project_id=project.id, provider_id=user.id, version=1, passport_version=1, profile_version=1,
            price_minor=price, currency='RUB', duration_days=12, valid_until=valid, observed_at=observed,
        ))


def send(client, path, body=None, code=200, key=None):
    response = client.post(path, headers={**H, 'Idempotency-Key': key or uuid4().hex}, json=body)
    assert response.status_code == code, response.text
    return response.json()


def signed(client, payload, expected=200, signature=None):
    raw = payload.model_dump_json().encode()
    response = client.post('/api/payment/webhooks/mock', content=raw, headers={
        'X-BizIT-Mock-Signature': signature or hmac.digest(config.BIZIT_MOCK_SECRET.encode(), raw, 'sha256').hex(),
    })
    assert response.status_code == expected, response.text
    return response.json()


def test_reference_weights_and_shadow_bounds():
    path = Path(matching.__file__).with_name('final_weights.csv')
    with path.open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert tuple(row['id'] for row in rows) == matching.FEATURE_IDS
    for mode in matching.MODES:
        assert sum(matching.PROFILES[mode].values()) == 10_000
        assert matching.PROFILES[mode] == {row['id']: int(Decimal(row[mode]) * 100) for row in rows}
    mix = matching.normalize_mix({'economy': .25, 'balanced': .25, 'urgent': .5})
    heads = {name: reputation.Head() for name in reputation.LEARNING_HEADS}
    for _ in range(220):
        for name, head in heads.items():
            head.update([i / 25 for i in range(25)], mix, int(name == 'acceptance'))
    profiles = reputation.candidate_profiles(heads)
    assert profiles == reputation.candidate_profiles(heads)
    assert profiles != matching.PROFILES
    for mode, weights in profiles.items():
        assert sum(weights.values()) == 10_000
        for key, weight in weights.items():
            assert 9 * matching.PROFILES[mode][key] <= 10 * weight <= 11 * matching.PROFILES[mode][key]


def test_observed_optional_features_replace_only_matching_priors():
    evidence = matching.optional_inputs({'feature_evidence': {
        'portfolio_cosines': [0.2, 0.6], 'verified_complexity': [2,3], 'task_complexity':4,
        'scope_items': ['a','b'], 'proven_module_items': ['a'], 'industry_cases':5, 'process_cases':0,
        'task_scale': 20, 'matched_case_scales':[10,18], 'reference_price_minor': 100_000,
        'net_payout_minor':60_000,'effort_hours':10,'reference_hourly_minor':4_000,
        'commercial_preferences':['a'],'commercial_fit':['a'],'maintenance_required':False,
        'pending_demand':2, 'acceptance_probability':{'observations':10,'successes':8},
        'quality':{'observations':2,'successes':8},
    }})
    experience = matching.experience_features(evidence)
    assert experience['portfolio_similarity'] == .8 and experience['complexity_fit'] == .75
    assert experience['industry_experience'] == .5 and experience['process_experience'] == 0
    assert experience['project_scale_fit'] == .9 and experience['ready_solution'] == .5
    assert experience['quality'] is None and experience['acceptance_probability'] == .65
    quote = matching.quote_features(evidence, 80_000, 2)
    assert quote['maintenance_cost'] == 1 and quote['pay_per_effort'] == .75
    assert quote['price_value'] == .6 and quote['low_competition'] == .5


def test_local_invoice_lifecycle(monkeypatch):
    from app.roadmap.execution import PaymentEvent
    monkeypatch.setattr(config, 'BIZIT_LOCAL_DEMO', True)
    monkeypatch.setattr(config, 'BIZIT_ROADMAP_STAGE', 7)
    monkeypatch.setattr(config, 'BIZIT_MOCK_SECRET', 'synthetic-only-test-key')
    with ExitStack() as stack:
        customers = [stack.enter_context(TestClient(app)) for _ in range(2)]
        customer, outsider = customers
        provider, reviewer, excluded = [stack.enter_context(TestClient(app)) for _ in range(3)]
        customer_id = create(customer, 'customer')[0]['id']
        create(outsider, 'customer')
        provider_id = create(provider, 'provider')[0]['id']
        reviewer_data = create(reviewer, 'provider')
        excluded_id = create(excluded, 'provider')[0]['id']
        monkeypatch.setattr(config, 'BIZIT_DISPUTE_REVIEWERS', {reviewer_data[1]})
        assert provider.put('/api/me/provider-profile', headers=H,
                            json={'company': 'DocumentLab', 'skills': ['1c', 'обработка документов']}).status_code == 200
        with SessionLocal() as db:
            seed_smart(db, {name: db.get(m.User, uid) for name, uid in [
                ('customer', customer_id), ('documentlab', provider_id), ('autoflow', reviewer_data[0]['id']),
                ('neurostart', excluded_id),
            ]}, invoice_fixture())
            db.commit()
        project = next(x for x in customer.get('/api/projects').json() if x['smart_matching'])
        path = f"/api/projects/{project['id']}"
        match_request = {'pipeline': 'smart', 'passport_version': 1}
        send(customer, path+'/matches', match_request, 409)
        assert confirm_project(customer, project).status_code == 200
        assert outsider.get(path+'/matches').status_code == 404
        send(customer, path+'/matches', match_request | {'passport_version': 2}, 409)
        send(customer, path+'/matches', match_request | {'mix': {'urgent': 1}}, 422)
        send(customer, '/api/deals', {'project_id': project['id'], 'provider_id': provider_id}, 409)
        result = send(customer, path+'/matches', match_request, 201, 'rank-test')
        assert result == send(customer, path+'/matches', match_request, 201, 'rank-test')
        send(customer, path+'/matches', match_request | {'passport_version': 2}, 409, 'rank-test')
        assert result['state'] == 'READY'
        assert [x['id'] for x in result['top']] == [provider_id]
        assert result['top'][0]['price_minor'] == 7_000_000
        assert result['reasons']['BUDGET'] == result['reasons']['REQUIRED_SKILL'] == 1
        with SessionLocal() as db:
            snapshot = db.scalar(select(r.FeatureSnapshot).where(r.FeatureSnapshot.run_id == result['id']))
            assert len(snapshot.trace['values']) == 25
            assert snapshot.trace['values']['quality'] == .5 and 'quality' in snapshot.trace['missing']
            quote = db.get(r.QuoteVersion, (project['id'], provider_id, 1))
            quote_kwargs = dict(project_id=quote.project_id, provider_id=quote.provider_id,
                                passport_version=1, profile_version=1, price_minor=6_900_000,
                                currency='RUB', duration_days=11, valid_until=quote.valid_until,
                                observed_at=quote.observed_at)
            db.add(r.QuoteVersion(version=2, **(quote_kwargs | {'valid_until': m.now()-timedelta(days=1)})))
            db.commit()
        needs_quote = send(customer, path+'/matches', match_request, 201)
        assert needs_quote['state'] == 'NEEDS_QUOTE' and not needs_quote['top']
        with SessionLocal() as db:
            db.add(r.QuoteVersion(version=3, **quote_kwargs))
            db.commit()
        search_body = {'passport_version': 1, 'scope': 'Синтетический импорт XLSX', 'consent': True,
                       'search_until': utc(m.now()+timedelta(minutes=20))}
        old = send(customer, f"/api/match-runs/{result['id']}/dispatch", search_body, 201)
        assert not old['offers'] and old['reason'] == 'POOL_EXHAUSTED'
        cancel = f"/api/match-runs/{result['id']}/dispatch/cancel"
        send(outsider, cancel, code=404)
        assert send(customer, cancel, key='cancel-old')['reason'] == 'OWNER_CANCELLED'
        assert send(customer, cancel, key='cancel-old')['reason'] == 'OWNER_CANCELLED'
        dispatch.sweep_once()
        result = send(customer, path+'/matches', match_request, 201)
        search = send(customer, f"/api/match-runs/{result['id']}/dispatch", search_body, 201)
        assert search['generation'] == 2 and len(search['offers']) == 1
        dispatch.sweep_once()
        expired, = provider.get('/api/provider/offers').json()['items']
        with SessionLocal() as db:
            offer_row = db.get(r.Offer, expired['id'])
            offer_row.delivered_at = m.now() - timedelta(seconds=10)
            offer_row.expires_at = m.now() - timedelta(seconds=2)
            db.get(r.Dispatch, search['id']).search_until = offer_row.expires_at
            db.commit()
        send(provider, f"/api/offers/{expired['id']}/accept",
             {'offer_version':1,'quote_version':expired['quote_version']}, 409)
        dispatch.sweep_once()
        result = send(customer, path+'/matches', match_request, 201)
        search = send(customer, f"/api/match-runs/{result['id']}/dispatch", search_body, 201)
        assert search['generation'] == 3 and len(search['offers']) == 1
        dispatch.sweep_once()
        dispatch.sweep_once()
        assert excluded.get('/api/provider/offers').json()['items'] == []
        offer, = (item for item in provider.get('/api/provider/offers').json()['items'] if item['state'] == 'PENDING')
        decision = {'offer_version': 1, 'quote_version': offer['quote_version']}
        consent_path = f"/api/offers/{offer['id']}/accept"
        send(excluded, consent_path, decision, 404)
        send(provider, consent_path, decision | {'offer_version': 2}, 409)
        def race(key):
            return provider.post(consent_path, headers={**H, 'Idempotency-Key': key}, json=decision)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(race, ('first-accept', 'second-accept')))
        assert sorted(res.status_code for res in responses) == [200, 409]
        won = next(res.json() for res in responses if res.status_code == 200)
        winning_key = 'first-accept' if responses[0].status_code == 200 else 'second-accept'
        assert send(provider, consent_path, decision, key=winning_key) == won
        deal, chat = won['id'], '/api/chats/'+won['chat_id']
        assert outsider.get(chat+'/messages').status_code == 404
        assert provider.get(chat+'/brief').json()['passport'] == {'goal': search_body['scope']}
        assert provider.get('/api/chats/'+project['chat_id']+'/messages').status_code == 404

        terms = {'scope': 'Импорт накладных без автопроведения', 'price_rub': 69000, 'duration_days': 11,
                 'data_policy': 'Синтетические XLSX', 'data_mode': 'synthetic', 'usage_rights': 'Демо',
                 'acceptance': 'Проверка двух показателей', 'metrics': [
                     {'name': 'Медианное время', 'unit': 'с', 'operator': 'lte', 'baseline': 100, 'target': 70,
                      'method': 'Хронометраж', 'source': 'Тестовая выборка'},
                     {'name': 'Точность критичных полей', 'unit': '%', 'operator': 'gte', 'target': 99,
                      'method': 'Контрольная разметка', 'source': 'Тестовая выборка'},
                 ]}
        send(customer, chat+'/terms', {'base_version': 0, 'terms': terms | {'price_rub': 80000}}, 409)
        first = send(customer, chat+'/terms', {'base_version': 0, 'terms': terms}, 201)
        approve_path = chat+'/terms/{version}/approve'
        first_ack = {'terms_hash': first['versions'][0]['hash'], 'acknowledged': True}
        send(customer, approve_path.format(version=1), first_ack)
        second = send(provider, chat+'/terms', {'base_version': 1, 'terms': terms | {'acceptance': 'Два KPI и протокол'}}, 201)
        assert second['versions'][1]['approvals'] == {'customer': True, 'provider': False}
        assert second['versions'][0]['approvals'] == {'customer': False, 'provider': False}
        send(provider, approve_path.format(version=1), first_ack, 409)
        send(customer, chat+'/pilot/start', {'terms_version': 2}, 409)
        approved = {'terms_hash': second['versions'][0]['hash'], 'acknowledged': True}
        send(customer, approve_path.format(version=2), approved)
        send(provider, approve_path.format(version=2), approved)
        send(customer, chat+'/pilot/start', {'terms_version': 2}, 409)
        notice = PaymentEvent(event_id=uuid4().hex, assignment_id=deal, customer_id=customer_id,
                              terms_version=2, amount_minor=6_900_000, currency='RUB', sequence=2, status='AUTHORIZED')
        signed(customer, notice, 401, signature='invalid')
        signed(customer, notice.model_copy(update={'amount_minor':1}), 409)
        signed(customer, notice.model_copy(update={'customer_id':excluded_id}), 409)
        assert signed(customer, notice)['effect'] == 'APPLIED'
        assert signed(customer, notice)['effect'] == 'APPLIED'
        late = notice.model_copy(update={'event_id':uuid4().hex,'sequence':1,'status':'AWAITING_PROVIDER'})
        assert signed(customer, late)['effect'] == 'OUT_OF_ORDER'
        assert customer.get(chat+'/pilot').json()['payment_status'] == 'AUTHORIZED'
        pilot = send(customer, chat+'/pilot/start', {'terms_version': 2})['pilot']
        measurements = [
            {'metric_index': 0, 'measured_value': 68, 'basis': 'measured', 'evidence': 'Тестовый протокол времени',
             'attachment': {'name':'test.txt','media_type':'text/plain','file_base64':'dGVzdA==','synthetic_ack':True}},
            {'metric_index': 1, 'measured_value': 99, 'basis': 'measured', 'evidence': 'Тестовая выборка'},
        ]
        submit = {'base_revision': 0, 'summary': 'Протокол версии 1', 'measurements': measurements}
        initial = send(provider, chat+'/pilot/submit', submit)['pilot']['submissions'][0]
        assert outsider.get(initial['attachments'][0]['url']).status_code == 404
        assert customer.get(initial['attachments'][0]['url']).content == b'test'
        review = {'submission_id': initial['id'], 'decision':'changes', 'comment':'Добавить протокол',
                  'criterion_judgments':{'kpi-1':'pass','kpi-2':'not_measured'}}
        send(customer, chat+'/pilot/review', review)
        submit = submit | {'base_revision':1,'summary':'Протокол версии 2'}
        latest, earlier = send(provider, chat+'/pilot/submit', submit)['pilot']['submissions']
        assert earlier['id'] == initial['id']
        send(customer, chat+'/pilot/review', review, 409)
        dispute_path = f'/api/deals/{deal}/disputes'
        dispute = {'terms_version':2,'pilot_id':pilot['id'],'reason_code':'quality',
                   'explanation':'Проверить протокол','requested_action':'Возобновить приёмку',
                   'submission_id':latest['id']}
        assert send(provider, dispute_path, dispute, 201)['state'] == 'DISPUTED'
        assert excluded.get(dispute_path).status_code == 404
        assert reviewer.get(dispute_path).status_code == 200
        assert reviewer.get('/api/dispute-queue').json()['items'][0]['assignment_id'] == deal
        assert excluded.get('/api/dispute-queue').status_code == 404
        accept = {'submission_id':latest['id'], 'decision':'accept', 'comment':'Проверено', 'evidence_reviewed': True,
                  'criterion_judgments':{'kpi-1':'pass','kpi-2':'pass'}}
        send(customer, chat+'/pilot/review', accept, 409)
        capture = notice.model_copy(update={'event_id':uuid4().hex,'sequence':3,'status':'CAPTURED'})
        assert signed(customer, capture)['effect'] == 'DISPUTED'
        resolution = {'decision':'resume','reason':'Тестовая проверка завершена'}
        send(provider, dispute_path+'/resolve', resolution, 404)
        send(reviewer, dispute_path+'/resolve', resolution)
        send(customer, chat+'/pilot/review', accept | {'criterion_judgments':{'kpi-1':'pass','kpi-2':'not_measured'}}, 409)
        assert send(customer, chat+'/pilot/review', accept, key='accept-pilot')['pilot']['status'] == 'accepted'
        send(customer, chat+'/pilot/review', accept, key='accept-pilot')
        close_url = f'/api/deals/{deal}/close'
        send(customer, close_url, code=409)
        assert signed(customer, capture.model_copy(update={'event_id':uuid4().hex,'sequence':4,
                                                           'reconciles_event_id':capture.event_id}))['effect'] == 'APPLIED'
        assert send(customer, close_url, key='close-test')['state'] == 'CLOSED'
        assert send(customer, close_url, key='close-test')['state'] == 'CLOSED'
        feedback_url = f'/api/assignments/{deal}/feedback'
        feedback = {'base_version':0,'communication':4,'quality':5,'comment':'Тестовый отчёт'}
        first_feedback = send(customer, feedback_url, feedback, 201, 'feedback-key')
        assert send(customer, feedback_url, feedback, 201, 'feedback-key') == first_feedback
        moderated = send(customer, feedback_url, feedback | {'base_version':1,'communication':5,
                                                             'visibility':'moderation'}, 201)
        assert moderated['version'] == 2
        moderation = feedback_url+'/customer/2/moderation'
        moderated = send(reviewer, moderation, {'base_revision':0,'decision':'reject','reason':'Нужна точность'})
        assert moderated['decisions'][0]['decision'] == 'reject'
        send(customer, moderation, {'base_revision':1,'decision':'appeal','reason':'Добавлен протокол'})
        send(provider, moderation, {'base_revision':2,'decision':'approve','reason':'Чужой актор'}, 404)
        approved_feedback = send(reviewer, moderation, {'base_revision':2,'decision':'approve','reason':'Протокол проверен'})
        assert [x['decision'] for x in approved_feedback['decisions']] == ['approve','appeal','reject']
        assert provider.get(feedback_url).json()['versions'] == []
        assert outsider.get(feedback_url).status_code == 404
        with SessionLocal() as db:
            item = db.get(r.Assignment, deal)
            assert item.released_at is not None
            assert db.get(r.Outcome, ('completion', deal)).value == 1
            assert db.get(r.Outcome, ('acceptance', offer['id'])).value == 1
            assert db.get(r.Outcome, ('acceptance', expired['id'])).value == 0
            assert not db.get(r.Outcome, ('completion', expired['id']))
            assert db.scalar(select(func.count()).select_from(r.PaymentObservation).where(
                r.PaymentObservation.assignment_id == deal, r.PaymentObservation.effect == 'APPLIED'
            )) == 2
            cutoff = m.now()+timedelta(minutes=1)
            report = reputation.train_shadow(db, cutoff)
            assert report['state'] == 'INSUFFICIENT_MATURE_LABELS'
            assert reputation.train_shadow(db, cutoff)['id'] == report['id']
        assert customer.get(path+'/matches').json()['top'] == result['top']
        monkeypatch.setattr(config, 'BIZIT_ROADMAP_STAGE', 0)
        assert provider.get('/api/provider/offers').status_code == 404
        assert provider.get(chat+'/pilot').json()['pilot']['status'] == 'accepted'
