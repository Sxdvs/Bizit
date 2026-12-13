import { tabUrl } from './tab-session.js';
/** Use ASGI notifications when available, with HTTP polling after disconnect. */
export function watchProject(chatId, websocketEnabled, refresh) {
    const lifetime = new AbortController();
    const options = {signal: lifetime.signal};
    let socket;
    let fallback = !websocketEnabled || typeof WebSocket === 'undefined';

    function reconnect() {
        if (document.hidden) {
            stopSocket();
            return;
        }
        if (fallback || socket) return;
        const endpoint = new URL(tabUrl('/api/chats/'+encodeURIComponent(chatId)+'/updates'), location.href);
        endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : 'ws:';
        try {
            const connection = new WebSocket(endpoint);
            socket = connection;
            connection.addEventListener('open', refresh, options);
            connection.addEventListener('message', event => {
                if (event.data === 'refresh') refresh();
            }, options);
            connection.addEventListener('close', () => {
                if (socket !== connection) return;
                socket = null;
                fallback = true;
                refresh();
            }, options);
        } catch { fallback = true; }
    }

    function stopSocket() {
        const previous = socket;
        socket = null;
        previous?.close();
    }

    document.addEventListener('visibilitychange', () => {
        reconnect();
        if (!document.hidden) refresh();
    }, options);
    reconnect();
    const timer = setInterval(() => {
        if (!document.hidden && (!socket || socket.readyState !== WebSocket.OPEN)) refresh();
    }, 3000);
    return () => {
        lifetime.abort();
        clearInterval(timer);
        stopSocket();
    };
}
