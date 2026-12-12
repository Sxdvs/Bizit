import { useState } from 'react';
import { ActionLink, Flash, Form, formatMoney, numberFormat } from './ui.jsx';

const groups = [
    { id: 'company', title: 'Компания и задача', first: 1, last: 7 },
    { id: 'process', title: 'Текущий процесс', first: 8, last: 15 },
    { id: 'requirements', title: 'Данные и требования', first: 16, last: 23 },
    { id: 'readiness', title: 'Готовность к внедрению', first: 24, last: 27 },
];

const estimates = [
    ['people', 'Сотрудников', 1, 100000], ['hours', 'Часов на человека в день', 0, 24],
    ['days', 'Рабочих дней в месяц', 1, 31], ['hourRate', 'Стоимость часа, ₽', 0, 1000000],
    ['reduction', 'Гипотеза сокращения, %', 0, 100], ['baseline', 'Текущий KPI', 0, 100000000],
    ['target', 'Целевой KPI', 0, 100000000], ['budget', 'Бюджет, ₽', 1, 100000000],
];

function Question({ id, definition, value }) {
    const [label, choices] = definition;
    return <label className="question">
        <span className="question-label">{label}</span>
        {choices ? <select name={'answers[' + id + ']'} defaultValue={value || ''}>
            <option value="">Не указано</option>
            {[...choices, 'Не знаю'].map(option => <option value={option} key={option}>{option}</option>)}
        </select> : <textarea name={'answers[' + id + ']'} rows="2" maxLength="1800" defaultValue={value} />}
    </label>;
}

function DiagnosticForm({ diagnostic, csrf, onDirty }) {
    return <Form csrf={csrf} action="ad_diag_form" returnTo="diagnosis.php" className="diagnostic-form" onChange={onDirty}>
        {groups.map(group => <section id={group.id} className="sheet diagnostic-panel" key={group.id}>
            <h2>{group.title}</h2>
            {group.id === "company" && diagnostic.answers[1] && <p className="industry-note">{diagnostic.industry}</p>}
            <div className="question-grid">
                {Object.entries(diagnostic.questions).filter(([id]) => Number(id) >= group.first && Number(id) <= group.last)
                    .map(([id, definition]) => <Question key={id} id={id} definition={definition} value={diagnostic.answers[id]} />)}
            </div>
        </section>)}
        <section id="estimates" className="sheet diagnostic-panel">
            <h2>Трудозатраты и KPI</h2>
            <div className="question-grid">
                {estimates.map(([key, label, min, max]) => <label key={key} className="question">
                    <span className="question-label">{label}</span>
                    <input type="number" name={key} min={min} max={max} step="any" defaultValue={diagnostic.values[key] ?? ''} />
                </label>)}
                <label className="question"><span className="question-label">Единица KPI</span><input name="unit" maxLength="80" defaultValue={diagnostic.values.unit || ''} /></label>
                <label className="question"><span className="question-label">Условие приёмки</span><select name="direction" defaultValue={diagnostic.values.direction || 'max'}>
                    <option value="max">Не выше цели</option><option value="min">Не ниже цели</option>
                </select></label>
            </div>
        </section>
        {diagnostic.passport?.specification?.fromChat && <section className="sheet diagnostic-panel" id="chat-specification">
            <h2>ТЗ из интервью</h2>
            <label className="question">Проверьте текст и внесите изменения перед публикацией
                <textarea rows="10" name="chatSpecification" maxLength="12000"
                    defaultValue={diagnostic.passport.specification.text} />
            </label>
        </section>}
        <div className="diagnostic-actions">
            <button type="submit" className="btn primary">Сформировать черновик <span aria-hidden="true">↗</span></button>
        </div>
    </Form>;
}

function DraftPassport({ diagnostic, user, csrf, dirty }) {
    const passport = diagnostic.passport;
    if (!passport) return null;
    const sections = [
        ['Процесс', passport.business.process], ['Последний случай', passport.problem],
        ['Как сейчас', passport.asIs], ['Желаемый результат', passport.toBe],
        ['Критерии приёмки', passport.requirements], ['Данные', passport.data],
        ['Инструменты', passport.tools], ['Ограничения', passport.constraints.join(', ')],
        ['Решение о внедрении', passport.business.decisionMaker],
    ];
    const estimate = passport.estimates;
    return <section id="diagnostic-review" className="sheet diagnostic-panel review-panel">
        <div className="sheet-top"><h2>Черновик задачи</h2><span className={'stage ' + (diagnostic.confirmed ? 'accepted' : 'new')}>
            {dirty ? 'Есть несохранённые ответы' : diagnostic.confirmed ? 'Подтверждён' : 'Требует подтверждения'}
        </span></div>
        {diagnostic.synthetic && <p className="muted">Демонстрационные данные A-001.</p>}
        <dl className="ad-facts">{sections.map(([key, value]) => <div className="fact-row" key={key}><dt>{key}</dt><dd>{value || 'Уточнить'}</dd></div>)}</dl>
        {passport.specification?.fromChat && <a className="btn outline" href="#chat-specification">Проверить и изменить ТЗ</a>}
        <h3>Варианты решения</h3>
        <ul className="solution-list">{Object.entries(passport.hypotheses).map(([name, text]) => <li key={name}><strong>{name}</strong><p>{text}</p></li>)}</ul>
        <h3>Трудозатраты</h3>
        {estimate.hours == null ? <p>Для расчёта нужны число сотрудников, часы в день и рабочие дни.</p> : <>
            <p>Текущая нагрузка: <strong>{numberFormat.format(estimate.hours)} ч/мес.</strong>{estimate.cost != null && <> ({formatMoney(estimate.cost)})</>}</p>
            {estimate.saved != null && <p>Сценарная оценка: {numberFormat.format(estimate.saved)} ч/мес. высвобождённого времени{estimate.value != null && <> ({formatMoney(estimate.value)} в пересчёте на трудозатраты)</>}.</p>}
        </>}
        {diagnostic.candidates.length > 0 && <>
            <h3>{diagnostic.synthetic ? 'Кандидаты из примера' : 'Предварительные кандидаты'}</h3>
            <ul>{diagnostic.candidates.map(candidate => <li key={candidate.name}>{candidate.name}{candidate.score != null && <> ({candidate.score} из 100)</>}</li>)}</ul>
        </>}
        <div className="actions">
            {dirty ? <a href="#diagnostic-form">Сначала сохраните ответы</a> : !diagnostic.confirmed ?
                <Form csrf={csrf} action="ad_diag_confirm" returnTo="diagnosis.php" className="inline-form">
                    <button className="btn primary" type="submit">Подтвердить описание</button>
                </Form> : !user ?
                    <Form csrf={csrf} action="ad_diag_resume" returnTo="diagnosis.php" className="inline-form">
                        <button className="btn primary" type="submit">Войти как заказчик</button>
                    </Form> : user.role === 'business' ?
                        <Form csrf={csrf} action="ad_diag_publish" returnTo="diagnosis.php" className="inline-form">
                            <button className="btn outline" type="submit">Опубликовать задачу</button>
                        </Form> : <p className="muted">Опубликовать задачу может заказчик.</p>}
        </div>
    </section>;
}

function PolzaPanel({ diagnostic, csrf, dirty }) {
    const { connected, model } = diagnostic.polza;
    const specification = diagnostic.passport?.specification;
    return <section id="polza" className="sheet diagnostic-panel polza-panel">
        <div className="sheet-top"><h2>Техническое задание</h2><span className={'stage ' + (connected ? 'accepted' : 'new')}>
            {connected ? 'Ключ подключён на сессию' : 'Polza.ai'}
        </span></div>
        <details open={!connected || undefined}>
            <summary>{connected ? 'Изменить подключение Polza.ai' : 'Подключить Polza.ai'}</summary>
            <Form csrf={csrf} action="ad_diag_polza_connect" returnTo="diagnosis.php" className="fields polza-form">
                <label>API-ключ<input type="password" name="apiKey" autoComplete="off" maxLength="400"
                    required={!connected} placeholder={connected ? 'Оставьте пустым, чтобы сохранить текущий ключ' : 'Введите ключ Polza.ai'} /></label>
                <label>Текстовая модель<input type="text" name="model" defaultValue={model} autoComplete="off" required maxLength="120" /></label>
                <button className="btn outline" type="submit">Сохранить подключение</button>
            </Form>
            {connected && <Form csrf={csrf} action="ad_diag_polza_disconnect" returnTo="diagnosis.php" className="inline-form">
                <button className="btn quiet" type="submit">Отключить ключ</button>
            </Form>}
        </details>
        {connected && <Form csrf={csrf} action="ad_diag_polza_generate" returnTo="diagnosis.php" className="fields polza-form">
            <p className="muted">{dirty ? 'Сохраните изменения в анкете.' :
                diagnostic.confirmed ? 'Для составления ТЗ ответы анкеты будут переданы в Polza.ai.' :
                    'Подтвердите описание задачи перед составлением ТЗ.'}</p>
            <button className="btn primary" type="submit" disabled={!diagnostic.confirmed || dirty}>Составить черновик ТЗ</button>
        </Form>}
        {specification && <div className="specification-result">
            <h3>Черновик ТЗ для заказчика</h3>
            <p className="muted">{specification.provider} / {specification.model}</p>
            <pre className="specification">{specification.text}</pre>
        </div>}
    </section>;
}

export function Diagnosis({ diagnostic, csrf, user, flash }) {
    const [dirty, setDirty] = useState(false);
    const isCustomer = user?.role === 'business';
    return <div className={'diagnostic-page' + (!user ? ' site-wrap public-diagnosis' : '')}>
        <div className="pagehead">
            <div><h1>Диагностика</h1><p>Опишите процесс и критерии результата, чтобы подготовить задание для команды.</p></div>
            <div className="actions">
                {isCustomer && <ActionLink kind="quiet" href="#polza">Polza.ai</ActionLink>}
                <Form csrf={csrf} action="ad_diag_sample" returnTo="diagnosis.php" className="inline-form">
                    <button type="submit" className="btn outline">Пример A-001</button>
                </Form>
                {diagnostic.hasDraft && <Form csrf={csrf} action="ad_diag_reset" returnTo="diagnosis.php" className="inline-form">
                    <button type="submit" className="btn quiet">Новый черновик</button>
                </Form>}
            </div>
        </div>
        {!user && <Flash flash={flash} />}
        <div className="diagnostic-layout">
            <div id="diagnostic-form">
                <DiagnosticForm diagnostic={diagnostic} csrf={csrf} onDirty={() => setDirty(true)} />
                <DraftPassport diagnostic={diagnostic} csrf={csrf} user={user} dirty={dirty} />
                {isCustomer && <PolzaPanel diagnostic={diagnostic} csrf={csrf} dirty={dirty} />}
            </div>
            <aside className="diagnostic-nav" aria-label="Разделы анкеты">
                {groups.map(group => <a href={'#' + group.id} key={group.id}>{group.title}</a>)}
                <a href="#estimates">Трудозатраты и KPI</a>
                {diagnostic.passport?.specification?.fromChat && <a href="#chat-specification">ТЗ из интервью</a>}
                {diagnostic.passport && <a href="#diagnostic-review">Черновик задачи</a>}
                {isCustomer && <a href="#polza">Техническое задание</a>}
            </aside>
        </div>
    </div>;
}
