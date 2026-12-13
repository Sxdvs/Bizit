"""Offline browser acceptance: real DOM and FastAPI, synthetic audio/upstream.
Run with Playwright/Chromium installed: python -m scripts.check_voice_browser.
This does not test physical microphone permissions or real Polza delivery.
"""
import os
import tempfile
from pathlib import Path
from uuid import uuid4


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'test.db'), APP_ENV='development',
                          COOKIE_SECURE='false', POLZA_API_KEY='offline-synthetic', AI_SYNTHETIC_ONLY_ACK='true',
                          BIZIT_LOCAL_DEMO='false', BIZIT_TELEGRAM_RUN_LOCAL='false', BIZIT_TELEGRAM_RUN_CRON='false',
                          BIZIT_FRONTEND_BUNDLE='false', BIZIT_AI_TRACE='false')
        from fastapi.testclient import TestClient
        from playwright.sync_api import sync_playwright, expect
        from app.main import app
        from app.db import engine
        from app.services import attachments, llm
        from app.schemas import AIResponse
        calls = []
        async def transcribe(data, mime, *, model):
            assert data and mime in attachments.AUDIO_TYPES
            calls.append((len(data), mime))
            return {'text':'Синтетическая запись для проверки'}
        async def reply(kind, context, history, text):
            return AIResponse(reply='Принято'), {}
        attachments.transcribe = transcribe
        llm.respond = reply
        static = Path(__file__).resolve().parents[1]/'app/static'
        modules = {str(p.relative_to(static)):p.read_text() for p in static.rglob('*.js') if 'build' not in p.parts}
        css = '\n'.join((static/p).read_text() for p in ['tokens.css','style.css','reports.css','mascot/motion.css','mascot/bizai.css'])
        setup = r'''async (sources) => {
          const urls={};function load(name){if(urls[name])return urls[name];let source=sources[name];if(source===undefined)throw new Error(name);
            source=source.replace(/(['"])(\.\/[^'"\s]+\.js(?:\?v=\d+)?)\1/g,(all,q,rel)=>{let path=name.split('/').slice(0,-1).concat(rel.split('?')[0].slice(2)).join('/');return JSON.stringify(load(path));});
            return urls[name]=URL.createObjectURL(new Blob([source],{type:'text/javascript'}));}
          // Synthetic MediaRecorder events exercise the real UI lifecycle without an actual mic.
          Object.defineProperty(window,'isSecureContext',{value:true,configurable:true});
          Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[{stop(){}}]})},configurable:true});
          window.MediaRecorder=class extends EventTarget{static isTypeSupported(){return true;} constructor(){super();this.mimeType='audio/webm';this.state='inactive';}
            start(){this.state='recording';}stop(){this.state='inactive';setTimeout(()=>{this.dispatchEvent(new BlobEvent('dataavailable',{data:new Blob(['synthetic sound'],{type:'audio/webm'})}));this.dispatchEvent(new Event('stop'));},30);}};
          window.confirm=()=>true;
          window.fetch=async (url,options={})=>{let body=options.body||null;if(body instanceof Blob)body=Array.from(new Uint8Array(await body.arrayBuffer()));const r=await apiBridge(String(url),options.method||'GET',body,options.headers||{});return new Response(r.status===204?null:r.body,{status:r.status,headers:r.headers});};
          await import(load('app.js'));
        }'''
        try:
            with TestClient(app) as client, sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None,args=['--no-sandbox'])
                for width,mobile in [(1280,False),(390,True)]:
                    client.cookies.clear(); H={'X-BizIT-Request':'1'}
                    r=client.post('/api/auth/register',headers=H,json={'email':uuid4().hex+'@example.test','password':'Synthetic-voice-1234','password_confirmation':'Synthetic-voice-1234','name':'Тест'})
                    assert r.status_code==201,r.text
                    assert client.put('/api/me/role',headers=H,json={'role':'customer'}).is_success
                    cid=client.post('/api/chats',headers=H).json()['id']
                    context=browser.new_context(viewport={'width':width,'height':844},has_touch=mobile,reduced_motion='reduce')
                    page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                    def bridge(url,method,body,headers):
                        assert url.startswith('/api/'),url
                        response=client.request(method,url,headers={**H,**headers},content=bytes(body) if isinstance(body,list) else body)
                        return {'status':response.status_code,'body':response.text,'headers':{'Content-Type':'application/json'}}
                    page.expose_function('apiBridge',bridge)
                    page.set_content('<!doctype html><html lang="ru"><head><style>'+css+'</style></head><body><main id="root"></main></body></html>')
                    page.evaluate(setup,modules)
                    mic=page.locator('.mic-button'); expect(mic).to_be_visible(timeout=10000)
                    if mobile:
                        # Synthetic pointer events target the real touch handlers.
                        pointer=lambda typ,i:mic.evaluate('(n,args)=>n.dispatchEvent(new PointerEvent(args[0],{pointerType:"touch",pointerId:args[1],isPrimary:true,bubbles:true,cancelable:true}))',[typ,i])
                        pointer('pointerdown',1);pointer('pointerup',1)
                        pointer('pointerdown',2);expect(mic).to_have_attribute('aria-label','Остановить запись')
                        page.wait_for_timeout(350);pointer('pointerup',2)
                    else:
                        mic.click();expect(mic).to_have_attribute('aria-label','Остановить запись');page.wait_for_timeout(350);mic.click()
                    box=page.get_by_role('textbox',name='Сообщение',exact=True)
                    expect(box).to_have_value('Синтетическая запись для проверки',timeout=10000)
                    expect(box).to_be_editable();assert len(calls)==(2 if mobile else 1)
                    assert all(not c['messages'] for c in [client.get('/api/chats/'+x['id']+'/messages').json() for x in client.get('/api/chats').json()])
                    box.fill('Исправленная голосовая запись')
                    page.get_by_role('button',name='Отправить',exact=True).click()
                    expect(page.get_by_text('Исправленная голосовая запись',exact=True)).to_be_visible(timeout=10000)
                    assert any(any(m['text']=='Исправленная голосовая запись' for m in client.get('/api/chats/'+x['id']+'/messages').json()['messages']) for x in client.get('/api/chats').json())
                    assert not errors,errors
                    print(f'{width}px: capture / transcript review / edited message saved PASS',flush=True)
                    context.close()
                browser.close()
        finally:engine.dispose()
if __name__=='__main__':main()
