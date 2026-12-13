"""Offline browser + real server API test. SMTP intercepted; no outbound email."""
import os, tempfile, re
from pathlib import Path
from uuid import uuid4


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'test.db'),APP_ENV='development',COOKIE_SECURE='false',POLZA_API_KEY='',BIZIT_LOCAL_DEMO='false',BIZIT_TELEGRAM_RUN_LOCAL='false',BIZIT_TELEGRAM_RUN_CRON='false',BIZIT_FRONTEND_BUNDLE='false',SMTP_HOST='smtp.example.test',SMTP_FROM='bizit@example.test',SMTP_USERNAME='',SMTP_PASSWORD='',SMTP_MODE='ssl')
        from fastapi.testclient import TestClient
        from playwright.sync_api import sync_playwright, expect
        from app.main import app
        from app.db import engine
        from app.services import password_reset
        from unittest.mock import patch
        static=Path(__file__).resolve().parents[1]/'app/static'
        modules={str(p.relative_to(static)):p.read_text() for p in static.rglob('*.js') if 'build' not in p.parts}
        css='\n'.join((static/p).read_text() for p in ['tokens.css','style.css','reports.css','mascot/motion.css','mascot/bizai.css'])
        setup=r'''async (sources) => {
          const urls={};function load(name){if(urls[name])return urls[name];let source=sources[name];if(source===undefined)throw new Error(name);
            source=source.replace(/(['"])(\.\/[^'"\s]+\.js(?:\?v=\d+)?)\1/g,(all,q,rel)=>{let path=name.split('/').slice(0,-1).concat(rel.split('?')[0].slice(2)).join('/');return JSON.stringify(load(path));});
            return urls[name]=URL.createObjectURL(new Blob([source],{type:'text/javascript'}));}
          window.fetch=async (url,options={})=>{const r=await apiBridge(String(url),options.method||'GET',options.body||null);return new Response(r.status===204?null:r.body,{status:r.status,headers:r.headers});};
          await import(load('app.js'));
        }'''
        try:
            with TestClient(app) as client, sync_playwright() as pw, patch.object(password_reset,'send_mail') as mail:
                browser=pw.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None,args=['--no-sandbox'])
                for width,theme in [(1280,'light'),(390,'dark')]:
                    client.cookies.clear();mail.reset_mock()
                    email=uuid4().hex+'@example.test'; old='Synthetic-Old-1234'; new='Synthetic-New-1234'
                    context=browser.new_context(viewport={'width':width,'height':844},color_scheme=theme,reduced_motion='reduce')
                    page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                    def bridge(url,method,body):
                        assert url.startswith('/api/'),url
                        response=client.request(method,url,headers={'X-BizIT-Request':'1','Content-Type':'application/json'},content=body)
                        return {'status':response.status_code,'body':response.text,'headers':{'Content-Type':'application/json'}}
                    page.expose_function('apiBridge',bridge)
                    page.set_content('<!doctype html><html lang="ru"><head><style>'+css+'</style></head><body><main id="root"></main></body></html>')
                    page.evaluate(setup,modules)
                    expect(page.get_by_role('heading',name='Войдите в BizIT')).to_be_visible()
                    field=page.get_by_label('Пароль',exact=True)
                    field.fill(old);page.get_by_role('button',name='Показать пароль',exact=True).click();expect(field).to_have_attribute('type','text')
                    page.get_by_role('button',name='Скрыть пароль',exact=True).click();expect(field).to_have_attribute('type','password')
                    page.get_by_role('button',name='Нет аккаунта? Зарегистрироваться').click()
                    page.get_by_label('Ваше имя').fill('Синтетический пользователь')
                    page.get_by_label('Электронная почта').fill(email)
                    page.get_by_label('Пароль (от 12 символов)',exact=True).fill(old)
                    confirm=page.get_by_label('Повторите пароль',exact=True);confirm.fill(new)
                    assert not confirm.evaluate('(e)=>e.checkValidity()')
                    confirm.fill(old);page.get_by_role('button',name='Зарегистрироваться',exact=True).click()
                    expect(page.get_by_role('heading',name='Как вы хотите использовать BizIT?')).to_be_visible()
                    assert mail.call_count==1 and email in mail.call_args.args[2] and old not in mail.call_args.args[2]
                    page.once('dialog',lambda dialog:dialog.accept())
                    page.get_by_role('button',name='Выйти',exact=True).click()
                    # logout preserves register mode in prior versions; move to login if necessary
                    if page.get_by_role('button',name='Уже есть аккаунт? Войти').count():page.get_by_role('button',name='Уже есть аккаунт? Войти').click()
                    page.get_by_role('button',name='Забыли пароль?').click()
                    page.get_by_label('Электронная почта').fill(email)
                    page.get_by_role('button',name='Получить временный пароль').click()
                    expect(page.get_by_label('Временный пароль из письма')).to_be_visible()
                    assert mail.call_count==2
                    token=re.search(r'Временный пароль:\n([A-Za-z0-9_-]{43})',mail.call_args.args[2]).group(1)
                    page.get_by_label('Временный пароль из письма').fill(token)
                    page.get_by_label('Новый пароль (от 12 символов)').fill(new)
                    page.get_by_label('Повторите новый пароль').fill(new)
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    if os.getenv('BIZIT_AUTH_SCREENSHOT_DIR'):
                        # screenshots deliberately contain no credentials
                        for item in page.locator('input').all(): item.fill('')
                        page.screenshot(path=str(Path(os.environ['BIZIT_AUTH_SCREENSHOT_DIR'])/f'auth-recovery-{width}.png'))
                        page.get_by_label('Электронная почта').fill(email);page.get_by_label('Временный пароль из письма').fill(token)
                        page.get_by_label('Новый пароль (от 12 символов)').fill(new);page.get_by_label('Повторите новый пароль').fill(new)
                    page.get_by_role('button',name='Изменить пароль').click()
                    expect(page.get_by_role('heading',name='Войдите в BizIT')).to_be_visible()
                    page.get_by_label('Электронная почта').fill(email);page.get_by_label('Пароль',exact=True).fill(new)
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.get_by_role('heading',name='Как вы хотите использовать BizIT?')).to_be_visible()
                    assert not errors,errors
                    print(f'{width}px {theme}: register / reveal / reset / login PASS',flush=True)
                    context.close()
                browser.close()
        finally:engine.dispose()
if __name__=='__main__':main()
