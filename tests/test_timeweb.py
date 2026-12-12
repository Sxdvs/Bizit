import asyncio
from datetime import timedelta
import importlib
import json

import httpx
import pytest

from app import config, models as m, schemas, telegram
from app.db import SessionLocal
from app.main import initialize_data, speech_prefetches
from app.services import llm, tts


def test_timeweb_wsgi_preserves_login_chat_and_auto_speech(monkeypatch,tmp_path):
    pytest.importorskip('a2wsgi')
    monkeypatch.setattr(config, 'TIMEWEB_WSGI', True)
    monkeypatch.setattr(config, 'APP_ENV', 'production')
    monkeypatch.setattr(config, 'OAUTH_PUBLIC_ORIGIN', 'https://bizit.example.test')
    monkeypatch.setattr(config, 'COOKIE_SECURE', True)
    monkeypatch.setattr(config, 'POLZA_API_KEY', 'synthetic-only')
    monkeypatch.setattr(config, 'AI_SYNTHETIC_ONLY_ACK', True)
    monkeypatch.setattr(config, 'POLZA_TTS_MODEL', 'elevenlabs/eleven-v4')
    monkeypatch.setattr(config, 'POLZA_TTS_VOICE', 'test-voice')
    calls = []

    async def respond(*args):
        return schemas.AIResponse(reply='Проверка озвучки.'), {}

    async def synthesize(text, *, model, voice):
        calls.append(text)
        return tts.Speech(b'ID3-local-test-audio', 'audio/mpeg', 0)

    monkeypatch.setattr(llm, 'respond', respond)
    monkeypatch.setattr(tts, 'synthesize', synthesize)
    manifest = tmp_path/'legal.json'
    manifest.write_text(json.dumps([{'kind':k,'version':'test-wsgi','effective_at':'2026-01-02T00:00:00','text':'Synthetic WSGI test only'} for k in ('terms','privacy')]))
    monkeypatch.setattr(config,'LEGAL_DOCUMENTS_FILE',str(manifest))
    initialize_data()
    wsgi = importlib.import_module('app.timeweb')
    transport = httpx.WSGITransport(app=wsgi.application, script_name='/index.wsgi')
    url = 'https://bizit.example.test'
    header = {'Origin': url, 'X-BizIT-Request': '1'}
    with httpx.Client(transport=transport, base_url=url) as client:
        assert client.get('https://different.example.test/api/health').status_code == 400
        assert client.get('/').status_code == 200
        assert client.get('/static/app.js').status_code == 200
        response = client.post('/api/auth/register', headers=header, json={
            'email': 'timeweb-hosting@example.test', 'name': 'Проверка WSGI', 'password': 'synthetic-password', 'versions': {d['kind']:d['version'] for d in client.get('/api/documents').json()['documents']}})
        assert response.status_code == 201
        assert 'Secure' in response.headers['Set-Cookie']
        assert client.put('/api/me/role', headers=header, json={'role':'customer'}).status_code == 200
        assert client.get('/api/registry').json()['total'] == 78
        chat = client.post('/api/chats', headers=header).json()['id']
        msg = client.post(f'/api/chats/{chat}/messages', headers=header,
                          json={'text':'Синтетическое сообщение', 'automatic_speech':True})
        assert msg.is_success
        assert calls == [] and speech_prefetches == {}
        reply = msg.json()['messages'][-1]
        speech = f"/api/chats/{chat}/messages/{reply['id']}/speech?automatic=true"
        assert client.post(speech, headers=header).content == b'ID3-local-test-audio'
        assert client.post(speech, headers=header).content == b'ID3-local-test-audio'
        assert calls == [reply['text']]


def test_cron_poll_resumes_from_saved_telegram_offset():
    initialize_data()
    bot_id = '999000777'
    source = {'update_id': 410}
    with SessionLocal() as db:
        db.add(m.TelegramCursor(bot_id=bot_id, offset=410, updated_at=m.now() - timedelta(minutes=1)))
        db.commit()

    class BatchBot(telegram.Bot):
        async def api(self, method, **kwargs):
            assert method == 'getUpdates'
            assert kwargs['timeout'] == 0
            return [source] if kwargs['offset'] == 410 else []

        async def handle(self, update_data):
            delivered.append(update_data['update_id'])

    delivered = []
    bot = BatchBot(None, 'synthetic', bot_id, 'https://bizit.example.test')

    async def poll():
        assert await bot.poll_batch(bot.saved_offset(), wait=0, limit=8) == 411
        assert await bot.poll_batch(bot.saved_offset(), wait=0, limit=8) == 411

    asyncio.run(poll())
    assert delivered == [410]
