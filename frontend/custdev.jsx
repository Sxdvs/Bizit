import { useEffect, useRef, useState } from 'react';
import { chatComposer, chatVoice, request } from './chat-controls.js';
import './mascot/bizai.js';
import './mascot/bizai.css';
import { makeMascotInteractive } from './mascot/interactions.js';
import './custdev.css';

async function api(path, method = 'GET') {
    const response = await request(path, { method });
    if (response.status === 204) return;
    const data = await response.json();
    if (!response.ok) {
        const error = new Error(typeof data.detail === 'string' ? data.detail : 'Не удалось открыть интервью.');
        error.status = response.status;
        throw error;
    }
    return data;
}

function Chat({ initial, settings, onRename, onImport }) {
    const [chat, setChat] = useState(initial.chat);
    const [messages, setMessages] = useState(initial.messages);
    const [pending, setPending] = useState('');
    const log = useRef(null);
    const host = useRef(null);
    const mascot = useRef(null);
    const controls = useRef(null);
    const online = chat.mode === 'diagnostic';
    const speech = online && settings.speech;

    useEffect(() => {
        setChat(initial.chat);
        setMessages(initial.messages);
    }, [initial]);

    // The original controls own the recorder, retry timers, and audio player.
    useEffect(() => {
        const bot = new window.BizAI(mascot.current);
        const release = makeMascotInteractive(mascot.current, bot);
        const voice = chatVoice(chat.id, bot, speech);
        const composer = chatComposer(chat, {
            online: online && settings.ai, voice, preview: setPending, clearPreview: () => setPending(''),
            sent(result) {
                setPending('');
                setChat(result.chat);
                onRename(result.chat);
                setMessages(previous => [...previous, ...result.messages.filter(m => !previous.some(x => x.id === m.id))]);
                voice.reply(result.messages.at(-1).id);
            },
        });
        controls.current = { composer, voice };
        const row = document.createElement('div');
        row.className = 'chat-entry';
        row.append(composer.textarea, composer.send);
        if (speech) composer.tools.append(voice.auto);
        host.current.replaceChildren(composer.review, row, composer.tools, composer.status, composer.retry, voice.status);
        return () => {
            composer.dispose();
            voice.dispose();
            release();
            bot.destroy();
        };
    }, [chat.id, online, speech, settings.ai]);

    useEffect(() => {
        const node = log.current;
        if (speech) {
            const voice = controls.current.voice;
            for (const slot of node.querySelectorAll('[data-speech]:empty')) {
                voice.remember(slot.dataset.speech);
                slot.append(voice.buttons(slot.dataset.speech));
            }
        }
        node.scrollTop = node.scrollHeight;
    }, [messages, pending, speech]);

    return <div className="chat-pane">
        <div className="chat-title">
            <div ref={mascot} className="chat-mascot" />
            <div><h1>Интервью с BizAI</h1>
                <p>{online ? settings.ai ? 'Ответы обрабатывает Polza.ai. Используйте вымышленные данные.' :
                    'ИИ отключён. История доступна для чтения.' : 'Анкета без ИИ · ответы остаются на сервере портала'}</p>
            </div>
        </div>
        <div ref={log} className="chat-messages" role="log" aria-label="Переписка">
            <div className="chat-bubble">
                <strong>BizAI</strong>
                <p>{online ? 'Вспомните недавнюю ситуацию на работе, которую вы хотите изменить. Что произошло?' : settings.question}</p>
                {!messages.length && <div className="chat-hints">
                    {['Мы вручную ', 'У нас уходит много времени на '].map(text =>
                        <button key={text} onClick={() => controls.current.composer.prefill(text)}>{text}…</button>)}
                </div>}
            </div>
            {messages.map(m => <div key={m.id} className={'chat-bubble' + (m.mine ? ' mine' : '')}>
                <strong>{m.mine ? 'Вы' : 'BizAI'}</strong>
                <p>{m.text}</p>
                {speech && !m.mine && <div data-speech={m.id} />}
            </div>)}
            {pending && <div className="chat-bubble mine"><strong>Вы</strong><p>{pending}</p></div>}
        </div>
        <div className="chat-compose">
            <div ref={host} hidden={online && !settings.ai} />
            <div className="chat-finish">
                {chat.specification ? <button className="btn primary" disabled={!!pending} onClick={() => onImport(chat.id)}>
                    Проверить черновик в диагностике
                </button> : <button className="btn outline mini" disabled={!messages.length || !!pending || (online && !settings.ai)}
                    onClick={() => controls.current.composer.finish()}>Составить ТЗ</button>}
            </div>
        </div>
    </div>;
}

export function CustDev() {
    const [settings, setSettings] = useState(null);
    const [current, setCurrent] = useState(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    async function perform(action) {
        setBusy(true);
        setError('');
        try { await action(); }
        catch (err) { setError(err.message); }
        finally { setBusy(false); }
    }

    async function load() {
        const result = await api('');
        setSettings(result);
        if (result.chats.length) setCurrent(await api('/' + result.chats[0].id + '/messages'));
        else await newChat();
    }

    async function newChat() {
        const chat = await api('', 'POST');
        setSettings(prev => ({ ...prev, chats: [chat, ...prev.chats] }));
        setCurrent({ chat, messages: [] });
    }

    function rename(chat) {
        setSettings(prev => ({ ...prev, chats: prev.chats.map(c => c.id === chat.id ? chat : c) }));
    }

    async function importDraft(id) {
        const path = '/' + id + '/import';
        let result;
        try { result = await api(path, 'POST'); }
        catch (err) {
            if (err.status !== 409) throw err;
            if (!confirm(err.message)) return;
            result = await api(path + '&replace=1', 'POST');
        }
        location.assign(result.project ? 'project.php?id=' + result.project : 'diagnosis.php#diagnostic-review');
    }

    useEffect(() => { perform(load); }, []);

    return <section className="custdev" id="custdev" aria-label="Интервью заказчика" aria-busy={busy}>
        <aside className="chat-side">
            <h2>Мои интервью</h2>
            <button className="btn primary" disabled={busy || !settings} onClick={() => perform(newChat)}>+ Новый чат</button>
            <div className="chat-history">
                {settings?.chats.map(c => <button key={c.id} title={c.title} disabled={busy}
                    aria-current={current?.chat.id === c.id} onClick={() => perform(async () =>
                        setCurrent(await api('/' + c.id + '/messages')))}>{c.title}</button>)}
            </div>
            {current && <button className="btn quiet mini" disabled={busy} onClick={() => {
                if (confirm('Удалить переписку? Опубликованные проекты сохранятся.')) perform(async () => {
                    await api('/' + current.chat.id, 'DELETE');
                    setCurrent(null);
                    await load();
                });
            }}>Удалить чат</button>}
            <a href="diagnosis.php">Заполнить анкету вручную</a>
        </aside>
        {error && <div role="alert" className="chat-error">{error}
            <button className="btn outline mini" disabled={busy} onClick={() => perform(load)}>Обновить</button>
        </div>}
        {current ? <Chat key={current.chat.id} initial={current} settings={settings} onRename={rename}
            onImport={id => perform(() => importDraft(id))} /> : busy && <p role="status">Загружаем интервью…</p>}
    </section>;
}
