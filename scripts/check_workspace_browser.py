"""Workspace DOM acceptance test. Browser receives real frontend modules from memory;
API calls use isolated FastAPI TestClient, not external network. HTTP/CSP integration
is separately checked via normal server tests. python -m scripts.check_brand_browser
"""
import os, tempfile, re, json
from pathlib import Path
from uuid import uuid4

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'test.db'),APP_ENV='development',COOKIE_SECURE='false',POLZA_API_KEY='',BIZIT_LOCAL_DEMO='false',BIZIT_TELEGRAM_RUN_LOCAL='false',BIZIT_TELEGRAM_RUN_CRON='false',BIZIT_FRONTEND_BUNDLE='false')
        from fastapi.testclient import TestClient
        from playwright.sync_api import sync_playwright, expect
        from app.main import app
        from app.db import engine
        static=Path(__file__).resolve().parents[1]/'app/static'
        modules={p.relative_to(static).as_posix():p.read_text(encoding='utf-8') for p in static.rglob('*.js') if 'build' not in p.parts}
        css='\n'.join((static/p).read_text(encoding='utf-8') for p in ['tokens.css','style.css','reports.css','mascot/motion.css','mascot/bizai.css'])
        setup=r'''async (sources) => {
          const urls={};function load(name){if(urls[name])return urls[name];let source=sources[name];if(source===undefined)throw new Error(name);
            source=source.replace(/(['"])(\.\/[^'"\s]+\.js(?:\?v=\d+)?)\1/g,(all,q,rel)=>{let path=name.split('/').slice(0,-1).concat(rel.split('?')[0].slice(2)).join('/');return JSON.stringify(load(path));});
            return urls[name]=URL.createObjectURL(new Blob([source],{type:'text/javascript'}));}
          window.fetch=async (url,options={})=>{const r=await apiBridge(String(url),options.method||'GET',options.body||null);return new Response(r.status===204?null:r.body,{status:r.status,headers:r.headers});};
          await import(load('app.js'));window.brandModules={load};
        }'''
        try:
            with TestClient(app) as client, sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None,args=['--no-sandbox'])
                for role,width,reduced in [('customer',1280,True),('provider',390,True)]:
                    client.cookies.clear()
                    H={'X-BizIT-Request':'1'}
                    r=client.post('/api/auth/register',headers=H,json={'email':uuid4().hex+'@example.test','password':'Synthetic-brand-1234','password_confirmation':'Synthetic-brand-1234','name':'Тест'})
                    assert r.status_code==201,r.text
                    assert client.put('/api/me/role',headers=H,json={'role':role}).is_success
                    if role=='customer':
                        cid=client.post('/api/chats',headers=H).json()['id']
                        item={'title':'OCR','expected_effect':'Меньше ручного ввода','test_method':'Проверить накладные','success_threshold':'Ошибок меньше','relevance':'high','relevance_reason':'Прямая связь с проблемой'}
                        low={**item,'title':'Смена ERP','relevance':'low','relevance_reason':'Избыточно для задачи'}
                        assert client.put('/api/chats/'+cid+'/passport',headers=H,json={'pain':'Ручной ввод','goal':'Быстрее','testable_hypotheses':[low,item]}).is_success
                    context=browser.new_context(viewport={'width':width,'height':844},reduced_motion='reduce' if reduced else 'no-preference',color_scheme='light')
                    page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                    def bridge(url,method,body):
                        assert url.startswith('/api/'),url
                        response=client.request(method,url,headers={**H,'Content-Type':'application/json'},content=body)
                        return {'status':response.status_code,'body':response.text,'headers':{'Content-Type':'application/json'}}
                    page.expose_function('apiBridge',bridge)
                    page.set_content('<!doctype html><html lang="ru"><head><style>'+css+'</style></head><body><main id="root"></main></body></html>')
                    page.evaluate(setup,modules)
                    expect(page.locator('.shell')).to_be_visible(timeout=10000)
                    if width>680:
                        expect(page.get_by_text('Для создания заказа в чате подключите BizAI.',exact=True)).to_be_visible()
                        expect(page.get_by_text('Дополнить паспорт',exact=True)).to_have_count(0)
                        page.get_by_role('button',name='Свернуть боковую панель').click()
                        expect(page.locator('.side')).to_have_class(re.compile('rail'))
                        assert abs(page.locator('.side').bounding_box()['width']-64)<2
                        page.get_by_role('button',name='Развернуть боковую панель').click()
                        grip=page.locator('.sidebar-grip'); grip.focus(); grip.press('End')
                        assert abs(page.locator('.side').bounding_box()['width']-420)<2
                        grip.press('Home'); assert abs(page.locator('.side').bounding_box()['width']-64)<2
                    else:
                        page.get_by_role('button',name='Список чатов').click()
                    page.locator('.account-link').click()
                    try: expect(page.get_by_role('heading',name='Организация',exact=True)).to_be_visible(timeout=10000)
                    except Exception:
                        print('UI errors:',errors,'content:',page.locator('body').inner_text()[:1000],flush=True);raise
                    expect(page.get_by_role('button',name='Найти сведения')).to_be_visible()
                    expect(page.get_by_role('button',name='Сменить роль')).to_have_count(0)
                    expect(page.get_by_text('Найти в ФНС',exact=True)).to_have_count(0)
                    expect(page.locator('.fns-manual, .profile-shortcuts')).to_have_count(0)
                    expect(page.get_by_text('Региональный реестр',exact=True)).to_have_count(0)
                    expect(page.locator('#profile-invitations')).to_be_visible()
                    if role=='provider':
                        page.get_by_text('Опубликованные заказы',exact=True).click()
                        expect(page.locator('#profile-orders')).to_be_visible()
                    page.locator('.company-panel').get_by_label('Название',exact=True).fill('Новая компания')
                    page.locator('.company-panel').get_by_role('button',name='Сохранить',exact=True).click()
                    expect(page.locator('.profile-identity h1')).to_have_text('Новая компания')
                    assert client.get('/api/me').json()['profile']['company']=='Новая компания'
                    page.locator('.company-extra summary').click()
                    expect(page.get_by_label('Код региона')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    if width<=680: page.get_by_role('button',name='Список чатов').click()
                    page.get_by_role('button',name='Главная',exact=True).click()
                    heading = 'Расскажите о задаче бизнеса' if role == 'customer' else 'Расскажите о своей команде'
                    expect(page.get_by_role('heading',name=heading,exact=True)).to_be_visible()
                    expect(page.locator('.demo-results, .demo-library')).to_have_count(0)
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    page.once('dialog',lambda dialog:dialog.dismiss())
                    page.get_by_role('button',name='Выйти',exact=True).click()
                    expect(page.locator('.shell')).to_be_visible()
                    assert client.get('/api/me').is_success
                    page.once('dialog',lambda dialog:dialog.accept())
                    page.get_by_role('button',name='Выйти',exact=True).click()
                    expect(page.get_by_role('heading',name='Войдите в BizIT')).to_be_visible()
                    assert not errors,errors
                    print(f'{role}, {width}px: profile / home / logout / navigation PASS',flush=True)
                    context.close()
                browser.close()
        finally:engine.dispose()
if __name__=='__main__':main()
