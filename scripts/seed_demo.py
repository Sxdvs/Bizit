"""Opt-in fixtures for a separate, local, synthetic SQLite database."""
import json
from pathlib import Path
from secrets import token_urlsafe
from argon2 import PasswordHasher
from sqlalchemy import select
from app import config, models as m
from app.db import Base, engine, SessionLocal
from app.schemas import Passport, ProviderProfile
from app.services.chat_state import snapshot_project

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.local'
MARKET = json.loads((ROOT/'data'/'demo_market.json').read_text(encoding='utf-8'))
ACCOUNTS = [('customer','КубаньОпт (демо)','customer')] + [(slug, item['name']+' (синтетический)', 'provider') for slug,item in MARKET.items()]
DEMO_ORDER_ID = 'e371be45-468a-4cc7-8dc6-56456ee8b29e'
DEMO_ORDER_TITLE = 'Учебный заказ: накладные для КубаньОпт'
PASSPORT_BUYER = 'passport-buyer@example.test'
PASSPORT_PROVIDER = 'kubanopt@example.test'


def ensure_passport_accounts(db, password):
    profile = ProviderProfile(
        company='КубаньОПТ', kind='company', skills=['Складской учёт', '1С'], industries=['Торговля'],
        products=['Учёт остатков и комплектация заказов в 1С'],
        limitations='Учебный профиль с синтетическими данными',
        price_min_rub=75000, available_days=1, delivery_days=5,
    )
    accounts = (
        (PASSPORT_BUYER, 'Учебный заказчик', 'customer', {}),
        (PASSPORT_PROVIDER, profile.company, 'provider', profile.model_dump()),
    )
    hasher = PasswordHasher()
    for email, name, role, data in accounts:
        if db.scalar(select(m.User.id).where(m.User.email == email)) is None:
            db.add(m.User(email=email, name=name, role=role, profile=data, password_hash=hasher.hash(password)))


def invoice_passport(budget):
    return Passport(
        industry='Торговля', process='Ручной перенос накладных в 1С', pain='300 накладных в день, по 4 минуты',
        baseline='20 человеко-часов в день', goal='Сократить время обработки до 1 минуты',
        kpi=['≤ 60 секунд на документ с проверкой','≥ 98% точности ключевых полей'],
        data='Синтетические тексты накладных', constraints='Только тестовые данные, без промышленной интеграции',
        budget_rub=budget, deadline_days=14, skills=['OCR','1C'],
        hypotheses=['Распознавание полей с ручной проверкой'], route='adapt',
    ).model_dump()


def ensure_demo_orders(db, customer):
    examples = (
        (DEMO_ORDER_ID, DEMO_ORDER_TITLE,
         'КубаньОпт ищет исполнителя для проверки OCR и экспорта синтетических накладных в 1С.',
         invoice_passport(150000)),
        ('a3d8fb30-74d0-417b-a5cc-369352d54190', 'Учебный заказ: сверка складских остатков',
         'Маяк Опт хочет быстрее находить расхождения между складом и 1С.',
         Passport(industry='Торговля', process='Сверка складских остатков в 1С', pain='Сверка занимает час',
                  goal='Сократить ручную сверку', success_check='Сравним время сверки до и после.',
                  skills=['Складской учёт','1С'], budget_rub=120000, deadline_days=14).model_dump()),
        ('b6a36ef2-3916-4d8c-bb6d-5181427f29f5', 'Учебный заказ: заявки из мессенджеров в CRM',
         'Пункт сервиса хочет получать все заявки в одной очереди и видеть, на какие ещё не ответили.',
         Passport(industry='Услуги', process='Обработка обращений клиентов', pain='Заявки теряются в разных каналах',
                  goal='Собрать заявки в CRM', success_check='Проверим, что тестовые заявки появляются в одной очереди.',
                  skills=['CRM'], budget_rub=110000, deadline_days=14).model_dump()),
    )
    for project_id, title, summary, passport in examples:
        if db.get(m.Project, project_id):
            continue
        chat = m.Chat(owner_id=customer.id, kind='diagnostic', title=title, context={'passport':passport})
        db.add(chat)
        db.flush()
        project = m.Project(id=project_id, owner_id=customer.id, chat_id=chat.id, passport=passport, status='confirmed')
        db.add(project)
        db.add(m.ChatMember(chat_id=chat.id, user_id=customer.id))
        db.flush()
        snapshot_project(db, project)
        db.add(m.ProjectPublication(project_id=project.id, version=project.version, title=title, summary=summary))

def seed():
    expected = 'sqlite:///' + (LOCAL / 'demo.db').as_posix()
    from app.services.settlements import demo_enabled
    if config.DATABASE_URL != expected or not demo_enabled():
        raise SystemExit('Run python -m scripts.dev --demo; seeding is forbidden in ordinary databases.')
    LOCAL.mkdir(exist_ok=True, mode=0o700)
    credentials = LOCAL / 'demo-accounts.json'
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        existing = db.scalars(select(m.User).where(m.User.email.in_([f'{x[0]}@example.test' for x in ACCOUNTS]))).all()
        if existing:
            if not credentials.exists() or len(existing) != len(ACCOUNTS):
                raise SystemExit('Existing demo data does not match credentials. Back up .local and inspect; no overwrite performed.')
            customer = next(user for user in existing if user.email == 'customer@example.test')
            ensure_demo_orders(db, customer)
            ensure_passport_accounts(db, json.loads(credentials.read_text(encoding='utf-8'))['password'])
            db.commit()
            return credentials
        if credentials.exists():
            raise SystemExit('Credential file already exists but demo accounts missing. Back up .local and inspect.')
        ph = PasswordHasher()
        pw = token_urlsafe(18)
        users = {}
        for slug, name, role in ACCOUNTS:
            u = m.User(name=name, email=f'{slug}@example.test', password_hash=ph.hash(pw), role=role, profile={})
            db.add(u)
            users[slug] = u
        db.flush()
        for slug,item in MARKET.items():
            users[slug].profile=ProviderProfile(company=users[slug].name, kind=item['kind'],skills=item['skills'],industries=item['industries'],products=[item['product']+' (синтетический)'], evidence=['Учебные демонстрационные сведения, не проверены в реальном мире'], limitations='Тестовые данные; интеграция не проверена',price_min_rub=item['price'],available_days=item['start'],delivery_days=item['duration'],free_poc=item['kind']=='talent').model_dump()
        for budget in (150000,0):
            p=invoice_passport(budget)
            c=m.Chat(owner_id=users['customer'].id,kind='diagnostic',title=f'Демо: накладные · {budget} ₽',context={'passport':p});db.add(c);db.flush()
            db.add_all([m.ChatMember(chat_id=c.id,user_id=users['customer'].id),m.Project(owner_id=users['customer'].id,chat_id=c.id,passport=p,status='draft'),m.Message(chat_id=c.id,author_id=users['customer'].id,role='user',text='Синтетический пример, загруженный разработчиком, без вызова нейросети. Проверьте паспорт и подтвердите задачу.')])
        ensure_demo_orders(db, users['customer'])
        ensure_passport_accounts(db, pw)
        # Never overwrite existing credentials; keep file local and excluded from Git.
        with credentials.open('x',encoding='utf-8') as f:
            credentials.chmod(0o600)
            json.dump({'password':pw,'accounts':[{'email':u.email,'name':u.name} for u in users.values()]}, f, ensure_ascii=False,indent=2)
        try: db.commit()
        except Exception:
            credentials.unlink(missing_ok=True)
            raise
    return credentials

if __name__=='__main__':
    path=seed()
    print('Synthetic demo accounts: '+str(path))
    print('Customer: customer@example.test; provider: documentlab@example.test (OCR); autoflow@example.test (CRM / vision). Password in the local JSON file.')
    print(f'Passport test: {PASSPORT_BUYER} (customer), {PASSPORT_PROVIDER} (provider). Same local password.')
