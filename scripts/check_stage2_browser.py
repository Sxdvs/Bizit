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
from uuid import uuid4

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


def check_chat_layout_and_send(page, chat_id):
    from playwright.sync_api import expect

    field = page.get_by_role('textbox', name='Сообщение', exact=True)
    scroll = page.locator('.chat-column .main')
    panel = page.get_by_role('complementary', name='Паспорт проекта')
    message = 'Проверка отправки синтетического сообщения'
    requests = []
    pattern = '**/api/chats/'+chat_id+'/messages'

    def reply(route):
        if route.request.method == 'POST':
            requests.append(route)
        else:
            route.continue_()

    page.route(pattern, reply)
    field.fill(message)
    field.press('Enter')
    expect(field).to_have_value('')
    expect(page.get_by_text(message, exact=True)).to_be_visible()
    assert len(requests) == 1
    original = requests[0].request.post_data_json
    requests[0].fulfill(status=422, json={'detail':'Синтетическая ошибка отправки'})
    expect(field).to_have_value(message)
    expect(page.get_by_text('Синтетическая ошибка отправки', exact=True)).to_be_visible()
    page.get_by_role('button', name='Отправить', exact=True).click()
    expect(field).to_have_value('')
    expect(page.get_by_text(message, exact=True)).to_be_visible()
    assert len(requests) == 2 and requests[1].request.post_data_json['request_id'] == original['request_id']
    messages = [
        {'id':str(uuid4()), 'text':message, 'mine':True, 'role':'user'},
        *[{'id':str(uuid4()), 'text':f'Проверочный ответ {i}. '+'Синтетическое содержимое для прокрутки. '*15,
           'mine':False, 'role':'assistant'} for i in range(1,12)],
    ]
    requests[1].fulfill(status=200, json={'messages':messages})
    expect(page.get_by_text('Проверочный ответ 11.', exact=False)).to_be_visible()
    expect(field).to_have_value('')
    assert page.get_by_text(message, exact=True).count() == 1
    assert panel.bounding_box()['x'] >= scroll.bounding_box()['x'] + scroll.bounding_box()['width'] - 1
    assert panel.evaluate('element => element.scrollWidth <= element.clientWidth + 1')
    y_before = panel.bounding_box()['y']
    scroll.evaluate('element => element.scrollTop = 0')
    expect(page.get_by_role('button', name='К последним сообщениям')).to_be_visible()
    assert panel.bounding_box()['y'] == y_before
    chat_top = scroll.evaluate('element => element.scrollTop')
    assert panel.evaluate('element => { element.scrollTop = 120; return element.scrollTop; }') > 0
    assert scroll.evaluate('element => element.scrollTop') == chat_top
    page.unroute(pattern, reply)
    print('PASS desktop: independent chat/passport scroll, immediate clear, error restore, safe retry', flush=True)


def check_empty_chat_alignment(page):
    from playwright.sync_api import expect

    for width in (1366, 1050, 840, 390):
        page.set_viewport_size({'width':width,'height':900})
        expect(page.locator('.chat-empty')).to_be_visible()
        page.wait_for_function('''() => {
            const card = document.querySelector('.chat-empty').getBoundingClientRect();
            const input = document.querySelector('.composer').getBoundingClientRect();
            return Math.abs(card.left - input.left) < 1 && Math.abs(card.right - input.right) < 1;
        }''', timeout=4000)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.set_viewport_size({'width':1366,'height':900})
    print('PASS desktop/tablet/mobile: empty chat aligns with the composer', flush=True)


def scenario(page, request, project, screenshots, *, http=True):
    from playwright.sync_api import expect
    page.get_by_role('button', name='Новая задача', exact=True).click(timeout=15000)
    expect(page.get_by_role('progressbar', name='Заполненность паспорта')).to_have_attribute('value','100')
    expect(page.get_by_role('button', name='PDF', exact=True)).to_be_visible()
    assert page.locator('.attachment-tools input[type=file]').first.get_attribute('accept') == '.pdf'
    assert page.get_by_role('button',name='PDF / аудио',exact=True).count() == 0
    expect(page.locator('.chat-empty h1')).to_have_text('Что хотите улучшить в бизнесе?')
    assert page.locator('#chat-drawer').get_by_role('link', name='Документы', exact=True).count() == 0
    check_empty_chat_alignment(page)
    choice = page.get_by_role('combobox', name='Выберите гипотезу для пилота')
    confirm = page.get_by_role('button', name='Подтвердить задачу', exact=True)
    ack = page.get_by_role('checkbox', name='Я проверил факты', exact=False)
    expect(choice).to_be_hidden()
    assert page.locator('.passport-card').bounding_box()['height'] < 130
    if screenshots: page.screenshot(path=str(screenshots/'desktop-passport-compact.png'))
    page.get_by_text('Открыть паспорт',exact=True).click()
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
    if screenshots:
        page.get_by_role('complementary',name='Паспорт проекта').evaluate('element => element.scrollTop = 0')
        page.screenshot(path=str(screenshots/'desktop-draft.png'))
    confirm.click()
    expect(page.get_by_text('Импорт XLSX/CSV по шаблону', exact=True)).to_be_visible(timeout=10000)
    assert request('GET', '/api/projects')[0]['status'] == 'confirmed'
    print('PASS desktop: explicit checkbox, selected H1, confirmed backend', flush=True)
    panel = page.get_by_role('complementary', name='Паспорт проекта')
    assert not panel.get_by_text('История версий', exact=True).count()
    assert request('GET', '/api/projects/'+project['id']+'/versions')[0]['version'] == 1
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Изменить паспорт', exact=True).click()
    expect(confirm).to_be_disabled(timeout=10000); expect(choice).to_have_value('')
    draft = request('GET', '/api/projects')[0]
    assert draft['version'] == 2 and draft['status'] == 'draft' and draft['passport']['decision'] is None
    request('GET', '/api/projects/'+project['id']+'/matches', expected=409)
    print('PASS desktop: revision, selection reset, matching blocked, passport version hidden', flush=True)
    if http:
        check_chat_layout_and_send(page,project['chat_id'])
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(choice).to_be_hidden()
    page.get_by_role('button', name='Паспорт', exact=True).click()
    expect(choice).to_be_visible()
    expect(page.get_by_role('textbox', name='Сообщение', exact=True)).to_be_hidden()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    choice.select_option('H4'); ack.check(); expect(confirm).to_be_enabled(); confirm.click()
    expect(page.locator('.passport-report .panel').filter(has=page.get_by_text('Выбранная гипотеза', exact=True)).first).to_be_visible(timeout=10000)
    saved = request('GET', '/api/projects')[0]
    assert saved['status'] == 'confirmed' and saved['passport']['decision']['hypothesis_id'] == 'H4'
    if screenshots: page.screenshot(path=str(screenshots/'mobile-confirmed.png'))
    page.get_by_role('button', name='К чату', exact=True).click()
    expect(page.get_by_role('textbox', name='Сообщение', exact=True)).to_be_visible()
    print('PASS mobile 390px: passport toggle, no horizontal overflow, confirm H4', flush=True)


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
            return response.json() if response.status != 204 else None
        project = seed(request, base)
        page = context.new_page(); errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base+'/')
        scenario(page, request, project, screenshots)
        page.reload(); page.set_viewport_size({'width':1366,'height':900})
        page.get_by_role('button', name='Новая задача', exact=True).click(timeout=15000)
        page.get_by_text('Открыть паспорт',exact=True).click()
        expect(page.get_by_text('Выбранная гипотеза', exact=True)).to_be_visible(timeout=10000)
        page.get_by_role('button', name='Профиль', exact=True).click()
        expect(page.get_by_role('button', name='Вернуться в чат', exact=True)).to_be_visible()
        expect(page.get_by_role('link', name='К профилю', exact=True)).to_have_count(0)
        expect(page.get_by_role('link', name='Документы', exact=True)).to_be_visible()
        docs = request('GET','/api/documents')['documents']
        assert {doc['kind'] for doc in docs} == {'terms','privacy'}
        for doc in docs:
            assert request('GET','/api'+doc['url'])['text'].startswith('ТЕСТОВАЯ РЕДАКЦИЯ.')
        page.get_by_role('button', name='Вернуться в чат', exact=True).click()
        assert len(request('GET','/api/projects')) == 1
        page.get_by_role('button', name='Новый чат', exact=True).click()
        expect(page.get_by_role('progressbar', name='Заполненность паспорта')).to_have_attribute('value','0')
        entries = request('GET','/api/projects')
        assert len(entries) == 2
        empty = next(item for item in entries if item['version'] == 0)
        request('DELETE','/api/chats/'+empty['chat_id'],headers={'X-BizIT-Request':'1'},expected=204)
        assert len(request('GET','/api/projects')) == 1
        assert not errors, errors
        context.close()
        print('PASS HTTP: persisted passport, profile cleanup, explicit new chat creates one draft', flush=True)
    # Restart using the same temporary database, not the developer database.
    with server(env) as base:
        context = browser.new_context(base_url=base, viewport={'width':1366,'height':900}, color_scheme='dark')
        page = context.new_page(); page.goto(base+'/')
        hero = page.get_by_role('heading',name='От бизнес-задачи к IT-решению')
        form = page.get_by_role('heading',name='Войдите в BizIT')
        expect(hero).to_be_visible()
        expect(page.locator('.gate-mascot .bizai')).to_be_visible()
        assert hero.bounding_box()['x'] < form.bounding_box()['x']
        assert page.locator('.branded-gate').evaluate('element => getComputedStyle(element).backgroundColor') == 'rgb(0, 0, 0)'
        if screenshots: page.screenshot(path=str(screenshots/'desktop-login.png'))
        page.set_viewport_size({'width':390,'height':844})
        expect(form).to_be_visible()
        assert hero.bounding_box()['y'] < form.bounding_box()['y']
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.set_viewport_size({'width':1366,'height':900})
        page.get_by_label('Электронная почта').fill(EMAIL); page.get_by_label('Пароль').fill(PASSWORD)
        page.get_by_role('button', name='Войти', exact=True).click()
        page.get_by_role('button', name='Новая задача', exact=True).click(timeout=15000)
        page.get_by_text('Открыть паспорт',exact=True).click()
        expect(page.get_by_text('Выбранная гипотеза', exact=True)).to_be_visible(timeout=10000)
        versions = context.request.get('/api/projects/'+project['id']+'/versions').json()
        assert [version['version'] for version in versions] == [2,1]
        context.close()
        print('PASS HTTP: branded desktop and mobile login, restart and both server snapshots', flush=True)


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
            return response.json() if response.status != 204 else None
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
        for path in ('style.css','reports.css','mascot/bizai.css','entry.css'):
            page.add_style_tag(content=(ROOT/'app/static'/path).read_text(encoding='utf-8'))
        for path in ('mascot/bizai.js','mascot/interactions.js','chat-voice.js','mic-capture.js','report-art.js','app.js'):
            page.add_script_tag(content=(ROOT/'app/static'/path).read_text(encoding='utf-8'))
        scenario(page, request, project, screenshots, http=False)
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
