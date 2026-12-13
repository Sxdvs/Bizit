import asyncio
from contextlib import asynccontextmanager, suppress
import json
import logging
import re
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from app import config, evidence, telegram
from app.db import Base, SessionLocal, engine
from app.routers import accounts, chat_updates, chats, deals, direct, onboard_workflow, projects, settlement
from app.routers.chats import speech_prefetches
from app.sandbox import router as sandbox_router
from app.routers import company
from app.services import agreements, ai_http, file_queue, llm, oauth, password_reset, registry, settlements
from app.static_delivery import PublicStaticFiles

log = logging.getLogger('uvicorn.error')
logging.getLogger('uvicorn.access').addFilter(oauth.CallbackLogFilter())


def initialize_data():
    if (config.BIZIT_LOCAL_DEMO or settlements.demo_database()) and not settlements.demo_enabled():
        raise RuntimeError('Demo mode must use only the isolated .local/demo.db and explicitly authorized demo AI (or no key).')
    if engine.dialect.name == 'sqlite':
        Base.metadata.create_all(engine)
    else:
        from alembic.config import Config
        from alembic.migration import MigrationContext
        from alembic.script import ScriptDirectory

        configuration = Config(Path(__file__).resolve().parents[1] / 'alembic.ini')
        expected = set(ScriptDirectory.from_config(configuration).get_heads())
        with engine.connect() as connection:
            current = set(MigrationContext.configure(connection).get_current_heads())
        if current != expected:
            raise RuntimeError('Database schema needs alembic upgrade head before BizIT starts.')
    with SessionLocal() as db:
        registry.import_catalog(db)


@asynccontextmanager
async def lifespan(app):
    initialize_data()
    attachments = file_queue.FileQueue()
    bot_settings = telegram.settings() if config.TELEGRAM_RUN_LOCAL else None
    async with ai_http.new_client() as client:
        token = ai_http.request_client.set(client)
        try:
            worker = asyncio.create_task(telegram.run(bot_settings)) if bot_settings else None
        finally:
            ai_http.request_client.reset(token)
        try:
            yield {'ai_http': client, 'file_queue': attachments}
        finally:
            await stop_workers(worker)
            await attachments.close()


async def stop_workers(worker):
    pending_speech = list(speech_prefetches.values())
    for task in pending_speech:
        task.cancel()
    await asyncio.gather(*pending_speech, return_exceptions=True)
    if worker:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


app = FastAPI(title='BizIT', version='4.0.0', lifespan=lifespan,
              docs_url='/docs' if config.APP_ENV == 'development' else None, redoc_url=None,
              openapi_url='/openapi.json' if config.APP_ENV == 'development' else None)
static = Path(__file__).parent / 'static'
app.mount('/static', PublicStaticFiles(directory=static), name='static')
for router in (sandbox_router, telegram.router, evidence.router, accounts.router,
               chats.router, projects.router, deals.router, direct.router, chat_updates.router, onboard_workflow.router, settlement.router, company.router):
    app.include_router(router)


@app.exception_handler(RequestValidationError)
async def safe_validation(request: Request, exc: RequestValidationError):
    if request.url.path.startswith('/api/auth/'):
        return JSONResponse({'detail': 'Проверьте заполнение полей. Пароль должен содержать от 12 до 128 символов при регистрации и восстановлении.'}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.middleware('http')
async def safety(request,call_next):
    if request.url.path.startswith('/api/') and request.method not in ('GET','HEAD','OPTIONS'):
        origin = request.headers.get('origin')
        if request.headers.get('x-bizit-request') != '1' or (
            origin is not None and origin != str(request.base_url).rstrip('/')
        ):
            return JSONResponse({'detail':'Запрос отклонён. Откройте BizIT в той же вкладке.'},status_code=403)
    rid=uuid4().hex; started=perf_counter()
    token = ai_http.request_client.set(getattr(request.state, 'ai_http', None))
    try:
        r=await call_next(request)
    except Exception:
        log.error('request_id=%s method=%s unexpected_failure',rid,request.method)
        raise
    finally:
        ai_http.request_client.reset(token)
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and 200 <= r.status_code < 300:
        parts = request.url.path.split('/')
        if len(parts) >= 5 and parts[1:3] == ['api', 'chats'] and chat_updates.subscribers:
            chat_updates.notify(parts[3])
    r.headers['X-Request-ID']=rid
    if request.url.path.startswith('/api/') and r.status_code>=400:
        log.warning('request_id=%s method=%s status=%s duration_ms=%.0f',rid,request.method,r.status_code,(perf_counter()-started)*1000)
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    # Swagger uses its standard CDN assets and inline initialization; scope this exception to local development docs.
    if config.APP_ENV=='development' and request.url.path=='/docs':
        r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; img-src 'self' data: https://fastapi.tiangolo.com; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    if request.url.path.startswith('/api/'): r.headers['Cache-Control']='no-store'
    return r


def bundled_entry():
    try:
        manifest = json.loads((static / 'build' / 'manifest.json').read_text(encoding='utf-8'))
        bundle = manifest['app/static/app.js']['file']
    except (OSError, KeyError, ValueError, TypeError):
        return None
    if isinstance(bundle, str) and re.fullmatch(r'assets/[a-zA-Z0-9_-]+\.js', bundle) and (static / 'build' / bundle).is_file():
        return '/static/build/' + bundle
    return None


@app.get('/')
def index():
    page = static / 'index.html'
    headers = {'Cache-Control': 'no-cache'}
    entry = bundled_entry() if config.FRONTEND_BUNDLE else None
    if entry:
        html = page.read_text(encoding='utf-8')
        return HTMLResponse(re.sub(r'/static/app\.js\?v=\d+', entry, html), headers=headers)
    return FileResponse(page, headers=headers)


@app.get('/api/health')
def health():
    document = agreements.published()
    return {'status': 'ok', 'ai_configured': llm.configured(), 'speech_enabled': chats.speech_enabled(),
            'stt_enabled': llm.configured() and bool(chats.ai_routes.voice_models()),
            'telegram_enabled': bool(telegram.settings()), 'stage': 'starter', 'version': '4.0.0',
            'local_demo': config.BIZIT_LOCAL_DEMO, 'oauth_providers': oauth.enabled(),
            'project_websocket': chat_updates.available(), 'password_reset': password_reset.enabled(),
            'user_agreement': {'version': document[0], 'url': agreements.URL} if document else None}
