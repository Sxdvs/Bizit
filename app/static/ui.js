import {makeBrand} from './mascot/brand.js?v=36';
function preference(key, value) {
    try {
        if (value !== undefined) localStorage.setItem(key, value);
        return localStorage.getItem(key);
    } catch { return null; }
}

const el=(tag,attrs={},...children)=>{const n=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){if(k==='class')n.className=v;else if(k.startsWith('on'))n.addEventListener(k.slice(2),v);else n.setAttribute(k,v)}for(const c of children.flat())if(c!=null)n.append(c instanceof Node?c:document.createTextNode(String(c)));return n};
const btn=(label,fn,cls='')=>el('button',{class:cls,type:'button',onclick:fn},label);const txt=(t)=>el('p',{},t);const brand=()=>makeBrand().node;
function showError(e){const n=document.querySelector('#error');if(n)n.textContent=e.message;else alert(e.message)}
function wrap(fn){return async()=>{try{await fn()}catch(e){showError(e)}}}
const themeKey = 'bizit-theme';
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
function applyTheme() {
    document.documentElement.dataset.theme = preference(themeKey) || (systemTheme.matches ? 'dark' : 'light');
}
applyTheme();
systemTheme.addEventListener('change', applyTheme);

const iconPaths = {
    eye:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7Z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
    clip:'M21 11.5l-8.8 8.8a5.5 5.5 0 0 1-7.8-7.8l9.2-9.2a3.5 3.5 0 0 1 5 5l-9.2 9.2a1.5 1.5 0 0 1-2.1-2.1l8.4-8.4',
    file:'M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10z M13 3v7h7 M8 14h8 M8 17h5',
    mic:'M9 10V6a3 3 0 1 1 6 0v4a3 3 0 1 1-6 0z M5 10v1a7 7 0 0 0 14 0v-1 M12 18v4 M9 22h6',
    photo:'M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
    logout:'M10 4H5v16h5 M10 12h11 M17 8l4 4-4 4',
    sidebar:'M3 4h18v16H3z M9 4v16 M15 9l-3 3 3 3',
    profile:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2',
    send:'M12 19V5 M5 12l7-7 7 7',
    plus:'M12 5v14 M5 12h14',
    menu:'M4 6h16 M4 12h16 M4 18h16',
    close:'M6 6l12 12 M18 6 6 18',
    arrow:'M4 12h15 M13 6l6 6-6 6',
    play:'M8 5l12 7-12 7z',
    stop:'M6 6h12v12H6z',
};
const svgNS = 'http://www.w3.org/2000/svg';
function icon(name) {
    const svg = document.createElementNS(svgNS, 'svg');
    for (const [key, value] of Object.entries({
        viewBox:'0 0 24 24', fill:'none', stroke:'currentColor', 'stroke-width':'1.7',
        'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':'true', focusable:'false',
    })) svg.setAttribute(key, value);
    function path(d, cls) {
        const node = document.createElementNS(svgNS, 'path');
        node.setAttribute('d', d);
        if (cls) node.setAttribute('class', cls);
        svg.append(node);
    }
    if (name === 'trash') {
        path('M7 9l1 11h8l1-11 M10 11v6 M14 11v6', 'trash-bin');
        path('M4 7h16 M9 7V4h6v3', 'trash-lid');
    } else if (name === 'sound') {
        path('M3.5 9.25h3.8l4.8-4.1a.65.65 0 0 1 1.08.5v12.7a.65.65 0 0 1-1.08.5l-4.8-4.1H3.5a1 1 0 0 1-1-1v-3.5a1 1 0 0 1 1-1Z');
        path('M16.15 9.45a3.7 3.7 0 0 1 0 5.1M19 6.7a7.55 7.55 0 0 1 0 10.6', 'sound-wave');
        path('M4 20 20 4', 'sound-slash-cut');
        path('M4 20 20 4', 'sound-slash');
    } else if (name === 'theme') {
        path('M12 2.7v2.05m0 14.5v2.05M2.7 12h2.05m14.5 0h2.05M6.15 6.15l1.5 1.5m8.7 8.7 1.5 1.5m0-11.7-1.5 1.5m-8.7 8.7-1.5 1.5', 'day-rays');
        path('M17.15 12a5.15 5.15 0 1 1-10.3 0 5.15 5.15 0 0 1 10.3 0Z');
        path('M12 6.85a5.15 5.15 0 0 1 0 10.3Z', 'theme-dial');
        path('M19.2 3.9v3.2m-1.6-1.6h3.2', 'night-star');
    } else path(iconPaths[name]);
    return svg;
}

function iconButton(name, label, action, cls, withText = false) {
    const button = btn('', action, 'icon-button '+cls);
    button.setAttribute('aria-label', label);
    button.title = label;
    button.replaceChildren(icon(name), ...(withText ? [el('span', {}, label)] : []));
    return button;
}

function activityGlyph(kind, paths) {
    const svg = document.createElementNS(svgNS,'svg');
    svg.setAttribute('viewBox','0 0 24 24');
    svg.setAttribute('data-glyph',kind);
    for (const [name, shape] of paths) {
        const path = document.createElementNS(svgNS,'path');
        path.setAttribute('class',name);
        path.setAttribute('d',shape);
        svg.append(path);
    }
    return svg;
}

function activityCloud() {
    const mic = icon('mic');
    mic.setAttribute('data-glyph','speech');
    const bulb = activityGlyph('answer',[
        ['bulb-glass','M8 16c0-2-3-3.1-3-7a7 7 0 1 1 14 0c0 3.9-3 5-3 7l-.5 2h-7z'],
        ['bulb-filament','M9 10l3 2 3-2m-3 2v5m-2 4h4'],
    ]);
    const camera = activityGlyph('photo',[
        ['camera-body','M3 7.5h4.2l2-3h5.6l2 3H21v12H3z'],
        ['camera-shutter','M16 13.5a4 4 0 1 1-8 0 4 4 0 0 1 8 0z'],
        ['camera-flash','M17.5 10h1'],
    ]);
    const pdf = activityGlyph('pdf',[
        ['paper','M5 3.5h8l5 5V21H5z M13 4v5h5'],
        ['paper-ink','M8 13h7m-7 3.5h5'],
        ['paper-open','M5 7h3v11l10 3V10'],
    ]);
    const sparks = el('span',{class:'activity-sparks'},Array.from({length:6},() => el('i')));
    return el('span',{class:'activity-cloud',role:'status','aria-hidden':'true'},
        el('span',{class:'activity-label'}),
        el('span',{class:'activity-art','aria-hidden':'true'},bulb,mic,camera,pdf,
            el('span',{class:'activity-wheel'}),sparks));
}

function reportHeading(kind, title, note, level = 'h2') {
    return el('header',{class:'report-heading'},
        el('div',{},el(level,{},title),note ? el('p',{class:'report-meta'},note) : null),
        el('report-emblem',{kind}));
}

function themeButton() {
    const control = iconButton('theme', 'Сменить тему', () => {
        const documentRoot = document.documentElement;
        const theme = documentRoot.dataset.theme === 'dark' ? 'light' : 'dark';
        preference(themeKey, theme);
        documentRoot.classList.add('theme-switching');
        documentRoot.dataset.theme = theme;
        sync();
        requestAnimationFrame(() => requestAnimationFrame(() => documentRoot.classList.remove('theme-switching')));
    }, 'theme-button');
    function sync() {
        const dark = document.documentElement.dataset.theme === 'dark';
        control.dataset.appearance = dark ? 'dark' : 'light';
        const label = dark ? 'Включить светлую тему' : 'Включить тёмную тему';
        control.setAttribute('aria-label', label);
        control.title = label;
    }
    sync();
    return control;
}

function panel(title, ...content) {
    return el('section', {class:'panel'}, el('b', {}, title), ...content);
}

export { activityCloud, brand, btn, el, icon, iconButton, panel, preference, reportHeading, showError, themeButton, txt, wrap };
