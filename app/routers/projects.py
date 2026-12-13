import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app import evidence, models as m, schemas as s
from app.db import get_db
from app.services import ai_trace, assessment, context, inbox, interview, matching, matching_criteria, registry, reputation, solution_matching, smart_dispatch
from app.services.auth import digest, get_user
from app.services.chat_state import (
    lock_project, own_project, project_out, publication_out, snapshot_project, withdraw_publication,
)

router = APIRouter()


@router.get('/api/projects')
def projects(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'customer':
        return []
    results = db.execute(select(m.Project,m.ProjectPublication).outerjoin(m.ProjectPublication).where(m.Project.owner_id==u.id))
    return [{**project_out(p), 'publication':publication_out(publication,p) if publication else None}
            for p, publication in results]


@router.put('/api/projects/{pid}')
def edit_project(pid:str,body:s.Passport,version:int|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    lock_project(db, p)
    if version is not None and version != p.version:
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    if p.status!='draft': raise HTTPException(409,'Откройте новую редакцию подтверждённой задачи')
    p.passport=context.edited_passport(body, p.passport); p.version+=1
    chat = db.get(m.Chat, p.chat_id)
    chat.context = context.manual_passport(p.passport, chat.context)
    db.commit(); return project_out(p)


@router.post('/api/projects/{pid}/hypothesis')
def select_hypothesis(pid: str, body: s.HypothesisSelection, u: m.User = Depends(get_user),
                      db: DBSession = Depends(get_db)):
    project = own_project(db, u, pid)
    lock_project(db, project)
    if project.status != 'draft' or project.version != body.version:
        raise HTTPException(409, 'Обновите черновик паспорта перед выбором гипотезы.')
    if body.number > len(project.passport.get('testable_hypotheses', [])):
        raise HTTPException(422, 'Выберите одну из гипотез паспорта.')
    chat = db.get(m.Chat, project.chat_id)
    if 'testable_hypotheses' in chat.context.get('conflicts', {}):
        raise HTTPException(409, 'Сначала разрешите расхождение в списке гипотез.')
    if project.passport.get('selected_hypothesis') != body.number:
        project.passport = {**project.passport, 'selected_hypothesis': body.number}
        project.version += 1
        chat.context = {**chat.context, 'passport': project.passport,
                        'field_sources': {**chat.context.get('field_sources', {}), 'selected_hypothesis': 'manual'}}
        db.commit()
    return project_out(project)


@router.post('/api/projects/{pid}/confirm')
def confirm(pid:str,version:int|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    lock_project(db, p)
    if version != p.version and (version is not None or (p.status == 'draft' and db.scalar(
        select(m.ProjectVersion.project_id).where(m.ProjectVersion.project_id == p.id).limit(1)
    ))):
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    chat = db.get(m.Chat, p.chat_id)
    if chat.context.get('conflicts'):
        raise HTTPException(409, 'Проверьте расхождения и сохраните паспорт вручную')
    missing = assessment.passport_gaps(p.passport, require_hypothesis=chat.context.get('require_hypothesis', False))
    if missing: raise HTTPException(422,'Не заполнены: '+', '.join(missing))
    snapshot_project(db, p)
    p.status='confirmed'; db.commit(); return project_out(p)


@router.post('/api/projects/{pid}/revise')
def revise(pid:str,body:s.ProjectRevision,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db, p)
    if p.status == 'draft' and p.version == body.version + 1 and db.get(m.ProjectVersion, (pid, body.version)):
        return project_out(p)
    if p.status != 'confirmed' or p.version != body.version:
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    snapshot_project(db, p)
    withdraw_publication(db, p)
    p.version += 1
    p.status = 'draft'
    db.commit()
    return project_out(p)


@router.get('/api/projects/{pid}/versions')
def project_versions(pid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    versions = db.scalars(select(m.ProjectVersion).where(
        m.ProjectVersion.project_id == p.id
    ).order_by(m.ProjectVersion.version.desc())).all()
    return [{'version':v.version,'passport':v.passport} for v in versions]


@router.post('/api/projects/{pid}/publish')
def publish_project(pid:str,body:s.ProjectPublication,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db,p)
    if p.status != 'confirmed' or p.version != body.version:
        raise HTTPException(409,'Подтвердите текущую версию задачи')
    publication = db.get(m.ProjectPublication,pid)
    if publication:
        if (publication.title,publication.summary) != (body.title,body.summary):
            raise HTTPException(409,'Снимите задачу с публикации, чтобы изменить объявление')
        return publication_out(publication,p)
    publication = m.ProjectPublication(project_id=pid,**body.model_dump())
    db.add(publication)
    db.flush()
    view = publication_out(publication, p)
    matches, _ = evaluate_matches(db, p, 'balanced')
    for candidate in matches['top']:
        inbox.notify(db, candidate['id'], p.id, 'new_order', view['publication_id'])
    db.commit()
    return view


@router.post('/api/projects/{pid}/unpublish')
def unpublish_project(pid:str,body:s.PublicationConsent,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db,p)
    if p.version != body.version:
        raise HTTPException(409,'Версия задачи изменилась. Обновите чат.')
    publication = db.get(m.ProjectPublication,pid)
    if publication and publication_out(publication,p)['publication_id'] != body.publication_id:
        raise HTTPException(409,'Публикация изменилась. Обновите чат.')
    withdraw_publication(db,p)
    db.commit()
    return {'ok':True}


@router.get('/api/opportunities')
def opportunities(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    profile = dict(u.profile,id=u.id,name=u.name)
    evidence.scoring_inputs(db,[profile])
    active = {deal.project_id: deal.status for deal in db.scalars(
        select(m.Deal).where(m.Deal.provider_id == u.id, m.Deal.status.not_in(('cancelled','declined')))
    )}
    results = db.execute(select(m.ProjectPublication,m.Project).join(m.Project).where(
        m.Project.owner_id != u.id, m.Project.status == 'confirmed',
        m.ProjectPublication.version == m.Project.version,
    ).order_by(m.ProjectPublication.created_at.desc(),m.Project.id))
    cards = []
    for publication, project in results:
        match = matching.assess(project.passport,profile,'balanced')
        if not match['failed']:
            cards.append({
                **publication_out(publication,project), 'unknown':list(dict.fromkeys(
                    'Условия выполнения' if label.startswith('Требование ') else label for label in match['unknown']
                )),
                'score':match['score'], 'score_max':match['score_max'],
                'engagement':active.get(project.id),
            })
    return sorted(cards,key=lambda item:(bool(item['unknown']),-item['score'],-item['score_max']))


def evaluate_matches(db, p, priority, *, allow_draft=False):
    if not allow_draft and p.status!='confirmed': raise HTTPException(409,'Подтвердите задачу')
    rows = db.execute(select(m.User.id, m.User.name, m.User.profile)
                      .where(m.User.role == 'provider', m.User.id != p.owner_id).order_by(m.User.id))
    profiles = [dict(profile, id=user_id, name=name) for user_id, name, profile in rows if profile]
    smart_dispatch.enrich(db,profiles)
    outcome = matching.evaluate(p.passport, profiles, priority, enrich=lambda selected: evidence.scoring_inputs(db, selected), summarize_excluded=True)
    # Rank the entire eligible pool, not only the old TOP-3.
    eligible = [matching.assess(p.passport, profile, priority) for profile in profiles]
    outcome['top'] = smart_dispatch.attach(p.passport, [c for c in eligible if not c['failed'] and not c['unknown']], profiles, priority)[:3]
    outcome['needs_clarification'] = smart_dispatch.attach(p.passport, outcome['needs_clarification'], profiles, priority)
    outcome['dispatch_model_version'] = smart_dispatch.VERSION
    return outcome, profiles


def match_view(db, p, outcome):
    return {
        **outcome, 'project_version':p.version,
        'excluded':len(outcome['excluded']),
        'registry_candidates':registry.search(db, passport=p.passport)[:5],
    }


@router.get('/api/projects/{pid}/matches')
def matches(pid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    outcome, _ = evaluate_matches(db,p,'balanced')
    return outcome['top']


@router.post('/api/projects/{pid}/matches',status_code=201)
def run_matching(pid:str,body:s.MatchRequest,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db,p)
    if p.version != body.version:
        raise HTTPException(409,'Версия паспорта изменилась. Обновите чат.')
    outcome, profiles = evaluate_matches(db,p,body.priority)
    view = match_view(db,p,outcome)
    candidates = [*view['top'], *view['needs_clarification']]
    ratings = reputation.ratings_by_provider(db, [candidate['id'] for candidate in candidates])
    for candidate in candidates:
        candidate['reputation'] = ratings.get(candidate['id'], {'score': None, 'reviews': 0})
    fingerprints = {p['id']: digest(json.dumps(p,ensure_ascii=False,sort_keys=True)) for p in profiles}
    run = m.MatchRun(project_id=p.id,project_version=p.version,result={
        **outcome,'profile_fingerprints':fingerprints, 'criteria_catalog': matching_criteria.snapshot(),
        'registry_ids':[card['id'] for card in view['registry_candidates']],
    })
    db.add(run)
    db.commit()
    return {**view,'id':run.id}


@router.get('/api/registry')
def regional_registry(q:str=Query(default='',max_length=120),offset:int=Query(default=0,ge=0),
                      u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    cards = registry.search(db, q)
    return {'total':len(cards), 'items':cards[offset:offset+20]}


def quick_candidates(db, p, priority='balanced', *, order_intake=False):
    """One candidate pool for displayed results and offer creation."""
    rows = db.execute(select(m.User.id, m.User.name, m.User.profile)
                      .where(m.User.role == 'provider', m.User.id != p.owner_id).order_by(m.User.id))
    profiles = [dict(profile, id=uid, name=name) for uid, name, profile in rows if profile]
    evidence.scoring_inputs(db, profiles)
    if order_intake:
        ranked = solution_matching.registered({**p.passport, 'requirements': []}, profiles)
    else:
        smart_dispatch.enrich(db, profiles)
        ranked = smart_dispatch.attach(p.passport, solution_matching.registered(p.passport, profiles), profiles, priority)
    attempted = {d.provider_id for d in db.scalars(select(m.Deal).where(m.Deal.project_id==p.id)) if d.terms.get('version')==p.version}
    ranked = [c for c in ranked if c['id'] not in attempted]
    from app.services import settlements
    if not order_intake and settlements.demo_enabled() and p.passport.get('budget_rub') is not None and p.passport.get('deadline_days') is not None:
        from app.routers import dispatch_demo
        # Keep the same strict availability rules as dispatch_next, but retain richer discovery metadata.
        _, _, eligible = dispatch_demo.eligible_candidates(db,p,priority,allow_draft=True)
        by_id = {c['id']:c for c in ranked}
        ranked = [{**by_id.get(c['id'],{}), **c} for c in eligible]
    return profiles, ranked


def quick_recommendation(db, p, chat, priority='balanced'):
    """Server-owned recommendation; no model-supplied company identity."""
    passport = p.passport
    result = {'project_version': p.version, 'effects': passport.get('hypotheses', []),
              'goal': passport.get('goal'), 'route': passport.get('route', 'unknown'),
              'budget_rub': passport.get('budget_rub'), 'deadline_days': passport.get('deadline_days'),
              'candidate': None, 'status': 'no_match', 'reason': None, 'deal': None, 'can_request': False}
    active = db.scalar(select(m.Deal).where(m.Deal.project_id==p.id,m.Deal.status.not_in(('declined','cancelled'))).limit(1))
    if active:
        provider=db.get(m.User,active.provider_id)
        name=active.terms.get('provider_name') or (provider.name if provider else 'Исполнитель')
        return {**result,'status':'assigned','candidate':{'id':active.provider_id,'name':name},
                'deal':{'id':active.id,'status':active.status,'chat_id':active.chat_id}}
    closed = list(db.scalars(select(m.Deal).where(m.Deal.project_id==p.id, m.Deal.status.in_(('declined','cancelled')))))
    result['closed_offers'] = [{'provider_name': d.terms.get('provider_name') or 'Исполнитель', 'status':d.status} for d in closed if d.terms.get('version')==p.version]
    if any(d.terms.get('customer_declined') and d.terms.get('version') == p.version for d in closed):
        result['customer_declined'] = True
    if chat.context.get('conflicts'):
        return {**result, 'reason': 'Есть противоречивые сведения о задаче.'}
    order_intake = chat.context.get('order_intake', False)
    profiles, ranked = quick_candidates(db,p,priority,order_intake=order_intake)
    if order_intake:
        if ranked:
            return {**result, 'candidate':ranked[0], 'status':'recommended', 'can_request':interview.order_ready(passport)}
        return {**result, 'reason':'Подходящего исполнителя пока нет. Можете уточнить задачу в чате.'}
    catalog = solution_matching.regional(db, passport)
    result['search'] = {'registered_profiles':len(profiles), 'registered_matches':len(ranked), 'registry_matches':len(catalog)}
    if ranked:
        candidate = ranked[0]
        ready = all(passport.get(k) for k in ('industry','process','pain','goal','skills')) and passport.get('budget_rub') is not None and passport.get('deadline_days') is not None
        return {**result, 'candidate': candidate, 'status': 'provisional' if candidate['unknown'] else 'recommended', 'can_request': bool(ready and not candidate['unknown'] and not candidate['failed'])}
    if catalog:
        return {**result, 'candidate': catalog[0], 'status': 'registry_only',
                'reason': 'Компания из регионального реестра. Участие, цена и сроки не подтверждены.'}
    return {**result, 'reason': 'Нет исполнителя, подходящего по известным обязательным условиям.'}


def recommendation_text(result):
    candidate=result.get('candidate')
    status=result['status']
    if not candidate:
        return result['reason'] or 'Подходящий исполнитель пока не найден.'
    if status=='assigned':
        return f"Заявка связана с компанией «{candidate['name']}». Статус можно проверить в сделках."
    if status=='registry_only':
        return f"В региональном реестре найдена компания «{candidate['name']}». Она не является подтверждённым исполнителем на портале; отправить заявку через BizIT пока нельзя."
    text=f"{'Рекомендую' if status=='recommended' else 'Предварительно подходит'} компанию «{candidate['name']}»."
    if result['can_request']:
        return text+' Можно отправить ей заявку; компания сможет принять или отклонить её. Цена и сроки требуют согласования.'
    return text+' Перед отправкой заявки необходимо уточнить условия.'


@router.get('/api/projects/{pid}/recommendation')
def recommendation(pid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    p = own_project(db, u, pid)
    chat = db.get(m.Chat, p.chat_id)
    if not chat.context.get('quick_diagnostic') or chat.context.get('interview', {}).get('outcome') != 'recommendation':
        raise HTTPException(409, 'Диагностика ещё не завершена')
    value=quick_recommendation(db,p,chat)
    ai_trace.record('recommendation', chat_id=p.chat_id, project_id=p.id, result=value)
    return value


@router.post('/api/projects/{pid}/request-offer',status_code=201)
def request_offer(pid:str,body:s.MatchRequest,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    """Explicit consent to a displayed candidate, not a binding assignment or quote."""
    from app.routers import deals
    p=own_project(db,u,pid);lock_project(db,p)
    if p.version!=body.version: raise HTTPException(409,'Версия задачи изменилась')
    chat=db.get(m.Chat,p.chat_id)
    if not chat.context.get('quick_diagnostic') or chat.context.get('interview',{}).get('outcome')!='recommendation' or chat.context.get('conflicts'):
        raise HTTPException(409,'Сначала завершите диагностику')
    prior=db.scalar(select(m.Deal).where(m.Deal.project_id==p.id,m.Deal.status.not_in(('declined','cancelled'))).limit(1))
    if prior:
        if (prior.terms.get('quick_offer') or prior.terms.get('demo_dispatch')) and prior.terms.get('version')==p.version:
            if body.candidate_id and prior.provider_id!=body.candidate_id: raise HTTPException(409,'По задаче уже отправлена заявка другой компании')
            return deals.deal_out(prior)
        raise HTTPException(409,'По этой задаче уже есть сделка')
    passport=p.passport
    order_intake = chat.context.get('order_intake', False)
    if not order_intake and (not all(passport.get(k) for k in ('industry','process','pain','goal','skills'))
                             or passport.get('budget_rub') is None or passport.get('deadline_days') is None):
        raise HTTPException(422,'Для запроса предложения нужны задача, бюджет и срок. Уточните эти сведения в чате.')
    result=quick_recommendation(db,p,chat,body.priority)
    if not result['can_request']: raise HTTPException(409,'Нет подходящего зарегистрированного исполнителя с известными заявленными условиями.')
    target=result['candidate']
    if body.candidate_id and target['id']!=body.candidate_id:
        raise HTTPException(409,'Рекомендация изменилась. Обновите карточку и подтвердите нового исполнителя.')
    from app.services import settlements
    if not order_intake and settlements.demo_enabled():
        from app.routers import dispatch_demo
        snapshot_project(db,p);p.status='confirmed'
        selected,deal,_,_,_=dispatch_demo.dispatch_next(db,p,body.priority, expected_provider_id=target['id'])
        if not deal: raise HTTPException(409,'Нет доступного учебного исполнителя.')
        return deal
    snapshot_project(db,p);p.status='confirmed'
    provider=db.get(m.User,target['id'])
    fields = ('industry','process','pain','goal','skills','budget_rub','deadline_days','success_check')
    summary = {k:passport.get(k) for k in fields}
    return deals.start_deal(db,p,provider,'invited',{
        'passport':summary, 'provider_name':target['name'], 'priority':body.priority, 'quick_offer':True,
        **({'order_intake':True} if order_intake else {}),
    })
