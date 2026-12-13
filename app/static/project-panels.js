import { tabUrl } from './tab-session.js';
import { paymentLabels } from './workflow-ui.js?v=54';
export { watchProject } from './chat-updates.js?v=54';
import { evidenceFileData } from './file-data.js';
import { sandboxButton } from './sandbox-link.js?v=54';
import { api } from './api.js?v=54';
import { DEAL_FIELDS, HYPOTHESIS_FIELDS, PASSPORT_FIELDS, attachFormSubmit, editDetails, labels, readable, recordFields } from './forms.js?v=46';
import { btn, el, panel, reportHeading, showError, txt, wrap } from './ui.js?v=40';

const diagnosticConsent = 'Поделиться с этим исполнителем текстом диагностики заказчика и ответами BizAI? Переписка сохранится в общем чате. Проверьте, что в тексте нет конфиденциальных данных.';

function termsPanel(chatId) {
    const endpoint = '/chats/'+chatId+'/terms';
    const node = panel('Условия сделки',txt('Загружаем условия…'));
    let last = '';
    let sequence = 0;
    async function refresh(force = false) {
        const update = prepare(force);
        update(await api(endpoint));
    }
    function prepare(force = false) {
        const request = ++sequence;
        return state => {
            if (request === sequence) show(state, force);
        };
    }
    function show(state, force = false) {
        if (!node.isConnected) return;
        const current = state.versions[0];
        const serialized = JSON.stringify(state);
        if (!force && (serialized === last || node.querySelector('[data-terms-editor][open]'))) return;
        last = serialized;
        const status = el('div',{role:'status'});
        const buttons = el('div',{class:'row'});
        const details = current ? termsVersion(current, true) : txt('Предложите первую версию условий.');
        const editable = ['negotiation','agreed'].includes(state.status);
        if (editable && current && !current.approvals[state.viewer]) {
            const approve = btn('Подтвердить версию '+current.version,wrap(async () => {
                approve.disabled = true;
                try {
                    await api(endpoint+'/'+current.version+'/approve','POST');
                    await refresh(true);
                } finally { approve.disabled = false; }
            }), 'primary');
            buttons.append(approve);
        }
        let editor = null;
        if (editable) {
            editor = editDetails(current ? 'Предложить новую версию' : 'Предложить условия',
                current?.terms || state.passport_draft || {}, DEAL_FIELDS, async terms => {
                    await api(endpoint,'POST',{base_version:state.current_version,terms});
                    await refresh(true);
                });
            editor.setAttribute('data-terms-editor','');
            editor.addEventListener('toggle',() => {
                if (!editor.open && editor.isConnected) refresh().catch(showError);
            });
        }
        const history = state.versions.length > 1 ? el('details',{},el('summary',{},'История условий'),
            ...state.versions.slice(1).map(version => termsVersion(version))) : null;
        status.textContent = current?.approvals.customer && current?.approvals.provider ? 'Условия согласованы обеими сторонами' :
            current ? 'Ожидает подтверждения обеих сторон' : '';
        node.replaceChildren(...el('div',{},el('b',{},'Условия сделки'), status, details, buttons, editor, history).childNodes);
    }
    return {node,prepare};
}

function termsVersion(version, expanded = false) {
    const who = {customer:'Заказчик',provider:'Исполнитель'};
    return el('details',expanded ? {class:'panel',open:''} : {class:'panel'},el('summary',{},'Версия '+version.version+' · предложил '+who[version.author].toLowerCase()),
        ...Object.entries(version.approvals).map(([role,approved]) =>
            txt(who[role]+': '+(approved ? 'подтвердил' : 'ожидает подтверждения'))),
        readable(version.terms,DEAL_FIELDS));
}

function pilotPanel(chatId) {
    const endpoint = '/chats/'+chatId+'/pilot';
    const node = panel('Пилот',txt('Загружаем состояние…'));
    let last = '';
    let sequence = 0;
    async function refresh(force = false) {
        const update = prepare(force);
        update(await api(endpoint));
    }
    function prepare(force = false) {
        const request = ++sequence;
        return state => {
            if (request === sequence) show(state, force);
        };
    }
    function show(state, force = false) {
        if (!node.isConnected) return;
        const serialized = JSON.stringify(state);
        if (!force && (serialized === last || node.querySelector('[data-pilot-editor][open]'))) return;
        last = serialized;
        const pilot = state.pilot;
        const customer = state.viewer === 'customer';
        const post = async (action,body) => {
            await api(endpoint+'/'+action,'POST',body);
            await refresh(true);
        };
        const payment = state.payment;
        const paymentStatus = payment ? txt((payment.simulated ? 'ДЕМО · условные деньги · ' : '') + paymentLabels[payment.status]) : null;
        if (!pilot) {
            let action;
            if (state.deal_status !== 'agreed') {
                action = txt('Пилот доступен после подтверждения условий обеими сторонами.');
            } else if (state.price_rub > 0 && payment?.status !== 'funded') {
                if (!state.settlement_enabled) action = txt('Платёжный процесс пока недоступен.');
                else if (customer && (!payment || payment.status === 'cancelled')) {
                    action = btn((state.demo_settlement ? 'Зарезервировать демо-сумму · ' : 'Запросить ссылку на оплату · ')+state.price_rub+' ₽',wrap(async () => {
                        await api('/chats/'+chatId+'/settlement','POST',{terms_version:state.terms_version});
                        await refresh(true);
                    }), 'primary');
                } else if (payment?.checkout_url) {
                    action = el('a',{class:'demo-link',href:payment.checkout_url,target:'_blank',rel:'noopener noreferrer'},'Открыть оплату');
                } else if (!payment) action = txt('Ожидается запрос на оплату от заказчика.');
            } else if (customer) {
                action = btn('Запустить пилот по версии '+state.terms_version,wrap(async () => {
                    await post('start',{terms_version:state.terms_version});
                }), 'primary');
            } else action = txt('Ожидает запуска заказчиком.');
            node.replaceChildren(...[el('b',{},'Пилот'),paymentStatus,action].filter(Boolean));
            return;
        }
        const statuses = {in_progress:'В работе',review:'На приёмке',accepted:'Принят',rejected:'Отклонён',
            cancelled:'Отменён',disputed:'На рассмотрении'};
        const current = pilot.submissions[0];
        const working = pilot.status === 'in_progress';
        const reviewing = pilot.status === 'review';
        node.replaceChildren(el('header',{class:'pilot-panel-heading'},
            el('h2',{},pilot.talent ? 'Пилот · Talent Track' : 'Пилот'),
            el('p',{class:'report-meta'},statuses[pilot.status]+' · условия версии '+pilot.terms_version),
            el('p',{},'Срок сдачи: '+new Date(pilot.due_at).toLocaleString('ru-RU'))));
        if (paymentStatus) node.append(paymentStatus);
        if (pilot.dispute) node.append(txt('Причина спора: '+pilot.dispute));
        if (working || reviewing) node.append(txt('Раундов правок осталось: '+pilot.revisions_left));
        if (working && pilot.overdue) node.append(txt('Срок сдачи истёк.'));
        if (current) node.append(pilotSubmissionCard(current,pilot.terms.metrics));
        if (working && !pilot.overdue && !customer) node.append(pilotSubmissionEditor(pilot,post));
        if (reviewing && customer && current) node.append(pilotReviewEditor(current, post, pilot.revisions_left));
        if (working || reviewing) {
            if (pilot.talent) node.append(btn('Отменить пилот',wrap(async () => {
                if (window.confirm('Завершить пилот без приёмки?')) await post('cancel');
            })));
            else {
                const reason = el('textarea',{required:'',maxlength:'1000'});
                const form = el('form',{class:'manualform'},el('label',{class:'field'},'Причина разногласия',reason));
                attachFormSubmit(form,'Зафиксировать спор',() => post('dispute',{reason:reason.value}));
                node.append(el('details',{class:'panel','data-pilot-editor':''},el('summary',{},'Открыть спор'),form));
            }
        }
        if (['accepted','rejected','cancelled'].includes(pilot.status)) {
            const saved = state.rating?.submitted;
            if (saved) node.append(txt('Ваша оценка: '+saved+' из 5'));
            else {
                const score = el('select',{'aria-label':'Оценка от 1 до 5'},
                    ...[5,4,3,2,1].map(value=>el('option',{value},value)));
                const form = el('form',{class:'manualform'},el('label',{class:'field'},'Оценка сотрудничества',score));
                attachFormSubmit(form,'Оценить',async () => {
                    await api('/chats/'+chatId+'/rating','PUT',{score:Number(score.value)});
                    await refresh(true);
                });
                node.append(form);
            }
        }
        if (pilot.submissions.length > 1) node.append(el('details',{},el('summary',{},'История сдачи'),
            ...pilot.submissions.slice(1).map(submission => pilotSubmissionCard(submission,pilot.terms.metrics))));
        for (const editor of node.querySelectorAll('[data-pilot-editor]')) {
            editor.addEventListener('toggle',() => {
                if (!editor.open && editor.isConnected) refresh().catch(showError);
            });
        }
    }
    return {node,prepare};
}

function pilotSubmissionEditor(pilot,post) {
    const current = pilot.submissions[0];
    const form = el('form',{class:'manualform'});
    const summary = recordFields(form,[['summary','Что выполнено',1000]],{});
    const readers = pilot.terms.metrics.map((metric,index) => {
        const fieldset = el('fieldset',{class:'panel'},el('legend',{},metric.name),
            txt('Цель: '+labels[metric.operator]+' '+metric.target+' '+metric.unit),
            txt('Метод: '+metric.method+' · источник: '+metric.source));
        const read = recordFields(fieldset,[
            ['measured_value','Полученное значение','decimal'],
            ['basis','Основание измерения',[null,'measured','simulated']],['evidence','Доказательство или описание проверки',1000]
        ],{});
        const file = el('input',{type:'file',accept:'.pdf,.txt,application/pdf,text/plain'});
        fieldset.append(el('label',{class:'field'},'Файл доказательства (TXT или PDF, до 2 МиБ)',file));
        form.append(fieldset);
        return {file,read:() => ({metric_index:index,...read()})};
    });
    const fileConsent = el('input',{type:'checkbox'});
    form.append(el('label',{class:'checkfield'},fileConsent,'Прикреплённые файлы содержат только синтетические данные.'));
    attachFormSubmit(form,'Отправить на приёмку',async () => {
        const files = readers.map(reader => reader.file.files[0]);
        const chosen = files.filter(Boolean);
        if (chosen.length && !fileConsent.checked) throw Error('Подтвердите, что во вложениях только синтетические данные.');
        if (chosen.reduce((total,file) => total+file.size,0)>5*1024*1024) throw Error('На одну сдачу можно приложить до 5 МиБ.');
        const measurements = await Promise.all(readers.map(async (reader,index) => {
            const result = reader.read();
            const file = files[index];
            if (!file) return result;
            const extension = file.name.split('.').at(-1).toLowerCase();
            if (!['pdf','txt'].includes(extension) || file.size>2*1024*1024 || !file.size)
                throw Error('Выберите непустой TXT или PDF размером до 2 МиБ.');
            return {...result,attachment:{
                name:file.name,media_type:extension === 'pdf' ? 'application/pdf' : 'text/plain',
                file_base64:await evidenceFileData(file),synthetic_ack:true,
            }};
        }));
        await post('submit',{base_revision:current?.revision ?? 0,...summary(),measurements});
    });
    return el('details',{class:'panel','data-pilot-editor':''},el('summary',{},'Сдать результат'),form);
}

function pilotReviewEditor(submission,post,revisionsLeft) {
    const form = el('form',{class:'manualform'});
    const decisions = [null, ...(submission.eligible_for_acceptance ? ['accept'] : []),
        ...(revisionsLeft ? ['changes'] : []), 'reject'];
    const read = recordFields(form,[
        ['decision','Решение',decisions],['comment','Комментарий к решению',1000],
        ['evidence_reviewed','Я проверил доказательства по согласованному методу','bool']
    ],{});
    form.querySelector('select').required = true;
    const comment = form.querySelector('input[type="text"]');
    comment.required = true;
    comment.pattern = '.*\\S.*';
    attachFormSubmit(form,'Сохранить решение',() => post('review',{submission_id:submission.id,...read()}));
    return el('details',{class:'panel','data-pilot-editor':''},el('summary',{},'Проверить и принять решение'),form);
}

function pilotSubmissionCard(submission,metrics) {
    const review = submission.review;
    const decisions = {accept:'Принято',changes:'На доработку',reject:'Отклонено'};
    const comparisons = {gte:'не меньше',lte:'не больше',eq:'ровно'};
    return el('article',{class:'report-card pilot-report'},
        reportHeading('pilot','Результаты пилота','Сдача '+submission.revision,'h3'),
        el('p',{class:'report-lead'},submission.summary),
        el('div',{class:'pilot-results'},...submission.results.map(result => {
            const metric = metrics[result.metric_index];
            const attachment = submission.attachments?.find(file => file.metric_index === result.metric_index);
            return el('section',{class:'pilot-metric'},
                el('h4',{},metric.name),
                el('dl',{class:'pilot-values'},
                    el('div',{},el('dt',{},'Результат'),el('dd',{},result.measured_value+' '+metric.unit)),
                    el('div',{},el('dt',{},'Цель'),el('dd',{},comparisons[metric.operator]+' '+metric.target+' '+metric.unit))),
                el('p',{class:'report-meta'},labels[result.basis]),
                el('strong',{class:'pilot-comparison'},result.passed ? 'Условие выполнено' : 'Условие не выполнено'),
                el('p',{class:'pilot-evidence'},result.evidence),
                attachment ? el('a',{href:tabUrl(attachment.url)},'Скачать доказательство: '+attachment.name) : null);
        })),
        review ? el('div',{class:'pilot-decision'},
            el('strong',{},decisions[review.decision]), review.comment ? txt(review.comment) : null) : null);
}

function projectBrief(chatId, role) {
    const endpoint = '/chats/'+chatId+'/brief';
    const node = el('section',{class:'report-card project-brief'});
    let previous;
    let sequence = 0;
    async function refresh() {
        const update = prepare();
        update(await api(endpoint));
    }
    function prepare(force = false) {
        const request = ++sequence;
        return state => {
            if (request === sequence) show(state, force);
        };
    }
    function show(brief) {
        if (!node.isConnected) return;
        const serialized = JSON.stringify(brief);
        if (previous === serialized) return;
        previous = serialized;
        const hypothesis = brief.selected_hypothesis;
        const chosen = hypothesis ? panel('Основа ТЗ', el('strong',{},hypothesis.title),
            readable(hypothesis, HYPOTHESIS_FIELDS.slice(1))) : null;
        const orderFields = [['process','Работа'],['pain','Что мешает'],['goal','Что должно измениться'],
            ['success_check','Как поймём, что стало лучше']];
        const passport = el('details',{},el('summary',{},brief.order_intake ? 'Что нужно сделать' : 'ТЗ · версия '+brief.version),
            readable(brief.passport, brief.order_intake ? orderFields : PASSPORT_FIELDS));
        const diagnostic = brief.diagnostic?.length ? el('details',{},
            el('summary',{},'Диагностика заказчика · '+brief.diagnostic.length+' сообщ.'),
            el('div',{class:'diagnostic-transcript'},...brief.diagnostic.map(message =>
                el('article',{},el('b',{},message.role === 'user' ? 'Заказчик' : 'BizAI'),el('p',{},message.text))))) : null;
        const share = brief.merged_history ? txt('История заказа и анкеты доступна в общем чате.') : brief.diagnostic == null && role === 'customer' ? btn('Открыть доступ к диагностике',wrap(async () => {
            if (!window.confirm(diagnosticConsent)) return;
            await api(endpoint+'/diagnostic','POST');
            await refresh();
        })) : null;
        const demo = brief.sandbox_url ? el('a',{class:'demo-link',href:tabUrl(brief.sandbox_url),target:'_blank',rel:'noopener'},
            'Открыть демо в песочнице') : brief.can_create_sandbox ? [
                sandboxButton('Подготовить демо по заявкам',brief.project_id,brief.version,{template:'acquisition_v1'}),
                sandboxButton('Подготовить демо накладных',brief.project_id,brief.version),
            ] : txt('Демо появится здесь после выдачи доступа заказчиком.');
        const giveAccess = brief.sandbox_grant ? btn('Открыть доступ к демо',wrap(async () => {
            if (!window.confirm('Открыть исполнителю доступ к песочнице на 24 часа? Проверьте, что загруженные данные подходят для демонстрации.')) return;
            const grant = brief.sandbox_grant;
            await api('/sandboxes/'+grant.id+'/grants','POST',{provider_id:grant.provider_id,hours:24});
            await refresh();
        })) : null;
        node.replaceChildren(reportHeading('passport','Материалы проекта'),passport,
            ...(chosen ? [chosen] : []), diagnostic || share || txt('Диагностика пока недоступна.'),el('div',{class:'row'},demo,giveAccess));
    }
    return {node,prepare};
}

export { pilotPanel, projectBrief, termsPanel };
