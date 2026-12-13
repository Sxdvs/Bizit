"""Authenticated preview/confirmation; site claims are not verified company ownership."""
from datetime import timedelta
from uuid import uuid4
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app import models as m, config
from app.db import get_db
from app.services import auth, company_info as ci, file_queue, provider_site, registry
from app.routers.accounts import public_user
router=APIRouter()
FIELDS={'company':160,'website_url':2048,'inn':12,'legal_name':300,'ogrn':15,'kpp':9,'address':300,'okved':20,'status':30,'description':500,'region':2}
class Query(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    inn:str=Field('',max_length=12)
    website_url:str=Field('',max_length=2048)
    region:str=Field('',pattern=r'^([0-9]{2})?$')
class Save(BaseModel):
    model_config=ConfigDict(extra='forbid')
    details:dict[str,str]=Field(max_length=11)
    revision:str|None=Field(None,max_length=36)
    use_logo:bool=False

def role(u):
    if u.role not in ('customer','provider'): raise HTTPException(403,'Выберите роль')
    return u.role

def get_record(db,u,create=False):
    r=db.get(m.CompanyIdentity,(u.id,role(u)))
    if r is None and create:
        r=m.CompanyIdentity(user_id=u.id,role=u.role,details={},sources={},draft={});db.add(r)
    return r

def initial(db,u):
    if u.role=='provider': return {k:u.profile[k] for k in ('company','website_url') if u.profile.get(k)}
    b=db.get(m.BusinessProfile,u.id); return {'company':b.company} if b and b.company else {}

def validated(fields):
    if any(k not in FIELDS or len(v)>FIELDS[k] for k,v in fields.items()): raise HTTPException(422,'Недопустимое поле или длина')
    fields={k:v.strip() for k,v in fields.items() if v.strip()}
    if fields.get('inn') and not ci.valid_inn(fields['inn']): raise HTTPException(422,'Проверьте контрольные цифры ИНН')
    if fields.get('region') and (len(fields['region'])!=2 or not fields['region'].isascii() or not fields['region'].isdigit()): raise HTTPException(422,'Код региона — две цифры')
    if fields.get('website_url'):
        try: provider_site.destination(fields['website_url'])
        except ValueError as e: raise HTTPException(422,str(e)) from e
    return fields

@router.get('/api/me/company')
def get_company(u:m.User=Depends(auth.get_user),db:Session=Depends(get_db)):
    r=get_record(db,u); values={**(r.details if r else {}),**initial(db,u)}
    return {'details':values,'sources':{k:v for k,v in r.sources.items() if r.details.get(k)==values.get(k)} if r else {},'dadata_configured':bool(config.DADATA_API_KEY)}

@router.post('/api/me/company/preview')
async def preview(body:Query,request:Request,u:m.User=Depends(auth.get_user),db:Session=Depends(get_db)):
    auth.limit_attempts(request.client.host if request.client else '', 'company-preview'); who=u.id; current_role=role(u)
    fields=validated(body.model_dump()); inn=fields.get('inn'); url=fields.get('website_url')
    if not inn and not url: raise HTTPException(422,'Укажите ИНН или HTTPS-сайт')
    catalog=[]
    if inn:
        catalog=[registry.public_card(x) for x in db.scalars(select(m.RegistryCandidate)) if str(x.card.get('inn') or '').strip()==inn]
    db.rollback(); found={}; sources={}; warnings=[]; logo=None
    def add(data,source):
        for k,v in data.items():
            if k not in found and v: found[k]=v;sources[k]=source
    if inn:
        if config.DADATA_API_KEY:
            try:
                result=await file_queue.for_request(request).run(ci.dadata,inn)
                if result: add(result,'DaData')
                else: warnings.append('Однозначная запись по ИНН не найдена в DaData.')
            except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError): warnings.append('Реестр DaData недоступен. Проверьте ключ и лимит.')
        if len(catalog)==1:
            add({'inn':inn,'company':ci.clean(catalog[0].get('name')),'description':ci.clean(catalog[0].get('description'),500)},'Региональный каталог (не проверен)')
        if not found: warnings.append('Нет сведений по ИНН. Можно заполнить вручную или указать сайт.')
        add({'inn':inn, 'region':fields.get('region')},'Введено пользователем')
    if url:
        try:
            result,logo=await file_queue.for_request(request).run(ci.website,url)
            if inn and result.get('inn') and result['inn']!=inn:
                warnings.append('ИНН сайта не совпадает с введённым. Сведения сайта не применены.'); logo=None
            else: add(result,'Сайт: '+result['website_url'])
        except ValueError as e: warnings.append(str(e));add({'website_url':url},'Введено пользователем')
    db.execute(update(m.User).where(m.User.id==who).values(name=m.User.name)); u=db.get(m.User,who,populate_existing=True)
    if not u or u.role!=current_role: raise HTTPException(409,'Роль изменилась')
    r=get_record(db,u,True); revision=str(uuid4());r.draft={'revision':revision,'expires':(m.now()+timedelta(minutes=30)).isoformat(),'details':found,'sources':sources};r.draft_logo=logo;db.commit()
    return {'revision':revision,'details':found,'sources':sources,'warnings':warnings,'logo_url':'/api/me/company/logo?v='+revision if logo else None}

@router.get('/api/me/company/logo')
def logo(v:str,u:m.User=Depends(auth.get_user),db:Session=Depends(get_db)):
    r=get_record(db,u)
    if not r or r.draft.get('revision')!=v or r.draft.get('expires','')<=m.now().isoformat() or not r.draft_logo: raise HTTPException(404,'Логотип не найден')
    return Response(r.draft_logo,media_type='image/webp')

@router.put('/api/me/company')
def save(body:Save,u:m.User=Depends(auth.get_user),db:Session=Depends(get_db)):
    values=validated(body.details);who=u.id;current_role=role(u)
    db.execute(update(m.User).where(m.User.id==who).values(name=m.User.name));u=db.get(m.User,who,populate_existing=True)
    if not u or u.role!=current_role: raise HTTPException(409,'Роль изменилась')
    r=get_record(db,u,True);draft=r.draft or {}
    if body.revision and (draft.get('revision')!=body.revision or draft.get('expires','')<=m.now().isoformat()): raise HTTPException(409,'Предпросмотр устарел')
    if body.revision and any(src == 'ФНС · публичный поиск' for src in draft.get('sources',{}).values()):
        raise HTTPException(409,'Предпросмотр устарел. Получите сведения заново.')
    r.sources={k:(draft.get('sources',{}).get(k,'Введено пользователем') if body.revision and draft.get('details',{}).get(k)==v else r.sources.get(k,'Введено пользователем') if r.details.get(k)==v else 'Введено пользователем') for k,v in values.items()}
    for k,src in list(r.sources.items()):
        if src not in ('DaData','ФНС · публичный поиск'): continue
        # Preserve legacy provenance on saved records only while identifiers match.
        prior = draft.get('details',{}) if body.revision and draft.get('details',{}).get(k)==values.get(k) and draft.get('sources',{}).get(k)==src else r.details
        if not values.get('inn') or prior.get('inn')!=values.get('inn') or (src.startswith('ФНС') and prior.get('region')!=values.get('region')):
            r.sources[k]='Введено пользователем; проверьте реквизиты'
    if r.details.get('website_url') and r.details.get('website_url')!=values.get('website_url'):
        r.sources={k:('Введено пользователем; проверьте источник' if src.startswith('Сайт:') and src!='Сайт: '+str(values.get('website_url')) else src) for k,src in r.sources.items()}
    r.details=values;r.updated_at=m.now()
    if u.role=='provider': u.profile={**u.profile,'company':values.get('company'),'website_url':values.get('website_url')}
    else:
        b=db.get(m.BusinessProfile,u.id)
        if b is None: b=m.BusinessProfile(user_id=u.id,industry='');db.add(b)
        b.company=values.get('company','')
    if body.use_logo:
        if not body.revision or not r.draft_logo or draft.get('details',{}).get('website_url')!=values.get('website_url'): raise HTTPException(422,'Сначала подтвердите сайт и логотип')
        db.merge(m.UserAvatar(user_id=u.id,pixels=r.draft_logo,revision=str(uuid4())))
    r.draft={};r.draft_logo=None;db.commit()
    return {'user':public_user(u,db),'details':r.details,'sources':r.sources}
