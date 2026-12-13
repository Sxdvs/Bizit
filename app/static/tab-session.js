import { requestId } from './request-id.js?v=40';

// The random selector is not a credential. Only the server can read the HttpOnly cookie.
const key = 'bizit-tab';
let slot = null;
let claimed = false;
try {
    const sandbox = location.pathname.startsWith('/sandbox/');
    const incoming = sandbox && new URLSearchParams(location.search).get('bizit_tab');
    if (incoming && /^[a-f0-9]{32}$/.test(incoming)) sessionStorage.setItem(key, incoming);
    slot = sessionStorage.getItem(key);
} catch { /* No tab storage on some embedded clients. */ }

function newSlot() {
    slot = requestId().replaceAll('-', '');
    try { sessionStorage.setItem(key, slot); } catch { /* In-memory until reload. */ }
}

export async function claimTab(login = false) {
    if (claimed) return;
    if (!slot && login) newSlot();
    if (!slot || !navigator.locks) return;
    // A duplicated tab inherits a copy of sessionStorage. Never let a second
    // live document log out or replace the original tab's account.
    await new Promise(resolve => {
        navigator.locks.request('bizit-tab-'+slot, {ifAvailable:true}, lock => {
            if (!lock) {
                newSlot();
                resolve();
                return;
            }
            claimed = true;
            resolve();
            return new Promise(release => window.addEventListener('pagehide', () => {
                claimed = false;
                release();
            }, {once:true}));
        }).catch(resolve);
    });
}

export function tabFetch(url, options = {}) {
    if (!slot) return fetch(url, options);
    const headers = new Headers(options.headers);
    headers.set('X-BizIT-Tab', slot);
    return fetch(url, {...options, headers});
}

// Images, downloads, the sandbox and WebSocket cannot send custom headers.
export function tabUrl(path) {
    if (!slot || !path) return path;
    const url = new URL(path, location.href);
    if (url.origin !== location.origin) return path;
    url.searchParams.set('bizit_tab', slot);
    return url.pathname + url.search + url.hash;
}
