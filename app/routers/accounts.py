from datetime import timedelta
import json
import logging
from secrets import compare_digest, token_urlsafe
from typing import Literal
from uuid import uuid4

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession
from starlette.concurrency import run_in_threadpool

from app import config, evidence, models as m, schemas as s
from app.db import get_db
from app.services import agreements, assessment, auth, avatars, oauth, password_reset, settlements
from app.services.auth import COOKIE, digest, get_user
from app.services.chat_state import read_attachment

router = APIRouter()
ph = PasswordHasher()
DUMMY_PASSWORD_HASH = ph.hash(token_urlsafe(32))
log = logging.getLogger('uvicorn.error')


def public_user(u, db):
    profile = {}
    if u.role == 'provider':
        profile = u.profile
    elif u.role == 'customer':
        business = db.get(m.BusinessProfile, u.id)
        if business:
            profile = {'company': business.company, 'industry': business.industry}
    result = {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'profile':profile,
              'can_review_evidence':evidence.can_review(u)}
    revision = db.scalar(select(m.UserAvatar.revision).where(m.UserAvatar.user_id == u.id))
    result['can_manage_settlements'] = settlements.operator(u)
    result['avatar_url'] = '/api/me/avatar?v='+revision if revision else None
    if u.role == 'provider':
        result['profile_completeness'] = assessment.provider_completeness(profile)
    return result


def login_session(u, request, response, db, *, cookie=None):
    cookie = cookie or auth.session_cookie(request)
    old=request.cookies.get(cookie)
    if old:
        sess=db.get(m.Session,digest(old))
        if sess: db.delete(sess)
    token=token_urlsafe(32)
    db.add(m.Session(token_hash=digest(token),user_id=u.id,expires=m.now()+timedelta(days=7)))
    db.commit(); response.set_cookie(cookie,token,httponly=True,secure=config.COOKIE_SECURE,samesite='lax',max_age=7*86400 if cookie == COOKIE else None,path='/')
    return public_user(u, db)


@router.get(agreements.URL, response_class=PlainTextResponse)
def user_agreement():
    document = agreements.published()
    if document is None:
        raise HTTPException(404, 'Пользовательское соглашение ещё не опубликовано.')
    return PlainTextResponse(document[1], headers={'Referrer-Policy': 'no-referrer'})


@router.post('/api/auth/register',status_code=201)
def register(body:s.Register,request:Request,response:Response,background:BackgroundTasks,db:DBSession=Depends(get_db)):
    auth.limit_attempts(request.client.host if request.client else '', 'register')
    if body.password != body.password_confirmation:
        raise HTTPException(422, 'Пароли не совпадают.')
    if not body.name.strip():
        raise HTTPException(422, 'Введите имя')
    version = agreements.version_for_registration(body.agreement_version)
    email = body.email.casefold().strip()
    if email in (config.EVIDENCE_REVIEWER_EMAILS | config.SETTLEMENT_OPERATOR_EMAILS) or email.endswith(oauth.ALIAS_SUFFIX):
        raise HTTPException(409,'Этот адрес зарезервирован')
    u=m.User(name=body.name.strip(),email=email,password_hash=ph.hash(body.password),profile={})
    db.add(u)
    try:
        db.flush()
        agreements.record(db, u.id, version)
        result = login_session(u, request, response, db)
        if password_reset.enabled():
            background.add_task(password_reset.welcome, email)
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Аккаунт уже существует')


@router.post('/api/auth/login')
def login(body:s.Login,request:Request,response:Response,db:DBSession=Depends(get_db)):
    auth.limit_attempts(request.client.host if request.client else '', 'login')
    u=db.scalar(select(m.User).where(m.User.email==body.email.casefold().strip()))
    try:
        if not ph.verify(u.password_hash if u else DUMMY_PASSWORD_HASH,body.password) or not u:
            raise HTTPException(401,'Неверный логин или пароль')
    except (VerificationError,InvalidHashError): raise HTTPException(401,'Неверный логин или пароль')
    # A reset that wins the race must also invalidate any concurrent old-password login.
    user_id, verified_hash = u.id, u.password_hash
    db.rollback()
    locked = db.scalar(update(m.User).where(m.User.id == user_id, m.User.password_hash == verified_hash)
                       .values(name=m.User.name).returning(m.User.id))
    if locked is None:
        raise HTTPException(401, 'Неверный логин или пароль')
    return login_session(db.get(m.User, user_id), request, response, db)


@router.post('/api/auth/password-reset/request', status_code=202)
def request_password_reset(body: s.PasswordResetRequest, request: Request, background: BackgroundTasks):
    auth.limit_attempts(request.client.host if request.client else '', 'password-reset-request')
    if not password_reset.enabled():
        raise HTTPException(503, 'Восстановление пароля по почте пока недоступно.')
    background.add_task(password_reset.issue, body.email.casefold().strip())
    return {'ok': True}


@router.post('/api/auth/password-reset/complete')
def complete_password_reset(body: s.PasswordResetComplete, request: Request, response: Response,
                            db: DBSession = Depends(get_db)):
    auth.limit_attempts(request.client.host if request.client else '', 'password-reset-complete')
    if body.password != body.password_confirmation:
        raise HTTPException(422, 'Пароли не совпадают.')
    if not password_reset.complete(db, body.token, body.password, body.email):
        raise HTTPException(422, 'Временный пароль недействителен или истёк. Запросите новое письмо.')
    response.delete_cookie(auth.session_cookie(request), path='/', secure=config.COOKIE_SECURE, httponly=True, samesite='lax')
    return {'ok': True}


@router.post('/api/auth/oauth/{provider}/start')
def oauth_start(provider: Literal['yandex', 'vk'], request: Request, response: Response,
                db: DBSession = Depends(get_db), body: s.AgreementChoice | None = None):
    if provider not in oauth.enabled():
        raise HTTPException(404, 'Этот способ входа ещё не подключён.')
    if str(request.base_url).rstrip('/') != oauth.origin():
        raise HTTPException(400, 'Откройте BizIT по адресу, указанному в настройках входа.')
    auth.limit_attempts(request.client.host if request.client else '', 'oauth')
    version = agreements.version_for_registration(body.agreement_version) if body and body.agreement_version else None
    state, verifier = token_urlsafe(32), token_urlsafe(48)
    state_hash = digest(state)
    now = m.now()
    db.execute(delete(m.OAuthFlow).where(m.OAuthFlow.expires <= now))
    db.add(m.OAuthFlow(state_hash=state_hash, provider=provider, verifier=verifier,
                       expires=now + timedelta(seconds=oauth.TTL)))
    if version is not None:
        db.flush()
        db.add(m.OAuthAgreement(state_hash=state_hash, version=version))
    db.commit()
    slot = request.headers.get('x-bizit-tab')
    auth.cookie_name(slot)
    binding = state + '.' + slot if slot else state
    response.set_cookie('bizit_oauth_' + provider, binding, max_age=oauth.TTL, httponly=True,
                        secure=config.COOKIE_SECURE, samesite='lax',
                        path=f'/api/auth/oauth/{provider}/callback')
    return {'url': oauth.authorize_url(provider, state, verifier)}


def oauth_result(provider, error=None):
    target = '/#oauth=' + error if error else '/'
    response = RedirectResponse(target, status_code=303, headers={'Referrer-Policy': 'no-referrer'})
    response.delete_cookie('bizit_oauth_' + provider, path=f'/api/auth/oauth/{provider}/callback',
                           secure=config.COOKIE_SECURE, httponly=True, samesite='lax')
    return response


@router.get('/api/auth/oauth/{provider}/callback')
def oauth_callback(provider: Literal['yandex', 'vk'], request: Request, db: DBSession = Depends(get_db)):
    if provider not in oauth.enabled():
        return oauth_result(provider, 'unavailable')
    data = request.query_params
    if provider == 'vk' and not data.get('code') and data.get('payload'):
        try:
            data = json.loads(data['payload'][:8192])
        except ValueError:
            return oauth_result(provider, 'expired')
        if not isinstance(data, dict):
            return oauth_result(provider, 'expired')
    state = data.get('state')
    cookie, _, slot = request.cookies.get('bizit_oauth_' + provider, '').partition('.')
    session_name = auth.cookie_name(slot or None)
    if not isinstance(state, str) or not state.isascii() or len(state) != 43 or not cookie.isascii() or not compare_digest(state, cookie):
        return oauth_result(provider, 'expired')
    state_hash = digest(state)
    verifier = db.scalar(update(m.OAuthFlow).where(
        m.OAuthFlow.state_hash == state_hash, m.OAuthFlow.provider == provider,
        m.OAuthFlow.expires > m.now(),
    ).values(expires=m.OAuthFlow.expires).returning(m.OAuthFlow.verifier))
    if not verifier:
        return oauth_result(provider, 'expired')
    agreement = db.get(m.OAuthAgreement, state_hash)
    accepted = agreement.version if agreement else None
    db.execute(delete(m.OAuthFlow).where(m.OAuthFlow.state_hash == state_hash))
    db.commit()
    code, device_id = data.get('code'), data.get('device_id')
    if not isinstance(code, str) or not 1 <= len(code) <= 4096:
        return oauth_result(provider, 'cancelled')
    if provider == 'vk' and (not isinstance(device_id, str) or not 1 <= len(device_id) <= 256):
        return oauth_result(provider, 'unavailable')
    try:
        subject, name, email = oauth.profile(provider, code, verifier, state, device_id)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        log.warning('oauth_provider=%s sign_in_failed', provider)
        return oauth_result(provider, 'unavailable')

    subject = digest(oauth.client_id(provider) + ':' + subject)
    identity_key = (provider, subject)
    identity = db.get(m.OAuthIdentity, identity_key)
    response = oauth_result(provider)
    if identity:
        login_session(db.get(m.User, identity.user_id), request, response, db, cookie=session_name)
        return response

    if not email:
        email = provider + '-' + subject + oauth.ALIAS_SUFFIX
    if email in (config.EVIDENCE_REVIEWER_EMAILS | config.SETTLEMENT_OPERATOR_EMAILS) or db.scalar(select(m.User.id).where(m.User.email == email)):
        return oauth_result(provider, 'email_exists')
    try:
        version = agreements.version_for_registration(accepted)
    except HTTPException:
        return oauth_result(provider, 'agreement_required')
    user = m.User(name=name, email=email, password_hash=DUMMY_PASSWORD_HASH, profile={})
    db.add(user)
    try:
        db.flush()
        db.add(m.OAuthIdentity(provider=provider, subject=subject, user_id=user.id))
        agreements.record(db, user.id, version)
        login_session(user, request, response, db, cookie=session_name)
    except IntegrityError:
        db.rollback()
        identity = db.get(m.OAuthIdentity, identity_key)
        if not identity:
            return oauth_result(provider, 'email_exists')
        login_session(db.get(m.User, identity.user_id), request, response, db, cookie=session_name)
    return response


@router.post('/api/auth/logout')
def logout(request:Request,response:Response,db:DBSession=Depends(get_db)):
    token=request.cookies.get(auth.session_cookie(request),''); sess=db.get(m.Session,digest(token)) if token else None
    if sess: db.delete(sess); db.commit()
    response.delete_cookie(auth.session_cookie(request),path='/'); return {'ok':True}


@router.get('/api/me')
def me(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)): return public_user(u, db)


@router.get('/api/me/avatar')
def get_avatar(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    avatar = db.get(m.UserAvatar, u.id)
    if not avatar:
        raise HTTPException(404, 'Фото профиля не задано')
    return Response(content=avatar.pixels, media_type='image/webp')


@router.put('/api/me/avatar')
async def put_avatar(request:Request,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    mime = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if mime not in avatars.FORMATS:
        raise HTTPException(415, 'Выберите JPG, PNG или WebP.')
    data = await read_attachment(request, avatars.MAX_BYTES)
    try:
        pixels = await run_in_threadpool(avatars.normalize, data, mime)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    db.execute(update(m.User).where(m.User.id == u.id).values(name=m.User.name))
    db.merge(m.UserAvatar(user_id=u.id, pixels=pixels, revision=str(uuid4())))
    db.commit()
    return public_user(u, db)


@router.delete('/api/me/avatar')
def delete_avatar(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    db.execute(delete(m.UserAvatar).where(m.UserAvatar.user_id == u.id))
    db.commit()
    return public_user(u, db)


@router.put('/api/me/role')
def role(body:s.Role,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    u.role=body.role; db.commit(); return public_user(u, db)


@router.put('/api/me/business-profile')
def business_profile(body:s.BusinessProfile,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'customer':
        raise HTTPException(403, 'Выберите роль заказчика')
    db.merge(m.BusinessProfile(user_id=u.id, **body.model_dump()))
    db.commit()
    return public_user(u, db)


@router.put('/api/me/provider-profile')
def provider_profile(body:s.ProviderProfile,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role!='provider': raise HTTPException(403,'Выберите роль исполнителя')
    u.profile=body.model_dump(); db.commit(); return public_user(u, db)
