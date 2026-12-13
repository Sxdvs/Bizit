const SCENARIOS = [
    {
        keywords:['склад','остатк','комплектов'],
        companies:[
            {title:'КубаньОПТ', text:'Мы настраиваем сверку складских остатков и комплектацию в 1С.'},
            {title:'СкладПоток', text:'Можем собрать отчёт о расхождениях между складом и учётной системой.'},
        ],
        orders:[
            {title:'Ускорить сверку остатков', by:'Маяк Опт', text:'Мы сверяем остатки вручную. Хотим видеть отчёт по расхождениям в 1С.'},
            {title:'Упростить сборку заказов', by:'Речной склад', text:'Собираем заказы по бумажным спискам. Хотим формировать список комплектации в 1С.'},
        ],
    },
    {
        keywords:['накладн','ocr','распознаван','документ'],
        companies:[
            {title:'DocumentLab', text:'Можем распознать поля накладной и подготовить их к загрузке в 1С.'},
            {title:'DocWorks', text:'Можем сделать очередь накладных с ручной проверкой спорных полей.'},
        ],
        orders:[
            {title:'Перенос накладных в 1С', by:'КубаньОпт', text:'Копируем реквизиты накладных вручную. Хотим проверить автоматический перенос.'},
            {title:'Сверка полей документов', by:'Линия торговли', text:'Получаем накладные в разных форматах. Хотим видеть ошибки до загрузки.'},
        ],
    },
    {
        keywords:['crm','срм','заявк','обращен','мессенджер','битрикс'],
        companies:[
            {title:'AutoFlow', text:'Можем подключить входящие обращения к CRM и настроить назначение ответственных.'},
            {title:'CRMWorks', text:'Можем собрать очередь новых обращений и показать время ответа.'},
        ],
        orders:[
            {title:'Собрать заявки в CRM', by:'Пункт сервиса', text:'Хотим собрать заявки с сайта и из мессенджеров в одной очереди.'},
            {title:'Сократить ожидание ответа', by:'Городская мастерская', text:'Хотим получать напоминания о заявках, на которые ещё не ответили.'},
        ],
    },
];

function readyProfile(chat) {
    const profile = chat.context.provider;
    const filled = chat.profile_completeness?.sections;
    const identity = filled?.identity || (profile?.kind === 'individual' && profile.industries?.length);
    return identity && filled?.competencies ? profile : null;
}

function readyOrder(chat) {
    const {passport, quick_diagnostic, interview} = chat.context;
    return quick_diagnostic && interview?.outcome === 'recommendation'
        && ['process','pain','goal'].every(field => passport?.[field]?.trim()) ? passport : null;
}

function buildDemoChats(chats, role) {
    const threads = new Map();
    const customer = role === 'customer';
    const options = customer ? 'companies' : 'orders';
    for (const chat of chats) {
        if (chat.context?.example) continue;
        const ready = customer ? chat.kind === 'diagnostic' && readyOrder(chat)
            : chat.kind === 'scoring' && readyProfile(chat);
        if (!ready) continue;
        const text = JSON.stringify(ready).toLowerCase().replaceAll('ё','е');
        const related = SCENARIOS.filter(scenario => scenario.keywords.some(keyword => text.includes(keyword)));
        const results = related.length ? related.flatMap(scenario => scenario[options]).slice(0,3)
            : SCENARIOS.map(scenario => scenario[options][0]);
        for (const result of results) {
            const title = result.by || result.title;
            const id = 'demo:'+role+':'+title;
            if (!threads.has(id)) threads.set(id, {id,kind:'demo',title,role,text:result.text});
        }
    }
    return [...threads.values()];
}

const tabHistory = new Map();
const historyKey = (userId, chat) => 'bizit-demo-history:'+userId+':'+chat.id;

function readDemoHistory(key) {
    if (tabHistory.has(key)) return tabHistory.get(key);
    try {
        const data = JSON.parse(sessionStorage.getItem(key) || '[]');
        if (Array.isArray(data)) return data;
    } catch { /* Older or restricted browser storage. */ }
    return [];
}

function demoChatMessages(userId, chat) {
    const text = chat.role === 'customer'
        ? 'Здравствуйте! Готовы обсудить задачу.'
        : 'Здравствуйте! Хотели бы обсудить с вами наш заказ.';
    return [{id:'demo-intro',text:text+' '+chat.text,mine:false},
        ...readDemoHistory(historyKey(userId,chat))];
}

function sendDemoMessage(userId, chat, draft) {
    const key = historyKey(userId,chat);
    const previous = readDemoHistory(key);
    const existing = previous.find(message => message.id === draft.request_id);
    if (existing) return {messages:[existing]};
    const messages = [{id:draft.request_id,text:draft.text,mine:true}];
    if (!previous.length) {
        const text = chat.role === 'customer'
            ? 'Можем начать с небольшого пилота. Какой результат стоит проверить первым?'
            : 'Давайте начнём с примера. Когда сможете показать первый результат?';
        messages.push({id:'demo-first-reply',text,mine:false});
    }
    const saved = [...previous,...messages].slice(-80);
    try { sessionStorage.setItem(key,JSON.stringify(saved)); }
    catch { tabHistory.set(key,saved); }
    return {messages};
}

export { buildDemoChats, demoChatMessages, sendDemoMessage };
