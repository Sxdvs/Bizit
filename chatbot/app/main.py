"""Customer chat from maxrpan/BizIT_Local, scoped to the portal session."""

import json
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session as DBSession
from starlette.concurrency import run_in_threadpool

from app import config
from app import models as m
from app import schemas as s
from app.db import Base, engine, get_db
from app.services import attachments, context, interview, llm, tts


@asynccontextmanager
async def lifespan(app):
    config.STORAGE.mkdir(mode=0o700, parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.state.token = secrets.token_hex(32)


def digest(value):
    return sha256(value.encode()).hexdigest()


def get_user(request: Request, db: DBSession = Depends(get_db)):
    token = request.headers.get("x-portal-token", "")
    uid = request.headers.get("x-portal-customer", "")
    if not secrets.compare_digest(token.encode(), app.state.token.encode()) or len(uid) != 64:
        raise HTTPException(403, "Войдите на портале как заказчик.")
    if not db.get(m.User, uid):
        db.execute(insert(m.User).values(id=uid).on_conflict_do_nothing())
        db.commit()
    return db.get(m.User, uid)


def member(db, user, cid):
    chat = db.get(m.Chat, cid)
    if not chat or chat.owner_id != user.id:
        raise HTTPException(404, "Чат не найден")
    return chat


def chat_out(chat):
    return {
        "id": chat.id,
        "title": chat.title,
        "mode": chat.kind,
        "passport": chat.context.get("passport", {}),
        "specification": chat.context.get("specification"),
    }


def lock_chat(db, cid):
    db.execute(update(m.Chat).where(m.Chat.id == cid).values(title=m.Chat.title))


@app.get("/api/chats")
def chats(u=Depends(get_user), db: DBSession = Depends(get_db)):
    rows = db.scalars(select(m.Chat).where(m.Chat.owner_id == u.id).order_by(m.Chat.created_at.desc()))
    return {
        "chats": [{"id": c.id, "title": c.title} for c in rows],
        "ai": llm.configured(),
        "speech": speech_enabled(),
        "question": interview.STEPS[0][2],
    }


@app.post("/api/chats", status_code=201)
def create_chat(u=Depends(get_user), db: DBSession = Depends(get_db)):
    chat = m.Chat(
        owner_id=u.id, title="Новая задача", kind="diagnostic" if llm.configured() else "offline"
    )
    db.add(chat)
    db.commit()
    return chat_out(chat)


@app.delete("/api/chats/{cid}", status_code=204)
def delete_chat(cid: str, u=Depends(get_user), db: DBSession = Depends(get_db)):
    chat = lock_member(db, u, cid)
    db.execute(delete(m.Message).where(m.Message.chat_id == cid))
    db.delete(chat)
    db.commit()


@app.get("/api/chats/{cid}/messages")
def messages(cid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    c = member(db, u, cid)
    msgs = db.scalars(
        select(m.Message).where(m.Message.chat_id == cid).order_by(m.Message.created_at, m.Message.id)
    ).all()
    return {"chat": chat_out(c), "messages": [message_out(x, u.id) for x in msgs]}


def message_out(message, user_id):
    return {
        "id": message.id,
        "role": message.role,
        "text": message.text,
        "mine": message.author_id == user_id,
        "created_at": message.created_at.isoformat() + "Z",
    }


def lock_member(db, user, cid):
    # Take the account lock before the chat lock everywhere that reserves an external call.
    db.execute(update(m.User).where(m.User.id == user.id).values(id=m.User.id))
    db.refresh(user)
    lock_chat(db, cid)
    db.get(m.Chat, cid, populate_existing=True)
    return member(db, user, cid)


def charge_ai_call(db, user, model):
    if not llm.configured():
        raise HTTPException(503, "AI не подключён. Проверьте локальные настройки.")
    calls = db.scalar(
        select(func.count())
        .select_from(m.AIUsage)
        .where(m.AIUsage.user_id == user.id, m.AIUsage.created_at > m.now() - timedelta(hours=1))
    )
    if calls >= 60:
        raise HTTPException(429, "Достигнут часовой лимит обращений к ИИ.")
    usage = m.AIUsage(user_id=user.id, model=model, status="pending")
    db.add(usage)
    return usage


def record_ai_usage(usage, stats):
    usage.status = "ok"
    for key in ("prompt_tokens", "completion_tokens"):
        value = stats.get(key)
        setattr(usage, key, value if type(value) is int and 0 <= value <= 2147483647 else None)


async def transcribe_voice(db, user, cid, data, mime):
    primary = config.POLZA_STT_MODEL
    if not primary:
        raise HTTPException(503, "Расшифровка отключена в локальных настройках.")
    routes = dict.fromkeys(filter(None, (primary, config.POLZA_STT_FALLBACK_MODEL)))
    for model in routes:
        lock_member(db, user, cid)
        usage = charge_ai_call(db, user, model)
        db.commit()
        try:
            result = await attachments.transcribe(data, mime, model=model)
        except attachments.VoiceError as error:
            usage.status = "error"
            db.commit()
            if error.allow_fallback and model == primary and len(routes) > 1:
                continue
            return JSONResponse(
                {"detail": str(error), "retryable": error.retryable}, status_code=error.status
            )
        usage.status = "ok"
        db.commit()
        return result


@app.post("/api/chats/{cid}/attachments/{kind}")
async def extract_attachment(
    cid: str,
    kind: Literal["pdf", "voice", "photo"],
    request: Request,
    u: m.User = Depends(get_user),
    db: DBSession = Depends(get_db),
):
    chat = member(db, u, cid)
    if chat.kind == "offline" and kind != "pdf":
        raise HTTPException(404, "Чат не найден")
    mime = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    allowed_mimes = {
        "pdf": {"application/pdf"},
        "voice": attachments.AUDIO_TYPES,
        "photo": {"image/jpeg", "image/png", "image/webp"},
    }
    if mime not in allowed_mimes[kind]:
        raise HTTPException(415, "Формат файла не поддерживается.")
    if kind != "pdf" and request.headers.get("x-bizit-media-consent") != "synthetic":
        raise HTTPException(403, "Подтвердите отправку синтетических данных в Polza.")
    db.rollback()
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > attachments.LIMITS[kind]:
            raise HTTPException(413, "Файл слишком большой.")
        data.extend(chunk)
    if not data:
        raise HTTPException(400, "Файл пуст.")
    if kind == "voice":
        return await transcribe_voice(db, u, cid, bytes(data), mime)
    try:
        if kind == "pdf":
            return await run_in_threadpool(attachments.read_pdf, data)
        if not llm.configured():
            raise HTTPException(503, "AI не подключён. Проверьте локальные настройки.")
        image = await run_in_threadpool(attachments.normalize_photo, data)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    lock_member(db, u, cid)
    usage = charge_ai_call(db, u, config.POLZA_MODEL)
    db.commit()
    try:
        result = await attachments.recognize_photo(*image)
    except llm.LLMError as error:
        usage.status = "error"
        db.commit()
        if isinstance(error, attachments.PhotoUnavailable):
            return JSONResponse(
                {"detail": str(error), "retryable": True, "retry_after": error.delay},
                status_code=503,
            )
        raise HTTPException(502, str(error)) from error
    usage.status = "ok"
    db.commit()
    return result


def speech_enabled():
    return llm.configured() and bool(config.POLZA_TTS_MODEL and config.POLZA_TTS_VOICE)


def busy_request():
    return JSONResponse(
        {"detail": "Запрос уже обрабатывается.", "retryable": True, "retry_after": 2},
        status_code=425,
        headers={"Retry-After": "2"},
    )


def audio_response(audio, mime, model):
    return Response(
        content=audio,
        media_type=mime,
        headers={
            "X-BizIT-Lip-Sync": "1" if model == tts.LIP_SYNC_MODEL else "0",
        },
    )


@app.post("/api/chats/{cid}/messages/{mid}/speech", response_class=Response)
async def speak_message(
    cid: str,
    mid: str,
    automatic: bool = False,
    u: m.User = Depends(get_user),
    db: DBSession = Depends(get_db),
):
    chat = member(db, u, cid)
    if chat.kind == "offline":
        raise HTTPException(404, "Ответ не найден")
    lock_member(db, u, cid)
    message = db.get(m.Message, mid)
    if not message or message.chat_id != cid or message.role != "assistant":
        raise HTTPException(404, "Ответ не найден")
    if not speech_enabled():
        raise HTTPException(503, "Озвучка недоступна.")
    model, voice = config.POLZA_TTS_MODEL, config.POLZA_TTS_VOICE
    text = tts.prepare(message.text, automatic)
    if not text:
        raise HTTPException(422, "В ответе нет текста для озвучки.")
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
        usage.status = "error"
        # Back off on paid generation failures, including queued double clicks.
        db.commit()
        raise HTTPException(502, "Озвучка временно недоступна.")
    lock_chat(db, cid)
    cached = db.get(m.MessageSpeech, key, populate_existing=True)
    if not cached or cached.attempt_id != attempt:
        usage.status = "stale"
        db.commit()
        raise HTTPException(404, "Ответ не найден")
    cached.audio, cached.mime = speech.audio, speech.mime
    usage.status = "ok"
    db.commit()
    return audio_response(speech.audio, speech.mime, model)


@app.post("/api/chats/{cid}/messages")
async def send(cid: str, body: s.TextIn, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    c = lock_member(db, u, cid)
    text = body.text.strip()
    offline = c.kind == "offline"
    if not text or not body.request_id:
        raise HTTPException(422, "Введите сообщение и повторите отправку.")
    if offline and len(text) > 1000:
        raise HTTPException(422, "В режиме анкеты сократите ответ до 1000 символов.")
    key = (cid, str(body.request_id))
    record = db.get(m.ChatSend, key)
    fingerprint = digest(text)
    if record:
        if record.fingerprint != fingerprint:
            raise HTTPException(409, "Сообщение изменилось. Отправьте его заново.")
        if record.user_message_id:
            identifiers = [record.user_message_id, record.reply_id]
            return {
                "ok": True,
                "chat": chat_out(c),
                "messages": [message_out(db.get(m.Message, mid), u.id) for mid in identifiers if mid],
            }
        if record.attempt_id and record.updated_at > m.now() - timedelta(seconds=llm.TIMEOUT + 15):
            return busy_request()
    else:
        record = m.ChatSend(chat_id=cid, request_id=key[1], fingerprint=fingerprint)
        db.add(record)
    user_message = m.Message(id=str(uuid4()), chat_id=cid, author_id=u.id, role="user", text=body.text)
    if (
        text.casefold() == "/готово"
        and not c.context.get("passport")
        and not db.scalar(select(m.Message.id).where(m.Message.chat_id == cid).limit(1))
    ):
        raise HTTPException(422, "Сначала опишите задачу.")
    usage = None if offline else charge_ai_call(db, u, config.POLZA_MODEL)
    attempt = str(uuid4())
    record.attempt_id = attempt
    record.updated_at = m.now()
    recent = (
        select(m.Message)
        .where(m.Message.chat_id == cid)
        .order_by(m.Message.created_at.desc(), m.Message.id.desc())
    )
    old = db.scalars(recent.limit(8)).all()
    history = [{"role": x.role, "content": x.text} for x in reversed(old)]
    prompt_context = context.build_context("diagnostic", c.context)
    memory = c.context.get("conversation", {})
    model_context = dict(prompt_context)
    if memory.get("summary"):
        model_context["conversation_summary"] = memory["summary"]
    pending = []
    if not offline and len(old) == 8:
        # Only summarize turns that have left the recent window, oldest first.
        oldest_recent = old[-1]
        earlier = (
            select(m.Message)
            .where(
                m.Message.chat_id == cid,
                or_(
                    m.Message.created_at < oldest_recent.created_at,
                    (m.Message.created_at == oldest_recent.created_at)
                    & (m.Message.id < oldest_recent.id),
                ),
            )
            .order_by(m.Message.created_at, m.Message.id)
        )
        pending = db.scalars(earlier.offset(memory.get("covered", 0)).limit(8)).all()
        if pending:
            model_context["messages_to_summarize"] = [
                {"role": msg.role, "content": msg.text} for msg in pending
            ]
    last_message_id = old[0].id if old else None
    db.commit()
    try:
        if offline:
            answer = interview.answer(prompt_context["passport"], text)
        else:
            answer, stats = await llm.respond(c.kind, model_context, history, text)
    except llm.LLMError as error:
        lock_chat(db, cid)
        record = db.get(m.ChatSend, key, populate_existing=True)
        if record and record.attempt_id == attempt:
            record.attempt_id = None
        usage.status = "error"
        db.commit()
        return JSONResponse({"detail": str(error), "retryable": error.retryable}, status_code=503)
    if usage:
        record_ai_usage(usage, stats)
    # Serialize AI commits for this chat and re-read state after the external call.
    lock_chat(db, cid)
    c = db.get(m.Chat, cid, populate_existing=True)
    db.refresh(u)
    latest = db.scalar(recent.limit(1))
    record = db.get(m.ChatSend, key, populate_existing=True)
    if (
        not c
        or c.owner_id != u.id
        or not record
        or record.attempt_id != attempt
        or c.context.get("conversation", {}) != memory
        or context.build_context("diagnostic", c.context) != prompt_context
        or (latest.id if latest else None) != last_message_id
    ):
        if usage:
            usage.status = "stale"
        retryable = bool(c and record and record.attempt_id == attempt and c.owner_id == u.id)
        if retryable:
            record.attempt_id = None
        db.commit()
        return JSONResponse(
            {"detail": "Чат изменился во время ответа AI.", "retryable": retryable}, status_code=409
        )
    if not last_message_id and body.text.strip().casefold() != "/готово":
        c.title = " ".join(body.text.split())[:64]
    user_message.created_at = m.now()
    reply = m.Message(
        id=str(uuid4()),
        chat_id=cid,
        role="assistant",
        text=answer.reply,
        created_at=user_message.created_at + timedelta(microseconds=1),
    )
    record.user_message_id, record.reply_id = user_message.id, reply.id
    record.attempt_id = None
    db.add_all([user_message, reply])
    if answer.passport is not None:
        c.context = context.merge_draft(prompt_context, "passport", answer.passport)
    # Any later input invalidates the previous specification.
    c.context = {k: v for k, v in c.context.items() if k != "specification"}
    if text.casefold() == "/готово":
        c.context = {
            **c.context,
            "specification": {
                "text": answer.reply,
                "provider": "Анкета" if offline else "Polza.ai",
                "model": "без ИИ" if offline else config.POLZA_MODEL,
            },
        }
    if pending and answer.conversation_summary and answer.conversation_summary.strip():
        memory = {
            "summary": answer.conversation_summary.strip(),
            "covered": memory.get("covered", 0) + len(pending),
        }
    if memory:
        c.context = {**c.context, "conversation": memory}
    db.commit()
    return {
        "ok": True,
        "chat": chat_out(c),
        "messages": [message_out(user_message, u.id), message_out(reply, u.id)],
    }
