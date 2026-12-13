"""Local-only, two-account scenario built on existing deal and pilot APIs."""
from pathlib import Path
from typing import Literal
from secrets import compare_digest
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app import models as m, schemas as s, config
from app.db import get_db
from app.services import smart_dispatch, settlements, solution_matching, matching
from app.services.auth import get_user
from app.services.chat_state import snapshot_project, lock_project
from app.routers import projects, deals, accounts

def available(db, provider_id):
    provider=db.get(m.User,provider_id)
    if not provider: return False
    item=smart_dispatch.DEMO_MARKET.get(provider.email.split('@')[0],{})
    if not provider.email.endswith('@example.test') or not item: return False
    used=db.scalar(select(func.count()).select_from(m.Deal).where(m.Deal.provider_id==provider_id,m.Deal.status.in_(('negotiation','agreed','in_progress','review','disputed'))))
    return used < item.get('free_slots',1)


def eligible_candidates(db,p,priority,*,allow_draft=False):
    outcome,profiles=projects.evaluate_matches(db,p,priority,allow_draft=allow_draft)
    attempted={d.provider_id for d in db.scalars(select(m.Deal).where(m.Deal.project_id==p.id))}
    candidates=[]
    for profile in profiles:
        c=matching.assess(p.passport,profile,priority)
        if not c['failed'] and not c['unknown'] and (c['price_min_rub'] or p.passport.get('budget_rub') == 0) and c['id'] not in attempted and available(db,c['id']): candidates.append(c)
    return outcome,profiles,smart_dispatch.attach(p.passport,candidates,profiles,priority)


def dispatch_next(db,p,priority,*,expected_provider_id=None):
    outcome,profiles,candidates=eligible_candidates(db,p,priority)
    selected=candidates[0] if candidates else None
    if expected_provider_id and (not selected or selected['id']!=expected_provider_id):
        raise HTTPException(409,'Рекомендация изменилась. Обновите карточку.')
    catalog=solution_matching.regional(db,p.passport)
    db.add(m.MatchRun(project_id=p.id,project_version=p.version,result={**outcome,'dispatch_candidates':candidates,'registry_candidates':catalog,'demo':True}))
    if not selected:
        chat=db.get(m.Chat,p.chat_id)
        chat.context={**chat.context,'demo_dispatch_status':'no_match'}
        db.commit()
        return None,None,catalog,profiles,candidates
    provider=db.get(m.User,selected['id'])
    deal=deals.start_deal(db,p,provider,'invited',{'passport':{k:p.passport[k] for k in ('industry','process','pain','goal','skills','budget_rub','deadline_days')},'provider_name':provider.name,'priority':priority,'demo_dispatch':True})
    return selected,deal,catalog,profiles,candidates


