import { tabUrl } from './tab-session.js';
import { api } from './api.js?v=54';
import { attachFormSubmit } from './forms.js?v=2';
import { btn, el, panel, showError, txt, wrap } from './ui.js?v=40';

export const paymentLabels = {
    awaiting_checkout:'Оператор готовит ссылку на оплату',
    awaiting_payment:'Ожидается подтверждение оплаты',
    funded:'Оплата подтверждена у платёжного партнёра',
    release_pending:'Результат принят, ожидается подтверждение выплаты',
    disputed:'Открыт спор, решение по средствам ожидается',
    released:'Выплата подтверждена',
    refunded:'Возврат подтверждён',
    cancelled:'Оплата отменена',
};

const inboxLabels = {
    provider_ready:'Исполнитель готов взять заказ. Подтвердите выбор или откажитесь.',
    provider_declined:'Заказчик отказался от сотрудничества.',
    matching_order:'Пришёл подходящий заказ', new_order:'Опубликован подходящий заказ', invited:'Получено приглашение', applied:'Получен отклик',
    matched:'Открыт проектный чат', declined:'Предложение отклонено',
};

export function inboxPanel(result, onUnread) {
    const title = el('h2',{},'Уведомления');
    const contents = el('div',{class:'entry-list'});
    let items = result.items;
    let unread = result.unread;
    let hasMore = result.has_more, offset = 0;
    function draw() {
        onUnread(unread);
        contents.replaceChildren(...(items.length ? items.map(item => {
            const message = inboxLabels[item.kind] || paymentLabels[item.kind.replace(/^payment_/, '')];
            const target = item.kind === 'new_order' ? '#profile-orders' : '#profile-invitations';
            return el('div',{class:'panel'},el('strong',{},message || 'Обновление по проекту'),
                el('small',{},new Date(item.created_at).toLocaleString('ru-RU')),
                el('a',{href:target},item.kind === 'new_order' ? 'К заказам' : 'К сделкам'),
                item.read ? null : btn('Прочитано',wrap(async () => {
                    const changed = await api('/me/notifications/'+item.id+'/read','POST');
                    items = items.map(previous => previous.id === item.id ? changed : previous);
                    unread = Math.max(0, unread - 1);
                    draw();
                })));
        }) : [txt('Уведомлений пока нет.')]));
        if (offset > 0) contents.append(btn('Предыдущие',wrap(() => load(offset-30))));
        if (hasMore) contents.append(btn('Следующие',wrap(() => load(offset+30))));
    }
    async function load(nextOffset) {
        const next = await api('/me/notifications?offset='+nextOffset);
        offset = nextOffset;
        items = next.items;
        unread = next.unread;
        hasMore = next.has_more;
        draw();
    }
    const reload = btn('Обновить',wrap(() => load(0)));
    draw();
    return el('section',{class:'panel'},title,reload,contents);
}

export function reputationPanel(scores) {
    const names = {customer:'Как заказчик',provider:'Как исполнитель'};
    return panel('Рейтинг', ...Object.entries(scores).map(([role, score]) =>
        el('div',{},el('strong',{},names[role]),
            txt(score.reviews ? score.score+' из 5 · оценок: '+score.reviews : 'Оценок пока нет.'),
            score.invitation_responses ? txt('Принято приглашений: '+score.invitation_acceptance_percent+' % · ответов: '+score.invitation_responses) : null)));
}

export function providerSitePanel(website, onSaved) {
    const url = el('input',{type:'url',required:'',maxlength:'2048',value:website || '',placeholder:'https://example.ru'});
    const preview = el('div',{class:'entry-list'});
    const form = el('form',{class:'manualform'},el('label',{class:'field'},'Адрес сайта компании',url));
    attachFormSubmit(form,'Найти данные на сайте',async () => {
        const result = await api('/me/provider-site/preview','POST',{url:url.value.trim()});
        const useName = result.company ? el('input',{type:'checkbox',checked:''}) : null;
        const useLogo = result.logo_url ? el('input',{type:'checkbox'}) : null;
        const confirm = el('form',{class:'manualform'},
            txt('Источник: '+result.site_url),
            useName ? el('label',{class:'checkfield'},useName,'Название: '+result.company) : txt('Название не найдено.'),
            useLogo ? el('label',{class:'checkfield'},useLogo,'Использовать логотип как фото профиля',
                el('img',{src:tabUrl(result.logo_url),alt:'Предпросмотр логотипа',width:'64',height:'64'})) : null);
        attachFormSubmit(confirm,'Применить к профилю',async () => {
            const profile = await api('/me/provider-site','PUT',{
                revision:result.revision,use_company:Boolean(useName?.checked),use_logo:Boolean(useLogo?.checked),
            });
            onSaved(profile);
            preview.replaceChildren(el('p',{role:'status'},'Сведения о сайте сохранены.'));
        });
        preview.replaceChildren(confirm);
    });
    return el('details',{class:'panel'},el('summary',{},'Заполнить профиль по сайту'),form,preview);
}

const operations = {
    awaiting_checkout:[['checkout','Указать ссылку'],['cancelled','Отметить отмену']],
    awaiting_payment:[['funded','Подтвердить оплату'],['cancelled','Отметить отмену']],
    release_pending:[['released','Подтвердить выплату']],
    disputed:[['released','Подтвердить выплату по спору'],['refunded','Подтвердить возврат по спору']],
};

export function settlementDesk() {
    const list = el('div',{class:'entry-list'});
    async function load(offset = 0) {
        const result = await api('/settlements?offset='+offset);
        const cards = result.items.map(item => {
            const allowed = operations[item.status] || [];
            const card = panel('Сделка '+item.deal_id,txt(paymentLabels[item.status]+' · '+item.price_rub+' ₽'),
                item.payment_reference ? txt('Запись партнёра: '+item.payment_reference) : null,
                item.dispute_reason ? txt('Причина спора: '+item.dispute_reason) : null);
            if (!allowed.length) return card;
            const action = el('select',{'aria-label':'Действие оператора'},...allowed.map(([value,name])=>el('option',{value},name)));
            const ref = el('input',{required:'',maxlength:'160'});
            const note = el('textarea',{required:'',maxlength:'1000'});
            const checkout = el('input',{type:'url',maxlength:'2048'});
            const amount = el('input',{type:'number',min:'1',step:'1'});
            const checkoutField = el('label',{class:'field'},'Ссылка платёжного партнёра',checkout);
            const amountField = el('label',{class:'field'},'Сумма по данным партнёра, ₽',amount);
            function fields() {
                checkout.required = action.value === 'checkout';
                amount.required = ['funded','released','refunded'].includes(action.value);
                checkoutField.hidden = !checkout.required;
                amountField.hidden = !amount.required;
            }
            action.addEventListener('change',fields);
            fields();
            const form = el('form',{class:'manualform'},action,checkoutField,amountField,
                el('label',{class:'field'},'Уникальный номер события или операции',ref),
                el('label',{class:'field'},'Подтверждение из кабинета партнёра или решение по спору',note));
            attachFormSubmit(form,'Записать подтверждение',async () => {
                await api('/settlements/'+item.deal_id,'POST',{
                    terms_version:item.terms_version,action:action.value,reference:ref.value,note:note.value,
                    ...(checkout.required ? {checkout_url:checkout.value} : {}),
                    ...(amount.required ? {amount_rub:Number(amount.value)} : {}),
                });
                await load(offset);
            });
            card.append(form);
            return card;
        });
        list.replaceChildren(...(cards.length ? cards : [txt('Платёжных операций пока нет.')]));
        if (offset > 0) list.append(btn('Назад',wrap(() => load(offset-30))));
        if (result.has_more) list.append(btn('Дальше',wrap(() => load(offset+30))));
    }
    const details = el('details',{class:'panel'},el('summary',{},'Подтверждение операций у платёжного партнёра'),
        btn('Обновить',wrap(() => load())),list);
    details.addEventListener('toggle',() => {
        if (details.open && !list.firstElementChild) load().catch(showError);
    });
    return details;
}
