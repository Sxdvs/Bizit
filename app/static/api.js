import { claimTab, tabFetch } from './tab-session.js';

async function api(path, method='GET', data) {
    if (method === 'POST' && (path === '/auth/login' || path === '/auth/register' || path.startsWith('/auth/oauth/'))) {
        await claimTab(true);
    }
    const response = await tabFetch('/api'+path, {
        method, headers:{'Content-Type':'application/json','X-BizIT-Request':'1'},
        body:data === undefined ? undefined : JSON.stringify(data),
    });
    if (response.status === 204) return;
    const result = await response.json();
    if (!response.ok) {
        const error = typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail);
        const id = response.headers.get('X-Request-ID');
        throw Error(error + (id ? ' · ID: '+id : ''));
    }
    return result;
}

function waitForRetry(seconds, signal) {
    return new Promise((resolve, reject) => {
        if (signal.aborted) { reject(signal.reason); return; }
        const abort = () => {
            clearTimeout(timer);
            reject(signal.reason);
        };
        const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort);
            resolve();
        }, seconds * 1000);
        signal.addEventListener('abort', abort, {once:true});
    });
}

export { api, waitForRetry };
