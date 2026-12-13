"""Optional offline Chromium acceptance check (requires playwright and Chromium).
Run: python -m scripts.check_quick_browser
Set CHROMIUM_EXECUTABLE for a system browser; otherwise uses Playwright Chromium.
"""
import os
import re
import tempfile
import threading
import time
import socket
from pathlib import Path
from uuid import uuid4


def main():
    with tempfile.TemporaryDirectory(prefix='bizit-browser-') as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'test.db'), APP_ENV='development',
                          BIZIT_LOCAL_DEMO='false', BIZIT_TELEGRAM_RUN_LOCAL='false', BIZIT_TELEGRAM_RUN_CRON='false',
                          COOKIE_SECURE='false', BIZIT_AI_TRACE='false', BIZIT_FRONTEND_BUNDLE='false', POLZA_API_KEY='')
        import uvicorn
        from playwright.sync_api import sync_playwright, expect
        from app.main import app
        from app.db import engine
        from app.schemas import AIResponse, Passport, ProviderProfile
        from app.services import llm
        turns = {
            'Сверяем складские остатки': {'process':'Сверка складских остатков'},
            'На это уходит слишком много времени': {'pain':'Долго сверяем остатки'},
            'Хочу быстрее узнать остатки': {'goal':'Быстрее узнать остатки', 'skills':['Складской учёт'],
                                             'success_check':'Сравним время сверки до и после.'},
        }
        questions = {
            'Сверяем складские остатки':'Что замедляет сверку?',
            'На это уходит слишком много времени':'Какой результат нужен? Когда?',
        }

        async def fake(kind, context, history, text):
            if kind == 'scoring':
                if text == 'Мы Складская команда':
                    return AIResponse(reply='Чем занимается команда?', provider=ProviderProfile(company='Складская команда')), {}
                assert text == 'Настраиваем складской учёт и 1С'
                return AIResponse(reply='Собрал черновик профиля.', provider=ProviderProfile(
                    company='Складская команда', skills=['Складской учёт','1С'], industries=['Торговля'],
                )), {}
            assert kind == 'diagnostic' and context['order_intake']
            return AIResponse(reply='Собираю заказ.', intake_question=questions.get(text), passport=Passport(**turns[text])), {}

        llm.configured=lambda:True
        llm.respond=fake
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='warning'))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        for _ in range(100):
            if server.started: break
            time.sleep(.05)
        assert server.started
        origin=f'http://127.0.0.1:{port}'; H={'X-BizIT-Request':'1'}
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True, executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None, args=['--no-sandbox'])
                customer=browser.new_context(base_url=origin,reduced_motion='reduce')
                seller=browser.new_context(base_url=origin); alternate=browser.new_context(base_url=origin)
                def register(ctx, role):
                    assert ctx.request.post('/api/auth/register',headers=H,data={'name':role,'email':uuid4().hex+'@example.test','password':'Synthetic-test-1234','password_confirmation':'Synthetic-test-1234'}).ok
                    assert ctx.request.put('/api/me/role',headers=H,data={'role':role}).ok
                register(customer,'customer');register(seller,'provider');register(alternate,'provider')
                for ctx, name in [(seller,'КубаньОПТ'), (alternate,'Складская команда')]:
                    response = ctx.request.put('/api/me/provider-profile',headers=H,data={
                        'company':name, 'skills':['Складской учёт'], 'industries':['Торговля'],
                    })
                    assert response.ok, response.text()
                errors = []
                def open_page(ctx):
                    page = ctx.new_page()
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(origin)
                    return page

                def sidebar_chat(page, group, title):
                    if page.viewport_size['width'] <= 680:
                        page.get_by_role('button',name='Список чатов',exact=True).click()
                    page.get_by_role('group',name=group,exact=True).get_by_role('button',name=title,exact=True).click()

                def check_demo_chat(page, title, screenshot_name):
                    source_title = page.locator('.thread-title').inner_text()
                    mutations = []
                    def observe(request):
                        if request.method != 'GET':
                            mutations.append(request.url)
                    page.on('request', observe)
                    sidebar_chat(page,'Проектные чаты',title)
                    expect(page.locator('.top-label').get_by_text('Демо-чат',exact=True)).to_be_visible()
                    expect(page.locator('.thread-title')).to_have_text(title)
                    expect(page.get_by_role('dialog')).to_have_count(0)
                    feed = page.get_by_role('log')
                    expect(feed.locator('.bubble')).to_have_count(1)
                    page.get_by_role('textbox',name='Сообщение',exact=True).fill('Пробное сообщение')
                    page.get_by_role('button',name='Отправить',exact=True).click()
                    expect(feed.get_by_text('Пробное сообщение',exact=True)).to_be_visible()
                    expect(feed.locator('.bubble')).to_have_count(3)
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    if os.getenv('BIZIT_BROWSER_SCREENSHOT'):
                        path = Path(os.environ['BIZIT_BROWSER_SCREENSHOT']).with_name(screenshot_name)
                        page.screenshot(path=path,animations='disabled')
                    sidebar_chat(page,'Диалоги с ИИ',source_title)
                    expect(page.locator('.demo-chat-label')).to_have_count(0)
                    page.reload()
                    sidebar_chat(page,'Проектные чаты',title)
                    expect(page.get_by_text('Пробное сообщение',exact=True)).to_be_visible()
                    sidebar_chat(page,'Диалоги с ИИ',source_title)
                    expect(page.locator('.demo-chat-label')).to_have_count(0)
                    page.remove_listener('request', observe)
                    assert not mutations, mutations

                page = open_page(customer)
                providers = {'КубаньОПТ':open_page(seller), 'Складская команда':open_page(alternate)}
                for provider in providers.values():
                    provider.get_by_role('button',name=re.compile('^Мой профиль')).click()
                    expect(provider.get_by_role('heading',name='Входящие заказы')).to_be_visible()

                page.bring_to_front()
                page.get_by_role('button',name='Новый чат').first.click()
                textbox = page.get_by_role('textbox',name='Сообщение',exact=True)
                company_samples = page.get_by_role('group',name='Проектные чаты',exact=True)
                expect(company_samples.get_by_role('button')).to_have_count(0)
                responses = ('Что замедляет сверку?', 'Какой результат вы хотите получить?',
                             'Я собрал заказ. Проверьте, как я понял задачу.')
                for text, reply in zip(turns, responses):
                    textbox.fill(text)
                    page.get_by_role('button',name='Отправить',exact=True).click()
                    expect(page.get_by_text(reply, exact=True)).to_be_visible(timeout=10000)
                    if reply.endswith('?'):
                        expect(company_samples.get_by_role('button')).to_have_count(0)
                expect(page.get_by_text('Сравним время сверки до и после.', exact=True)).to_be_visible()
                expect(page.get_by_text('Как поймём, что стало лучше', exact=True)).to_be_visible()
                expect(company_samples.get_by_role('button',name='КубаньОПТ',exact=True)).to_be_visible()
                expect(company_samples.get_by_role('button',name='СкладПоток',exact=True)).to_be_visible()
                for old_label in ['Дополнить паспорт', 'Критерии подбора', 'Уточнения:']:
                    expect(page.get_by_text(old_label, exact=False)).to_have_count(0)
                for old_action in ['Подобрать исполнителей', 'Подтвердить задачу']:
                    expect(page.get_by_role('button',name=old_action,exact=True)).to_have_count(0)

                page.set_viewport_size({'width':390,'height':844})
                expect(page.get_by_role('button',name='Прикрепить файл',exact=True)).to_be_visible()
                expect(page.get_by_role('button',name='Голосовой ввод',exact=True)).to_be_visible()
                expect(page.get_by_role('button',name='Отправить',exact=True)).to_be_hidden()
                textbox.fill('Мобильный черновик')
                expect(page.get_by_role('button',name='Отправить',exact=True)).to_be_visible()
                expect(page.get_by_role('button',name='Голосовой ввод',exact=True)).to_be_hidden()
                textbox.fill('')
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                if os.getenv('BIZIT_BROWSER_SCREENSHOT'):
                    page.locator('.order-card').scroll_into_view_if_needed()
                    page.screenshot(path=os.environ['BIZIT_BROWSER_SCREENSHOT'],animations='disabled')
                check_demo_chat(page, 'КубаньОПТ', 'demo-chat-customer.png')

                name = page.locator('.order-card').get_by_text('Исполнитель · ',exact=False).inner_text().split(' · ')[1]
                page.get_by_role('button',name='Отправить заказ',exact=True).click()
                expect(page.get_by_text('Заказ отправлен. Ждём ответа исполнителя.',exact=True)).to_be_visible()
                provider = providers.pop(name)
                provider.bring_to_front()
                card = provider.locator('.deal-card')
                expect(card.get_by_role('button',name='Принять заказ',exact=True)).to_be_visible(timeout=12000)
                expect(card.get_by_text('Сравним время сверки до и после.',exact=True)).to_be_visible()
                card.get_by_role('button',name='Отказаться',exact=True).click()
                expect(card.get_by_text('Отклонено',exact=True)).to_be_visible()

                page.bring_to_front()
                next_order = page.get_by_role('button',name='Отправить другому исполнителю',exact=True)
                expect(next_order).to_be_visible(timeout=12000)
                next_order.click()
                expect(page.get_by_text('Заказ отправлен. Ждём ответа исполнителя.',exact=True)).to_be_visible()
                other = next(iter(providers.values()))
                other.bring_to_front()
                other.get_by_role('button',name='Принять заказ',exact=True).click(timeout=12000)
                expect(other.get_by_text('Ждём решения заказчика',exact=True)).to_be_visible()
                page.bring_to_front()
                page.get_by_role('button',name='Принять исполнителя',exact=True).click(timeout=12000)
                expect(page.get_by_text('Предложить условия',exact=True)).to_be_visible(timeout=12000)
                other.bring_to_front()
                expect(other.get_by_text('Предложить условия',exact=True)).to_be_visible(timeout=12000)
                page.bring_to_front()
                page.get_by_role('textbox',name='Сообщение',exact=True).fill('Проверка общего чата')
                page.get_by_role('button',name='Отправить',exact=True).click()
                other.bring_to_front()
                expect(other.get_by_text('Проверка общего чата',exact=True)).to_be_visible(timeout=10000)
                other.get_by_role('button',name='Новый чат',exact=True).first.click()
                order_samples = other.get_by_role('group',name='Проектные чаты',exact=True)
                sample = order_samples.get_by_role('button',name='Маяк Опт',exact=True)
                expect(sample).to_have_count(0)
                other.get_by_role('textbox',name='Сообщение',exact=True).fill('Мы Складская команда')
                other.get_by_role('button',name='Отправить',exact=True).click()
                expect(other.get_by_text('Чем занимается команда?',exact=True)).to_be_visible()
                expect(other.get_by_text('Черновик профиля',exact=True)).to_be_visible()
                expect(sample).to_have_count(0)
                other.get_by_role('textbox',name='Сообщение',exact=True).fill('Настраиваем складской учёт и 1С')
                other.get_by_role('button',name='Отправить',exact=True).click()
                expect(sample).to_be_visible()
                expect(order_samples.get_by_role('button',name='Речной склад',exact=True)).to_be_visible()
                check_demo_chat(other, 'Маяк Опт', 'demo-chat-provider.png')
                other.get_by_role('button',name='Сохранить профиль',exact=True).click()
                expect(other.get_by_text('Профиль сохранён.',exact=True)).to_be_visible()

                llm.configured = lambda: False
                offline = customer.new_page()
                offline.on('pageerror', lambda error: errors.append(str(error)))
                offline.goto(origin)
                offline.get_by_role('button',name='Новый чат').first.click()
                expect(offline.get_by_text('Заполните три поля заказа ниже. Для диалога с ИИ подключите BizAI.',exact=True)).to_be_visible()
                expect(offline.get_by_text('Дополнить паспорт',exact=True)).to_have_count(0)
                assert not errors, errors
                browser.close()
                print('PASS: Chromium, демо-собеседники в проектных чатах, история после перезагрузки, сохранённый заказ и общий чат.')
        finally:
            server.should_exit=True;thread.join(timeout=10);engine.dispose()


if __name__=='__main__': main()
