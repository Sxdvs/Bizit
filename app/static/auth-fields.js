import {el, iconButton} from './ui.js?v=40';

export function passwordField(title, input) {
    const id = 'credential-' + (++fieldCounter);
    input.id = id;
    const toggle = iconButton('eye', 'Показать пароль', () => {
        const showing = input.type === 'password';
        input.type = showing ? 'text' : 'password';
        toggle.setAttribute('aria-pressed', String(showing));
        toggle.setAttribute('aria-label', showing ? 'Скрыть пароль' : 'Показать пароль');
        toggle.title = showing ? 'Скрыть пароль' : 'Показать пароль';
        toggle.classList.toggle('revealed', showing);
    }, 'password-toggle');
    toggle.setAttribute('aria-controls', id);
    toggle.setAttribute('aria-pressed', 'false');
    return el('div', {class:'field'}, el('label', {for:id}, title), el('div', {class:'password-wrap'}, input, toggle));
}
let fieldCounter = 0;
export function passwordsMatch(password, confirmation) {
    const check = () => confirmation.setCustomValidity(confirmation.value && confirmation.value !== password.value ? 'Пароли не совпадают.' : '');
    password.addEventListener('input', check);
    confirmation.addEventListener('input', check);
    return check;
}
