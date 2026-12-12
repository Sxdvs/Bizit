import { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import parse, { attributesToProps, domToReact } from 'html-react-parser';
import '@fontsource-variable/montserrat';
import './theme.css';
import './workspace.css';
import { CustDev } from './custdev.jsx';
import { Diagnosis } from './diagnosis.jsx';
import { ActionLink, Flash, Form, Icon, formatMoney, numberFormat } from './ui.jsx';

const record = document.getElementById('portal-data');
const state = JSON.parse(record.textContent);

function Brand({ compact = false }) {
    return <a className={'brand' + (compact ? ' brand-compact' : '')} href="index.php" aria-label="BizIT, главная">
        <span className="brand-mark" aria-hidden="true"><i /><i /><i /><i /></span>
        <span>Biz<span className="brand-accent">IT</span></span>
    </a>;
}

function Header({ user, csrf, isWorkspace, menuOpen, onMenu }) {
    return <header className="site-bar">
        <div className="site-bar-inner">
            <Brand />
            <nav className="site-nav" aria-label="Основная навигация">
                <a href="index.php#modules">Инструменты</a>
                <a href="diagnosis.php">Диагностика</a>
                {user && <a href="crm.php">CRM</a>}
            </nav>
            <div className="site-actions">
                {isWorkspace && <button className="btn quiet mobile-trigger" type="button" aria-controls="workspace-nav"
                    aria-expanded={menuOpen} onClick={onMenu}>{menuOpen ? 'Закрыть' : 'Меню'}</button>}
                {user ? <>
                    <ActionLink kind="quiet" href="dashboard.php" className={isWorkspace ? "btn quiet desktop-account" : "btn quiet"}>Кабинет</ActionLink>
                    <Form csrf={csrf} action="logout" returnTo="index.php" className="inline-form">
                        <button className="btn outline logout" type="submit">Выйти</button>
                    </Form>
                </> : <ActionLink kind="outline" href="login.php">Личный кабинет</ActionLink>}
            </div>
        </div>
    </header>;
}

function Footer() {
    return <footer className="site-footer">
        <div className="site-footer-inner">
            <Brand compact />
            <p>Демонстрационная версия платформы</p>
            <a className="partner" href="https://каиро.рф/">КАИРО</a>
        </div>
    </footer>;
}

const pixelCells = Array.from({ length: 95 }, (_, index) => {
    const row = Math.floor(index / 10);
    const column = index % 10;
    const spread = Math.abs(column - 4.8) * .14 + Math.abs(row - 4.2) * .1;
    const seed = ((index * 47 + 13) % 31) / 31;
    const stripe = Math.abs(column - row * .68 - 1.9) < 1.25;
    return { alpha: stripe ? .64 + seed * .34 : Math.max(.03, (.65 - spread) * seed * .9), rise: stripe ? 8 + seed * 22 : seed * 6 };
});

function HeroArt() {
    return <div className="hero-art" aria-hidden="true">
        <div className="hero-halo" />
        <div className="hero-guides" />
        <div className="signal-plane">{pixelCells.map((cell, index) =>
            <i key={index} style={{ '--strength': cell.alpha, '--rise': cell.rise + 'px' }} />)}</div>
        <div className="art-cross art-cross-top" /><div className="art-cross art-cross-bottom" />
    </div>;
}

const toolArt = { pilot: 'assets/industry-unit.webp', match: 'assets/technology-unit.webp' };

function Home({ modules, pages, icons, user, flash }) {
    return <main className="site-wrap landing">
        <Flash flash={flash} />
        {user?.role === 'business' ? <CustDev /> : <section className="hero">
            <div className="hero-copy">
                <h1>От бизнес-задачи<br /><span>до внедрения</span></h1>
                <p>{user ? 'Откройте проекты и проверьте результат на пилоте.' : 'Войдите как заказчик. BizAI задаст уточняющие вопросы и подготовит черновик технического задания.'}</p>
                <div className="actions">
                    <ActionLink href={user ? 'crm.php' : 'login.php'} arrow>
                        {user ? 'Открыть проекты' : 'Начать интервью с BizAI'}
                    </ActionLink>
                    <a className="hero-secondary" href="#modules">Инструменты <span aria-hidden="true">↓</span></a>
                </div>
            </div>
            <HeroArt />
        </section>}
        <section className="tool-section" id="modules">
            <div className="section-heading"><h2>Инструменты</h2></div>
            <div className="tool-grid">
                {Object.entries(modules).map(([key, description]) => <a className={'tool-card tool-' + key}
                    key={key} href={key + '.php'}>
                    <span className="tool-icon"><Icon path={icons[key]} /></span>
                    <span className="tool-arrow" aria-hidden="true">↗</span>
                    <h3>{pages[key]}</h3>
                    <p>{description}</p>
                    {toolArt[key] && <img className="tool-art" src={toolArt[key]} alt="" loading="lazy" />}
                </a>)}
            </div>
        </section>
    </main>;
}

const demoRoles = [
    ['business', 'Анна Волкова', 'Заказчик'],
    ['it', 'Максим Орлов', 'Исполнитель'],
    ['operator', 'Мария Соколова', 'Оператор'],
];

function Login({ csrf, flash }) {
    return <main className="site-wrap auth-page">
        <div className="auth-title"><h1>Личный кабинет</h1></div>
        <Flash flash={flash} />
        <div className="auth-grid">
            <section className="sheet">
                <h2>Вход</h2>
                <Form csrf={csrf} action="login" returnTo="login.php">
                    <label>Электронная почта<input type="email" name="email" required autoComplete="username" /></label>
                    <label>Пароль<input type="password" name="password" required autoComplete="current-password" /></label>
                    <button className="btn primary" type="submit">Войти</button>
                </Form>
                <div className="demo-grid">
                    <h3>Демо-вход</h3>
                    {demoRoles.map(([role, name, label]) => <Form key={role} csrf={csrf} action="demo" returnTo="login.php" className="inline-form">
                        <input type="hidden" name="role" value={role} />
                        <button className="demo-option" type="submit"><span>{name}<small>{label}</small></span><span aria-hidden="true">↗</span></button>
                    </Form>)}
                </div>
            </section>
            <section className="sheet">
                <h2>Регистрация</h2>
                <Form csrf={csrf} action="register" returnTo="login.php">
                    <label>Имя<input name="name" required autoComplete="name" /></label>
                    <label>Организация<input name="company" required autoComplete="organization" /></label>
                    <label>Электронная почта<input type="email" name="email" required autoComplete="email" /></label>
                    <label>Пароль от 10 символов<input type="password" name="password" minLength="10" required autoComplete="new-password" /></label>
                    <label>Роль<select name="role"><option value="business">Заказчик</option><option value="it">Исполнитель</option></select></label>
                    <button className="btn outline" type="submit">Создать кабинет</button>
                </Form>
            </section>
        </div>
    </main>;
}

function WorkspaceNav({ pages, modules, icons, page, user, open, onClose }) {
    const initials = user.name.split(/\s+/).slice(0, 2).map(part => Array.from(part)[0] || '').join('');
    const groups = [
        ['Рабочая область', ['dashboard', 'crm', 'profile']],
        ['Инструменты', Object.keys(modules)],
    ];
    return <>
        {open && <button className="rail-overlay" type="button" aria-label="Закрыть меню" onClick={onClose} />}
        <aside className={'workspace-rail' + (open ? ' is-open' : '')} id="workspace-nav">
            <div className="rail-user"><span className="rail-avatar">{initials}</span><div><strong>{user.name}</strong><small>{user.label}</small></div></div>
            <nav aria-label="Рабочие разделы">
                {groups.map(([label, keys]) => <div className="rail-group" key={label}>
                    <h2>{label}</h2>
                    {keys.map(key => <a href={key + '.php'} key={key} onClick={onClose} aria-current={page === key || (page === 'project' && key === 'crm') ? 'page' : undefined}>
                        <Icon path={icons[key]} />{pages[key]}
                    </a>)}
                </div>)}
            </nav>
        </aside>
    </>;
}

const shortcuts = {
    business: [['diagnosis', 'Описать задачу'], ['match', 'Выбрать исполнителя'], ['pilot', 'Принять результаты пилота']],
    it: [['crm', 'Открыть назначенные проекты'], ['pilot', 'Передать фактический KPI'], ['talent', 'Выполнить микрозадачи']],
    operator: [['crm', 'Контролировать этапы проектов'], ['funnel', 'Посмотреть воронку'], ['talent', 'Проверить микропроекты']],
};

function Dashboard({ dashboard, user, icons }) {
    const activeAction = user.role === 'business' ? ['index.php#custdev', 'Интервью с BizAI'] : ['crm.php', 'Открыть CRM'];
    return <>
        <div className="pagehead">
            <div><h1>Личный кабинет</h1><p>{user.name} / {user.company}</p></div>
            <ActionLink href={activeAction[0]} arrow>{activeAction[1]}</ActionLink>
        </div>
        <div className="metricgrid">
            {[
                ['Всего проектов', numberFormat.format(dashboard.total)],
                ['Активные пилоты', numberFormat.format(dashboard.active)],
                ['Принято', numberFormat.format(dashboard.accepted)],
                ['Объём заявок', formatMoney(dashboard.budget)],
            ].map(([label, value]) => <div className="metric" key={label}><small>{label}</small><strong>{value}</strong></div>)}
        </div>
        <div className="dashboard-columns">
            <section className="sheet">
                <div className="sheet-top"><h2>Последние проекты</h2><a href="crm.php">Все проекты <span aria-hidden="true">↗</span></a></div>
                {dashboard.projects.length ? <ul className="project-list">
                    {dashboard.projects.map(project => <li key={project.id}>
                        <a href={'project.php?id=' + project.id}><strong>{project.title}</strong><small>#{project.id}, {project.industry}</small></a>
                        <span className={'stage ' + project.stage}>{project.stageLabel}</span>
                        <span className="project-list-budget">{formatMoney(project.budget)}</span>
                    </li>)}
                </ul> : <p className="muted">У вас пока нет проектов.</p>}
            </section>
            <section className="sheet">
                <h2>Быстрые действия</h2>
                <ul className="shortcut-list">
                    {(shortcuts[user.role] || []).map(([key, label]) => <li key={key}><a href={key + '.php'}><Icon path={icons[key]} />{label}<span aria-hidden="true">↗</span></a></li>)}
                </ul>
            </section>
        </div>
    </>;
}

const fragmentOptions = {
    replace(node) {
        if (node.type !== 'tag') return;
        if (node.name === 'select') {
            const selected = node.children.find(option => option.name === 'option' && option.attribs?.selected !== undefined);
            const props = attributesToProps(node.attribs, 'select');
            if (selected) props.defaultValue = selected.attribs.value ?? selected.children.find(child => child.type === 'text')?.data;
            return <select {...props}>{domToReact(node.children, fragmentOptions)}</select>;
        }
        if (node.name === 'option' && node.attribs?.selected !== undefined) {
            const { selected, ...attributes } = node.attribs;
            return <option {...attributesToProps(attributes, 'option')}>{domToReact(node.children, fragmentOptions)}</option>;
        }
    },
};

function ModuleContent({ html }) {
    const content = useMemo(() => parse(html, fragmentOptions), [html]);
    function chooseProject(event) {
        if (event.target.matches('select[data-project]')) event.target.form?.requestSubmit();
    }
    return <div className="module-content" onChange={chooseProject}>{content}</div>;
}

function Portal() {
    const { user, page, csrf, pages, flash } = state;
    const isWorkspace = user && !['index', 'login'].includes(page);
    const [menuOpen, setMenuOpen] = useState(false);
    useEffect(() => {
        if (!menuOpen) return;
        function closeOnEscape(event) {
            if (event.key === 'Escape') setMenuOpen(false);
        }
        window.addEventListener('keydown', closeOnEscape);
        return () => window.removeEventListener('keydown', closeOnEscape);
    }, [menuOpen]);

    useEffect(() => {
        const hash = window.location.hash;
        if (!hash) return;
        document.getElementById(hash.slice(1))?.scrollIntoView();
    }, [page]);

    let screen;
    if (page === 'index') screen = <Home {...state} />;
    else if (page === 'login') screen = <Login csrf={csrf} flash={flash} />;
    else if (page === 'diagnosis') screen = <Diagnosis {...state} />;
    else if (page === 'dashboard') screen = <Dashboard {...state} />;
    else screen = <ModuleContent html={state.content} />;

    return <>
        <a className="skip-link" href="#main-content">К содержимому</a>
        <Header user={user} csrf={csrf} isWorkspace={isWorkspace} menuOpen={menuOpen} onMenu={() => setMenuOpen(!menuOpen)} />
        {isWorkspace ? <div className="workspace">
            <WorkspaceNav {...state} open={menuOpen} onClose={() => setMenuOpen(false)} />
            <main className="workspace-main" id="main-content">
                <div className="workspace-top">
                    <a href="dashboard.php">Кабинет</a>
                    {page !== 'dashboard' && <><span aria-hidden="true">/</span><span>{pages[page]}</span></>}
                </div>
                <Flash flash={flash} />
                {screen}
            </main>
        </div> : <div id="main-content" className="public-content">{screen}</div>}
        <Footer />
    </>;
}

createRoot(document.getElementById('portal-root')).render(<Portal />);
