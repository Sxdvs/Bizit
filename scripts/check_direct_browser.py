"""Offline check with a temporary database and two isolated Chrome sessions."""
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright, expect


def account(browser, url, role):
    ctx = browser.new_context(base_url=url, reduced_motion='reduce')
    headers = {'X-BizIT-Request':'1'}
    password = 'Synthetic-test-1234'
    assert ctx.request.post('/api/auth/register', headers=headers, data=dict(
        name=role, email=role+'@example.test', password=password, password_confirmation=password)).ok
    assert ctx.request.put('/api/me/role', headers=headers, data={'role':role}).ok
    page = ctx.new_page()
    page.set_default_timeout(10000)
    page.on('pageerror', lambda e: print('Page error', e))
    page.goto(url)
    page.get_by_role('button', name='Новый чат').first.click()
    return page


def check(browser, url):
    a = account(browser, url, 'customer')
    b = account(browser, url, 'provider')
    for key, value in [('Текущий процесс','Склад'), ('Проблема','Медленно'), ('Цель','Ускорить')]:
        a.get_by_label(key, exact=True).fill(value)
    a.locator('.manualform').get_by_text('Сохранить', exact=True).click()
    expect(a.get_by_text('Заказ сохранён.', exact=False)).to_be_visible()
    b.get_by_text('Заполнить профиль вручную').click()
    for key, value in [('Название компании','Кубань'), ('Навыки (','1С'), ('Отрасли (','Торговля'),
                       ('Портфолио (','Кейс'), ('Пилот от','1000'), ('Старт через','1'), ('Длительность работ','5')]:
        b.locator('.manualform').get_by_label(key).first.fill(value)
    b.locator('.manualform').get_by_text('Сохранить',exact=True).click()
    b.get_by_label('Почта заказчика').fill('customer@example.test')
    b.get_by_text('Разрешить чат и передать историю').click()
    a.on('dialog', lambda d: d.accept())
    a.get_by_text('Войти в чат с исполнителем').click()
    b.get_by_role('button',name='Кубань · Ускорить').first.click()
    for sender, reader, text in [(a,b,'Привет от заказчика'),(b,a,'Ответ команды')]:
        sender.get_by_role('textbox', name='Сообщение', exact=True).fill(text)
        sender.get_by_role('button',name='Отправить', exact=True).click()
        expect(reader.get_by_text(text,exact=True)).to_be_visible(timeout=12000)
    for page in [a,b]:
        page.reload()
        page.get_by_role('button',name='Кубань · Ускорить').first.click()
        expect(page.get_by_text('Ответ команды',exact=True)).to_be_visible()
    print('PASS two browsers, forms, discovery, messages, persistence')


def run(check):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        os.environ.update(DATABASE_URL='sqlite:///'+str(Path(tmp)/'test.db'), APP_ENV='development',
                          BIZIT_LOCAL_DEMO='false', BIZIT_TELEGRAM_RUN_LOCAL='false', COOKIE_SECURE='false',
                          BIZIT_FRONTEND_BUNDLE='false', POLZA_API_KEY='')
        from app.main import app
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='warning'))
        thread = threading.Thread(target=server.run,daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            check(pw.chromium.launch(channel='chrome'), f'http://127.0.0.1:{port}')
        finally:
            server.should_exit = True
            thread.join(10)


if __name__ == '__main__':
    run(check)
