"""Synthetic Chromium acceptance. Default is real HTTP; ASGI-DOM is a partial check only."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
EMAIL = 'stage2-browser@example.test'
PASSWORD = 'synthetic-stage2-password'


def isolated_env(folder):
    return {**os.environ, 'DATABASE_URL': 'sqlite:///' + (Path(folder)/'browser.db').as_posix(),
            'POLZA_API_KEY': '', 'AI_SYNTHETIC_ONLY_ACK': 'false', 'BIZIT_LOCAL_DEMO': 'false',
            'APP_ENV': 'development', 'COOKIE_SECURE': 'false', 'BIZIT_TIMEWEB_WSGI': 'false',
            'BIZIT_TELEGRAM_RUN_LOCAL': 'false', 'TELEGRAM_BOT_TOKEN': '', 'YANDEX_CLIENT_ID': '',
            'YANDEX_CLIENT_SECRET': '', 'VK_CLIENT_ID': '', 'LEGAL_DOCUMENTS_FILE': ''}


def seed(request, base):
    headers = {'Origin': base, 'X-BizIT-Request': '1'}
    documents = request('GET', '/api/documents')['documents']
    request('POST', '/api/auth/register', {'name': 'Тест этапа 2', 'email': EMAIL, 'password': PASSWORD,
            'versions': {d['kind']: d['version'] for d in documents}}, headers, 201)
    request('PUT', '/api/me/role', {'role': 'customer'}, headers)
    cid = request('POST', '/api/chats', {}, headers, 201)['id']
    fields = json.loads((ROOT/'data/stage2_invoice_demo.json').read_text(encoding='utf-8'))
    fields['hypotheses'][2]['constraints_fit'] = 'conflict'
    project = request('PUT', f'/api/chats/{cid}/passport?version=0', fields, headers)
    assert project['status'] == 'draft' and not project['confirmation_gaps']
    return project


def scenario(page, request, project, screenshots):
    from playwright.sync_api import expect
    page.get_by_role('button', name='Новая задача', exact=True).click(timeout=15000)
    choice = page.get_by_role('combobox', name='Выберите гипотезу для пилота')
    confirm = page.get_by_role('button', name='Подтвердить задачу', exact=True)
    ack = page.get_by_role('checkbox', name='Я проверил факты', exact=False)
    expect(choice).to_be_visible(timeout=10000)
    expect(confirm).to_be_disabled()
    assert choice.locator('option').count() == 5
    assert choice.locator('option[value="H3"]').evaluate('el => el.disabled')
    page.locator('.passport-report summary').filter(has_text='H1 · Импорт XLSX/CSV по шаблону').click()
    expect(page.get_by_text('Вероятность подтверждения: не оценена.').first).to_be_visible()
    assert page.get_by_role('link', name='Открыть источник карточки').first.get_attribute('href') == 'https://www.shark-dev.com/o-kompanii/'
    print('PASS desktop: four options, H3 excluded, source link and no probability', flush=True)
    choice.select_option('H1'); expect(confirm).to_be_disabled()
    ack.check(); expect(confirm).to_be_enabled()
    ack.uncheck(); expect(confirm).to_be_disabled()
    assert request('GET', '/api/projects')[0]['status'] == 'draft'
    ack.check()
    if screenshots: page.screenshot(path=str(screenshots/'desktop-draft.png'))
    confirm.click()
    expect(page.get_by_text('Выбрана H1 · Импорт XLSX/CSV по шаблону · версия 1', exact=True)).to_be_visible(timeout=10000)
    assert request('GET', '/api/projects')[0]['status'] == 'confirmed'
    print('PASS desktop: explicit checkbox, selected H1, confirmed backend', flush=True)
    page.get_by_role('button', name='История версий', exact=True).click()
    expect(page.get_by_text('Версия 1', exact=True)).to_be_visible()
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Начать новую редакцию', exact=True).click()
    expect(confirm).to_be_disabled(timeout=10000); expect(choice).to_have_value('')
    draft = request('GET', '/api/projects')[0]
    assert draft['version'] == 2 and draft['status'] == 'draft' and draft['passport']['decision'] is None
    request('GET', '/api/projects/'+project['id']+'/matches', expected=409)
    print('PASS desktop: history, revision, selection reset, matching blocked', flush=True)
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(choice).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    choice.select_option('H4'); ack.check(); expect(confirm).to_be_enabled(); confirm.click()
    expect(page.get_by_text('Выбрана H4', exact=False).first).to_be_visible(timeout=10000)
    saved = request('GET', '/api/projects')[0]
    assert saved['status'] == 'confirmed' and saved['passport']['decision']['hypothesis_id'] == 'H4'
    if screenshots: page.screenshot(path=str(screenshots/'mobile-confirmed.png'))
    print('PASS mobile 390px: no horizontal overflow, confirm H4', flush=True)


@contextmanager
def server(env):
    import httpx
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    env = {**env, 'OAUTH_PUBLIC_ORIGIN': base}
    proc = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(port), '--log-level', 'warning'], cwd=ROOT, env=env)
    try:
        for _ in range(100):
            if proc.poll() is not None: raise RuntimeError(f'Uvicorn exited {proc.returncode}')
            try:
                if httpx.get(base+'/api/health', timeout=0.5).status_code == 200: break
            except httpx.RequestError: pass
            time.sleep(0.1)
        else: raise RuntimeError('Uvicorn health timeout')
        yield base
    finally:
        proc.terminate()
        try: proc.wait(timeout=10)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait()


def http_mode(browser, env, screenshots):
    from playwright.sync_api import expect
    with server(env) as base:
        context = browser.new_context(base_url=base, viewport={'width':1366,'height':900}, reduced_motion='reduce')
        def request(method, path, body=None, headers=None, expected=200):
            kwargs = {'headers': headers or {}}
            if body is not None: kwargs['data'] = body
            response = context.request.fetch(path, method=method, **kwargs)
            assert response.status == expected, (method, path, response.status, response.text())
            return response.json()
        project = seed(request, base)
        page = context.new_page(); errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base+'/')
        scenario(page, request, project, screenshots)
        page.reload(); page.set_viewport_size({'width':1366,'height':900})
        page.get_by_role('button', name='Новая задача', exact=True).click(timeout=15000)
        expect(page.get_by_text('Выбрана H4', exact=False).first).to_be_visible(timeout=10000)
        assert not errors, errors
        context.close()
        print('PASS HTTP: reload, persisted decision, no JavaScript page errors', flush=True)
    # Restart using the same temporary database, not the developer database.
    with server(env) as base:
        context = browser.new_context(base_url=base, viewport={'width':1366,'height':900})
        page = context.new_page(); page.goto(base+'/')
        page.get_by_label('Электронная почта').fill(EMAIL); page.get_by_label('Пароль').fill(PASSWORD)
        page.get_by_role('button', name='Войти', exact=True).click()
        page.get_by_role('button', name='Новая задача', exact=True).click(timeout=15000)
        expect(page.get_by_text('Выбрана H4', exact=False).first).to_be_visible(timeout=10000)
        page.get_by_role('button', name='История версий', exact=True).click()
        expect(page.get_by_text('Версия 1', exact=True)).to_be_visible()
        expect(page.get_by_text('Версия 2', exact=True)).to_be_visible()
        context.close()
        print('PASS HTTP: restart, real login and both versions', flush=True)


def asgi_dom_mode(browser, env, screenshots):
    # Explicitly partial: JS/CSS and real app, no browser HTTP, cookies, navigation or CSP.
    os.environ.update(env)
    from fastapi.testclient import TestClient
    from app.main import app
    base = 'http://bizit.test'
    with TestClient(app, base_url=base) as client:
        def request(method, path, body=None, headers=None, expected=200):
            kwargs = {'headers': headers or {}}
            if body is not None: kwargs['json'] = body
            response = client.request(method, path, **kwargs)
            assert response.status_code == expected, (method, path, response.status_code, response.text)
            return response.json()
        project = seed(request, base)
        context = browser.new_context(viewport={'width':1366,'height':900}, reduced_motion='reduce')
        page = context.new_page(); errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_content('<!doctype html><html lang="ru"><head><title>BizIT</title></head><body><main id="root"></main></body></html>')
        def asgi_fetch(source, path, opts):
            assert path.startswith('/api/'), path
            response = client.request(opts.get('method','GET'), path, headers={'Origin':base,'X-BizIT-Request':'1',**opts.get('headers',{})}, content=opts.get('body'))
            return {'status':response.status_code,'headers':dict(response.headers),'text':response.text}
        page.expose_binding('asgiFetch', asgi_fetch)
        page.evaluate('''() => {window.fetch = async (path, opts={}) => {const r=await window.asgiFetch(path,opts);return new Response(r.status===204?null:r.text,{status:r.status,headers:r.headers});};history.replaceState=()=>{};}''')
        for path in ('style.css','reports.css','mascot/bizai.css'):
            page.add_style_tag(content=(ROOT/'app/static'/path).read_text(encoding='utf-8'))
        for path in ('mascot/bizai.js','mascot/interactions.js','chat-voice.js','mic-capture.js','report-art.js','app.js'):
            page.add_script_tag(content=(ROOT/'app/static'/path).read_text(encoding='utf-8'))
        scenario(page, request, project, screenshots)
        assert not errors, errors
        context.close()
        print('PASS ASGI-DOM only: no JavaScript page errors; HTTP, cookie and restart browser checks NOT performed', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium', help='Optional installed Chromium executable')
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--transport', choices=['http','asgi-dom'], default='http')
    args = parser.parse_args()
    if args.screenshots: args.screenshots.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory(prefix='bizit-stage2-') as tmp, sync_playwright() as pw:
        env = isolated_env(tmp)
        browser = pw.chromium.launch(headless=True, **({'executable_path':args.chromium} if args.chromium else {}))
        try:
            (http_mode if args.transport == 'http' else asgi_dom_mode)(browser, env, args.screenshots)
        finally: browser.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
