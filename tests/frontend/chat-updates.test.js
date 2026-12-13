import assert from 'node:assert/strict';
import test from 'node:test';
import { watchProject } from '../../app/static/chat-updates.js';

test('WebSocket connects on the same origin, refreshes and closes with the chat', t => {
    const document = new EventTarget();
    let socket;
    class FakeSocket extends EventTarget {
        static OPEN = 1;
        readyState = FakeSocket.OPEN;
        constructor(url) {
            super();
            this.url = url;
            socket = this;
        }
        close() { this.closed = true; }
    }
    t.mock.method(globalThis, 'setInterval', () => 1);
    t.mock.method(globalThis, 'clearInterval', () => {});
    const replacements = {document, location: {href: 'https://example.test/'}, WebSocket: FakeSocket};
    const original = Object.fromEntries(Object.keys(replacements).map(key =>
        [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
    for (const [key, value] of Object.entries(replacements)) {
        Object.defineProperty(globalThis, key, {configurable: true, value});
    }
    t.after(() => {
        for (const [key, descriptor] of Object.entries(original)) {
            if (descriptor) Object.defineProperty(globalThis, key, descriptor);
            else delete globalThis[key];
        }
    });
    let count = 0;
    const stop = watchProject('project-id', true, () => count++);
    assert.equal(socket.url.href, 'wss://example.test/api/chats/project-id/updates');
    socket.dispatchEvent(new Event('open'));
    socket.dispatchEvent(new MessageEvent('message', {data: 'refresh'}));
    socket.dispatchEvent(new MessageEvent('message', {data: 'ignore'}));
    assert.equal(count, 2);
    stop();
    assert.equal(socket.closed, true);
    socket.dispatchEvent(new MessageEvent('message', {data: 'refresh'}));
    assert.equal(count, 2);
});
