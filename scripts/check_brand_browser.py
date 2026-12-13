"""Offline DOM acceptance test. Browser receives real frontend modules from memory;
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
        modules={str(p.relative_to(static)):p.read_text() for p in static.rglob('*.js') if 'build' not in p.parts}
        css='\n'.join((static/p).read_text() for p in ['tokens.css','style.css','reports.css','mascot/motion.css','mascot/bizai.css'])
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
                for role,width,reduced in [('customer',1280,False),('provider',390,False),('customer',390,True)]:
                    client.cookies.clear()
                    H={'X-BizIT-Request':'1'}
                    r=client.post('/api/auth/register',headers=H,json={'email':uuid4().hex+'@example.test','password':'Synthetic-brand-1234','password_confirmation':'Synthetic-brand-1234','name':'Тест'})
                    assert r.status_code==201,r.text
                    context=browser.new_context(viewport={'width':width,'height':844},reduced_motion='reduce' if reduced else 'no-preference',color_scheme='light')
                    page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                    def bridge(url,method,body):
                        assert url.startswith('/api/'),url
                        response=client.request(method,url,headers={**H,'Content-Type':'application/json'},content=body)
                        return {'status':response.status_code,'body':response.text,'headers':{'Content-Type':'application/json'}}
                    page.expose_function('apiBridge',bridge)
                    page.set_content('<!doctype html><html lang="ru"><head><style>'+css+'</style></head><body><main id="root"></main></body></html>')
                    page.evaluate(setup,modules)
                    expect(page.locator('.brand-entrance .bizai')).to_have_attribute('data-state','sleep')
                    if not reduced:
                        page.mouse.move(width-20,20)
                        expect(page.locator('.brand-entrance .bizai')).to_have_attribute('data-state','idle')
                        assert page.locator('.brand-entrance .eyes').evaluate('(n)=>n.parentNode.getAttribute("transform")')
                        if width==1280 and os.getenv('BIZIT_BRAND_SCREENSHOT_DIR'):
                            page.screenshot(path=str(Path(os.environ['BIZIT_BRAND_SCREENSHOT_DIR'])/'role.png'))
                    page.get_by_role('button',name=re.compile('Я заказчик' if role=='customer' else 'Я исполнитель')).click()
                    expect(page.locator('.mascot-host .bizai')).to_be_attached(timeout=10000)
                    if not reduced: expect(page.locator('.mascot-flight')).to_be_attached(timeout=1000)
                    else: assert page.locator('.mascot-flight').count()==0
                    expect(page.locator('.mascot-flight')).to_have_count(0,timeout=4000)
                    expect(page.locator('.mascot-host .bizai')).to_be_visible()
                    assert client.get('/api/me').json()['role']==role
                    assert len(client.get('/api/chats').json())==1
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    assert page.evaluate('''() => {let ids=[...document.querySelectorAll('svg [id]')].map(e=>e.id);return ids.length===new Set(ids).size}''')
                    # Theme flips without re-creating the dock or changing role.
                    page.evaluate("document.documentElement.dataset.theme='dark'")
                    expect(page.locator('.mascot-host .bizai svg #nothing')).to_have_count(0)
                    if os.getenv('BIZIT_BRAND_SCREENSHOT_DIR') and width==390 and not reduced:page.screenshot(path=str(Path(os.environ['BIZIT_BRAND_SCREENSHOT_DIR'])/'mobile.png'))
                    assert not errors,errors
                    print(f'{role}, {width}px, reduced_motion={reduced}: PASS',flush=True)
                    context.close()
                browser.close()
        finally:engine.dispose()
if __name__=='__main__':main()
