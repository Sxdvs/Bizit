import { api } from './api.js?v=54';
import { btn, el, txt } from './ui.js?v=40';
import { passwordField, passwordsMatch } from './auth-fields.js?v=37';

export function renderRecovery(card, error, {enabled, token, back, completed}) {
    let emailValue = '';
    const content = el('div', {class:'auth-recovery auth'});
    card.append(content);
    const backButton = btn('Вернуться ко входу', back, 'auth-link');
    const label = (title, input) => el('label', {class:'field'}, title, input);
    function screen(resetting, requested=false) {
        error.textContent = '';
        const email = el('input', {type:'email', required:'', autocomplete:'email', maxlength:'254'});
        email.value = emailValue;
        const status = el('p', {class:'auth-notice',role:'status'}, 'Если для этой почты доступно восстановление, на неё будет отправлен временный пароль. Проверьте входящие и папку «Спам».');
        const title = el('h1', {}, resetting ? 'Новый пароль' : 'Восстановление пароля');
        const submit = el('button', {class:'primary',type:'submit'}, resetting ? 'Изменить пароль' : 'Получить временный пароль');
        const alternate = btn(resetting ? 'Запросить новое письмо' : 'Уже есть временный пароль', () => {
            emailValue=email.value; if (resetting) token=null; screen(!resetting);
        }, 'auth-link');
        if (!resetting && !enabled) {
            content.replaceChildren(title, txt('Отправка писем пока не настроена. Обратитесь к администратору.'), alternate, backButton);
            return;
        }
        const temporary = el('input', {type:'password', required:'', autocomplete:'off', minlength:'43', maxlength:'43', spellcheck:'false', autocapitalize:'none'});
        const password = el('input', {type:'password', required:'', autocomplete:'new-password', minlength:'12', maxlength:'128'});
        const confirm = el('input', {type:'password', required:'', autocomplete:'new-password', minlength:'12', maxlength:'128'});
        passwordsMatch(password, confirm);
        const form=el('form',{class:'auth'},
            // Old emailed link remains usable: the token is already present.
            resetting && token ? null : label('Электронная почта',email),
            resetting && !token ? passwordField('Временный пароль из письма',temporary) : null,
            resetting ? passwordField('Новый пароль (от 12 символов)',password) : null,
            resetting ? passwordField('Повторите новый пароль',confirm) : null, error, submit);
        form.addEventListener('submit',async event=>{
            event.preventDefault(); if(submit.disabled)return;
            error.textContent='';
            submit.disabled=alternate.disabled=backButton.disabled=true;
            const previous=submit.textContent; submit.textContent='Подождите…';
            try {
                if(resetting){
                    await api('/auth/password-reset/complete','POST',{token:token||temporary.value.trim(),password:password.value,password_confirmation:confirm.value,...(token?{}:{email:email.value})});
                    completed();
                }else{
                    await api('/auth/password-reset/request','POST',{email:email.value});
                    emailValue=email.value; screen(true,true);
                }
            }catch(failure){error.textContent=failure.message;}
            finally{submit.disabled=alternate.disabled=backButton.disabled=false;submit.textContent=previous;}
        });
        content.replaceChildren(title,requested?status:resetting?txt('Временный пароль действует 30 минут и используется один раз.'):txt('Отправим временный пароль на почту вашего аккаунта.'),form,alternate,backButton);
    }
    screen(Boolean(token));
}
