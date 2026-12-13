import { btn, el, panel, showError, txt } from './ui.js?v=40';

const PASSPORT_FIELDS=[['industry','Отрасль'],['process','Текущий процесс'],['pain','Проблема'],['baseline','Исходные показатели'],['goal','Цель'],['kpi','Признаки результата','list'],['data','Данные'],['constraints','Ограничения'],['budget_rub','Бюджет пилота, ₽','number'],['deadline_days','Срок, дней','number'],['skills','Компетенции (по одной на строку)','list'],['hypotheses','Гипотезы (по одной на строку)','list'],['route','Маршрут',['unknown','buy','adapt','build','non_ai']]];
const PROVIDER_FIELDS=[['company','Название компании / команды'],['kind','Тип',['company','individual','talent']],['skills','Навыки (по одному на строку)','list'],['industries','Отрасли (по одной на строку)','list'],['products','Продукты (по одному на строку)','list'],['evidence','Портфолио (по одной записи на строку)','list'],['limitations','Ограничения'],['price_min_rub','Пилот от, ₽','number'],['available_days','Старт через дней','number'],['free_poc','Добровольно готов к бесплатному PoC','bool']];
const REQUIREMENT_FIELDS = [
    ['title','Требование',160], ['category','Категория',['functional','integration','security','operational']],
    ['priority','Приоритет',[null,'must','should','could']], ['acceptance','Критерий приёмки',1000], ['capability','Тег для подбора',160],
    ['minimum_level','Минимальный уровень навыка 0–4','number']
];
const METRIC_FIELDS = [
    ['name','Название показателя',160], ['unit','Единица измерения',160], ['baseline','Исходное значение','decimal'],
    ['target','Целевое значение','decimal'], ['operator','Сравнение',[null,'lte','gte','eq']],
    ['method','Метод измерения',1000], ['source','Источник данных',1000]
];
const COMPETENCY_FIELDS = [['name','Навык',160],['level','Самооценка 0–4','number'],['example','Пример применения',1000]];
const OFFERING_FIELDS = [['name','Решение',160],['maturity','Зрелость',[null,'prototype','pilot','production']],
    ['integrations','Интеграции (по одной на строку)','list']];
const EVIDENCE_FIELDS = [['title','Название',160],['kind','Тип',['portfolio','repository','demo','case','training']],
    ['reference','Ссылка или описание',1000],['outcome','Заявленный результат',1000]];
const HYPOTHESIS_FIELDS = [
    ['title','Гипотеза',160], ['expected_effect','Ожидаемый эффект',1000],
    ['test_method','Как проверить',1000], ['success_threshold','Порог успеха',1000],
    ['relevance','Приоритет проверки',[null,'high','medium','low']], ['relevance_reason','Обоснование приоритета',1000],
    ['confidence_percent','Экспертная вероятность, %','number'], ['confidence_basis','Основание оценки',1000],
];
PASSPORT_FIELDS.push(['success_check','Как поймём, что стало лучше',1000],
    ['scale','Масштаб',1000],['impact','Последствия',1000],
    ['decision_process','Как принимается решение',1000],['metrics','Как проверим результат',{fields:METRIC_FIELDS,max:10}],
    ['requirements','Требования',{fields:REQUIREMENT_FIELDS,max:20}],
    ['testable_hypotheses','Проверяемые гипотезы',{fields:HYPOTHESIS_FIELDS,max:5}]);
PROVIDER_FIELDS.push(['website_url','Сайт компании',2048],['delivery_days','Длительность работ, дней','number'],
    ['implementation_min_rub','Внедрение от, ₽','number'],['competencies','Самооценка компетенций',{fields:COMPETENCY_FIELDS,max:30}],
    ['offerings','Решения и интеграции',{fields:OFFERING_FIELDS,max:20}],
    ['evidence_claims','Заявленные доказательства',{fields:EVIDENCE_FIELDS,max:20}],
    ['declared_controls','Меры безопасности и эксплуатации (по одной на строку)','list']);
const labels={high:'Стоит проверить',medium:'При наличии ресурсов',low:'Отложить',verified:'Подтвердить доказательство',rejected:'Отклонить доказательство',synthetic:'Синтетические данные',deidentified:'Обезличенные данные',
    measured:'Фактическое измерение',simulated:'Симуляция',accept:'Принять',changes:'Вернуть на доработку',reject:'Отклонить',functional:'Функции',integration:'Интеграция',security:'Безопасность',operational:'Эксплуатация',
    must:'Обязательно',should:'Желательно',could:'Опционально',lte:'Не более',gte:'Не менее',eq:'Равно',
    prototype:'Прототип',pilot:'Пилот',production:'В эксплуатации',portfolio:'Портфолио',repository:'Репозиторий',
    demo:'Демонстрация',case:'Кейс',training:'Учебный проект',unknown:'Не определён',buy:'Готовый продукт',adapt:'Кастомизация',build:'Разработка',non_ai:'Без ИИ',company:'Компания',individual:'Специалист',talent:'Молодая команда'};
const DEAL_FIELDS = [
    ['scope','Объём работ',1000], ['price_rub','Цена, ₽','number'], ['duration_days','Срок выполнения, дней','number'],
    ['data_policy','Какие данные используются и как',1000],
    ['data_mode','Режим данных для Talent',[null,'synthetic','deidentified']], ['usage_rights','Права использования результата',1000],
    ['acceptance','Правила приёмки',1000], ['metrics','Как проверим результат',{fields:METRIC_FIELDS,max:10}]
];

function draftSources(context, fields) {
    const sourceLabels = {manual:'Введено пользователем', ai_draft:'Черновик AI', legacy:'Источник неизвестен'};
    const sources = context.field_sources || {};
    const conflicts = context.conflicts || {};
    const details = el('details', {}, el('summary', {}, 'Источники полей'));
    const list = el('ul');
    for (const [field, label] of fields) {
        if (sources[field]) list.append(el('li', {}, label+' — '+(sourceLabels[sources[field]] || sourceLabels.legacy)));
    }
    details.append(list.children.length ? list : txt('Источники ещё не записаны.'));
    const disputed = fields.filter(([field]) => Object.hasOwn(conflicts, field));
    if (!disputed.length) return details;
    return [
        details,
        panel('Требуется уточнение',
            txt('Проверьте предложения AI и сохраните нужные значения в ручной форме.'),
            ...disputed.map(([field, label]) => {
                const value = conflicts[field];
                return el('div', {}, txt(label+' — предложение AI'),
                    value == null || value === '' || Array.isArray(value) && !value.length
                        ? txt('Очистить поле') : displayValue(value, fields.find(([key]) => key === field)?.[2]));
            }))
    ];
}
function displayValue(value, kind) {
    if (kind?.fields) return el('div', {class:'entry-list'}, value.map(entry =>
        el('div', {class:'panel'}, readable(entry,kind.fields))));
    if (Array.isArray(value)) return value.join(' · ');
    if (typeof value === 'boolean') return value ? 'Да' : 'Нет';
    return typeof value === 'string' && Object.hasOwn(labels,value) ? labels[value] : String(value);
}

function readable(data, fields) {
    const items = fields.filter(([key]) => data?.[key] != null && data[key] !== '' &&
        (!Array.isArray(data[key]) || data[key].length));
    return items.length ? el('dl',{class:'facts'}, ...items.flatMap(([key,label,kind]) => [
        el('dt',{},label.replace(/ [(]по.*[)]$/,'')), el('dd',{},displayValue(data[key],kind))
    ])) : txt('Пока нет данных.');
}

function recordFields(container, fields, data) {
    const entries = fields.map(([key,label,kind], index) => {
        if (kind?.fields) return [key, recordList(container,label,kind,data[key] || [])];
        const node = Array.isArray(kind) ? el('select', {}, ...kind.map(option =>
            el('option',{value:option ?? ''},option == null ? 'Не указано' : labels[option] || option))) :
            kind === 'list' ? el('textarea',{rows:'2'}) : el('input', {
                type:kind === 'bool' ? 'checkbox' : ['number','decimal'].includes(kind) ? 'number' : 'text',
                ...(kind === 'number' ? {min:'0',step:'1'} : kind === 'decimal' ? {step:'any'} :
                    {maxlength:String(typeof kind === 'number' ? kind : 4000)})
            });
        if (kind === 'bool') node.checked = Boolean(data[key]);
        else node.value = kind === 'list' ? (data[key] || []).join('\n') :
            data[key] ?? (Array.isArray(kind) ? kind[0] ?? '' : '');
        if (container.tagName === 'FIELDSET' && index === 0) node.required = true;
        container.append(el('label',{class:kind === 'bool' ? 'checkfield' : 'field'},label,node));
        return [key, () => {
            if (kind === 'bool') return node.checked;
            if (kind === 'list') return node.value.split('\n').map(line => line.trim()).filter(Boolean);
            const value = node.value.trim();
            if (value === '') return null;
            return ['number','decimal'].includes(kind) ? Number(value) : value;
        }];
    });
    return () => Object.fromEntries(entries.map(([key,read]) => [key,read()]));
}

function recordList(container, label, spec, initial) {
    const list = el('div',{class:'entry-list'});
    const rows = new Map();
    const add = btn('Добавить запись',() => append({}));
    function append(value) {
        const row = el('fieldset',{class:'panel'},el('legend',{},label));
        const read = recordFields(row,spec.fields,value);
        row.append(btn('Удалить запись',() => {
            rows.delete(row);
            row.remove();
            add.disabled = rows.size >= spec.max;
        }));
        rows.set(row,read);
        list.append(row);
        add.disabled = rows.size >= spec.max;
    }
    const section = el('details',{class:'panel'},el('summary',{},label),list,add);
    section.addEventListener('invalid', () => { section.open = true; }, true);
    for (const value of initial) append(value);
    container.append(section);
    return () => Array.from(rows.values(), read => read());
}

function editDetails(title,data,fields,save) {
    const form = el('form',{class:'manualform'});
    const read = recordFields(form,fields,data);
    const submit = el('button',{type:'submit',class:'primary'},'Сохранить');
    form.append(submit);
    form.addEventListener('submit',async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        try { await save(read()); } catch (error) { showError(error); }
        finally { submit.disabled = false; }
    });
    return el('details',{class:'panel'},el('summary',{},title),form);
}

function completenessCard(result) {
    if (!result) return null;
    const sections = {identity:'Команда и отрасли',competencies:'Компетенции',evidence:'Материалы',delivery:'Цена и сроки'};
    return el('section',{class:'profile-completeness'},
        el('div',{class:'match-score'},el('span',{},'Заполненность профиля'),
            el('strong',{},result.filled+' из '+result.total)),
        el('progress',{value:result.filled,max:result.total,'aria-label':'Заполненность профиля'}),
        el('ul',{class:'profile-checklist'},...Object.entries(sections).map(([name,label]) => {
            const filled = result.sections[name];
            return el('li',{class:filled ? 'complete' : ''},
                el('span',{'aria-hidden':'true'},filled ? '✓' : '○'),label,el('small',{},filled ? 'Заполнено' : 'Не заполнено'));
        })));
}

function attachFormSubmit(form,label,save) {
    const submit = el('button',{type:'submit',class:'primary'},label);
    form.append(submit);
    form.addEventListener('submit',async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        try { await save(); } catch (error) { showError(error); }
        finally { submit.disabled = false; }
    });
}

export { HYPOTHESIS_FIELDS, attachFormSubmit, DEAL_FIELDS, PASSPORT_FIELDS, PROVIDER_FIELDS, completenessCard, draftSources, editDetails, labels, readable, recordFields };
