"""Explicit real-model acceptance check, synthetic accounts and a temporary SQLite DB.
Run from project root: python -m scripts.check_quick_live --live
May consume paid API tokens; no calls unless --live is supplied.
"""
import argparse
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4

H = {'X-BizIT-Request':'1'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Authorize real API calls for this synthetic case')
    parser.add_argument('--decision', choices=['accept','decline'], default='accept', help='Действие исполнителя после реального интервью')
    args = parser.parse_args()
    if not args.live:
        parser.error('Для реальных запросов необходимо явное --live')
    with tempfile.TemporaryDirectory(prefix='bizit-quick-live-') as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'test.db'), APP_ENV='development',
                          BIZIT_LOCAL_DEMO='false', BIZIT_TELEGRAM_RUN_LOCAL='false',
                          BIZIT_TELEGRAM_RUN_CRON='false', BIZIT_AI_TRACE='true', COOKIE_SECURE='false',
                          BIZIT_TIMEWEB_WSGI='false')
        from app import config
        from app.services import ai_trace, interview, llm
        if not llm.configured():
            print('Нет POLZA_API_KEY или AI_SYNTHETIC_ONLY_ACK=true. Реальных вызовов не выполнено.')
            return 2
        from app.main import app
        from app.db import engine
        from fastapi.testclient import TestClient
        # Every run has its own private trace folder.
        ai_trace.TRACE_FOLDER = ai_trace.TRACE_FOLDER / ('live-'+uuid4().hex)
        print('Трасса (только синтетические данные):', ai_trace.TRACE_FOLDER, flush=True)
        def checked(r):
            if not r.is_success:
                raise RuntimeError(f'HTTP {r.status_code}: {r.json().get("detail", "Ошибка")}')
            return r.json()
        def register(client, role):
            checked(client.post('/api/auth/register',headers=H,json={'name':'Тест '+role,'email':uuid4().hex+'@example.test','password':'Synthetic-test-1234','password_confirmation':'Synthetic-test-1234'}))
            checked(client.put('/api/me/role',headers=H,json={'role':role}))
        replies = {
            'process':'Синтетический оптовый склад. Бухгалтер вручную вводит текстовые накладные в 1С, возникают ошибки.',
            'outcome':'Хотим быстрее переносить данные и меньше ошибаться, цифр пока нет.',
            'budget':'До 60 000 рублей именно на работу исполнителя. Лицензии отдельно.',
            'deadline':'Первый результат за две недели.',
            'constraints':'Работаем с 1С, используем только синтетические текстовые накладные.'
        }
        try:
            with TestClient(app) as buyer, TestClient(app) as seller:
                register(buyer,'customer'); register(seller,'provider')
                checked(seller.put('/api/me/provider-profile',headers=H,json={'company':'СИНТЕТИЧЕСКИЙ исполнитель 1С',
                    'skills':['1С','автоматизация документооборота','обработка текстовых накладных'],
                    'industries':['Оптовая торговля','Торговля'], 'price_min_rub':30000,'available_days':1,'delivery_days':7}))
                cid=checked(buyer.post('/api/chats?quick=true',headers=H))['id']; base=f'/api/chats/{cid}'
                text='Синтетический кейс: помогите подобрать решение для моего бизнеса.'
                questions=[]
                for _ in range(6):
                    data=checked(buyer.post(base+'/messages',headers=H,json={'text':text}))
                    answer=data['messages'][-1]; print('Заказчик:',text,'\nBizAI:',answer['text'],flush=True)
                    state=data['context']['interview']
                    if state.get('outcome')=='recommendation': break
                    topic=state['asked'][-1]; assert topic not in questions; questions.append(topic)
                    assert answer['text']==interview.QUICK_TOPICS[topic]
                    text=replies[topic]
                else: raise AssertionError('Нет рекомендации после 5 вопросов')
                assert len(questions)<=5
                p=checked(buyer.get(base+'/state'))['project']; passport=p['passport']
                result=checked(buyer.get(f"/api/projects/{p['id']}/recommendation"))
                print(json.dumps({'questions':questions,'passport':passport,'recommendation':result},ensure_ascii=False,indent=2))
                assert passport['budget_rub']==60000, 'Модель неверно извлекла бюджет'
                assert passport['deadline_days']==14, 'Модель неверно извлекла срок'
                assert result['status']=='recommended' and result['can_request'], 'Не найден исполнитель, которому можно отправить заявку. Проверьте извлечённые навыки и условия.'
                assert result['candidate']['name']=='СИНТЕТИЧЕСКИЙ исполнитель 1С'
                assert result['effects'], 'Модель не предложила возможный эффект'
                assert p['status']=='draft' and not checked(buyer.get('/api/deals'))
                assert result['candidate']['name'] in answer['text'], 'Название компании отсутствует в итоговом сообщении'
                offer=checked(buyer.post(f"/api/projects/{p['id']}/request-offer", headers=H, json={'version':p['version'],'candidate_id':result['candidate']['id']}))
                assert offer['provider_id']==result['candidate']['id']
                assert any(d['id']==offer['id'] and d['status']=='invited' for d in checked(seller.get('/api/deals')))
                decision=checked(seller.post(f"/api/deals/{offer['id']}/{args.decision}",headers=H,json={'consent_id':offer['terms']['consent_id']}))
                assert decision['status']==('negotiation' if args.decision=='accept' else 'declined')
                assert any(d['id']==offer['id'] and d['status']==decision['status'] for d in checked(buyer.get('/api/deals')))
                if args.decision=='accept':
                    assert decision['chat_id']
                    for client in (buyer,seller): checked(client.get(f"/api/chats/{decision['chat_id']}/brief"))
                print('PASS: живой API, не более 5 вопросов, бюджет, срок, эффект, исполнитель, заявка и решение:',args.decision)
                return 0
        except (RuntimeError,AssertionError) as error:
            print('FAIL:',error, '\nПодробности в локальной трассе.'); return 1
        finally:
            engine.dispose()


if __name__=='__main__':
    raise SystemExit(main())
