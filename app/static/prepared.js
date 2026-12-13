import {api} from './api.js?v=54';
import {PASSPORT_FIELDS, PROVIDER_FIELDS, readable} from './forms.js?v=40';
import {btn, el, txt, wrap} from './ui.js?v=40';

const rubles = new Intl.NumberFormat('ru-RU');

export function providerChoice(deal) {
    const offer = deal.terms.provider_offer;
    const details = [];
    if (offer.skills?.length) details.push(offer.skills.join(' · '));
    if (offer.price_min_rub != null) details.push('Пилот от '+rubles.format(offer.price_min_rub)+' ₽');
    if (offer.available_days != null) details.push('Старт через '+offer.available_days+' дн.');
    if (offer.delivery_days != null) details.push('Работы '+offer.delivery_days+' дн.');
    return el('div',{class:'prepared-incoming',role:'status'},
        el('strong',{},'Исполнитель готов взять заказ · '+deal.terms.provider_name),
        details.length ? el('p',{},details.join(' · ')) : null,
        txt(deal.terms.example
            ? 'Примите исполнителя, чтобы открыть чат с историей заказа и анкеты. При отказе история останется личной.'
            : 'Общий чат откроется после вашего подтверждения. Условия работ вы согласуете отдельно.'));
}

export function preparedCard(chat, project, deal, {reload, enter, respond}) {
    const customer = chat.kind === 'diagnostic';
    const draft = customer ? project.passport : chat.context.provider;
    const confirmed = !!chat.context.confirmed_at;
    const price = customer ? draft.budget_rub : draft.price_min_rub;
    const duration = customer ? draft.deadline_days : draft.delivery_days;
    const title = customer ? draft.process : draft.products[0];
    const card = el('section',{class:'panel prepared-card'},
        el('div',{class:'row'}, el('small',{class:'prepared-label'},customer ? 'Заказ' : 'Компетенции · '+draft.company),
            el('small',{},confirmed ? (customer ? 'Отправлен' : 'Подтверждены') : 'Форма заполнена')),
        el('h2',{},title), txt(customer ? draft.goal : draft.evidence[0]),
        el('div',{class:'prepared-facts'},
            el('strong',{},(customer ? 'До ' : 'От ')+rubles.format(price)+' ₽'),
            el('span',{},(customer ? 'Срок ' : 'Работы ')+duration+' дн.'),
            ...draft.skills.map(skill=>el('span',{},skill))),
        el('details',{},el('summary',{},customer ? 'Весь заказ' : 'Вся анкета'),
            readable(draft, customer ? PASSPORT_FIELDS : PROVIDER_FIELDS)));
    if (deal?.chat_id) {
        card.append(btn('Открыть общий чат',wrap(()=>enter(deal.chat_id)),'primary'));
    } else if (deal?.status === 'awaiting_customer') {
        if (customer) card.append(providerChoice(deal),respond(deal));
        else card.append(el('p',{role:'status'},'Вы согласились на заказ. Ждём решения заказчика.'));
    } else if (deal?.status === 'invited' && !customer) {
        card.append(el('div',{role:'status',class:'prepared-incoming'},el('strong',{},'Пришёл подходящий заказ'),
            txt(deal.terms.passport.process+' · '+deal.terms.passport.goal),
            txt('Бюджет до '+rubles.format(deal.terms.passport.budget_rub)+' ₽ · срок '+deal.terms.passport.deadline_days+' дн.'),
            el('details',{},el('summary',{},'Посмотреть условия заказа'),readable(deal.terms.passport,PASSPORT_FIELDS)),
            txt('Заказчик увидит ваши навыки, стоимость и сроки. История обоих диалогов откроется только после его согласия.')),
            respond(deal));
    } else if (deal && ['declined','cancelled'].includes(deal.status)) {
        const refused = customer ? 'Вы отказались от исполнителя.' : 'Заказчик отказался от сотрудничества.';
        card.append(el('p',{role:'status'},deal.terms.customer_declined ? refused+' Общий чат не создан.'
            : deal.status === 'declined' ? 'Исполнитель отказался от заказа.' : 'Заказ отозван.'));
    } else if (confirmed) {
        card.append(el('p',{role:'status'}, customer
            ? (deal ? 'Заказ доставлен. Ждём решения исполнителя.' : 'Заказ отправлен. Ждём подтверждения компетенций исполнителя.')
            : 'Компетенции подтверждены. Здесь появится подходящий заказ.'));
    } else {
        const submit = btn(customer ? 'Отправить заказ' : 'Подтвердить компетенции',wrap(async () => {
            submit.disabled = true;
            try {
                await api('/chats/'+chat.id+'/confirm-prepared','POST',
                    customer ? {version:project.version,share_history:true} : {});
                await reload();
            } finally { submit.disabled = false; }
        }),'primary');
        card.append(el('small',{},customer
            ? 'После ответа команды «Вектор» вы сможете принять исполнителя или отказаться. История откроется только при взаимном согласии.'
            : 'Проверьте анкету для подбора. История останется личной до согласия обеих сторон.'),submit);
    }
    return card;
}

export function watchPrepared(check) {
    const lifetime = new AbortController();
    let pending = false;
    async function poll() {
        if (document.hidden || pending || lifetime.signal.aborted) return;
        pending = true;
        try { await check(); }
        catch { /* Reconnect on the next poll. */ }
        finally { pending = false; }
    }
    const timer = setInterval(poll, 2000);
    document.addEventListener('visibilitychange', poll, {signal:lifetime.signal});
    return () => { lifetime.abort(); clearInterval(timer); };
}
