import asyncio
from datetime import timedelta
import json
import logging
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, or_, select, tuple_, update
from sqlalchemy.orm import Session as DBSession

from app import config, models as m, schemas as s
from app.db import SessionLocal, get_db
from app.routers.deals import active_pilot, brief_view, chat_deal, pilot_out, terms_for_viewer
from app.services import ai_routes, ai_trace, attachments, chat_files, context, file_queue, interview, llm, tts
from app.services.auth import digest, get_user
from app.services.chat_state import (
    chat_out, lock_chat, member, project_out, publication_out, read_attachment, visible_chat_kinds,
)

router = APIRouter()
speech_prefetches: dict[str, asyncio.Task] = {}
ORDER_INTAKE = {'quick_diagnostic': True, 'order_intake': True}
ORDER_FIELDS = {'industry','process','pain','goal','success_check','baseline','data','constraints',
                'budget_rub','deadline_days','skills'}


@router.get('/api/chats')
def chats(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    query = select(m.Chat).join(m.ChatMember).where(
        m.ChatMember.user_id == u.id, m.Chat.kind.in_(visible_chat_kinds(u.role)),
        or_(m.Chat.kind == 'project', m.Chat.owner_id == u.id)
    ).order_by(m.Chat.created_at.desc())
    return [chat_out(c) for c in db.scalars(query)]


def create_owned_chat(user, db, chat_id=None, *, structured=False, quick=False, intake=False):
    if user.role not in ('customer', 'provider'):
        raise HTTPException(409, 'Выберите роль на сайте')
    kind = 'diagnostic' if user.role == 'customer' else 'scoring'
    if chat_id:
        existing = db.get(m.Chat, chat_id)
        if existing:
            return member(db, user, chat_id)
    flags = (dict(ORDER_INTAKE) if intake else {'quick_diagnostic': True} if quick
             else {'require_hypothesis': True} if structured else {})
    chat = m.Chat(id=chat_id or str(uuid4()), owner_id=user.id, kind=kind,
                  title='Новая задача' if kind == 'diagnostic' else 'Профиль исполнителя',
                  context=flags if kind == 'diagnostic' else {})
    db.add(chat)
    db.flush()
    db.add(m.ChatMember(chat_id=chat.id, user_id=user.id))
    return chat


@router.post('/api/chats', status_code=201)
def create_chat(u: m.User = Depends(get_user), db: DBSession = Depends(get_db),
                structured: bool = False, quick: bool = False, intake: bool = False):
    chat = create_owned_chat(u, db, structured=structured, quick=quick, intake=intake)
    db.commit()
    return chat_out(chat)


@router.delete('/api/chats/{cid}', status_code=204)
def delete_chat(cid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    chat = member(db, u, cid)
    if chat.kind == 'project':
        raise HTTPException(409, 'Общий проектный чат нельзя удалить из AI-истории.')
    lock_chat(db, cid)
    chat = db.get(m.Chat, cid, populate_existing=True)
    if not chat or chat.kind not in visible_chat_kinds(u.role):
        raise HTTPException(404, 'Чат не найден')
    project = db.scalar(select(m.Project).where(m.Project.chat_id == cid))
    db.execute(delete(m.Message).where(m.Message.chat_id == cid))
    db.execute(delete(m.ChatMember).where(m.ChatMember.chat_id == cid))
    if project:
        # Older databases require a chat FK on a project. Move business state off the deleted ID.
        anchor = m.Chat(owner_id=u.id, kind='deleted', title='Связанная задача',
                        context={key: value for key, value in chat.context.items() if key != 'conversation'})
        db.add(anchor)
        db.flush()
        project.chat_id = anchor.id
        db.flush()
    db.delete(chat)
    db.commit()


@router.get('/api/chats/{cid}/messages')
def messages(
    cid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db),
    limit: int | None = Query(None, ge=1, le=100),
    before: str | None = Query(None, min_length=1, max_length=36),
    after: str | None = Query(None, max_length=36),
    include_panels: bool = False,
):
    chat = member(db, u, cid)
    result = {'chat': chat_out(chat)}
    query = select(m.Message, m.MessageFollowUp).outerjoin(m.MessageFollowUp).where(m.Message.chat_id == cid)
    order = (m.Message.created_at, m.Message.id)
    report_ids = set(chat.context.get('interview', {}).get('report_ids', ()))
    if limit is None and before is None and after is None:
        rows = db.execute(query.order_by(*order))
        result['messages'] = [message_out(message, u.id, follow_up, report_ids) for message, follow_up in rows]
        return result

    if before is not None and after is not None:
        raise HTTPException(422, 'Выберите одно направление загрузки')
    size = 50 if limit is None else limit
    if before or after:
        cursor = db.scalar(select(m.Message).where(m.Message.chat_id == cid, m.Message.id == (before or after)))
        if cursor is None:
            raise HTTPException(404, 'Сообщение не найдено')
        position = tuple_(*order)
        edge = tuple_(cursor.created_at, cursor.id)
        query = query.where(position > edge if after else position < edge)
    sort = order if after is not None else tuple(column.desc() for column in order)
    rows = db.execute(query.order_by(*sort).limit(size + 1)).all()
    page = rows[:size] if after is not None else reversed(rows[:size])
    result['messages'] = [message_out(message, u.id, follow_up, report_ids) for message, follow_up in page]
    result['has_more'] = len(rows) > size
    if before is None and after is None:
        result.update(chat_state(db, u, chat))
    if include_panels and chat.kind == 'project':
        deal = chat_deal(db, u, cid, chat=chat)
        result['panels'] = {
            'brief': brief_view(db, u, chat, deal),
            'terms': terms_for_viewer(db, u, deal),
            'pilot': pilot_out(db, deal, active_pilot(db, deal), u),
        }
    return result


def chat_state(db, user, chat):
    result = {'chat': chat_out(chat)}
    if chat.kind == 'diagnostic':
        project = db.scalar(select(m.Project).where(m.Project.chat_id == chat.id, m.Project.owner_id == user.id))
        if project is not None:
            publication = db.get(m.ProjectPublication, project.id)
            result['project'] = {**project_out(project),
                                 'publication': publication_out(publication, project) if publication else None}
    return result


@router.get('/api/chats/{cid}/state')
def read_chat_state(cid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    return chat_state(db, u, member(db, u, cid))


def message_out(message, user_id, follow_up=None, report_ids=()):
    return {'id': message.id, 'role': message.role, 'text': message.text,
            **({'follow_up':follow_up.content} if follow_up else {}),
            **({'passport_report':True} if message.id in report_ids else {}),
            'mine': message.author_id == user_id, 'created_at': message.created_at.isoformat() + 'Z'}


def lock_member(db, user, cid):
    # Take the account lock before the chat lock everywhere that reserves an external call.
    db.execute(update(m.User).where(m.User.id == user.id).values(name=m.User.name))
    db.refresh(user)
    lock_chat(db, cid)
    db.get(m.Chat, cid, populate_existing=True)
    return member(db, user, cid)


def charge_ai_call(db, user, model):
    if not llm.configured():
        raise HTTPException(503, 'AI не подключён. Проверьте локальные настройки.')
    usage = m.AIUsage(user_id=user.id, model=model, status='pending')
    db.add(usage)
    return usage


def record_ai_usage(usage, stats):
    usage.status = 'ok'
    for key in ('prompt_tokens', 'completion_tokens'):
        value = stats.get(key)
        setattr(usage, key, value if type(value) is int and 0 <= value <= 2147483647 else None)


@router.post('/api/chats/{cid}/extract-text')
async def extract_chat_text(cid:str,request:Request,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    chat = member(db,u,cid)
    if chat.owner_id != u.id or chat.kind not in ('diagnostic','scoring'):
        raise HTTPException(404,'AI-чат не найден')
    mime = request.headers.get('content-type','').split(';',1)[0].strip().lower()
    if mime not in chat_files.FORMATS:
        raise HTTPException(415,'Поддерживаются PDF, JPEG, PNG и WAV')
    kind,limit = chat_files.FORMATS[mime]
    if kind != 'pdf':
        if request.headers.get('x-bizit-media-consent') != 'synthetic':
            raise HTTPException(403,'Подтвердите отправку синтетических данных в Polza')
        if not llm.configured():
            raise HTTPException(503, 'AI не подключён. Проверьте локальные настройки.')
    db.rollback()
    data = await read_attachment(request,limit)
    run_file = file_queue.for_request(request).run
    try:
        if kind == 'pdf':
            return await run_file(chat_files.read_pdf,data)
        prepared = await (
            run_file(chat_files.prepare_photo,data,mime) if kind == 'photo'
            else run_file(chat_files.prepare_audio,data)
        )
    except chat_files.AttachmentError as error:
        raise HTTPException(422,str(error)) from error
    lock_member(db, u, cid)
    model = chat_files.upstream_model(kind)
    usage = charge_ai_call(db,u,model)
    db.commit()
    try:
        result,stats = await chat_files.recognize(kind,prepared,model)
    except chat_files.AttachmentError as error:
        usage.status = 'error'
        db.commit()
        raise HTTPException(503,str(error)) from error
    record_ai_usage(usage,stats)
    db.commit()
    if not result['text'] or result['text'] == '[НЕТ ТЕКСТА]':
        raise HTTPException(422,'Распознаваемый текст не найден')
    return result


async def transcribe_voice(db, user, cid, data, mime):
    if not llm.configured():
        raise HTTPException(503, 'Распознавание речи не настроено. Проверьте ключ AI и разрешение обработки данных.')
    routes = ai_routes.voice_models()
    if not routes:
        raise HTTPException(503, 'Расшифровка отключена в локальных настройках.')
    for index, model in enumerate(routes):
        lock_member(db, user, cid)
        usage = charge_ai_call(db, user, model)
        db.commit()
        try:
            result = await attachments.transcribe(data, mime, model=model)
        except attachments.VoiceError as error:
            usage.status = 'error'
            db.commit()
            if error.allow_fallback and index + 1 < len(routes):
                continue
            return JSONResponse({'detail': str(error), 'retryable': error.retryable}, status_code=error.status)
        usage.status = 'ok'
        db.commit()
        return result


@router.post('/api/chats/{cid}/attachments/{kind}')
async def extract_attachment(
    cid: str, kind: Literal['pdf', 'voice', 'photo'], request: Request,
    u: m.User = Depends(get_user), db: DBSession = Depends(get_db),
):
    chat = member(db, u, cid)
    if chat.kind == 'project' or chat.owner_id != u.id:
        raise HTTPException(404, 'Чат не найден')
    mime = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    allowed_mimes = {
        'pdf': {'application/pdf'},
        'voice': attachments.AUDIO_TYPES,
        'photo': {'image/jpeg', 'image/png', 'image/webp'},
    }
    if mime not in allowed_mimes[kind]:
        raise HTTPException(415, 'Формат файла не поддерживается.')
    if kind != 'pdf' and request.headers.get('x-bizit-media-consent') != 'synthetic':
        raise HTTPException(403, 'Подтвердите отправку синтетических данных в Polza.')
    db.rollback()
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > attachments.LIMITS[kind]:
            raise HTTPException(413, 'Файл слишком большой.')
        data.extend(chunk)
    if not data:
        raise HTTPException(400, 'Файл пуст.')
    run_file = file_queue.for_request(request).run
    if kind == 'voice':
        return await transcribe_voice(db, u, cid, bytes(data), mime)
    try:
        if kind == 'pdf':
            return await run_file(attachments.read_pdf, data)
        if not llm.configured():
            raise HTTPException(503, 'AI не подключён. Проверьте локальные настройки.')
        image = await run_file(attachments.normalize_photo, data)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    lock_member(db, u, cid)
    model = config.POLZA_OCR_MODEL
    usage = charge_ai_call(db, u, model)
    db.commit()
    try:
        result = await attachments.recognize_photo(*image, model=model)
    except llm.LLMError as error:
        usage.status = 'error'
        db.commit()
        if isinstance(error, attachments.PhotoUnavailable):
            return JSONResponse(
                {'detail': str(error), 'retryable': True, 'retry_after': error.delay},
                status_code=503,
            )
        raise HTTPException(502, str(error)) from error
    usage.status = 'ok'
    db.commit()
    return result


def speech_enabled():
    return llm.configured() and bool(config.POLZA_TTS_MODEL and config.POLZA_TTS_VOICE)


def busy_request():
    return JSONResponse({'detail': 'Запрос уже обрабатывается.', 'retryable': True, 'retry_after': 2},
                        status_code=425, headers={'Retry-After': '2'})


def audio_response(audio, mime, model):
    return Response(content=audio, media_type=mime, headers={
        'X-BizIT-Lip-Sync': '1' if model == tts.LIP_SYNC_MODEL else '0',
    })


@router.post('/api/chats/{cid}/messages/{mid}/speech', response_class=Response)
async def speak_message(cid: str, mid: str, automatic: bool = False,
                        u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    return await message_speech(cid, mid, automatic, u, db, join_prefetch=True)


async def prefetch_speech(cid: str, mid: str, user_id: str):
    try:
        with SessionLocal() as db:
            user = db.get(m.User, user_id)
            if not user:
                raise HTTPException(404, 'Ответ не найден')
            return await message_speech(cid, mid, True, user, db)
    except HTTPException as error:
        return JSONResponse({'detail': error.detail}, status_code=error.status_code, headers=error.headers)
    except Exception:
        logging.getLogger(__name__).exception('Automatic speech generation failed')
        return JSONResponse({'detail': 'Озвучка временно недоступна.'}, status_code=502)
    finally:
        speech_prefetches.pop(mid, None)


async def message_speech(cid, mid, automatic, u, db, *, join_prefetch=False):
    chat = member(db, u, cid)
    if chat.kind == 'project':
        raise HTTPException(404, 'Ответ не найден')
    message = db.get(m.Message, mid)
    if not message or message.chat_id != cid or message.role != 'assistant':
        raise HTTPException(404, 'Ответ не найден')
    if not speech_enabled():
        raise HTTPException(503, 'Озвучка недоступна.')
    pending = speech_prefetches.get(mid) if automatic and join_prefetch else None
    if pending:
        db.rollback()
        return await asyncio.shield(pending)
    lock_member(db, u, cid)
    message = db.get(m.Message, mid, populate_existing=True)
    if not message or message.chat_id != cid or message.role != 'assistant':
        raise HTTPException(404, 'Ответ не найден')
    model, voice = config.POLZA_TTS_MODEL, config.POLZA_TTS_VOICE
    text = tts.prepare(message.text, automatic)
    if not text:
        raise HTTPException(422, 'В ответе нет текста для озвучки.')
    variant = digest(json.dumps([model, voice, text], ensure_ascii=False))
    key = mid, variant
    cached = db.get(m.MessageSpeech, key)
    if cached and cached.audio:
        return audio_response(cached.audio, cached.mime, model)
    if cached and cached.started_at > m.now() - timedelta(seconds=tts.TIMEOUT + 15):
        return busy_request()
    usage = charge_ai_call(db, u, model)
    attempt = str(uuid4())
    db.merge(m.MessageSpeech(message_id=mid, variant=variant, attempt_id=attempt, started_at=m.now()))
    db.commit()
    try:
        speech = await tts.synthesize(text, model=model, voice=voice)
    except tts.SpeechError:
        usage.status = 'error'
        # Back off on paid generation failures, including queued double clicks.
        db.commit()
        raise HTTPException(502, 'Озвучка временно недоступна.')
    lock_chat(db, cid)
    cached = db.get(m.MessageSpeech, key, populate_existing=True)
    if not cached or cached.attempt_id != attempt:
        usage.status = 'stale'
        db.commit()
        raise HTTPException(404, 'Ответ не найден')
    cached.audio, cached.mime = speech.audio, speech.mime
    usage.status = 'ok'
    db.commit()
    return audio_response(speech.audio, speech.mime, model)


@router.post('/api/chats/{cid}/messages')
async def send(cid:str,body:s.TextIn,u:m.User=Depends(get_user),db:DBSession=Depends(get_db),intake:bool=False):
    c=member(db,u,cid)
    if not body.text.strip(): raise HTTPException(422,'Пустое сообщение')
    if c.kind != 'project' and body.text.strip().casefold() in ('/готово','/ready'):
        raise HTTPException(422,'Напишите о задаче обычным сообщением, и BizAI обновит черновик.')
    key = (cid, str(body.request_id)) if body.request_id else None
    if key or c.kind != 'project':
        c = lock_member(db, u, cid)
    record = db.get(m.ChatSend, key) if key else None
    report_ids = c.context.get('interview', {}).get('report_ids', ())
    fingerprint = digest(body.text)
    if record:
        if record.fingerprint != fingerprint:
            raise HTTPException(409, 'Сообщение изменилось. Отправьте его заново.')
        if record.user_message_id:
            identifiers = [record.user_message_id, record.reply_id]
            return {'ok': True, 'messages': [
                message_out(db.get(m.Message, mid), u.id, db.get(m.MessageFollowUp, mid), report_ids)
                for mid in identifiers if mid
            ]}
        if record.attempt_id and record.updated_at > m.now() - timedelta(seconds=llm.TIMEOUT + 15):
            return busy_request()
    elif key:
        record = m.ChatSend(chat_id=cid, request_id=key[1], fingerprint=fingerprint)
        db.add(record)
    user_message = m.Message(id=str(uuid4()), chat_id=cid, author_id=u.id, role='user', text=body.text)
    if c.kind == 'project':
        if record:
            record.user_message_id = user_message.id
        db.add(user_message)
        db.commit()
        return {'ok': True, 'messages': [message_out(user_message, u.id)]}
    usage = charge_ai_call(db, u, ai_routes.chat_model(c.kind))
    attempt = str(uuid4())
    if record:
        record.attempt_id = attempt
        record.updated_at = m.now()
    project = db.scalar(select(m.Project).where(m.Project.chat_id == cid))
    if intake and c.kind == 'diagnostic' and (not project or project.status == 'draft') and not c.context.get('order_intake'):
        c.context = {**c.context, **ORDER_INTAKE, 'require_hypothesis': False, 'conflicts': {}}
    recent = select(m.Message).where(m.Message.chat_id == cid).order_by(
        m.Message.created_at.desc(), m.Message.id.desc()
    )
    old=db.scalars(recent.limit(8)).all()
    history=[{'role':x.role,'content':x.text} for x in reversed(old)]
    prompt_context = context.build_context(c.kind, c.context, project)
    memory = c.context.get('conversation', {})
    model_context = dict(prompt_context)
    if config.AI_TRACE_ENABLED:
        model_context['_trace'] = {'chat_id': cid, 'attempt_id': attempt}
    reply_count = db.scalar(select(func.count()).select_from(m.Message).where(
        m.Message.chat_id == cid,m.Message.role == 'assistant',
    ))
    diagnostic_draft = c.kind == 'diagnostic' and prompt_context['status'] != 'confirmed'
    interview_state = c.context.get('interview', {})
    model_context['offer_choices'] = c.kind == 'scoring' and llm.offer_choices(prompt_context,reply_count,body.text)
    if diagnostic_draft:
        model_context['interview'] = {key:value for key,value in interview_state.items() if key != 'report_ids'}
    if diagnostic_draft and prompt_context.get('quick_diagnostic'):
        profiles = db.scalars(select(m.User.profile).where(m.User.role == 'provider')).all()
        model_context['skill_catalog'] = sorted({skill for profile in profiles if profile for skill in (profile.get('skills', []) + [c['name'] for c in profile.get('competencies', []) if c.get('level') != 0]) if isinstance(skill, str)})[:200]
    if memory.get('summary'):
        model_context['conversation_summary'] = memory['summary']
    pending = []
    if len(old) == 8:
        # Only summarize turns that have left the recent window, oldest first.
        oldest_recent = old[-1]
        earlier = select(m.Message).where(
            m.Message.chat_id == cid,
            or_(m.Message.created_at < oldest_recent.created_at,
                (m.Message.created_at == oldest_recent.created_at) & (m.Message.id < oldest_recent.id)),
        ).order_by(m.Message.created_at, m.Message.id)
        pending = db.scalars(earlier.offset(memory.get('covered', 0)).limit(8)).all()
        if pending:
            model_context['messages_to_summarize'] = [
                {'role': msg.role, 'content': msg.text} for msg in pending
            ]
    last_message_id = old[0].id if old else None
    db.commit()
    try: answer,stats=await llm.respond(c.kind,model_context,history,body.text)
    except llm.LLMError as error:
        lock_chat(db, cid)
        if key:
            record = db.get(m.ChatSend, key, populate_existing=True)
            if record and record.attempt_id == attempt:
                record.attempt_id = None
        usage.status = 'error'
        db.commit()
        return JSONResponse({'detail': str(error), 'retryable': error.retryable}, status_code=503)
    record_ai_usage(usage, stats)
    # Serialize AI commits for this chat and re-read state after the external call.
    lock_chat(db, cid)
    c = db.get(m.Chat, cid, populate_existing=True)
    db.refresh(u)
    project = db.scalar(
        select(m.Project).where(m.Project.chat_id == cid).execution_options(populate_existing=True)
    )
    latest = db.scalar(recent.limit(1))
    record = db.get(m.ChatSend, key, populate_existing=True) if key else None
    if (
        not c or c.kind not in visible_chat_kinds(u.role)
        or (key and (not record or record.attempt_id != attempt))
        or c.context.get('conversation', {}) != memory
        or c.context.get('interview', {}) != interview_state
        or context.build_context(c.kind, c.context, project) != prompt_context
        or (latest.id if latest else None) != last_message_id
    ):
        usage.status = 'stale'
        retryable = bool(c and record and record.attempt_id == attempt and c.kind in visible_chat_kinds(u.role))
        if retryable:
            record.attempt_id = None
        db.commit()
        return JSONResponse({'detail': 'Чат изменился во время ответа AI.', 'retryable': retryable},
                            status_code=409)
    if not last_message_id and not project:
        c.title = ' '.join(body.text.split())[:64]
    user_message.created_at = m.now()
    reply = m.Message(id=str(uuid4()), chat_id=cid, role='assistant', text=answer.reply,
                      created_at=user_message.created_at + timedelta(microseconds=1))
    if record:
        record.user_message_id, record.reply_id = user_message.id, reply.id
        record.attempt_id = None
    db.add_all([user_message, reply])
    follow_up = None
    if answer.follow_up and model_context['offer_choices']:
        db.flush()
        follow_up = m.MessageFollowUp(message_id=reply.id,content=answer.follow_up.model_dump())
        db.add(follow_up)
    if diagnostic_draft and prompt_context.get('quick_diagnostic') and answer.passport is not None:
        order_fields = ORDER_FIELDS if prompt_context.get('order_intake') else None
        answer.passport = s.Passport.model_validate(answer.passport.model_dump(
            exclude_unset=True, include=order_fields, exclude={'selected_hypothesis'},
        ))
    if answer.passport is not None and prompt_context['status'] != 'confirmed':
        c.context = context.merge_draft(prompt_context, 'passport', answer.passport)
        passport = c.context['passport']
        if not project:
            db.add(m.Project(owner_id=u.id,chat_id=cid,passport=passport))
        elif project.passport != passport:
            project.passport = passport
            project.version += 1
    if diagnostic_draft:
        current_passport = c.context['passport'] if answer.passport is not None else prompt_context['passport']
        if prompt_context.get('order_intake'):
            state, reply.text, show_report = interview.order_advance(
                current_passport, interview_state, answer.intake_question, answer.reply,
                user_question=body.text.rstrip().endswith('?'),
            )
        elif prompt_context.get('quick_diagnostic'):
            state, reply.text, show_report = interview.quick_advance(
                current_passport,
                interview_state, answer.reply, user_question=body.text.rstrip().endswith('?'),
            )
            if show_report and not project and answer.passport is None:
                passport = s.Passport().model_dump()
                c.context = {**c.context, 'passport': passport}
                db.add(m.Project(owner_id=u.id, chat_id=cid, passport=passport))
        else:
            state, reply.text, show_report = interview.advance(
                current_passport,
                c.context.get('conflicts', {}),
                interview_state, answer.reply, user_question=body.text.rstrip().endswith('?'),
                require_hypothesis=prompt_context.get('require_hypothesis', False),
            )
        if show_report:
            state['report_ids'] = [*state.get('report_ids', []), reply.id]
        c.context = {**c.context, 'interview':state}
    if answer.provider is not None:
        c.context = context.merge_draft(prompt_context, 'provider', answer.provider)
    if answer.prototype_config is not None and prompt_context['status'] == 'confirmed':
        c.context = {**c.context,'prototype_suggestion':{
            'project_version':prompt_context['version'],'config':answer.prototype_config.model_dump(),
        }}
    if pending and answer.conversation_summary and answer.conversation_summary.strip():
        memory = {
            'summary': answer.conversation_summary.strip(),
            'covered': memory.get('covered', 0) + len(pending),
        }
    if interview_state and not diagnostic_draft:
        c.context = {**c.context, 'interview':interview_state}
    if memory:
        c.context = {**c.context, 'conversation': memory}
    if diagnostic_draft and prompt_context.get('quick_diagnostic') and c.context.get('interview', {}).get('outcome') == 'recommendation':
        from app.routers.projects import quick_recommendation, recommendation_text
        db.flush()
        p = db.scalar(select(m.Project).where(m.Project.chat_id==cid))
        if p:
            result = quick_recommendation(db,p,c)
            if not prompt_context.get('order_intake'):
                reply.text = recommendation_text(result)
            ai_trace.record('recommendation', chat_id=cid, project_id=p.id, result=result)
    db.commit()
    ai_trace.record('visible_reply', chat_id=cid, attempt_id=attempt, text=reply.text,
                    interview=c.context.get('interview', {}), passport=c.context.get('passport', {}))
    if body.automatic_speech and speech_enabled() and not config.TIMEWEB_WSGI:
        speech_prefetches[reply.id] = asyncio.create_task(prefetch_speech(cid, reply.id, u.id))
    return {'ok': True, 'context': chat_out(c)['context'],
            'messages': [message_out(user_message, u.id), message_out(reply, u.id, follow_up, c.context.get('interview', {}).get('report_ids', ()))]}


@router.put('/api/chats/{cid}/passport')
def save_manual_passport(cid:str,body:s.Passport,version:int|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    if u.role!='customer' or c.kind!='diagnostic' or c.owner_id!=u.id:
        raise HTTPException(403,'Недоступно')
    lock_chat(db, cid)
    c = db.get(m.Chat, cid, populate_existing=True)
    if not c or c.kind != 'diagnostic':
        raise HTTPException(404, 'Чат не найден')
    p=db.scalar(select(m.Project).where(m.Project.chat_id==cid))
    if version is not None and version != (p.version if p else 0):
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    if p and p.status!='draft': raise HTTPException(409,'Откройте новую редакцию подтверждённой задачи')
    passport=context.edited_passport(body, p.passport if p else None)
    if p:
        p.passport=passport; p.version+=1
    else:
        p=m.Project(owner_id=u.id,chat_id=cid,passport=passport); db.add(p)
    c.context=context.manual_passport(passport, c.context)
    db.commit(); return project_out(p)
