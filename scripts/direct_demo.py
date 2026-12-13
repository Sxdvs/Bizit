"""Two disposable local accounts with two complete, paired order and skill drafts."""
import os
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4


EXAMPLES = (
    {
        'topic': 'Сверка остатков', 'area': 'Интеграция с 1С', 'industry': 'Оптовая торговля',
        'process': 'Сверка остатков склада с 1С', 'skills': ['1С', 'Складской учёт'],
        'pain': 'Два сотрудника каждое утро вручную ищут расхождения в 800 позициях.',
        'goal': 'Сократить сверку с двух часов до десяти минут.',
        'check': 'Проверить время сверки на пяти выгрузках и найти все контрольные расхождения.',
        'data': 'Обезличенные выгрузки склада и 1С в CSV', 'budget': 90000, 'days': 14,
        'product': 'Отчёт по расхождениям в 1С', 'price': 75000, 'start': 1, 'duration': 8,
        'evidence': 'На складе дистрибьютора сверили 1 200 позиций за 7 минут.',
        'customer': 'Мы каждое утро вручную сравниваем остатки склада с 1С.',
        'question': 'Сколько времени уходит на сверку и какой результат нужен?',
        'provider': 'Интегрируем склады с 1С и автоматизируем сверку остатков.',
        'prompt': 'На каком объёме данных вы уже проверили интеграцию?',
    },
    {
        'topic': 'Заявки в CRM', 'area': 'Автоматизация CRM', 'industry': 'Сервисные услуги',
        'process': 'Распределение заявок в CRM', 'skills': ['CRM', 'Интеграция API'],
        'pain': 'Менеджеры переносят обращения вручную. Часть заявок теряется.',
        'goal': 'Распределять каждую заявку за две минуты без дубликатов.',
        'check': 'Отправить 100 тестовых обращений и проверить ответственного и время назначения.',
        'data': 'Тестовые обращения с сайта и макет API CRM', 'budget': 120000, 'days': 21,
        'product': 'Маршрутизация заявок с сайта в CRM', 'price': 98000, 'start': 2, 'duration': 12,
        'evidence': 'Подключили четыре формы к CRM сервисного центра и устранили дубли заявок.',
        'customer': 'Заявки с сайта разбираем по почте и вручную заносим в CRM.',
        'question': 'Какие заявки теряются и как быстро нужно назначать менеджера?',
        'provider': 'Подключаем веб-формы к CRM, настраиваем очереди и правила назначения.',
        'prompt': 'Расскажите о внедрении, где вы устранили дубли обращений.',
    },
)


def seed(db, password):
    from app import models as m
    from app.routers.accounts import ph
    from app.routers.chats import create_owned_chat
    from app.schemas import Passport, ProviderProfile

    def account(role, name):
        user = m.User(email=role+'@example.test', name=name, role=role, password_hash=ph.hash(password))
        db.add(user)
        db.flush()
        return user

    def conversation(chat, lines):
        for index, text in enumerate(lines):
            db.add(m.Message(chat_id=chat.id, author_id=chat.owner_id if index % 2 == 0 else None,
                             role='user' if index % 2 == 0 else 'assistant', text=text))

    customer = account('customer', 'Анна · Север')
    provider = account('provider', 'Иван · Вектор')
    db.add(m.BusinessProfile(user_id=customer.id, company='Север', industry='Торговля и услуги'))
    # The most recently created thread opens first on login.
    for number, item in reversed(list(enumerate(EXAMPLES, 1))):
        key = uuid4().hex
        passport = Passport(industry=item['industry'], process=item['process'], pain=item['pain'],
                            goal=item['goal'], skills=item['skills'], data=item['data'], kpi=[item['goal']],
                            budget_rub=item['budget'], deadline_days=item['days'], success_check=item['check'],
                            constraints='Только тестовые данные', route='adapt').model_dump()
        profile = ProviderProfile(company='Вектор', skills=item['skills'], industries=[item['industry']],
                                  products=[item['product']], evidence=[item['evidence']],
                                  competencies=[dict(name=skill, level=4, example=item['evidence'])
                                                for skill in item['skills']],
                                  price_min_rub=item['price'], available_days=item['start'],
                                  delivery_days=item['duration']).model_dump()
        order = create_owned_chat(customer, db, intake=True)
        order.title = f"{number:02} · {item['topic']}"
        order.context = {**order.context, 'example': key, 'passport': passport}
        db.add(m.Project(owner_id=customer.id, chat_id=order.id, passport=passport))
        conversation(order, [item['customer'], item['question'], item['pain']+' '+item['goal'],
                             'Заказ готов. '+item['check']])
        scoring = create_owned_chat(provider, db)
        scoring.title = f"{number:02} · {item['area']}"
        scoring.context = {'example': key, 'provider': profile}
        conversation(scoring, [item['provider'], item['prompt'], item['evidence'],
                               'Анкета готова. Указал решение «'+item['product']+'» и условия пилота.'])
    db.commit()


def main():
    with tempfile.TemporaryDirectory(prefix='bizit-direct-') as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'demo.db'), APP_ENV='development',
                          BIZIT_LOCAL_DEMO='false', BIZIT_TELEGRAM_RUN_LOCAL='false', COOKIE_SECURE='false',
                          BIZIT_FRONTEND_BUNDLE='false', POLZA_API_KEY='', BIZIT_AI_TRACE='false',
                          TELEGRAM_BOT_TOKEN='', SMTP_HOST='', YANDEX_CLIENT_ID='', VK_CLIENT_ID='')
        import uvicorn
        from app.main import app, initialize_data
        from app.db import SessionLocal, engine

        initialize_data()
        password = secrets.token_urlsafe(16)
        with SessionLocal() as db:
            seed(db, password)
        print('Откройте http://127.0.0.1:8005 в двух новых вкладках. При остановке история удалится.')
        print('Заказчик customer@example.test | Исполнитель provider@example.test')
        print('Временный пароль для обоих аккаунтов', password, flush=True)
        try:
            uvicorn.run(app, host='127.0.0.1', port=8005, proxy_headers=False, access_log=False)
        finally:
            engine.dispose()


if __name__ == '__main__':
    main()
