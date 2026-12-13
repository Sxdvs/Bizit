from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session as DBSession

from app import models as m, schemas as s
from app.db import get_db
from app.services import deals as deal_policy, inbox, matching, pilots, prepared_orders, private_files, settlements, smart_dispatch
from app.services.auth import get_user
from app.services.chat_state import lock_chat, lock_project, member, own_project, publication_out

router = APIRouter()
PILOT_ATTACHMENT_LIMIT = 5 * 1024 * 1024
PILOT_BODY_LIMIT = 4 * ((PILOT_ATTACHMENT_LIMIT + 2) // 3) + 32 * 1024


def deal_out(deal):
    result={key:getattr(deal,key) for key in ('id','project_id','customer_id','provider_id','chat_id','status','terms')}
    result['terms']={k:v for k,v in deal.terms.items() if k!='dispatch_snapshot'}
    return result


@router.get('/api/deals')
def deals(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    counterparty_id = case((m.Deal.customer_id == u.id,m.Deal.provider_id),else_=m.Deal.customer_id)
    query = select(m.Deal,m.User.name).outerjoin(m.User,m.User.id == counterparty_id).where(
        or_(m.Deal.customer_id == u.id,m.Deal.provider_id == u.id)
    )
    return [{**deal_out(deal),'counterparty_name':(
        deal.terms.get('provider_name') if deal.customer_id == u.id else None
    ) or name} for deal,name in db.execute(query)]


@router.post('/api/chats/{cid}/confirm-prepared')
def confirm_prepared(cid: str, body: s.PreparedConfirmation, u: m.User = Depends(get_user),
                     db: DBSession = Depends(get_db)):
    ready = prepared_orders.confirm(db, u, cid, body)
    if ready:
        project, provider, profile, terms = ready
        start_deal(db, project, provider, 'invited', terms, confirmed_profile=profile)
    else:
        db.commit()
    return {'ok': True}


def start_deal(db, project, provider, status, terms, *, confirmed_profile=None):
    deal = db.scalar(select(m.Deal).where(m.Deal.project_id == project.id,m.Deal.provider_id == provider.id))
    if deal and deal.status == status and deal.terms.get('version') == project.version:
        return deal_out(deal)
    if deal and deal.status not in ('declined','cancelled'):
        raise HTTPException(409,'По этой задаче уже есть отклик, приглашение или общий чат. Откройте профиль.')
    from app import evidence
    profile = dict(confirmed_profile or provider.profile,id=provider.id,name=provider.name)
    evidence.scoring_inputs(db,[profile])
    smart_dispatch.enrich(db,[profile])
    snapshot = smart_dispatch.snapshot(project.passport,profile,terms.get('priority','balanced'))
    snapshot.update(project_id=project.id,project_version=project.version,provider_id=provider.id)
    terms = {**terms, 'version':project.version, 'consent_id':uuid4().hex,'dispatch_snapshot':snapshot}
    if deal:
        deal.status = status
        deal.terms = {**terms,'reopened':True}
    else:
        deal = m.Deal(project_id=project.id,customer_id=project.owner_id,provider_id=provider.id,
                      status=status,terms=terms)
        db.add(deal)
    recipient = provider.id if status == 'invited' else project.owner_id
    event = 'matching_order' if terms.get('example') else status
    inbox.notify(db, recipient, project.id, event, terms['consent_id'])
    db.commit()
    return deal_out(deal)


def ensure_provider_fit(project, provider, priority='balanced'):
    if not matching.rank(project.passport,[dict(provider.profile,id=provider.id,name=provider.name)],priority):
        raise HTTPException(409,'Исполнитель не прошёл обязательные условия подбора')


@router.post('/api/deals',status_code=201)
def invite(body:s.Invite,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,body.project_id)
    lock_project(db,p)
    if body.version is not None and body.version != p.version:
        raise HTTPException(409,'Версия паспорта изменилась. Повторите подбор.')
    target = db.get(m.User,body.provider_id)
    if p.status != 'confirmed' or not target or target.role != 'provider' or target.id == u.id:
        raise HTTPException(409,'Приглашение недоступно')
    ensure_provider_fit(p,target,body.priority)
    summary = {key:p.passport.get(key) for key in ('industry','goal','skills','budget_rub','deadline_days')}
    return start_deal(db,p,target,'invited',{
        'passport':summary,'provider_name':target.profile.get('company') or target.name,'priority':body.priority,
        'diagnostic_cutoff':m.now().isoformat() if body.share_diagnostic else None,
    })


@router.post('/api/opportunities/{pid}/apply',status_code=201)
def apply_to_project(pid:str,body:s.PublicationConsent,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    p = db.get(m.Project,pid)
    if not p or p.owner_id == u.id:
        raise HTTPException(404,'Задача не найдена')
    lock_project(db,p)
    publication = db.get(m.ProjectPublication,pid)
    if not publication or p.status != 'confirmed' or publication.version != p.version:
        raise HTTPException(404,'Задача не найдена')
    published = publication_out(publication,p)
    if body.version != publication.version or body.publication_id != published['publication_id']:
        raise HTTPException(409,'Версия задачи изменилась. Обновите ленту.')
    ensure_provider_fit(p,u)
    return start_deal(db,p,u,'applied',{
        'publication':published,'provider_name':u.profile.get('company') or u.name,
    })


def locked_deal(db, user, deal_id):
    deal = db.get(m.Deal,deal_id)
    if not deal or user.id not in (deal.customer_id,deal.provider_id):
        raise HTTPException(404,'Приглашение или отклик не найден')
    project = db.get(m.Project,deal.project_id)
    lock_project(db,project)
    db.refresh(deal)
    return deal


def check_consent(deal, body):
    if (body or deal.terms.get('reopened') or deal.status == 'awaiting_customer') and (
        body is None or body.consent_id != deal.terms.get('consent_id')
    ):
        raise HTTPException(409,'Приглашение или отклик обновились. Обновите профиль.')


def diagnostic_snapshot(db, project, cutoff=None):
    source = db.get(m.Chat, project.chat_id)
    if not source or source.kind != 'diagnostic' or source.owner_id != project.owner_id:
        return []
    query = select(m.Message).where(
        m.Message.chat_id == source.id, m.Message.role.in_(('user','assistant')),
    )
    if cutoff is not None:
        query = query.where(m.Message.created_at <= cutoff)
    messages = db.scalars(query.order_by(m.Message.created_at,m.Message.id))
    return [{'role':message.role,'text':message.text} for message in messages]


def request_customer_choice(db, deal, project, provider, body):
    if project.status != 'confirmed' or project.version != deal.terms['version']:
        raise HTTPException(409, 'Заказ изменился. Обновите страницу.')
    profile = provider.profile
    if deal.terms.get('example'):
        _, scoring = prepared_orders.approved_sources(db, deal, project, body)
        profile = scoring.context['provider']
    offer = {key: profile.get(key) for key in ('skills', 'price_min_rub', 'available_days', 'delivery_days')}
    smart_dispatch.observe(db, deal, 'accepted')
    # Rotate the consent ID so a delayed click on the previous stage cannot decide the outcome.
    deal.status = 'awaiting_customer'
    deal.terms = {**deal.terms, 'provider_offer': offer, 'consent_id': uuid4().hex}
    inbox.notify(db, deal.customer_id, project.id, 'provider_ready', deal.terms['consent_id'])
    db.commit()
    return deal_out(deal)


@router.post('/api/deals/{did}/accept')
def accept(did:str,body:s.DealConsent|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = locked_deal(db,u,did)
    if deal.status not in ('invited','applied','awaiting_customer'):
        raise HTTPException(409,'Приглашение или отклик уже обработаны')
    receiver = (deal.provider_id,'provider') if deal.status == 'invited' else (deal.customer_id,'customer')
    if receiver != (u.id,u.role):
        raise HTTPException(404,'Приглашение или отклик не найден')
    check_consent(deal,body)
    title = deal.terms.get('publication', {}).get('title') or 'Проектный чат'
    project = db.get(m.Project,deal.project_id)
    if deal.terms.get('quick_offer') or deal.terms.get('demo_dispatch'):
        if project.version != deal.terms.get('version') or project.status != 'confirmed':
            raise HTTPException(409,'Задача изменилась; запросите новое предложение')
        if not deal.terms.get('order_intake'):
            ensure_provider_fit(project,db.get(m.User,deal.provider_id),deal.terms.get('priority','balanced'))
        if deal.terms.get('demo_dispatch'):
            from app.routers.dispatch_demo import available
            db.execute(update(m.User).where(m.User.id==deal.provider_id).values(name=m.User.name))
            if not available(db,deal.provider_id):
                raise HTTPException(409,'Демо-исполнитель уже занят')
            if db.scalar(select(m.Deal.id).where(m.Deal.project_id==project.id,m.Deal.id!=deal.id,m.Deal.status.in_(('negotiation','agreed','in_progress','review','accepted','disputed'))).limit(1)):
                raise HTTPException(409,'По задаче уже назначен исполнитель')
    if deal.status == 'invited' and (deal.terms.get('order_intake') or deal.terms.get('quick_offer')):
        return request_customer_choice(db, deal, project, u, body)
    if deal.status == 'awaiting_customer':
        provider = db.get(m.User, deal.provider_id)
        if not provider or provider.role != 'provider' or deal.chat_id:
            raise HTTPException(409, 'Исполнитель больше недоступен.')
    shared = {}
    cutoff = deal.terms.get('diagnostic_cutoff')
    if deal.status == 'invited' and cutoff:
        shared['shared_diagnostic'] = diagnostic_snapshot(db,project,datetime.fromisoformat(cutoff))
    if deal.terms.get('example'):
        title = 'Проект · ' + project.passport['process'][:140]
        shared['merged_history'] = True
    chat = m.Chat(owner_id=deal.customer_id,kind='project',title=title,context=shared)
    db.add(chat)
    db.flush()
    db.add_all([m.ChatMember(chat_id=chat.id,user_id=user_id) for user_id in (deal.customer_id,deal.provider_id)])
    deal.chat_id = chat.id
    if deal.terms.get('example'):
        prepared_orders.attach_history(db, deal, project, body)
    deal.status = 'negotiation'
    if receiver[1] == 'provider': smart_dispatch.observe(db,deal,'accepted')
    other = deal.provider_id if u.id == deal.customer_id else deal.customer_id
    inbox.notify(db, other, deal.project_id, 'matched', deal.terms['consent_id'])
    db.commit()
    return deal_out(deal)


@router.post('/api/deals/{did}/decline')
@router.post('/api/deals/{did}/cancel')
def close_pending_deal(did:str,request:Request,body:s.DealConsent|None=None,
                       u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = locked_deal(db,u,did)
    action = request.url.path.rsplit('/',1)[1]
    result = 'declined' if action == 'decline' else 'cancelled'
    choosing = deal.status == 'awaiting_customer'
    if deal.status not in ('invited','applied','awaiting_customer') or not deal_policy.allowed(deal.status,result):
        raise HTTPException(409,'Приглашение или отклик уже обработаны')
    sender = deal.customer_id if deal.status == 'invited' else deal.provider_id
    receiver = deal.provider_id if deal.status == 'invited' else deal.customer_id
    if u.id != (receiver if action == 'decline' else sender) or (choosing and u.role != 'customer'):
        raise HTTPException(404,'Приглашение или отклик не найден')
    check_consent(deal,body)
    deal.status = result
    if action == 'decline':
        if receiver == deal.provider_id: smart_dispatch.observe(db,deal,'refused')
        if choosing:
            deal.terms = {**deal.terms, 'customer_declined': True}
        inbox.notify(db, sender, deal.project_id, 'provider_declined' if choosing else 'declined', deal.terms['consent_id'])
        if deal.terms.get('demo_dispatch') and settlements.demo_enabled():
            from app.routers.dispatch_demo import dispatch_next
            db.flush()
            dispatch_next(db,db.get(m.Project,deal.project_id),deal.terms.get('priority','balanced'))
    db.commit()
    return deal_out(deal)


def chat_deal(db, user, cid, *, write=False, chat=None):
    chat = chat or member(db,user,cid)
    if chat.kind != 'project':
        raise HTTPException(404,'Условия сделки не найдены')
    if write:
        lock_chat(db,cid)
    deal = db.scalar(select(m.Deal).where(m.Deal.chat_id == cid))
    if not deal or user.id not in (deal.customer_id,deal.provider_id):
        raise HTTPException(404,'Условия сделки не найдены')
    return deal


@router.get('/api/chats/{cid}/brief')
def project_brief(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    chat = member(db, u, cid)
    return brief_view(db, u, chat, chat_deal(db, u, cid, chat=chat))


def brief_view(db, u, chat, deal):
    version = deal.terms['version']
    snapshot = db.get(m.ProjectVersion,(deal.project_id,version))
    sandbox = db.scalar(select(m.Sandbox).where(
        m.Sandbox.project_id == deal.project_id, m.Sandbox.project_version == version,
    ))
    owner = u.id == deal.customer_id
    grant = db.get(m.SandboxGrant,(sandbox.id,deal.provider_id)) if sandbox else None
    has_grant = bool(grant and grant.expires_at > m.now())
    passport = snapshot.passport if snapshot else deal.terms.get('passport') or deal.terms.get('publication', {})
    return {
        'project_id':deal.project_id,'version':version, 'passport':passport,
        **({'order_intake': True} if deal.terms.get('order_intake') else {}),
        'selected_hypothesis': selected_hypothesis(passport),
        'diagnostic':chat.context.get('shared_diagnostic'),
        **({'merged_history':True} if chat.context.get('merged_history') else {}),
        'sandbox_url':'/sandbox/'+sandbox.id if sandbox and (owner or has_grant) else None,
        'sandbox_grant':{'id':sandbox.id,'provider_id':deal.provider_id} if sandbox and owner and not has_grant else None,
        'can_create_sandbox':owner and not sandbox,
    }


@router.post('/api/chats/{cid}/brief/diagnostic')
def share_diagnostic(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if u.id != deal.customer_id or u.role != 'customer':
        raise HTTPException(404,'Чат не найден')
    chat = db.get(m.Chat,cid,populate_existing=True)
    if 'shared_diagnostic' not in chat.context:
        project = db.get(m.Project,deal.project_id)
        chat.context = {**chat.context,'shared_diagnostic':diagnostic_snapshot(db,project)}
        db.commit()
    return {'ok':True}


def deal_versions(db, deal):
    return db.scalars(select(m.DealVersion).where(m.DealVersion.deal_id == deal.id)
                      .order_by(m.DealVersion.version.desc())).all()


def terms_view(db, deal, versions=None):
    if versions is None:
        versions = deal_versions(db,deal)
    current = versions[0] if versions else None
    approvals = db.scalars(select(m.DealApproval).where(m.DealApproval.deal_id == deal.id)).all() if current else []
    by_version = {}
    for approval in approvals:
        by_version.setdefault(approval.version,set()).add(approval.user_id)
    return {
        'status':deal.status,
        'current_version':current.version if current else 0,
        'versions':[{
            'version':version.version, 'terms':version.content,
            'author':'customer' if version.author_id == deal.customer_id else 'provider',
            'approvals':{
                'customer':deal.customer_id in by_version.get(version.version, ()),
                'provider':deal.provider_id in by_version.get(version.version, ()),
            },
        } for version in versions],
    }


@router.get('/api/chats/{cid}/terms')
def read_terms(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    return terms_for_viewer(db, u, deal)


def selected_hypothesis(passport):
    number = passport.get('selected_hypothesis')
    hypotheses = passport.get('testable_hypotheses', [])
    return hypotheses[number - 1] if type(number) is int and 1 <= number <= len(hypotheses) else None


def terms_for_viewer(db, user, deal):
    view = {**terms_view(db,deal),'viewer':'customer' if user.id == deal.customer_id else 'provider'}
    if not view['versions']:
        snapshot = db.get(m.ProjectVersion, (deal.project_id, deal.terms.get('version')))
        hypothesis = selected_hypothesis(snapshot.passport) if snapshot else None
        if hypothesis:
            problem = (snapshot.passport.get('pain') or '')[:220]
            effect = hypothesis['expected_effect'][:250]
            method = hypothesis['test_method'][:250]
            view['passport_draft'] = {
                'scope': f'Проблема: {problem}\nГипотеза: {hypothesis["title"]}\n'
                         f'Эффект: {effect}\nПроверка: {method}',
                'acceptance': hypothesis['success_threshold'],
                'metrics': snapshot.passport.get('metrics', []),
            }
    return view


@router.post('/api/chats/{cid}/terms',status_code=201)
def propose_terms(cid:str,body:s.DealTermsUpdate,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if deal.status != 'negotiation' and not deal_policy.allowed(deal.status,'negotiation'):
        raise HTTPException(409,'На текущем этапе условия нельзя изменить')
    versions = deal_versions(db,deal)
    current = versions[0] if versions else None
    version = current.version if current else 0
    if version != body.base_version:
        raise HTTPException(409,'Появилась новая версия условий. Обновите карточку.')
    content = body.terms.model_dump()
    if deal.terms.get('quick_offer') or deal.terms.get('demo_dispatch'):
        project=db.get(m.Project,deal.project_id)
        cap=project.passport.get('budget_rub'); deadline=project.passport.get('deadline_days')
        if cap is None or deadline is None or content['price_rub']>cap or content['duration_days']>deadline:
            raise HTTPException(409,'Условия выходят за согласованный бюджет или срок задачи.')
    if current and content == current.content:
        return terms_view(db,deal,versions)
    payment = db.get(m.PilotSettlement, deal.id)
    if payment and payment.status != 'cancelled':
        raise HTTPException(409, 'Для изменения условий сначала нужно закрыть платёж по текущей версии.')
    offered = m.DealVersion(deal_id=deal.id,version=version+1,author_id=u.id,content=content)
    db.add(offered)
    deal.status = 'negotiation'
    db.commit()
    return terms_view(db,deal,[offered,*versions])


@router.post('/api/chats/{cid}/terms/{version}/approve')
def approve_terms(cid:str,version:int,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    versions = deal_versions(db,deal)
    if not versions or versions[0].version != version:
        raise HTTPException(409,'Подтвердите текущую версию условий')
    if deal.status not in ('negotiation','agreed'):
        raise HTTPException(409,'На текущем этапе условия нельзя подтвердить')
    key = (deal.id,version,u.id)
    if not db.get(m.DealApproval,key):
        db.add(m.DealApproval(deal_id=deal.id,version=version,user_id=u.id))
        other = deal.provider_id if u.id == deal.customer_id else deal.customer_id
        if db.get(m.DealApproval,(deal.id,version,other)):
            deal.status = 'agreed'
        db.commit()
    return terms_view(db,deal,versions)


def active_pilot(db,deal):
    return db.scalar(select(m.Pilot).where(m.Pilot.deal_id == deal.id))


def pilot_submissions(db,pilot):
    return db.scalars(select(m.PilotSubmission).where(m.PilotSubmission.pilot_id == pilot.id)
                      .order_by(m.PilotSubmission.revision.desc())).all()


def pilot_out(db,deal,pilot,user):
    viewer = 'customer' if deal.customer_id == user.id else 'provider'
    state = {'viewer':viewer,'deal_status':deal.status,'pilot':None}
    payment = db.get(m.PilotSettlement, deal.id)
    state['payment'] = settlements.public_state(payment, viewer)
    state['settlement_enabled'] = settlements.enabled()
    state['demo_settlement'] = settlements.demo_enabled()
    if not pilot:
        if deal.status == 'agreed':
            version = db.scalar(select(m.DealVersion).where(m.DealVersion.deal_id == deal.id)
                                .order_by(m.DealVersion.version.desc()).limit(1))
            if version:
                state['terms_version'] = version.version
                state['price_rub'] = version.content['price_rub']
        return state
    version = db.get(m.DealVersion,(deal.id,pilot.terms_version))
    attachments = {}
    rows = db.scalars(select(m.PilotEvidenceAttachment).join(m.PilotSubmission)
                      .where(m.PilotSubmission.pilot_id == pilot.id).order_by(m.PilotEvidenceAttachment.metric_index))
    for row in rows:
        attachments.setdefault(row.submission_id,[]).append({
            'metric_index':row.metric_index,'name':row.name,'media_type':row.media_type,'size':row.size,
            'url':f'/api/chats/{deal.chat_id}/pilot/submissions/{row.submission_id}/evidence/{row.metric_index}',
        })
    submissions = pilot_submissions(db, pilot)
    dispute = db.get(m.PilotDispute, pilot.id) if pilot.status == 'disputed' else None
    feedback = db.get(m.DealFeedback, (deal.id, user.id)) if deal.status in ('accepted','commercial','rejected','cancelled') else None
    state['rating'] = {'submitted': feedback.score if feedback else None}
    state['pilot'] = {
        'revisions_left': max(0, 2 - sum((item.review or {}).get('decision') == 'changes' for item in submissions)),
        'dispute': dispute.reason if dispute else None,
        'id':pilot.id,'status':pilot.status,'talent':pilot.talent,'terms_version':pilot.terms_version,
        'terms':version.content,
        'started_at':pilot.started_at.isoformat()+'Z','due_at':pilot.due_at.isoformat()+'Z',
        'overdue':pilot.due_at < m.now(),
        'submissions':[{
            'id':submission.id,'revision':submission.revision,'summary':submission.summary,
            'results':submission.results,'review':submission.review,
            'eligible_for_acceptance':pilots.can_accept(submission.results),
            'attachments':attachments.get(submission.id,[]),
        } for submission in submissions],
    }
    return state


@router.get('/api/chats/{cid}/pilot')
def read_pilot(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    return pilot_out(db,deal,active_pilot(db,deal),u)


@router.post('/api/chats/{cid}/pilot/start')
def start_pilot(cid:str,body:s.PilotStart,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if deal.customer_id != u.id:
        raise HTTPException(403,'Пилот запускает заказчик')
    previous = active_pilot(db,deal)
    if previous:
        if previous.terms_version != body.terms_version:
            raise HTTPException(409,'Пилот привязан к другой версии условий')
        return pilot_out(db,deal,previous,u)
    versions = deal_versions(db,deal)
    if not deal_policy.allowed(deal.status,'in_progress') or not versions or versions[0].version != body.terms_version:
        raise HTTPException(409,'Согласуйте текущую версию условий перед запуском')
    approved = set(db.scalars(select(m.DealApproval.user_id).where(
        m.DealApproval.deal_id == deal.id,m.DealApproval.version == body.terms_version,
    )))
    if approved != {deal.customer_id,deal.provider_id}:
        raise HTTPException(409,'Нужны согласия двух участников')
    terms = versions[0].content
    talent = terms['price_rub'] == 0
    if not talent:
        payment = db.get(m.PilotSettlement, deal.id)
        if not payment or payment.status != 'funded' or payment.terms_version != body.terms_version:
            raise HTTPException(409, 'Запуск доступен после подтверждения оплаты этой версии пилота.')
    if talent:
        db.execute(update(m.User).where(m.User.id == deal.provider_id).values(name=m.User.name))
        provider = db.get(m.User,deal.provider_id,populate_existing=True)
        if provider.profile.get('kind') != 'talent' or not provider.profile.get('free_poc'):
            raise HTTPException(409,'Бесплатный PoC доступен команде Talent с действующим согласием на бесплатный пилот')
        if terms['duration_days'] > 14 or terms.get('data_mode') not in ('synthetic','deidentified'):
            raise HTTPException(409,'Для Talent согласуйте срок до 14 дней и режим синтетических или обезличенных данных')
        if db.get(m.ActiveTalentPilot,deal.provider_id):
            raise HTTPException(409,'У команды уже есть активный бесплатный пилот')
    started = m.now()
    pilot = m.Pilot(deal_id=deal.id,terms_version=body.terms_version,talent=talent,
                    started_at=started,due_at=started+timedelta(days=terms['duration_days']))
    db.add(pilot)
    db.flush()
    if talent:
        db.add(m.ActiveTalentPilot(provider_id=deal.provider_id,pilot_id=pilot.id))
    deal.status = 'in_progress'
    db.commit()
    return pilot_out(db,deal,pilot,u)


def require_pilot(db,deal):
    pilot = active_pilot(db,deal)
    if not pilot:
        raise HTTPException(404,'Пилот не запущен')
    return pilot


def decode_pilot_attachments(measurements):
    files = []
    total = 0
    for measurement in measurements:
        attachment = measurement.attachment
        if attachment is None:
            continue
        if any(ord(char)<32 or char in '/\\' for char in attachment.name):
            raise HTTPException(422,'Недопустимое имя файла доказательства')
        contents = private_files.decode_file(attachment.file_base64,attachment.media_type)
        total += len(contents)
        if total > PILOT_ATTACHMENT_LIMIT:
            raise HTTPException(413,'На одну сдачу можно приложить до 5 МиБ')
        files.append(m.PilotEvidenceAttachment(
            metric_index=measurement.metric_index,name=attachment.name,media_type=attachment.media_type,
            size=len(contents),checksum=sha256(contents).hexdigest(),contents=contents,
        ))
    return files


def attachment_signature(files):
    return sorted((file.metric_index,file.name,file.media_type,file.checksum) for file in files)


@router.post('/api/chats/{cid}/pilot/submit')
async def submit_pilot(cid:str,request:Request,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    if deal.provider_id != u.id:
        raise HTTPException(403,'Результат сдаёт исполнитель')
    raw = await private_files.bounded_json_body(request,PILOT_BODY_LIMIT)
    try:
        body = s.PilotSubmission.model_validate_json(raw)
    except ValidationError as error:
        raise HTTPException(422,'Проверьте результаты измерений и приложенные файлы') from error
    files = decode_pilot_attachments(body.measurements)
    deal = chat_deal(db,u,cid,write=True)
    pilot = require_pilot(db,deal)
    terms = db.get(m.DealVersion,(deal.id,pilot.terms_version)).content
    try:
        results = pilots.evaluate_measurements(terms['metrics'],body.measurements)
    except ValueError as error:
        raise HTTPException(422,str(error)) from error
    submissions = pilot_submissions(db,pilot)
    current = submissions[0] if submissions else None
    revision = current.revision if current else 0
    if (pilot.status == 'review' and current and revision == body.base_revision+1
            and current.summary == body.summary and current.results == results):
        previous = db.scalars(select(m.PilotEvidenceAttachment).where(
            m.PilotEvidenceAttachment.submission_id == current.id
        ))
        if attachment_signature(previous) == attachment_signature(files):
            return pilot_out(db,deal,pilot,u)
    if pilot.status != 'in_progress' or revision != body.base_revision:
        raise HTTPException(409,'Результат уже обновился. Откройте актуальный пилот')
    if m.now() > pilot.due_at:
        raise HTTPException(409,'Срок сдачи пилота истёк')
    submission = m.PilotSubmission(pilot_id=pilot.id,revision=revision+1,summary=body.summary,results=results)
    db.add(submission)
    db.flush()
    for file in files:
        file.submission_id = submission.id
    db.add_all(files)
    deal.status = pilot.status = 'review'
    db.commit()
    return pilot_out(db,deal,pilot,u)


@router.get('/api/chats/{cid}/pilot/submissions/{submission_id}/evidence/{metric_index}')
def pilot_attachment(cid:str,submission_id:str,metric_index:int,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    pilot = require_pilot(db,deal)
    submission = db.get(m.PilotSubmission,submission_id)
    if not submission or submission.pilot_id != pilot.id:
        raise HTTPException(404,'Файл доказательства не найден')
    evidence_file = db.get(m.PilotEvidenceAttachment,(submission_id,metric_index))
    if not evidence_file:
        raise HTTPException(404,'Файл доказательства не найден')
    return private_files.download_file(evidence_file.contents,evidence_file.media_type,f'pilot-kpi-{metric_index+1}')


def release_talent_slot(db,deal,pilot):
    if pilot.talent:
        slot = db.get(m.ActiveTalentPilot,deal.provider_id)
        if slot and slot.pilot_id == pilot.id:
            db.delete(slot)


def open_pilot_dispute(db, deal, pilot, user, reason):
    if pilot.status == 'disputed':
        return pilot_out(db, deal, pilot, user)
    if pilot.status not in ('in_progress', 'review'):
        raise HTTPException(409, 'Спор можно открыть по действующему пилоту.')
    payment = db.get(m.PilotSettlement, deal.id)
    db.add(m.PilotDispute(pilot_id=pilot.id, opened_by=user.id, reason=reason))
    pilot.status = deal.status = 'disputed'
    if payment and payment.status == 'funded':
        payment.status = 'disputed'
        settlements.event(db, payment, user.id, 'disputed', note=reason)
    db.commit()
    return pilot_out(db, deal, pilot, user)


@router.post('/api/chats/{cid}/pilot/dispute')
def dispute_pilot(cid: str, body: s.DisputeRequest, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    deal = chat_deal(db, u, cid, write=True)
    pilot = require_pilot(db, deal)
    if pilot.talent:
        raise HTTPException(409, 'Для бесплатного пилота доступна приёмка, правки или отмена.')
    return open_pilot_dispute(db, deal, pilot, u, body.reason)


@router.post('/api/chats/{cid}/pilot/review')
def review_pilot(cid:str,body:s.PilotReview,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if deal.customer_id != u.id:
        raise HTTPException(403,'Результат проверяет заказчик')
    pilot = require_pilot(db,deal)
    submissions = pilot_submissions(db,pilot)
    latest = submissions[0] if submissions else None
    if not latest or latest.id != body.submission_id:
        raise HTTPException(409,'Проверьте последнюю сдачу результата')
    review = body.model_dump(exclude={'submission_id'})
    if latest.review == review:
        return pilot_out(db,deal,pilot,u)
    if pilot.status != 'review' or latest.review:
        raise HTTPException(409,'Результат уже обработан')
    if body.decision == 'accept' and (not body.evidence_reviewed or not pilots.can_accept(latest.results)):
        raise HTTPException(409,'Для приёмки проверьте, что замеры подтверждены и согласованный результат достигнут')
    if body.decision == 'changes' and sum((item.review or {}).get('decision') == 'changes' for item in submissions) >= 2:
        raise HTTPException(409, 'Два раунда правок исчерпаны. Примите результат или зафиксируйте разногласие.')
    latest.review = review
    if body.decision == 'reject' and not pilot.talent:
        return open_pilot_dispute(db, deal, pilot, u, body.comment)
    next_status = {'changes':'in_progress','reject':'rejected','accept':'accepted'}[body.decision]
    deal.status = pilot.status = next_status
    if next_status in ('accepted','rejected'):
        release_talent_slot(db,deal,pilot)
    if next_status == 'accepted':
        smart_dispatch.observe(db,deal,'completed')
        payment = db.get(m.PilotSettlement, deal.id)
        if payment and payment.status == 'funded':
            payment.status = 'release_pending'
            settlements.event(db, payment, u.id, 'release_pending')
            inbox.notify(db, deal.provider_id, deal.project_id, 'payment_release_pending', latest.id)
            if settlements.demo_enabled():
                payment.status = 'released'
                settlements.event(db,payment,u.id,'released',note='DEMO: no real funds')
        db.add_all(m.XPEvent(pilot_id=pilot.id,kind=kind,provider_id=deal.provider_id,points=points)
                   for kind, points in pilots.XP_AWARDS.items())
    db.commit()
    return pilot_out(db,deal,pilot,u)


@router.post('/api/chats/{cid}/pilot/cancel')
def cancel_pilot(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    pilot = require_pilot(db,deal)
    if pilot.status == 'cancelled':
        return pilot_out(db,deal,pilot,u)
    if not deal_policy.allowed(deal.status,'cancelled'):
        raise HTTPException(409,'Завершённый пилот нельзя отменить')
    if not pilot.talent:
        return open_pilot_dispute(db, deal, pilot, u, 'Запрошено завершение оплаченного пилота.')
    deal.status = pilot.status = 'cancelled'
    release_talent_slot(db,deal,pilot)
    db.commit()
    return pilot_out(db,deal,pilot,u)


@router.get('/api/me/xp')
def xp_history(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    events = db.scalars(select(m.XPEvent).where(m.XPEvent.provider_id == u.id)
                        .order_by(m.XPEvent.created_at.desc(),m.XPEvent.kind)).all()
    return {'total':sum(event.points for event in events), 'events':[{
        'pilot_id':event.pilot_id,'kind':event.kind,'points':event.points,'created_at':event.created_at.isoformat()+'Z',
    } for event in events]}
