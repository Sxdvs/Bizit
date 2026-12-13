import {preparedCard, providerChoice, watchPrepared} from './prepared.js?v=56';
import { claimTab, tabFetch, tabUrl } from './tab-session.js';
import {requestId as makeRequestId} from './request-id.js?v=40';
import {makeBrand, stageMascot, landMascot, cancelFlight} from './mascot/brand.js?v=36';
import {BizAI} from './mascot/bizai.js?v=36';
import {makeMascotInteractive} from './mascot/interactions.js?v=36';
import {companyPanel} from './company-profile.js?v=54';
import { api } from './api.js?v=54';
import { renderRecovery } from './auth-recovery.js?v=54';
import { passwordField, passwordsMatch } from './auth-fields.js?v=37';
import { evidenceFileData } from './file-data.js';
import { buildDemoChats, demoChatMessages, sendDemoMessage } from './demo-chats.js?v=53';
import { PROVIDER_FIELDS, attachFormSubmit, completenessCard, draftSources, editDetails,
    labels, readable, recordFields } from './forms.js?v=40';
import { sandboxButton } from './sandbox-link.js?v=54';
import { brand, btn, el, icon, iconButton, panel, reportHeading, showError, themeButton, txt, wrap, preference } from './ui.js?v=40';

const root=document.querySelector('#root');let me=null,chats=[],deals=[],active=null,view='chat',authMode='login',health=null;
let disposeComposer = () => {};
let disposeGate = () => {};
let stopWatchingDeal = () => {};
let stopPrepared = () => {};
let entranceOrigin = null;
function enterMascot(target) {
    const origin=entranceOrigin; entranceOrigin=null;
    if(origin) landMascot(origin,target);
}
let renderVersion = 0;
let creatingChat = false;
let refreshVersion = 0;
const chatDrafts = new Map();
let resetToken = null;
let authNotice = null;
let unreadNotices = 0;
let badgeUpdate = () => {};

async function refreshNoticeBadge() {
    if (!me || me.role === 'unselected' || document.hidden) return;
    const userId = me.id;
    try {
        const result = await api('/me/notifications?count_only=true');
        if (me?.id === userId) {
            unreadNotices = result.unread;
            badgeUpdate();
        }
    } catch { /* Retry on the next refresh. */ }
}

setInterval(refreshNoticeBadge, 30_000);
document.addEventListener('visibilitychange', refreshNoticeBadge);

async function checkBrowserAccount() {
    const displayed = me;
    if (!displayed) return false;
    const signedIn = await api('/me');
    if (me !== displayed) return false;
    if (signedIn.id === displayed.id && signedIn.role === displayed.role) return true;
    me = signedIn;
    active = null;
    chatDrafts.clear();
    await start();
    showError(new Error('Аккаунт или роль изменились. Проверьте открытый профиль.'));
    return false;
}

document.addEventListener('visibilitychange', () => {
    if (!document.hidden && me) void checkBrowserAccount().catch(() => {});
});

function demoSignInLinks() {
    if (!health?.local_demo || !['127.0.0.1','localhost'].includes(location.hostname)) return null;
    return el('div', {class:'row'},
        ...[['127.0.0.1','Окно заказчика'],['localhost','Окно исполнителя']].map(([host,label]) => {
            const url = new URL('/', location.href);
            url.hostname = host;
            return el('a', {href:url.href, target:'_blank', rel:'noopener'}, label);
        }));
}

function showTelegramPairing() {
    const ticket = new URLSearchParams(location.hash.slice(1)).get('telegram');
    if (!ticket || !health?.telegram_enabled || !me || me.role === 'unselected') return;
    history.replaceState(null, '', location.pathname + location.search);
    const dialog = el('dialog', {class:'delete-dialog', 'aria-labelledby':'telegram-pair-title'});
    const content = el('div', {});
    const error = el('p', {class:'error', role:'alert'});
    const close = btn('Закрыть', () => dialog.close());
    const confirmButton = btn('Получить код', async () => {
        confirmButton.disabled = true;
        try {
            const result = await api('/telegram/pair', 'POST', {ticket});
            content.replaceChildren(txt('Отправьте эту команду в личном чате с ботом. Она подтверждает, что Telegram-аккаунт принадлежит вам.'),
                el('pre', {class:'pair-code'}, '/link '+result.code));
            confirmButton.hidden = true;
        } catch (failure) {
            error.textContent = failure.message;
            confirmButton.disabled = false;
        }
    }, 'primary');
    content.append(txt('Вы вошли как '+me.email+'. После подтверждения вы сможете открывать свои AI-диалоги из Telegram.'));
    dialog.append(el('h2', {id:'telegram-pair-title'}, 'Подключить Telegram'), content, error,
        el('div', {class:'row dialog-actions'}, close, confirmButton));
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    root.append(dialog);
    dialog.showModal();
}

async function telegramProfile() {
    if (!health?.telegram_enabled) return null;
    const binding = await api('/telegram/status');
    return panel('Telegram', txt(binding.linked ? 'Аккаунт Telegram подключён.' : 'Чтобы подключиться, напишите боту /start.'),
        binding.linked ? btn('Отключить Telegram', wrap(async () => {
            await api('/telegram/link', 'DELETE');
            await render();
        })) : null);
}

function gate() {
    renderVersion++;
    stopWatchingDeal();
    stopPrepared();
    disposeComposer();
    const error = el('div', {id:'error', class:'error', role:'alert'});
    cancelFlight();
    entranceOrigin = null;
    disposeGate();
    const entrance = makeBrand({interactive:true});
    disposeGate = entrance.dispose;
    const card = el('div', {class:'auth'}, entrance.node);
    badgeUpdate = () => {};
    unreadNotices = 0;
    root.replaceChildren(el('div', {class:'gate'}, el('div', {class:'gate-theme'}, themeButton()), card));
    if (resetToken || authMode === 'forgot') {
        card.classList.add('auth-credentials');
        renderRecovery(card, error, {
            token: resetToken, enabled: health?.password_reset,
            back: async () => {
                resetToken = null;
                authMode = 'login';
                await start();
            },
            completed: () => {
                resetToken = null;
                me = null;
                active = null;
                chatDrafts.clear();
                authMode = 'login';
                authNotice = 'Пароль изменён. Войдите с новым паролем.';
                gate();
            },
        });
        return;
    }
    if (me?.role === 'unselected') {
        const choices = el('div', {class:'role-choices'});
        for (const [role, label] of [['customer','Я заказчик'],['provider','Я исполнитель']]) {
            const choice = btn(label, async () => {
                const controls = choices.querySelectorAll('button');
                controls.forEach(button => button.disabled = true);
                entranceOrigin = entrance.prepare();
                try {
                    me = await api('/me/role', 'PUT', {role});
                    await newChat();
                } catch (err) {
                    entranceOrigin = null;
                    entrance.recover();
                    showError(err);
                } finally {
                    controls.forEach(button => button.disabled = false);
                }
            }, 'role');
            choice.append(el('small',{},role==='customer'?'Найти IT-решение для своего бизнеса':'Получать задачи и предложения от бизнеса'));
            choices.append(choice);
        }
        card.append(el('h1', {}, 'Как вы хотите использовать BizIT?'), choices, error, btn('Выйти', wrap(logout)));
        return;
    }
    card.classList.add('auth-credentials');
    const oauthCode = new URLSearchParams(location.hash.slice(1)).get('oauth');
    if (oauthCode === 'agreement_required') authMode = 'register';
    const registering = authMode === 'register';
    const agreement = registering ? health?.user_agreement : null;
    const accept = agreement ? el('input', {type:'checkbox', required:''}) : null;
    const agreementField = agreement ? el('label', {class:'checkfield'}, accept,
        el('span', {}, 'Принимаю ', el('a', {href:agreement.url, target:'_blank', rel:'noopener noreferrer'}, 'пользовательское соглашение'))) : null;
    function acceptedVersion() {
        return accept?.checked ? {agreement_version:agreement.version} : {};
    }
    const name = el('input', {required:'', autocomplete:'name', maxlength:'100'});
    const email = el('input', {type:'email', required:'', autocomplete:'username', maxlength:'254'});
    const password = el('input', {type:'password', required:'', maxlength:'128',
        autocomplete:registering ? 'new-password' : 'current-password', ...(registering ? {minlength:'12'} : {})});
    const confirmation = registering ? el('input', {type:'password', required:'', minlength:'12', maxlength:'128', autocomplete:'new-password'}) : null;
    const label = (title, input) => el('label', {class:'field'}, title, input);
    const action = registering ? 'Зарегистрироваться' : 'Войти';
    const submit = el('button', {class:'primary', type:'submit'}, action);
    const toggle = btn(registering ? 'Уже есть аккаунт? Войти' : 'Нет аккаунта? Зарегистрироваться', () => {
        authMode = registering ? 'login' : 'register';
        gate();
    }, 'auth-link');
    const form = el('form', {class:'auth'},
        registering ? label('Ваше имя', name) : null,
        label('Электронная почта', email), passwordField(registering ? 'Пароль (от 12 символов)' : 'Пароль', password),
        confirmation ? passwordField('Повторите пароль', confirmation) : null,
        agreementField, error, submit);
    if (confirmation) passwordsMatch(password, confirmation);
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = toggle.disabled = true;
        submit.textContent = 'Подождите…';
        error.textContent = '';
        try {
            me = await api('/auth/'+authMode, 'POST', {
                email:email.value, password:password.value, ...(registering ? {name:name.value, password_confirmation:confirmation.value, ...acceptedVersion()} : {})
            });
            if(me?.role && me.role !== 'unselected') entranceOrigin = entrance.prepare();
            await start();
        } catch (err) {
            entranceOrigin = null;
            entrance.recover();
            showError(err);
        } finally {
            submit.disabled = toggle.disabled = false;
            submit.textContent = action;
        }
    });
    card.append(el('h1', {}, registering ? 'Создайте аккаунт' : 'Войдите в BizIT'), form, toggle);
    if (!registering) card.append(btn('Забыли пароль?', () => {
        authMode = 'forgot';
        gate();
    }, 'auth-link'));
    if (authNotice) {
        card.append(el('p', {role:'status'}, authNotice));
        authNotice = null;
    }
    const labels = {yandex:'Войти через Яндекс ID', vk:'Войти через VK ID'};
    for (const provider of health?.oauth_providers || []) {
        if (!Object.hasOwn(labels, provider)) continue;
        const social = btn(labels[provider], wrap(async () => {
            if (accept && !accept.reportValidity()) return;
            social.disabled = true;
            try {
                const {url} = await api('/auth/oauth/'+provider+'/start', 'POST', accept ? acceptedVersion() : undefined);
                location.assign(url);
            } finally {
                social.disabled = false;
            }
        }));
        card.append(social);
    }
    const oauthErrors = {
        expired:'Сеанс входа истёк. Попробуйте ещё раз.',
        cancelled:'Вход отменён.',
        unavailable:'Войти через этот сервис не удалось. Попробуйте ещё раз.',
        email_exists:'Аккаунт с такой почтой уже есть. Войдите прежним способом.',
        agreement_required:'Перед регистрацией через этот сервис примите пользовательское соглашение.',
    };
    if (oauthCode && Object.hasOwn(oauthErrors, oauthCode)) {
        error.textContent = oauthErrors[oauthCode];
        history.replaceState(null, '', location.pathname + location.search);
    }
    if (health?.local_demo) {
        card.append(el('div', {class:'demo-signin'}, txt('Учебный каталог · условные платежи'), demoSignInLinks()));
    }
}
async function refresh() {
    const version = ++refreshVersion;
    const result = await Promise.all([api('/chats'), api('/deals')]);
    if (version === refreshVersion) [chats, deals] = result;
}
async function start(){if(!me||me.role==='unselected'){gate();return}await refresh();active=chats[0]?.id||null;view='chat';await render();void refreshNoticeBadge()}
async function logout(){if(!window.confirm('Вы действительно хотите выйти?')) return;await api('/auth/logout','POST');me=null;active=null;authMode='login';chatDrafts.clear();gate()}
async function newChat(draft) {
    if (creatingChat) return;
    creatingChat = true;
    const previous = root.querySelector('.composer-dock');
    if (previous) previous.inert = true;
    try {
        const path = me.role === 'customer' ? '/chats?intake=true' : '/chats';
        const chat = await api(path, 'POST');
        refreshVersion++;
        chats = [chat, ...chats.filter(item => item.id !== chat.id)];
        active = chat.id;
        if(typeof draft==='string'&&draft)chatDrafts.set(chat.id,{text:draft});
        view = 'chat';
        await render();
    } finally {
        if (previous) previous.inert = false;
        creatingChat = false;
    }
}

async function openChat(id) {
    if (active === id && view === 'chat') {
        root.querySelector('.drawer-close')?.click();
        return;
    }
    if (!chats.some(chat => chat.id === id) && !id.startsWith('demo:')) await refresh();
    active = id;
    view = 'chat';
    await render();
}

function watchAcceptedDeal(deal, origin, onChanged) {
    if (renderVersion !== origin) return;
    stopWatchingDeal();
    let checking = false;
    const activeWatch = () => renderVersion === origin && stopWatchingDeal === stop;
    const timer = setInterval(async () => {
        if (checking || document.hidden || !activeWatch()) return;
        checking = true;
        try {
            const entries = await api('/deals');
            if (!activeWatch()) return;
            const currentDeal = entries.find(entry => entry.id === deal.id);
            if (currentDeal?.chat_id) {
                await refresh();
                if (activeWatch()) await openChat(currentDeal.chat_id);
            } else if (currentDeal?.status !== deal.status) {
                stop();
                await onChanged?.();
            }
        } catch { /* Retry while the user is still on the same screen. */ }
        finally { checking = false; }
    }, 3000);
    function stop() { clearInterval(timer); }
    stopWatchingDeal = stop;
}

function showDeleteChat(chat, onRemoved) {
    const message = 'Переписка и сохранённая озвучка будут удалены без возможности восстановления. Связанные задачи и сделки сохранятся.';
    const dialog = el('dialog', {class:'delete-dialog', 'aria-labelledby':'delete-title'});
    const error = el('p', {class:'error', role:'alert'});
    const cancel = btn('Отмена', () => dialog.close());
    const remove = btn('Удалить чат', async () => {
        remove.disabled = cancel.disabled = true;
        error.textContent = '';
        try {
            await api('/chats/'+chat.id, 'DELETE');
        } catch (failure) {
            error.textContent = failure.message;
            remove.disabled = cancel.disabled = false;
            return;
        }
        dialog.close();
        await onRemoved();
    }, 'primary');
    dialog.addEventListener('cancel', event => { if (remove.disabled) event.preventDefault(); });
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    dialog.append(el('div', {class:'dialog-icon'}, icon('trash')),
        el('h2', {id:'delete-title'}, 'Удалить диалог?'),
        el('strong', {class:'dialog-chat-title'}, chat.title),
        txt(message), error, el('div', {class:'row dialog-actions'}, cancel, remove));
    root.append(dialog);
    dialog.showModal();
    cancel.focus();
}

async function render() {
    const version = ++renderVersion;
    stopWatchingDeal();
    stopPrepared();
    cancelFlight();
    if(entranceOrigin)stageMascot(entranceOrigin);
    disposeGate();
    disposeGate = () => {};
    disposeComposer();
    disposeComposer = () => {};
    const current = () => renderVersion === version;
    const chatId = active;
    const prepared = chats.find(chat => chat.id === chatId)?.context?.example;
    const presentation = chats.some(chat => chat.context?.example);
    if (view === 'profile' || prepared) {
        await refresh();
        if (!current()) return;
    }
    const history = el('nav', {class:'history', 'aria-label':'История чатов'});
    const threadTitle = el('b', {class:'thread-title'});
    let demoThreads;

    function drawHistory() {
        demoThreads = presentation ? [] : buildDemoChats(chats, me.role);
        const entries = [...chats, ...demoThreads];
        const groups = [['Диалоги с ИИ', false], ['Проектные чаты', true]];
        const sections = groups.map(([label, shared]) => {
            const rows = entries.filter(chat => (chat.kind === 'project' || chat.kind === 'demo') === shared).map(chat => {
                const isActive = chat.id === active && view === 'chat';
                const open = btn(chat.title, wrap(() => openChat(chat.id)), 'chat-link');
                if (isActive) open.setAttribute('aria-current', 'page');
                if (chat.kind === 'demo') open.title = chat.title+' · Демо-чат';
                const remove = shared || chat.context?.example ? null : iconButton('trash', 'Удалить чат: '+chat.title, () => {
                    showDeleteChat(chat, wrap(async () => {
                        refreshVersion++;
                        chatDrafts.delete(chat.id);
                        chats = chats.filter(item => item.id !== chat.id);
                        if (active === chat.id && view === 'chat') {
                            active = chats[0]?.id || null;
                            await render();
                        } else if (current()) {
                            drawHistory();
                            history.querySelector('[aria-current="page"]')?.focus();
                        }
                    }));
                }, 'delete-chat');
                return el('div', {class:'chat-row'+(isActive ? ' active' : '')}, open, remove);
            });
            return el('div', {class:'chat-group',role:'group','aria-label':label}, el('small', {}, label), ...rows);
        });
        history.replaceChildren(...sections);
        threadTitle.textContent = entries.find(chat => chat.id === chatId)?.title || 'Главная';
        threadTitle.title = threadTitle.textContent;
    }
    drawHistory();

    const openProfile = async () => { view = 'profile'; await render(); };
    const profileAction = wrap(openProfile);
    const incomingOrders = () => btn('Входящие заказы', wrap(async () => {
        await openProfile();
        document.querySelector('#profile-invitations')?.scrollIntoView();
    }));
    const close = iconButton('close', 'Закрыть список чатов', () => toggleDrawer(false), 'mobile drawer-close');
    const accountButton = iconButton('profile','Мой профиль',profileAction,'account-link');
    const badge = el('span',{class:'account-indicator',hidden:''});
    accountButton.append(badge);
    function syncAccountButton() {
        if (!me) return;
        const notice = unreadNotices || deals.filter(isIncomingDeal).length;
        badge.hidden = !notice;
        accountButton.title = 'Мой профиль · '+me.name+(notice ? ' · '+notice+' новых' : '');
        accountButton.setAttribute('aria-label',accountButton.title);
    }
    badgeUpdate = syncAccountButton;
    syncAccountButton();
    const home = btn('',wrap(async()=>{ active=null; view='chat'; await render(); }),'home-brand');
    home.setAttribute('aria-label','Главная'); home.title='Главная'; home.append(brand(),el('img',{class:'rail-brand',src:'/static/mascot/favicon.svg',alt:''}));
    const collapse = iconButton('sidebar','Свернуть боковую панель',()=>setWidth(width===64?expanded:64),'sidebar-toggle');
    const historyToggle = iconButton('menu','Развернуть историю чатов',()=>setWidth(expanded),'rail-history');
    const grip=el('div',{class:'sidebar-grip',role:'separator','aria-label':'Ширина боковой панели', 'aria-orientation':'vertical',tabindex:'0','aria-valuemin':'64','aria-valuemax':'420'});
    const side = el('aside', {class:'side', id:'chat-drawer'},
        el('div', {class:'side-heading'}, home, collapse, close),
        iconButton('plus', 'Новый чат', wrap(newChat), 'new-chat', true), historyToggle,history, accountButton,grip);
    let expanded=Math.max(210,Math.min(420,Number(preference('bizit-sidebar-expanded'))||268));
    let width=Number(preference('bizit-sidebar-width'))===64?64:expanded;
    function setWidth(value,save=true){
        width=value<150?64:Math.max(210,Math.min(420,Math.round(value)));
        if(width!==64) expanded=width;
        side.classList.toggle('rail',width===64);
        side.parentElement?.style.setProperty('--sidebar-width',width+'px');
        collapse.setAttribute('aria-label',width===64?'Развернуть боковую панель':'Свернуть боковую панель');
        collapse.title=collapse.getAttribute('aria-label');collapse.setAttribute('aria-expanded',String(width!==64));
        grip.setAttribute('aria-valuenow',String(width));
        if(save){preference('bizit-sidebar-width',String(width));preference('bizit-sidebar-expanded',String(expanded));}
    }
    grip.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();grip.setPointerCapture(e.pointerId);});
    grip.addEventListener('pointermove',e=>{if(grip.hasPointerCapture(e.pointerId))setWidth(e.clientX,false);});
    grip.addEventListener('lostpointercapture',()=>setWidth(width));
    grip.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();setWidth(e.key==='Home'?64:e.key==='End'?420:width===64&&e.key==='ArrowRight'?210:width+(e.key==='ArrowLeft'?-32:32));});
    const backdrop = btn('Закрыть список чатов', () => toggleDrawer(false), 'drawer-backdrop');
    backdrop.tabIndex = -1;
    backdrop.setAttribute('aria-hidden', 'true');
    const drawer = iconButton('menu', 'Список чатов', wrap(async () => {
        toggleDrawer(true);
        await refresh();
        if (current()) drawHistory();
    }), 'mobile menu-toggle');
    drawer.setAttribute('aria-controls', side.id);
    drawer.setAttribute('aria-expanded', 'false');
    function toggleDrawer(open) {
        const wasOpen = side.classList.contains('open');
        side.classList.toggle('open', open);
        drawer.setAttribute('aria-expanded', String(open));
        if (open) close.focus();
        else if (wasOpen) drawer.focus();
    }
    side.addEventListener('keydown', event => { if (event.key === 'Escape') toggleDrawer(false); });
    const main = el('div', {class:'main'});
    const inner = el('div', {class:'inner'});
    main.append(inner);
    const inChat = view === 'chat';
    const demoChat = inChat && demoThreads.find(chat => chat.id === chatId);
    const privateChat = inChat && chats.some(chat => chat.id === chatId && chat.kind !== 'project');
    const mascotHost = privateChat && !prepared ? btn('Привет, BizAI', () => {}, 'mascot-host') : null;
    if (mascotHost) {
        mascotHost.setAttribute('aria-label', 'Поздороваться с BizAI');
        mascotHost.title = 'Поздороваться с BizAI';
        mascotHost.replaceChildren();
    }
    const title = el('div', {class:'top-label'},
        inChat ? threadTitle : el('b', {}, 'Мой профиль'),
        demoChat ? el('small', {class:'demo-chat-label'}, 'Демо-чат') : null,
        prepared ? el('small',{},me.role === 'provider' ? 'Исполнитель · учебная анкета' : 'Заказчик · учебный заказ')
            : privateChat && !health?.ai_configured ? el('small', {}, 'AI не подключён') : null);
    const identity = el('div', {class:'assistant-identity'}, drawer, title);
    const theme = themeButton();
    const exit = iconButton('logout','Выйти',wrap(logout),'top-exit',true);
    const topActions = el('div', {class:'top-actions'}, theme, exit);
    const top = el('header', {class:'top'}, identity, el('div', {class:'thread-illustration', 'aria-hidden':'true'}), topActions);
    const workArea = el('section', {class:mascotHost ? 'work has-mascot' : 'work'}, top, main);
    root.replaceChildren(el('div', {class:'shell'}, side, backdrop, workArea));
    setWidth(width,false);
    showTelegramPairing();
    inner.append(el('div', {id:'error', class:'error', role:'alert'}));
    if (!inChat) {
        const [workflow] = await Promise.all([import('./workflow-ui.js?v=56'), import('./report-art.js?v=2')]);
        if (current()) await profile(inner, syncAccountButton, workflow);
        return;
    }
    let updatePrepared = () => {};
    if (presentation) {
        const banner = el('div',{class:'order-alert',role:'status'});
        top.after(banner);
        function updateBanner() {
            const incoming = deals.find(d => d.terms.example && isIncomingDeal(d) && d.terms.example !== prepared);
            const target = incoming && chats.find(c => c.context?.example === incoming.terms.example);
            banner.replaceChildren();
            if (incoming && target) banner.append(
                el('strong',{},incoming.status === 'awaiting_customer'
                    ? 'Исполнитель готов взять заказ · '+incoming.terms.provider_name
                    : 'Пришёл подходящий заказ · '+incoming.terms.passport.process),
                btn(incoming.status === 'awaiting_customer' ? 'Выбрать исполнителя' : 'Посмотреть заказ',
                    wrap(()=>openChat(target.id))));
        }
        updateBanner();
        stopPrepared = watchPrepared(async () => {
            const before = refreshVersion;
            const incoming = await api('/deals');
            if (!current() || before !== refreshVersion || JSON.stringify(incoming) === JSON.stringify(deals)) return;
            const opened = incoming.find(d => d.chat_id && d.terms.example &&
                !deals.some(old => old.chat_id === d.chat_id));
            const refreshed = opened ? await api('/chats') : null;
            if (!current() || before !== refreshVersion) return;
            if (refreshed) { chats = refreshed; drawHistory(); }
            deals = incoming;
            syncAccountButton();
            updateBanner();
            if (opened && opened.terms.example === prepared) {
                await openChat(opened.chat_id);
            } else updatePrepared();
        });
    }
    if (!chatId) {
        const provider = me.role === 'provider';
        const host = el('div',{class:'welcome-mascot home-mascot','aria-hidden':'true'});
        inner.classList.add('home-page');
        inner.append(el('section',{class:'panel home-intro'},
            el('div',{class:'home-copy'},
                el('h1',{},provider ? 'Расскажите о своей команде' : 'Расскажите о задаче бизнеса'),
                txt(provider ? 'Опишите, чем занимается команда, и BizAI соберёт профиль.'
                    : 'Опишите задачу. BizAI задаст короткие вопросы и соберёт заказ.')),
            host, el('div',{class:'row home-actions'},iconButton('plus','Новый чат',wrap(newChat),'primary',true),
                provider ? incomingOrders() : null)));
        const mascot=new BizAI(host);const motion=makeMascotInteractive(host,mascot);
        disposeComposer=()=>{motion.dispose();mascot.destroy();};
        enterMascot(mascot.root);
        return;
    }

    const chatPath = '/chats/'+chatId;
    const historyPath = chatPath+'/messages?limit=50';
    const panelQuery = privateChat ? '' : '&include_panels=true';
    const privateModules = mascotHost ? Promise.all([
        import('./mascot/bizai.js?v=36'), import('./mascot/interactions.js?v=36'), import('./chat-voice.js?v=54'),
    ]) : null;
    const accountId = me.id;
    const [data, {chatComposer, followUpCard}, privateFeatures, projectFeatures] = await Promise.all([
        demoChat ? {chat:demoChat, messages:demoChatMessages(accountId,demoChat)} : api(historyPath+panelQuery),
        import('./chat-composer.js?v=54'), privateModules,
        privateChat || demoChat ? null : import('./project-panels.js?v=54'), import('./report-art.js?v=2'),
    ]);
    if (!current()) return;
    const mascot = privateFeatures ? new privateFeatures[0].BizAI(mascotHost) : null;
    const mascotMotion = mascot ? privateFeatures[1].makeMascotInteractive(mascotHost, mascot) : null;
    const voice = privateFeatures ? privateFeatures[2].chatVoice(chatId, me.id, mascot, mascotMotion, health) : null;
    let disposeInputs = () => {};
    let stopProjectUpdates = () => {};
    let detailsLifetime;
    function dispose() {
        detailsLifetime?.abort();
        stopProjectUpdates();
        disposeInputs();
        voice?.dispose();
        mascotMotion?.dispose();
        mascot?.destroy();
        window.removeEventListener('pagehide', dispose);
    }
    disposeComposer = dispose;
    window.addEventListener('pagehide', dispose);

    if (voice && health?.speech_enabled) topActions.prepend(voice.auto);
    const initialReply = data.messages.slice().reverse().find(message => message.role === 'assistant');
    if (initialReply) voice?.remember(initialReply.id);
    const welcome = el('div', {class:privateChat ? 'welcome welcome-card' : 'welcome'}, el('div', {class:'welcome-copy'},
        el('h1', {}, data.chat.kind==='scoring' ? 'Что умеет ваша команда?' :
            data.chat.kind==='project' ? 'Обсудите проект' : 'Расскажите о задаче бизнеса'),
        txt(data.chat.kind === 'project' ? 'Сообщения видны участникам проекта.'
            : data.chat.kind === 'diagnostic' ? (health?.ai_configured
                ? 'Расскажите, что хотите улучшить. BizAI задаст короткие вопросы и сам соберёт заказ.'
                : 'Заполните три поля заказа ниже. Для диалога с ИИ подключите BizAI.')
            : health?.ai_configured ? 'Начните с конкретного примера. BizAI задаст уточняющий вопрос.' : 'Заполните профиль вручную.')));
    if (data.chat.kind === 'scoring' && health?.ai_configured) {
        const prompts = [['Рассказать о команде', 'Наша команда занимается…'], ['Описать кейс', 'Один из наших проектов — …']];
        welcome.append(el('div', {class:'starter-actions'},
            ...prompts.map(([label, draft]) => {
                const action = btn(label, () => inputs.prefill(draft), 'starter-action');
                action.append(icon('arrow'));
                return action;
            })));
    }
    const list = el('div', {class:'messages', role:'log', 'aria-label':'Сообщения чата', 'aria-live':'off', 'aria-relevant':'additions'});
    const details = el('div', {class:'chat-details'});
    let oldest = data.messages[0]?.id;
    let newest = data.messages.at(-1)?.id || '';
    const older = btn('Загрузить предыдущие сообщения', wrap(async () => {
        older.disabled = true;
        try {
            const page = await api(historyPath+'&before='+encodeURIComponent(oldest));
            if (!current()) return;
            const anchor = list.firstElementChild;
            const top = anchor?.getBoundingClientRect().top;
            append(page.messages, false, true);
            oldest = page.messages[0]?.id ?? oldest;
            older.hidden = !page.has_more;
            if (anchor) main.scrollTop += anchor.getBoundingClientRect().top - top;
            if (older.hidden && document.activeElement === document.body) {
                anchor?.setAttribute('tabindex','-1');
                anchor?.focus({preventScroll:true});
            }
        } finally { older.disabled = false; }
    }));
    older.hidden = !data.has_more;
    if (demoChat) inner.append(list);
    else if (data.chat.kind === 'project') inner.append(details, welcome, older, list);
    else inner.append(welcome, older, list, details);
    const seen = new Set();
    let activeFollowUp;

    const projectDeal = data.chat.kind === 'project' && deals.find(deal => deal.chat_id === chatId);
    const isCustomer = projectDeal ? projectDeal.customer_id === accountId : me.role === 'customer';
    const peerLabel = isCustomer ? 'Исполнитель' : 'Заказчик';

    function bubble(message, fresh, finalReport) {
        const archive = {
            customer_user:'История заказа · Заказчик', customer_ai:'История заказа · BizAI',
            provider_user:'История анкеты · Исполнитель', provider_ai:'История анкеты · BizAI',
        }[message.role];
        const scoring = data.chat.kind === 'scoring';
        const item = el('article', {class:'bubble '+(message.mine ? 'mine' : 'other')+
            (archive ? ' archived' : '')+(fresh ? ' fresh' : '')+(finalReport && scoring ? ' report-card report-message' : '')},
            finalReport && scoring ? reportHeading('matching','Черновик профиля','BizAI')
                : el('small', {class:'message-name'}, archive || (message.mine ? 'Вы'
                    : demoChat ? demoChat.title : message.role === 'assistant' ? 'BizAI' : peerLabel)),
            el('div', {class:'message-text'}, message.text),
            message.role === 'assistant' && health?.speech_enabled ? voice?.buttons(message.id) : null);
        return item;
    }
    function append(messages, fresh = false, prepend = false) {
        const added = [];
        let previous;
        for (const message of messages) {
            const finalReport = message.passport_report || (privateChat && message.role === 'assistant' &&
                previous?.role === 'user' && previous.text.trim().toLowerCase() === '/готово');
            previous = message;
            if (seen.has(message.id)) continue;
            seen.add(message.id);
            const item = bubble(message, fresh, finalReport);
            if (!prepend && message.role === 'assistant') {
                activeFollowUp?.remove();
                activeFollowUp = null;
                if (message.follow_up && data.chat.kind !== 'project') {
                    activeFollowUp = followUpCard(message.follow_up, answer => inputs.addAnswer(answer));
                    item.append(activeFollowUp);
                }
            }
            added.push(item);
        }
        if (prepend) list.prepend(...added);
        else list.append(...added);
        if (data.chat.context?.merged_history && !list.querySelector('.history-end')) {
            const last = list.querySelectorAll('.archived');
            if (last.length) last[last.length-1].after(el('div',{class:'history-end'},'Начало общего чата'));
        }
        welcome.hidden = !!list.childElementCount;
        return added;
    }

    function scroll(fresh = false) {
        main.scrollTo({top:main.scrollHeight, behavior:fresh && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'instant'});
    }
    let pendingBubble = null;
    function preview(text) {
        pendingBubble = bubble({text, mine:true}, true);
        list.append(pendingBubble);
        welcome.hidden = true;
        pendingBubble.scrollIntoView({
            block:'nearest', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
        });
    }
    function clearPreview() {
        pendingBubble?.remove();
        pendingBubble = null;
        welcome.hidden = !!list.childElementCount;
    }
    async function sent(result) {
        const userMessage = result.messages.find(message => message.mine);
        if (pendingBubble && userMessage && !seen.has(userMessage.id)) {
            seen.add(userMessage.id);
            pendingBubble = null;
        } else clearPreview();
        const newItems = append(result.messages, true);
        const reply = result.messages.find(message => message.role === 'assistant');
        if (reply && newItems.length) voice?.reply(reply.id);
        // Keep the new exchange in view even when a generated draft follows it.
        if (newItems.length) newItems.at(-1).scrollIntoView({
            block:'nearest', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
        });
        if (privateChat) {
            try { await reloadDetails(); }
            catch { /* The committed messages are already visible. */ }
        }
    }

    async function reloadDetails() {
        const state = await api(chatPath+'/state');
        if (!current()) return;
        chats = chats.map(chat => chat.id === chatId ? state.chat : chat);
        drawHistory();
        showDetails(state);
    }

    function showDetails({chat, project: existing}) {
        if (chat.kind === 'project') return;
        detailsLifetime?.abort();
        detailsLifetime = new AbortController();
        details.replaceChildren();
        const context = chat.context;
        if (chat.kind === 'diagnostic') {
            if (context.order_intake) {
                if (!existing || existing.status === 'draft') {
                    const fields = [['process','Текущий процесс'],['pain','Проблема'],['goal','Цель']];
                    const form = editDetails('Заполнить заказ вручную', existing?.passport || {}, fields, async value => {
                        await api(chatPath+'/passport?version='+(existing?.version || 0),'PUT',
                            {...existing?.passport, ...value});
                        await reloadDetails();
                    });
                    form.querySelectorAll('input').forEach(input => {input.required = true;});
                    form.open = !existing && !health?.ai_configured;
                    details.append(form);
                }
                if (existing && ['process','pain','goal'].every(k => existing.passport[k]?.trim())) {
                    const slot = el('div', {'aria-live':'polite'});
                    details.append(slot);
                    if (context.interview?.outcome !== 'recommendation') details.append(orderSummary(existing.passport,true));
                    watchDirect(existing, slot, detailsLifetime.signal, context.interview?.outcome === 'recommendation');
                    if (context.interview?.outcome !== 'recommendation') return;
                }
            }
            if (existing && context.quick_diagnostic && context.interview?.outcome === 'recommendation') {
                const target = el('div', {'aria-live':'polite'}, txt('Загружаем заказ…'));
                details.append(target);
                if (buildDemoChats([chat],me.role).length) details.append(txt('Демо-чаты доступны в разделе «Проектные чаты».'));
                loadOrder(existing, target, detailsLifetime.signal);
            } else if (existing?.status === 'confirmed') {
                details.append(orderSummary(existing.passport), publicationControls(existing, reloadDetails),
                    invoicePilotControls(existing, context));
            }
            return;
        }
        if (chat.kind === 'scoring') details.append(incomingOrders());
        if (chat.kind === 'scoring' && context.provider) {

            details.append(el('section',{class:'report-card'},
                reportHeading('matching','Черновик профиля'), readable(context.provider, PROVIDER_FIELDS),
                draftSources(context, PROVIDER_FIELDS), completenessCard(chat.profile_completeness),
                el('div',{class:'row'},btn('Сохранить профиль', wrap(async () => {
                    me = await api('/me/provider-profile', 'PUT', context.provider);
                    await reloadDetails();
                    if (current()) details.prepend(el('p',{role:'status'},'Профиль сохранён.'));
                }), 'primary'))));
            if (buildDemoChats([chat],me.role).length) details.append(txt('Демо-чаты доступны в разделе «Проектные чаты».'));
        }
        if (chat.kind === 'scoring' && me.role === 'provider') {
            details.append(completenessCard(me.profile_completeness));
            details.append(editDetails('Заполнить профиль вручную', me.profile?.company ? me.profile : context.provider || {}, PROVIDER_FIELDS, async value => {
                me = await api('/me/provider-profile', 'PUT', value);
                await reloadDetails();
                if (current()) details.prepend(el('p',{role:'status'},'Профиль сохранён.'));
            }));
            const invite = context.direct_invite;
            const email = el('input',{type:'email',required:'',placeholder:'customer@example.test'});
            email.value = invite?.email || '';
            async function change(share) {
                if (share && !email.reportValidity()) return;
                if (!await checkBrowserAccount()) return;
                await api(chatPath+'/direct-invite','PUT',{email:email.value,share_history:share});
                await reloadDetails();
            }
            const ready = me.profile_completeness?.filled === me.profile_completeness?.total;
            const box = el('section',{class:'panel'},el('h2',{},'Чат с заказчиком'),
                invite ? txt('Приглашение для '+invite.email+' действует до первого подключения или изменения профиля.') : null,
                !ready ? txt('Заполните команду, отрасли, навыки, портфолио, цену, старт и длительность работ.') : null,
                ready ? el('label',{class:'field'},'Почта заказчика',email) : null,
                ready ? txt('Заказчик увидит всю историю этого диалога с BizAI на момент приглашения, название команды, навыки, цену и сроки.') : null,
                ready ? btn('Разрешить чат и передать историю',wrap(() => change(true)),'primary') : null,
                invite ? btn('Отозвать приглашение',wrap(() => change(false))) : null);
            details.append(box);
            if (invite) {
                const signal = detailsLifetime.signal;
                const timer = setInterval(async () => {
                    if (signal.aborted || document.hidden) return;
                    try {
                        const state = await api(chatPath+'/state');
                        if (!signal.aborted && !state.chat.context.direct_invite) {
                            await refresh();
                            if (!signal.aborted) {drawHistory(); await reloadDetails();}
                        }
                    } catch { /* Retry after reconnecting. */ }
                },3000);
                signal.addEventListener('abort',()=>clearInterval(timer),{once:true});
            }
        }
    }

    append(data.messages);
    list.setAttribute('aria-live', 'polite');
    if (prepared) {
        entranceOrigin = null;
        cancelFlight();
        updatePrepared = () => {
            const deal = deals.find(d => d.terms.example === prepared);
            details.replaceChildren(preparedCard(data.chat,data.project,deal,{
                reload:async () => {
                    if (!current()) return;
                    const user = await api('/me');
                    if (!current()) return;
                    me = user;
                    await render();
                },
                enter:openChat,
                respond:entry => dealActions(entry,updatePrepared),
            }));
            scroll();
        };
        updatePrepared();
        return;
    }
    const inputs = chatComposer(data.chat, {
        sent, preview, clearPreview, voice, health, chatDrafts,
        sendDraft:demoChat ? (chat,draft) => sendDemoMessage(accountId,chat,draft) : undefined,
    });
    disposeInputs = inputs.dispose;
    const compose = el('div', {class:'dock-inner'}, voice?.status, inputs.status, inputs.retry, inputs.voiceOptions, inputs.review,
        el('div', {class:'composer'}, inputs.textarea, el('div', {class:'composer-actions'}, inputs.tools, inputs.send)));
    if (data.chat.context?.merged_history) {
        compose.prepend(el('small',{class:'live-chat-label'},'Общий чат · только заказчик и исполнитель · без ИИ'));
    }
    const mascotDock = mascotHost ? el('div', {class:'mascot-anchor'}, mascotHost, voice?.cloud) : null;
    workArea.append(el('div', {class:'composer-dock'}, el('div', {class:'dock-layout'}, mascotDock, compose)));
    if(mascot) enterMascot(mascot.root); else {entranceOrigin=null;cancelFlight();}
    if (data.chat.kind === 'project') {
        const {termsPanel, pilotPanel, projectBrief, watchProject} = projectFeatures;
        const terms = termsPanel(chatId), pilot = pilotPanel(chatId);
        const brief = projectBrief(chatId, me.role);
        if (data.chat.context.merged_history) {
            details.append(el('details',{class:'panel'},el('summary',{},'Материалы и условия проекта'),
                brief.node,terms.node,pilot.node));
        } else details.append(brief.node, terms.node, pilot.node);
        function panelUpdate() {
            const showBrief = brief.prepare(), showTerms = terms.prepare(), showPilot = pilot.prepare();
            return panels => {
                if (!panels) return;
                showBrief(panels.brief);
                showTerms(panels.terms);
                showPilot(panels.pilot);
            };
        }
        panelUpdate()(data.panels);
        let polling = false;
        async function pollProject() {
            if (!current() || document.hidden || polling) return;
            polling = true;
            try {
                let more;
                do {
                    const applyPanels = panelUpdate();
                    const fresh = await api(historyPath+'&after='+encodeURIComponent(newest)+panelQuery);
                    if (!current()) return;
                    const atEnd = main.scrollHeight - main.scrollTop - main.clientHeight < 100;
                    const received = append(fresh.messages, true).length;
                    newest = fresh.messages.at(-1)?.id ?? newest;
                    applyPanels(fresh.panels);
                    if (received && atEnd) scroll(true);
                    more = fresh.has_more;
                } while (more);
            } catch { /* Recover on the next poll. */ }
            finally { polling = false; }
        }
        stopProjectUpdates = watchProject(chatId, health?.project_websocket, pollProject);
    } else if (privateChat) showDetails(data);
    if (current()) scroll();
}
function xpPanel(history) {
    const names = {pilot_accepted:'Принятый пилот',kpi_confirmed:'Проверенный результат'};
    const breakdown = Object.entries(names).map(([kind,label]) => {
        const points = history.events.filter(event => event.kind === kind).reduce((sum,event) => sum + event.points,0);
        return el('div',{class:'profile-xp-row'},el('span',{},label),el('strong',{},points+' XP'),
            el('progress',{max:Math.max(history.total,1),value:points,'aria-label':label}));
    });
    return el('section',{class:'panel profile-xp'},el('h2',{},'Опыт'),el('strong',{class:'profile-xp-total'},history.total+' XP'),
        history.events.length ? el('div',{class:'entry-list'},...breakdown) : txt('Начисления появятся после приёмки пилота.'),
        history.events.length ? el('details',{},el('summary',{},'История начислений'),
            ...history.events.map(event => txt('+'+event.points+' XP · '+(names[event.kind] || event.kind)))) : null);
}

function orderSummary(passport, showProcess = true) {
    const howToCheck = passport.success_check || passport.testable_hypotheses?.[0]?.test_method
        || 'Сравним результат до и после на одном рабочем примере.';
    return el('div', {class:'order-summary'},
        showProcess && passport.process ? txt(passport.process) : null,
        el('dl', {class:'facts'},
            passport.pain ? [el('dt',{},'Что мешает'), el('dd',{},passport.pain)] : null,
            passport.goal ? [el('dt',{},'Что должно измениться'), el('dd',{},passport.goal)] : null,
            el('dt',{},'Как поймём, что стало лучше'), el('dd',{},howToCheck)));
}

function watchDirect(project, slot, signal, hasOrderCard) {
    const path = '/projects/'+project.id+'/direct';
    let previous, busy = false;
    async function update() {
        if (busy || signal.aborted || document.hidden) return;
        busy = true;
        try {
            const result = await api(path);
            if (signal.aborted || previous === JSON.stringify(result)) return;
            previous = JSON.stringify(result);
            async function enter(id) {
                await refresh();
                if (!signal.aborted) await openChat(id);
            }
            if (hasOrderCard && (result.pending || result.chat_id || !result.options.length)) {
                slot.replaceChildren();
                return;
            }
            if (result.pending) {
                slot.replaceChildren(txt('По заказу уже отправлено приглашение.'));
                return;
            }
            if (result.chat_id) {
                slot.replaceChildren(btn('Войти в чат с исполнителем',wrap(() => enter(result.chat_id)),'primary'));
                clearInterval(timer);
                return;
            }
            slot.replaceChildren(...result.options.map(option => el('section',{class:'panel'},
                el('h2',{},option.name),txt(option.skills.join(', ')),
                txt('Анкета от '+new Date(option.date+'Z').toLocaleString()),
                btn('Войти в чат с исполнителем',wrap(async () => {
                    if (!confirm('Передать «'+option.name+'» заказ и всю историю этого диалога с BizAI? Копия останется в общем чате.')) return;
                    if (!await checkBrowserAccount() || signal.aborted) return;
                    const result = await api(path,'POST',{token:option.token,version:project.version,share_history:true});
                    await enter(result.chat_id);
                }),'primary'))));
            if (!result.options.length) slot.append(txt('Заказ сохранён. Когда исполнитель разрешит чат для вашей почты, здесь появится кнопка входа.'));
        } catch { previous = null; slot.replaceChildren(txt('Проверяем подключение…')); }
        finally { busy = false; }
    }
    const timer = setInterval(update,3000);
    signal.addEventListener('abort',()=>clearInterval(timer),{once:true});
    update();
}

async function loadOrder(project, target, signal) {
    const endpoint = '/projects/'+project.id;
    const reload = () => loadOrder(project, target, signal);
    try {
        const result = await api(endpoint+'/recommendation');
        if (signal.aborted) return;
        const {candidate, deal} = result;
        const decision = deal?.status === 'awaiting_customer'
            ? (await api('/deals')).find(entry => entry.id === deal.id && entry.status === deal.status) : null;
        if (signal.aborted) return;
        const status = deal?.chat_id ? 'Общий чат открыт'
            : deal?.status === 'invited' ? 'Заказ отправлен. Ждём ответа исполнителя.' : null;
        const origin = renderVersion;
        if (deal?.status === 'invited' || deal?.status === 'awaiting_customer') watchAcceptedDeal(deal, origin, reload);
        const sendOrder = btn(result.closed_offers?.length ? 'Отправить другому исполнителю' : 'Отправить заказ',
            wrap(async () => {
                if (!await checkBrowserAccount() || signal.aborted) return;
                sendOrder.disabled = true;
                try {
                    const order = await api(endpoint+'/request-offer','POST',{version:project.version,candidate_id:candidate.id});
                    if (order.chat_id && !signal.aborted) {
                        await refresh();
                        if (!signal.aborted) await openChat(order.chat_id);
                    } else await reload();
                } catch (error) {
                    await reload();
                    throw error;
                } finally { sendOrder.disabled = false; }
            }), 'primary');
        target.replaceChildren(el('section', {class:'report-card order-card'},
            el('h2',{},'Ваш заказ'), orderSummary(project.passport),
            result.customer_declined ? txt('Вы отказались от исполнителя. Общий чат не создан.')
                : result.closed_offers?.length ? txt('Предыдущий исполнитель отказался от заказа.') : null,
            decision ? providerChoice(decision) : null,
            decision ? dealActions(decision,reload) : null,
            candidate && !decision && (result.can_request || deal) ? txt('Исполнитель · '+candidate.name) : null,
            status ? el('p',{role:'status'},status) : null,
            !candidate || (!result.can_request && !deal) ? txt(result.reason || 'Продолжите разговор с BizAI, чтобы уточнить заказ.') : null,
            result.can_request ? sendOrder : null,
            deal?.chat_id ? btn('Открыть общий чат',wrap(async () => {
                await refresh();
                await openChat(deal.chat_id);
            }),'primary') : null));
    } catch (error) {
        if (!signal.aborted) target.replaceChildren(txt('Не удалось загрузить заказ: '+error.message),
            btn('Повторить',wrap(reload)));
    }
}

function invoicePilotControls(project, context) {
    const suggestion = context.prototype_suggestion;
    const config = suggestion?.project_version === project.version ? suggestion.config : null;
    return panel('AI Pilot',config ? txt('Предложение AI: '+config.title) : null,
        el('div',{class:'row'},
            sandboxButton('Песочница накладных',project.id,project.version,config || {template:'text_invoice_v1'}),
            sandboxButton('Демо по заявкам',project.id,project.version,{template:'acquisition_v1'})));
}

function sharedTask(card) {
    return [
        card.summary ? txt(card.summary) : null,
        card.industry ? txt('Отрасль: '+card.industry) : null,
        card.skills?.length ? txt('Навыки: '+card.skills.join(', ')) : null,
        txt('Бюджет пилота: '+(card.budget_rub == null ? 'не указан' : card.budget_rub+' ₽')),
        txt('Срок: '+(card.deadline_days == null ? 'не указан' : card.deadline_days+' дн.'))
    ];
}

function publicationControls(project, reloadDetails) {
    const endpoint = '/projects/'+project.id;
    if (project.publication) {
        const card = project.publication;
        return panel('Задача опубликована', el('b',{},card.title), ...sharedTask(card),
            btn('Снять с публикации',wrap(async () => {
                if (!window.confirm('Снять задачу и отменить ожидающие отклики?')) return;
                await api(endpoint+'/unpublish','POST',{version:card.version,publication_id:card.publication_id});
                await reloadDetails();
            })));
    }
    const {process, pain, goal} = project.passport;
    const title = (goal || process || 'Задача').slice(0,120);
    const summary = [process,pain,goal].filter(Boolean).join('\n').slice(0,1200) || title;
    return el('details',{class:'panel'},el('summary',{},'Опубликовать для исполнителей'),
        el('b',{},title), txt(summary), ...sharedTask(project.passport),
        btn('Опубликовать задачу',wrap(async () => {
            await api(endpoint+'/publish','POST',{title,summary,version:project.version});
            await reloadDetails();
        }),'primary'));
}

function opportunitiesPanel() {
    const output = el('div',{class:'opportunity-grid'});
    const status = el('p',{class:'opportunities-status',role:'status'});
    const count = el('span',{class:'opportunities-count',hidden:''});
    const load = btn('Обновить',() => refreshTasks(),'opportunities-refresh');
    async function refreshTasks() {
        load.disabled = true;
        status.textContent = 'Загружаем задачи…';
        try {
            const cards = await api('/opportunities');
            output.replaceChildren(...cards.map(opportunityCard));
            count.textContent = cards.length;
            count.hidden = !cards.length;
            status.textContent = cards.length ? '' : 'Подходящих опубликованных задач пока нет.';
        } catch (error) {
            status.textContent = error.message;
        } finally { load.disabled = false; }
    }
    refreshTasks();
    return el('section',{class:'opportunities',id:'profile-orders'},el('div',{class:'opportunities-header'},
        el('div',{class:'opportunities-title'},el('h2',{},'Подходящие заказы'),count),load),status,output);
}

function initialsAvatar(name) {
    return el('span',{class:'match-avatar','aria-hidden':'true'},
        (name.match(/[\p{L}\p{N}]+/gu) || []).slice(0,2).map(word=>word[0]).join('').toUpperCase() || '•');
}

function opportunityCard(card) {
    const labels = {applied:'Отклик отправлен',invited:'Получено приглашение',negotiation:'Общий чат открыт'};
    const actions = el('div',{class:'match-actions','aria-live':'polite'});
    const state = card.engagement;
    const related = deals.find(deal => deal.project_id === card.project_id && deal.status === state);
    if (related?.chat_id) actions.append(btn('Открыть чат',wrap(() => openChat(related.chat_id)), 'primary'));
    else if (state === 'invited') actions.append(el('a',{class:'match-status',href:'#profile-invitations'},labels.invited));
    else if (state) actions.append(el('span',{class:'match-status'},labels[state] || 'Заказ в работе'));
    else if (!card.unknown.length) {
        const apply = btn('Откликнуться',wrap(async () => {
            const origin = renderVersion;
            apply.disabled = true;
            try {
                const deal = await api('/opportunities/'+card.project_id+'/apply','POST',
                    {version:card.version,publication_id:card.publication_id});
                watchAcceptedDeal(deal, origin);
                actions.replaceChildren(el('span',{class:'match-status'},labels.applied));
                await refresh();
            } finally { apply.disabled = false; }
        }), 'primary');
        actions.append(apply);
    }
    const money = card.budget_rub === 0 ? 'Бесплатный пилот' : card.budget_rub == null ? 'Не указан' :
        new Intl.NumberFormat('ru-RU').format(card.budget_rub)+' ₽';
    return el('article',{class:'match-card opportunity-card'},
        el('div',{class:'match-heading'},initialsAvatar(card.industry || card.title),el('div',{},
            card.industry ? el('small',{},card.industry) : null,el('h3',{},card.title))),
        card.summary ? el('p',{class:'opportunity-summary'},card.summary) : null,
        el('dl',{class:'match-facts'},
            el('div',{class:'opportunity-budget'},el('dt',{},'Бюджет пилота'),el('dd',{},money)),
            el('div',{},el('dt',{},'Срок'),el('dd',{},card.deadline_days == null ? 'Не указан' : card.deadline_days+' дн.'))),
        card.skills?.length ? el('ul',{class:'profile-chips','aria-label':'Требуемые навыки'},
            ...card.skills.map(skill=>el('li',{},skill))) : null,
        el('footer',{class:'opportunity-footer'},
            card.unknown.length ? txt('Условия заказа уточняются.') : null,
            actions));
}

function isIncomingDeal(deal) {
    return deal.status === 'invited' && deal.provider_id === me.id && me.role === 'provider' ||
        ['applied','awaiting_customer'].includes(deal.status) && deal.customer_id === me.id && me.role === 'customer';
}

function dealActions(deal, onChanged) {
    const incoming = isIncomingDeal(deal);
    const choosing = deal.status === 'awaiting_customer';
    const pending = choosing || ['invited','applied'].includes(deal.status);
    const application = deal.status === 'applied' || !!deal.terms.publication;
    const order = !!deal.terms.order_intake;
    const sender = application ? deal.provider_id : deal.customer_id;
    const consent = deal.terms.consent_id ? {consent_id:deal.terms.consent_id} : undefined;
    const actions = el('footer',{class:'deal-card-actions'});
    let responding = false;
    async function respond(action) {
        if (responding) return;
        responding = true;
        const buttons = [...actions.querySelectorAll('button')];
        buttons.forEach(button => {button.disabled = true;});
        try {
            const body = action === 'accept' && deal.terms.example ? {...consent,share_history:true} : consent;
            const result = await api('/deals/'+deal.id+'/'+action,'POST',body);
            if (result.chat_id) {
                await refresh();
                await openChat(result.chat_id);
            } else {
                refreshVersion++;
                deals = deals.map(item => item.id === deal.id ? {...item, ...result} : item);
                await onChanged();
            }
        } finally {
            responding = false;
            buttons.forEach(button => {button.disabled = false;});
        }
    }
    if (pending && incoming) actions.append(
        btn(choosing ? 'Принять исполнителя' : order ? 'Принять заказ' : application ? 'Принять отклик' : 'Принять приглашение',wrap(() => respond('accept')),'primary'),
        btn(choosing || order ? 'Отказаться' : 'Отклонить',wrap(() => respond('decline'))));
    if (pending && !choosing && sender === me.id) actions.append(
        btn(order ? 'Отозвать заказ' : application ? 'Отозвать отклик' : 'Отозвать приглашение',wrap(() => respond('cancel'))));
    if (deal.chat_id) {
        const open = btn('Открыть чат', wrap(() => openChat(deal.chat_id)), 'primary');
        open.append(icon('arrow'));
        actions.append(open);
    }
    return actions;
}

function dealCard(deal, heading, onChanged) {
    const incoming = isIncomingDeal(deal);
    const choosing = deal.status === 'awaiting_customer';
    const pending = choosing || ['invited','applied'].includes(deal.status);
    const application = deal.status === 'applied' || !!deal.terms.publication;
    const order = !!deal.terms.order_intake;
    const sender = application ? deal.provider_id : deal.customer_id;
    const task = deal.terms.publication || deal.terms.passport || {};
    const direction = (sender === me.id ? 'Исходящий' : 'Входящий') + ' отклик';
    const kind = application ? direction : (sender === me.id ? 'Исходящее' : 'Входящее') + ' приглашение';
    const statuses = {negotiation:'Общий чат открыт',agreed:'Условия согласованы',
        in_progress:'Пилот в работе',review:'Пилот на проверке',accepted:'Пилот принят',
        rejected:'Пилот отклонён',cancelled:'Отменено',declined:'Отклонено'};
    const status = deal.terms.customer_declined ? (me.id === deal.customer_id ? 'Вы отказались' : 'Заказчик отказался')
        : choosing && !incoming ? 'Ждём решения заказчика'
        : pending ? (incoming ? 'Ждёт вашего решения' : 'Ожидает ответа') :
        statuses[deal.status] || (deal.chat_id ? 'Общий чат открыт' : 'Завершено');
    const tone = incoming ? 'attention' : pending ? 'waiting' :
        ['declined','cancelled','rejected'].includes(deal.status) ? 'closed' : 'active';
    const name = deal.counterparty_name || (me.id === deal.customer_id ? deal.terms.provider_name : null);
    const title = order ? task.process || 'Заказ'
        : task.title || (task.industry ? 'Задача · '+task.industry : 'Проект '+deal.project_id.slice(0,8));
    const description = task.summary || task.goal;
    const budget = task.budget_rub === 0 ? 'Бесплатный пилот' : task.budget_rub == null ? 'Не указан' :
        new Intl.NumberFormat('ru-RU').format(task.budget_rub)+' ₽';
    const facts = !order || task.budget_rub != null || task.deadline_days != null ? el('dl',{class:'deal-facts'},
        !order || task.budget_rub != null ? el('div',{},el('dt',{},'Бюджет пилота'),el('dd',{},budget)) : null,
        !order || task.deadline_days != null ? el('div',{},el('dt',{},'Срок'),
            el('dd',{},task.deadline_days == null ? 'Не указан' : task.deadline_days+' дн.')) : null,
        task.title && task.industry ? el('div',{},el('dt',{},'Отрасль'),el('dd',{},task.industry)) : null) : null;
    return el('article',{class:'deal-card','data-tone':tone},
        el('header',{class:'deal-heading'},heading,el('span',{class:'deal-badge'},status)),
        el('div',{class:'deal-card-top'},initialsAvatar(name || task.industry || title),
            el('div',{class:'deal-card-title'},order ? null : el('small',{},kind),el('h3',{},title),
                name ? el('small',{},me.id === deal.customer_id ? 'Исполнитель' : 'Заказчик',
                    el('span',{class:'deal-party'},name)) : null)),
        order ? orderSummary(task, false) : description ? el('details',{class:'deal-description'},
            el('summary',{},'Описание задачи'),txt(description)) : null,
        !order && task.skills?.length ? el('ul',{class:'profile-chips','aria-label':'Требуемые навыки'},
            ...task.skills.map(skill=>el('li',{},skill))) : null,
        choosing && incoming ? providerChoice(deal) : null,
        deal.terms.example && deal.status === 'invited' && incoming
            ? txt('Заказчик увидит ваши навыки, стоимость и сроки. История анкеты «'+deal.terms.scoring_title+'» и заказа откроется после его согласия.') : null,
        el('div',{class:'deal-bottom'},facts,dealActions(deal,onChanged)));
}

const EVIDENCE_KINDS = {portfolio:'Портфолио',demo:'Демонстрация',case:'Кейс с измеримым результатом'};

function evidenceCard(item,...actions) {
    const status = {pending:'На проверке',verified:'Проверено',rejected:'Отклонено'}[item.status];
    return panel(item.title,txt(item.skill+' · '+EVIDENCE_KINDS[item.kind]+' · '+status+(item.level ? ' E'+item.level : '')),
        txt(item.description), item.note ? txt('Решение эксперта: '+item.note) : null,
        el('a',{href:tabUrl('/api/evidence/'+encodeURIComponent(item.id)+'/file')},'Скачать материал'), ...actions);
}

async function evidencePanel() {
    const rows = await api('/me/evidence');
    const form = el('form',{class:'manualform'});
    const read = recordFields(form, [
        ['title','Название материала',160],['skill','Навык, который подтверждает материал',160],
        ['kind','Вид доказательства',['portfolio','demo','case']],['description','Что проверить',1000],
        ['synthetic_ack','Материал не содержит персональных или конфиденциальных данных','bool'],
    ],{});
    const file = el('input',{type:'file',required:'',accept:'.pdf,.txt,application/pdf,text/plain'});
    form.append(el('label',{class:'field'},'TXT или PDF до 2 МиБ',file));
    const details = el('details',{class:'panel'},el('summary',{},'Добавить доказательство'),form);
    const empty = txt('Материалов пока нет.');
    const cards = new Map(rows.map(item => [item.id,evidenceCard(item)]));
    let requestId = makeRequestId();
    form.addEventListener('input',() => { requestId = makeRequestId(); });
    attachFormSubmit(form,'Отправить на проверку',async () => {
        const values = read();
        if (!values.synthetic_ack) throw Error('Подтвердите, что в файле нет конфиденциальных данных.');
        const chosen = file.files[0];
        const extension = chosen?.name.split('.').at(-1).toLowerCase();
        if (!chosen || !['pdf','txt'].includes(extension) || chosen.size > 2*1024*1024)
            throw Error('Загрузите TXT или PDF размером до 2 МиБ.');
        const item = await api('/me/evidence','POST',{...values,request_id:requestId,file_base64:await evidenceFileData(chosen),
            media_type:extension === 'pdf' ? 'application/pdf' : 'text/plain'});
        empty.remove();
        cards.get(item.id)?.remove();
        const card = evidenceCard(item);
        cards.set(item.id, card);
        details.after(card);
        form.reset();
        requestId = makeRequestId();
        details.open = false;
    });
    return panel('Доказательства компетенций',
        txt('Проверенное доказательство учитывается по указанному навыку. Материалы доступны вам и назначенным экспертам.'),
        details, ...(rows.length ? cards.values() : [empty]));
}

function expertReviewPanel() {
    const content = el('div',{class:'entry-list'});
    async function load(offset = 0) {
        const queue = await api('/review/evidence?offset='+offset);
        const cards = queue.items.map(item => {
            const form = el('form',{class:'manualform'});
            const read = recordFields(form,[['outcome','Решение',[null,'verified','rejected']],
                ['note','Что просмотрено и почему принято решение',1000]],{});
            attachFormSubmit(form,'Сохранить проверку',async () => {
                await api('/review/evidence/'+item.id,'POST',read());
                await load(0);
            });
            return evidenceCard(item,form);
        });
        content.replaceChildren(...(cards.length ? cards : [txt('Материалов на проверке нет.')]));
        if (offset > 0) content.append(btn('Предыдущие материалы',wrap(() => load(offset-20))));
        if (queue.has_more) content.append(btn('Следующие материалы',wrap(() => load(offset+20))));
    }
    return panel('Экспертная проверка',btn('Показать материалы на проверке',wrap(() => load())),content);
}

function profilePhoto(heading) {
    const preview = el('div',{class:'profile-avatar-preview'});
    const status = el('p',{class:'profile-avatar-status',role:'status'});
    const input = el('input',{type:'file',accept:'image/jpeg,image/png,image/webp',hidden:''});
    const choose = btn('Сменить фото',() => input.click(),'avatar-action');
    const remove = btn('Убрать фото',() => save(),'avatar-remove');
    const owner = me.id;

    function display() {
        const avatar = initialsAvatar(heading());
        if (me.avatar_url) {
            const img = el('img',{src:tabUrl(me.avatar_url),alt:'',width:'96',height:'96'});
            img.addEventListener('error',() => img.remove(),{once:true});
            avatar.append(img);
        }
        preview.replaceChildren(avatar);
        choose.textContent = me.avatar_url ? 'Сменить фото' : 'Добавить фото';
        remove.hidden = !me.avatar_url;
    }

    async function save(file) {
        if (choose.disabled) return;
        if (file && (!file.size || file.size > 5 * 1024 ** 2)) {
            status.textContent = 'Выберите фото размером до 5 МБ.';
            return;
        }
        choose.disabled = remove.disabled = true;
        status.textContent = file ? 'Сохраняем фото…' : 'Удаляем фото…';
        try {
            const response = await tabFetch('/api/me/avatar',{
                method:file ? 'PUT' : 'DELETE',
                headers:{'X-BizIT-Request':'1',...(file ? {'Content-Type':file.type} : {})},body:file,
            });
            const result = await response.json();
            if (!response.ok) throw Error(result.detail || 'Не удалось сохранить фото.');
            if (me?.id !== owner) return;
            me = result;
            display();
            status.textContent = file ? 'Фото обновлено.' : 'Фото удалено.';
        } catch (error) {
            status.textContent = error instanceof TypeError ? 'Связь прервалась. Попробуйте ещё раз.' : error.message;
        } finally {
            choose.disabled = remove.disabled = false;
        }
    }

    input.addEventListener('change',() => {
        const file = input.files[0];
        input.value = '';
        if (file) save(file);
    });
    display();
    return {preview, display, settings:el('div',{class:'profile-photo-settings'},
        el('div',{class:'row'},choose,remove,input),status)};
}

const BUSINESS_FIELDS = [['company','Организация',160], ['industry','Отрасль',120]];
async function profile(inner, syncAccountButton, {inboxPanel, reputationPanel, providerSitePanel, settlementDesk}) {
    const customer = me.role === 'customer';
    const fields = customer ? BUSINESS_FIELDS.filter(([k])=>k!=='company') : PROVIDER_FIELDS.filter(([k])=>!['company','website_url'].includes(k));
    const [xp, telegramSection, proof, notifications, scores, company] = await Promise.all([
        customer ? null : api('/me/xp'), telegramProfile(), customer ? null : evidencePanel(),
        api('/me/notifications'), api('/me/reputation'), api('/me/company'),
    ]);
    if (!inner.isConnected) return;
    const owner = me.id;
    const updateProfile = async value => {
        const body = customer ? {company:me.profile.company||'',industry:value.industry||''} : {...value,company:me.profile.company||null,website_url:me.profile.website_url||null};
        showProfileChange(await api(customer ? '/me/business-profile' : '/me/provider-profile', 'PUT', body));
    };
    function showProfileChange(updated) {
        if (me?.id !== owner || me.role !== updated.role) return;
        me = updated;
        if (!inner.isConnected) return;
        fillIdentity();
        photo.display();
        fillPortfolio();
        if (overview) overview.firstChild.replaceWith(completenessCard(me.profile_completeness));
        status.textContent = 'Профиль сохранён';
    }
    const heading = () => me.profile.company || me.name;
    const kind = {company:'Компания',individual:'Специалист',talent:'Специалист'};
    const photo = profilePhoto(heading);
    const identityTitle = el('h1');
    const role = el('span',{class:'profile-role'});
    function fillIdentity() {
        identityTitle.textContent = heading();
        role.textContent = customer ? 'Заказчик' : 'Исполнитель' + (kind[me.profile.kind] ? ' · '+kind[me.profile.kind] : '');
    }
    const identity = el('section',{class:'profile-identity'},
        el('div',{class:'profile-identity-main'},photo.preview,
            el('div',{class:'profile-identity-text'},role,identityTitle,txt(me.name+' · '+me.email)),
            el('details',{class:'profile-photo-disclosure'},el('summary',{},'Фото'),photo.settings)));
    const status = el('div',{id:'profile-status',role:'status'});
    const portfolio = panel(customer ? 'Профиль заказчика' : 'Компетенции и портфолио', status);
    function fillPortfolio() {
        while (portfolio.children.length > 2) portfolio.children[1].remove();
        const editor = editDetails('Редактировать',me.profile,fields,updateProfile);
        status.before(customer ? readable(me.profile,fields) : editor);
        if(customer) status.before(editor);
    }
    fillIdentity();
    fillPortfolio();
    const overview = customer ? null : el('div',{class:'profile-overview'},completenessCard(me.profile_completeness),xpPanel(xp));
    const invitations = el('section',{class:'deal-inbox',id:'profile-invitations'});
    const opportunities = customer ? null : opportunitiesPanel();
    function fillInvitations() {
        const priority = d => {
            if (isIncomingDeal(d)) return 3;
            if (['invited','applied','awaiting_customer'].includes(d.status)) return 2;
            return d.chat_id || d.terms.customer_declined ? 1 : 0;
        };
        const latest = [...deals].sort((a,b) => priority(b) - priority(a) ||
            (b.terms.submitted_at || '').localeCompare(a.terms.submitted_at || ''))[0];
        const waiting = customer && chats.filter(c => c.kind === 'diagnostic' && c.context.example &&
            c.context.confirmed_at && !deals.some(d => d.terms.example === c.context.example))
            .sort((a,b) => b.context.confirmed_at.localeCompare(a.context.confirmed_at))[0];
        const heading = el('h2',{},customer ? 'Заказы и отклики' : 'Входящие заказы');
        let card = null;
        if (waiting && (!latest || priority(latest) < 2)) {
            card = el('article',{class:'deal-card'},el('header',{class:'deal-heading'},heading),
                el('strong',{},waiting.context.passport.process),
                txt('Заказ отправлен. Ждём подтверждения компетенций исполнителя.'),
                btn('К заказу',wrap(()=>openChat(waiting.id))));
        } else if (latest) {
            card = dealCard(latest, heading, () => {
                if (!inner.isConnected) return;
                fillInvitations();
                syncAccountButton();
            });
        }
        if (card) invitations.replaceChildren(card);
        else invitations.replaceChildren(heading,txt('Откликов и приглашений пока нет.'));
    }
    portfolio.id = 'profile-portfolio';
    inner.classList.add('account-page');
    const group=(title,...nodes)=>{const items=nodes.filter(Boolean);return items.length?el('details',{class:'profile-section'},el('summary',{},title),...items):null;};
    inner.append(...[identity, invitations, companyPanel(company,showProfileChange),
        group('Опубликованные заказы',opportunities),
        group(customer?'Деятельность':'Компетенции и опыт',portfolio,proof,overview),
        group('Уведомления и репутация',inboxPanel(notifications,count=>{unreadNotices=count;syncAccountButton();}),reputationPanel(scores)),
        group('Подключения и служебные функции',me.can_review_evidence?expertReviewPanel():null,me.can_manage_settlements?settlementDesk():null,telegramSection)].filter(Boolean));
    fillInvitations();
    disposeComposer = watchPrepared(async () => {
        if (!inner.isConnected) return;
        const version = refreshVersion;
        const incoming = await api('/deals');
        if (!inner.isConnected || version !== refreshVersion || JSON.stringify(incoming) === JSON.stringify(deals)) return;
        const opened = incoming.find(d => d.chat_id && d.provider_id === owner &&
            deals.some(old => old.id === d.id && old.status === 'awaiting_customer'));
        deals = incoming;
        if (opened) {
            await openChat(opened.chat_id);
            return;
        }
        fillInvitations();
        syncAccountButton();
    });
}

(async () => {
    await claimTab();
    resetToken = new URLSearchParams(location.hash.slice(1)).get('reset-password');
    if (resetToken) history.replaceState(null, '', location.pathname + location.search);
    [health, me] = await Promise.all(['/health','/me'].map(path => api(path).catch(() => null)));
    try {
        if (resetToken) gate();
        else await start();
    } catch (error) { showError(error); }
})();
