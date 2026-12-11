export function Icon({ path, className }) {
    return path ? <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={path} />
    </svg> : null;
}

export function Form({ csrf, action, returnTo, children, className = 'fields', ...props }) {
    return <form method="post" className={className} {...props}>
        <input type="hidden" name="csrf" value={csrf} />
        <input type="hidden" name="action" value={action} />
        <input type="hidden" name="return" value={returnTo} />
        {children}
    </form>;
}

export function Flash({ flash }) {
    if (!flash?.text) return null;
    return <div className={'flash' + (flash.error ? ' error' : '')} role={flash.error ? 'alert' : 'status'}>{flash.text}</div>;
}

export function ActionLink({ href, children, kind = 'primary', arrow = false, ...props }) {
    return <a className={'btn ' + kind} href={href} {...props}>{children}{arrow && <span aria-hidden="true">↗</span>}</a>;
}

export const numberFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
export const formatMoney = value => value == null ? 'Уточняется' : numberFormat.format(value) + ' ₽';
