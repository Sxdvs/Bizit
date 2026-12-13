"""Run the presentation using two tabs in ONE Chrome context, including actual logins."""
import os
import re
import secrets
from pathlib import Path

from playwright.sync_api import expect

from scripts.check_direct_browser import run
from scripts.direct_demo import seed


def check(browser, url):
    from app.db import SessionLocal

    password = secrets.token_urlsafe(16)
    with SessionLocal() as db:
        seed(db, password)
    context = browser.new_context(base_url=url, reduced_motion='reduce', color_scheme='light',
                                  device_scale_factor=2 if os.getenv('BIZIT_SCREENSHOTS') else 1, viewport={'width': 1200, 'height':820})
    context.set_default_timeout(12000)
    errors = []

    def snap(page, name):
        if folder := os.getenv('BIZIT_SCREENSHOTS'):
            page.screenshot(path=Path(folder)/(name+'.png'))

    def login(role):
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.get_by_label('Электронная почта').fill(role+'@example.test')
        page.get_by_label('Пароль',exact=True).fill(password)
        page.get_by_role('button',name='Войти',exact=True).click()
        expect(page.locator('.prepared-card')).to_be_visible(timeout=12000)
        expect(page.locator('.history .chat-link')).to_have_count(2)
        return page

    def send(sender, reader, text):
        sender.bring_to_front()
        sender.get_by_role('textbox',name='Сообщение',exact=True).fill(text)
        sender.get_by_role('button',name='Отправить',exact=True).click()
        expect(sender.get_by_text(text,exact=True)).to_be_visible()
        reader.bring_to_front()
        expect(reader.get_by_text(text,exact=True)).to_be_visible(timeout=12000)
        verify_sender(reader)

    def verify_sender(page):
        role = 'Исполнитель' if page == a else 'Заказчик'
        incoming = page.locator('.bubble.other:not(.archived) .message-name')
        expect(incoming).to_have_text(role)
        expect(incoming).to_be_visible()

    def verify_chat(page, history):
        page.bring_to_front()
        try:
            expect(page.locator('.live-chat-label')).to_be_visible(timeout=12000)
        except AssertionError:
            print('Missing chat', 'customer' if page == a else 'provider', errors,
                  page.locator('body').inner_text()[:1000])
            raise
        expect(page.locator('.message-text')).to_have_text(history)
        expect(page.locator('.message-name',has_text='История заказа')).to_have_count(4)
        expect(page.locator('.message-name',has_text='История анкеты')).to_have_count(4)
        expect(page.locator('.mascot-host')).to_have_count(0)

    def profile(page):
        page.get_by_role('button',name=re.compile('^Мой профиль')).click()
        expect(page.locator('#profile-invitations .deal-card')).to_have_count(1)

    a = login('customer')
    snap(a,'customer')
    a.get_by_role('button',name='Отправить заказ',exact=True).click()
    expect(a.get_by_text('Заказ отправлен.',exact=False)).to_be_visible()
    b = login('provider')
    expect(b.get_by_text('Принять заказ',exact=True)).to_have_count(0)
    first = a.locator('.message-text').all_text_contents() + b.locator('.message-text').all_text_contents()
    b.get_by_role('button',name='Подтвердить компетенции').click()
    expect(b.get_by_text('Пришёл подходящий заказ',exact=True)).to_be_visible(timeout=12000)
    snap(b,'incoming')
    b.get_by_role('button',name='Принять заказ',exact=True).click()
    expect(b.get_by_text('Вы согласились на заказ.',exact=False)).to_be_visible()
    a.bring_to_front()
    choose = a.get_by_role('button',name='Принять исполнителя',exact=True)
    expect(choose).to_be_visible(timeout=12000)
    expect(a.get_by_role('button',name='Отказаться',exact=True)).to_be_visible()
    for page in [a,b]:
        expect(page.locator('.history .chat-link')).to_have_count(2)
        expect(page.locator('.live-chat-label')).to_have_count(0)
    snap(a,'decision')
    choose.click()
    for page in [a,b]:
        verify_chat(page,first)
    send(a,b,'Когда можно начать?')
    send(b,a,'Начинаем завтра.')
    for page in [a,b]:
        page.reload()
        verify_chat(page,first+['Когда можно начать?','Начинаем завтра.'])
        verify_sender(page)
        snap(page,'joint-customer' if page == a else 'joint')
        if folder := os.getenv('BIZIT_SCREENSHOTS'):
            path = Path(folder)/('reply-customer.png' if page == a else 'reply-provider.png')
            page.locator('.bubble.other:not(.archived)').screenshot(path=path)
    profile(b)
    block = b.locator('#profile-invitations')
    expect(block.get_by_role('heading',name='Входящие заказы')).to_be_visible()
    expect(block.locator('.match-avatar')).to_have_text('АС')
    expect(block.locator('.deal-badge')).to_have_text('Общий чат открыт')
    for width in [1200, 390, 320, 768]:
        b.set_viewport_size({'width':width, 'height':844})
        assert block.evaluate('node => node.scrollWidth <= node.clientWidth')
        assert b.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert block.locator('h2').bounding_box()['x'] - block.bounding_box()['x'] >= 16
        if width in (1200,390):
            name = 'profile' if width == 1200 else 'mobile'
            snap(b,name)
            if folder := os.getenv('BIZIT_SCREENSHOTS'):
                block.screenshot(path=Path(folder)/(name+'-card.png'))
    b.set_viewport_size({'width':1200,'height':820})
    b.emulate_media(color_scheme='dark')
    expect(b.locator('html')).to_have_attribute('data-theme','dark')
    snap(b,'dark')
    b.emulate_media(color_scheme='light')
    expect(b.locator('html')).to_have_attribute('data-theme','light')
    block.get_by_role('button',name='Открыть чат').click()
    verify_chat(b,first+['Когда можно начать?','Начинаем завтра.'])
    verify_sender(b)
    for page in [b,a]:
        page.bring_to_front()
        page.get_by_role('button',name=re.compile('^02 ·')).click()
        expect(page.locator('.prepared-card')).to_be_visible()
    second = a.locator('.message-text').all_text_contents() + b.locator('.message-text').all_text_contents()
    assert len(second) == 8 and not set(first).intersection(second)
    b.get_by_role('button',name='Подтвердить компетенции').click()
    expect(b.get_by_text('Компетенции подтверждены.',exact=False)).to_be_visible()
    b.get_by_role('button',name=re.compile('^01 ·')).click()
    a.get_by_role('button',name='Отправить заказ',exact=True).click()
    b.bring_to_front()
    b.get_by_role('button',name='Посмотреть заказ').click()
    expect(b.get_by_text('Пришёл подходящий заказ',exact=True)).to_be_visible()
    profile(b)
    b.get_by_role('button',name='Принять заказ',exact=True).click()
    expect(b.get_by_text('Ждём решения заказчика',exact=True)).to_be_visible()
    a.bring_to_front()
    profile(a)
    expect(choose).to_be_visible(timeout=12000)
    snap(a,'decision-profile')
    if os.getenv('BIZIT_CHECK_DECLINE'):
        a.set_viewport_size({'width':320,'height':844})
        assert a.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        expect(choose).to_be_visible()
        a.set_viewport_size({'width':1200,'height':820})
        a.get_by_role('button',name='Отказаться',exact=True).click()
        expect(a.get_by_text('Вы отказались',exact=True)).to_be_visible()
        b.bring_to_front()
        expect(b.get_by_text('Заказчик отказался',exact=True)).to_be_visible(timeout=12000)
        for page in [a,b]:
            if folder := os.getenv('BIZIT_SCREENSHOTS'):
                name = 'declined-customer' if page == a else 'declined-provider'
                page.locator('#profile-invitations').screenshot(path=Path(folder)/(name+'.png'))
                page.locator('#profile-invitations .deal-heading').screenshot(
                    path=Path(folder)/(name+'-heading.png'))
            expect(page.locator('.history .chat-link')).to_have_count(3)
            page.get_by_role('button',name=re.compile('^02 ·')).click()
            expect(page.get_by_text('Общий чат не создан.',exact=False)).to_be_visible()
            expect(page.locator('.message-text')).to_have_count(4)
        assert not errors,errors
        print('PASS customer declined, both profiles updated, no second chat and both histories private')
        return
    choose.click()
    for page in [a,b]:
        verify_chat(page, second)
        profile(page)
        expect(page.locator('#profile-invitations .deal-card-actions button')).to_have_text(['Открыть чат'])
        expect(page.locator('.history .chat-link')).to_have_count(4)
    b.on('dialog',lambda dialog: dialog.accept())
    b.get_by_role('button',name='Выйти',exact=True).click()
    expect(b.get_by_role('button',name='Войти',exact=True)).to_be_visible()
    a.bring_to_front()
    a.reload()
    verify_chat(a, second)
    assert not errors,errors
    print('PASS two tabs, both sequences, notification, both histories, live chat, single profile card, isolated logout')


if __name__ == '__main__':
    run(check)
