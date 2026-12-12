// BizIT_Local chat controls and media adapters, mounted inside the portal.
const chatDrafts = new Map();
const csrf = JSON.parse(document.getElementById('portal-data').textContent).csrf;

export function request(path, options = {}) {
    return fetch('chat.php?path=chats' + path, {
        ...options,
        headers: {...options.headers, 'X-CSRF-Token': csrf},
    });
}

const el=(tag,attrs={},...children)=>{const n=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){if(k==='class')n.className=v;else if(k.startsWith('on'))n.addEventListener(k.slice(2),v);else n.setAttribute(k,v)}for(const c of children.flat())if(c!=null)n.append(c instanceof Node?c:document.createTextNode(String(c)));return n};
const btn=(label,fn,cls='')=>el('button',{class:cls,type:'button',onclick:fn},label);
const iconPaths = {
    file:'M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10z M13 3v7h7 M8 14h8 M8 17h5',
    mic:'M9 10V6a3 3 0 1 1 6 0v4a3 3 0 1 1-6 0z M5 10v1a7 7 0 0 0 14 0v-1 M12 18v4 M9 22h6',
    photo:'M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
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
const photoRetryDelays = [2, 5, 10, 10, 15, 15, 20, 20, 25, 30];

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

async function extractText(chatId, kind, file, mime, signal) {
    const url = '/'+chatId+'/attachments/'+kind;
    const headers = {'Content-Type':mime, 'X-BizIT-Request':'1'};
    if (kind !== 'pdf') headers['X-BizIT-Media-Consent'] = 'synthetic';
    for (let attempt = 0; ; attempt++) {
        let delay = 0;
        try {
            const response = await request(url, {
                method:'POST', headers, body:file, signal
            });
            const result = await response.json().catch(() => null);
            if (response.ok && typeof result?.text === 'string') return result;
            const retryable = result?.retryable ?? (
                !result?.detail && [408, 429, 500, 502, 503, 504].includes(response.status)
            );
            if (kind !== 'photo' || !retryable) {
                const error = new Error(typeof result?.detail === 'string' ? result.detail : 'Не удалось обработать файл.');
                error.retryable = result?.retryable === true;
                throw error;
            }
            delay = result?.retry_after || 0;
        } catch (error) {
            if (kind !== 'photo' || signal.aborted || !(error instanceof TypeError)) throw error;
        }
        if (attempt === photoRetryDelays.length || delay > 120) {
            throw new Error('Временно не удалось распознать фото. Попробуйте позже.');
        }
        await waitForRetry(Math.max(photoRetryDelays[attempt], delay), signal);
    }
}

const messageRetryDelays = [1, 2, 4, 8, 12, 16, 24];

async function submitMessage(chatId, draft, signal) {
    const url = '/'+chatId+'/messages';
    for (let attempt = 0; ; attempt++) {
        let delay = 0;
        try {
            const response = await request(url, {
                method:'POST', headers:{'Content-Type':'application/json', 'X-BizIT-Request':'1'},
                body:JSON.stringify(draft), signal
            });
            const result = await response.json().catch(() => null);
            if (response.ok && Array.isArray(result?.messages)) return result;
            const retryable = result?.retryable ?? (
                !result?.detail && [200, 408, 425, 429, 500, 502, 503, 504].includes(response.status)
            );
            if (!retryable) throw new Error(typeof result?.detail === 'string' ? result.detail : 'Проверьте текст сообщения.');
            delay = result?.retry_after || 0;
        } catch (error) {
            if (signal.aborted || !(error instanceof TypeError)) throw error;
        }
        if (attempt === messageRetryDelays.length || delay > 30) {
            throw new Error('Не удалось отправить сообщение. Текст сохранён в поле ввода.');
        }
        await waitForRetry(Math.max(delay, messageRetryDelays[attempt]), signal);
    }
}

export function chatComposer(chat, {sent, preview, clearPreview, voice, online}) {
    const textarea = el('textarea', {placeholder:'Сообщение…','aria-label':'Сообщение',maxlength:chat.mode === 'offline' ? 1000 : 12000});
    const lifetime = new AbortController();
    let processing = false, sendPending = false, recording = null, failedVoice = null, remoteAllowed = false;

    function confirmMedia() {
        if (!online) {
            setStatus('AI не подключён. PDF с текстовым слоем можно обработать локально.');
            return false;
        }
        remoteAllowed ||= confirm('Отправить синтетическую запись или фото на внешнюю обработку? Используйте вымышленные данные.');
        return remoteAllowed;
    }
    textarea.value = chatDrafts.get(chat.id)?.text || '';
    textarea.addEventListener('input', () => {
        if (textarea.value) chatDrafts.set(chat.id, {text:textarea.value});
        else chatDrafts.delete(chat.id);
        updateControls();
    });
    const send = iconButton('send', 'Отправить', async () => {
        const text = textarea.value;
        if (sendPending || processing || recording || !text.trim()) return;
        const saved = chatDrafts.get(chat.id);
        const draft = {text, request_id:saved?.text === text && saved.request_id || crypto.randomUUID()};
        chatDrafts.set(chat.id, draft);
        sendPending = true;
        setStatus('Готовим ответ…');
        voice?.unlockIfAutomatic();
        voice?.setWork('message', true);
        preview(text);
        updateControls();
        try {
            const result = await submitMessage(chat.id, draft, lifetime.signal);
            if (chatDrafts.get(chat.id) === draft) chatDrafts.delete(chat.id);
            if (!lifetime.signal.aborted) {
                textarea.value = '';
                setStatus('');
                voice?.setWork('message', false);
                await sent(result);
            }
        } catch (error) {
            if (!lifetime.signal.aborted) {
                clearPreview();
                setStatus(error.message);
            }
        } finally {
            sendPending = false;
            if (!lifetime.signal.aborted) {
                voice?.setWork('message', false);
                updateControls();
            }
        }
    }, 'primary send-button');
    textarea.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            send.click();
        }
    });

    const status = el('div', {role:'status', class:'foot'});
    status.hidden = true;
    const retry = btn('Повторить расшифровку', () => {
        if (failedVoice && !processing && !recording && !sendPending) {
            processFile('voice', failedVoice.file, failedVoice.mime);
        }
    }, 'retry-voice');
    retry.hidden = true;
    const review = el('textarea', {'aria-label':'Распознанный текст'});
    const reviewPanel = el('div', {class:'review-panel'}, review, btn('Добавить в сообщение', () => {
        if (insertText(review.value)) {
            review.value = '';
            updateControls();
            reviewPanel.hidden = true;
            setStatus('Проверьте текст перед отправкой.');
        } else {
            setStatus('Сократите текст до допустимой длины вместе с сообщением.');
        }
    }), btn('Убрать', () => {
        review.value = '';
        reviewPanel.hidden = true;
        setStatus('');
    }));
    reviewPanel.hidden = true;

    function setStatus(text) {
        status.textContent = text;
        status.hidden = !text;
    }

    function insertText(text) {
        const combined = [textarea.value.trim(), text.trim()].filter(Boolean).join('\n\n');
        if (Array.from(combined).length > textarea.maxLength) return false;
        textarea.value = combined;
        chatDrafts.set(chat.id, {text:combined});
        textarea.focus();
        return true;
    }

    async function processFile(kind, file, mime) {
        failedVoice = null;
        processing = true;
        voice?.setWork('attachment', true);
        updateControls();
        const labels = {pdf:'Извлекаем текст…', photo:'Распознаём фото…', voice:'Расшифровываем запись…'};
        setStatus(labels[kind]);
        try {
            const result = await extractText(chat.id, kind, file, mime, lifetime.signal);
            if (lifetime.signal.aborted) return;
            if (insertText(result.text)) {
                setStatus(['Проверьте текст перед отправкой.', result.note].filter(Boolean).join(' '));
            } else {
                review.value = result.text;
                reviewPanel.hidden = false;
                setStatus('Сократите распознанный текст перед добавлением в сообщение.');
                review.focus();
            }
        } catch (error) {
            if (!lifetime.signal.aborted) {
                if (kind === 'voice' && (error.retryable || error instanceof TypeError)) failedVoice = {file, mime};
                setStatus(error instanceof TypeError ? 'Связь прервалась.' : error.message);
            }
        } finally {
            processing = false;
            if (!lifetime.signal.aborted) {
                voice?.setWork('attachment', false);
                updateControls();
            }
        }
    }

    function fileButton(label, kind, accept) {
        const input = el('input', {type:'file', accept});
        input.hidden = true;
        input.addEventListener('change', () => {
            const file = input.files[0];
            input.value = '';
            if (!file || processing || sendPending || recording) return;
            const extension = file.name.split('.').pop().toLowerCase();
            const types = {
                pdf:'application/pdf', jpg:'image/jpeg', jpeg:'image/jpeg', png:'image/png',
                webp:'image/webp', webm:'audio/webm', mp4:'audio/mp4', m4a:'audio/mp4',
                ogg:'audio/ogg', wav:'audio/wav', mp3:'audio/mpeg', flac:'audio/flac'
            };
            const selectedKind = kind === 'file' ? (extension === 'pdf' ? 'pdf' : 'voice') : kind;
            const limit = {pdf:10, photo:8, voice:5}[selectedKind];
            if (!file.size || file.size > limit * 1024 ** 2) {
                setStatus('Файл пуст или больше '+limit+' МБ.');
                return;
            }
            if (selectedKind !== 'pdf' && !confirmMedia()) return;
            processFile(selectedKind, file, types[extension] || file.type);
        });
        return [iconButton(kind === 'photo' ? 'photo' : 'file', label, () => input.click(), 'tool', true), input];
    }

    function release(session) {
        clearTimeout(session.timer);
        session.stream?.getTracks().forEach(track => track.stop());
    }

    const mic = iconButton('mic', 'Голос', async () => {
        if (recording?.recorder?.state === 'recording') {
            recording.recorder.stop();
            updateControls();
            return;
        }
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
            setStatus('Запись недоступна в этом браузере. Можно загрузить аудиофайл.');
            return;
        }
        if (!confirmMedia()) return;
        const session = {chunks:[]};
        failedVoice = null;
        recording = session;
        updateControls();
        setStatus('Разрешите доступ к микрофону.');
        try {
            session.stream = await navigator.mediaDevices.getUserMedia({audio:true});
            if (recording !== session) {
                release(session);
                return;
            }
            const formats = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm', 'audio/ogg;codecs=opus'];
            const mimeType = formats.find(type => MediaRecorder.isTypeSupported(type));
            const recorder = new MediaRecorder(session.stream, mimeType ? {mimeType} : {});
            session.recorder = recorder;
            recorder.addEventListener('dataavailable', event => session.chunks.push(event.data));
            recorder.addEventListener('error', () => {
                if (recording === session) cancelRecording('Не удалось записать звук.');
            });
            recorder.addEventListener('stop', () => {
                release(session);
                if (recording !== session) return;
                recording = null;
                const audio = new Blob(session.chunks, {type:session.chunks.find(part => part.type)?.type || recorder.mimeType});
                if (session.limitReached) {
                    session.audio = audio;
                    recording = session;
                    setStatus('Достигнут лимит в одну минуту. Расшифруйте или отмените запись.');
                    updateControls();
                    return;
                }
                processAudio(audio);
            });
            recorder.start();
            session.timer = setTimeout(() => {
                session.limitReached = true;
                if (recorder.state === 'recording') recorder.stop();
            }, 60000);
            setStatus('Идёт запись.');
            updateControls();
        } catch {
            if (recording === session) cancelRecording('Микрофон недоступен. Проверьте разрешение или загрузите аудиофайл.');
        }
    }, 'tool', true);

    function processAudio(audio) {
        recording = null;
        if (!audio.size || audio.size > 5 * 1024 ** 2) {
            setStatus('Запись пуста или больше 5 МБ.');
            updateControls();
            return;
        }
        processFile('voice', audio, audio.type.split(';')[0]);
    }

    function cancelRecording(message = '') {
        const session = recording;
        recording = null;
        if (session?.recorder?.state === 'recording') session.recorder.stop();
        if (session) release(session);
        setStatus(message);
        updateControls();
    }

    const cancelVoice = btn('Отменить запись', () => cancelRecording('Запись отменена.'));
    const transcribe = btn('Расшифровать', () => processAudio(recording.audio));
    const [file, fileInput] = fileButton(online ? 'PDF / аудио' : 'PDF', 'file', online ? '.pdf,.webm,.mp4,.m4a,.ogg,.wav,.mp3,.flac' : '.pdf');
    const [photo, photoInput] = fileButton('Фото', 'photo', '.jpg,.jpeg,.png,.webp');
    function updateControls() {
        textarea.readOnly = sendPending;
        const isRecording = recording?.recorder?.state === 'recording';
        const locked = processing || sendPending || !!recording;
        file.disabled = photo.disabled = retry.disabled = locked;
        send.disabled = locked || !textarea.value.trim();
        retry.hidden = !failedVoice;
        mic.classList.toggle('is-recording', !!isRecording);
        mic.disabled = processing || sendPending || (!!recording && !isRecording);
        const micLabel = isRecording ? 'Стоп и расшифровать' : 'Голос';
        mic.setAttribute('aria-label', micLabel);
        mic.title = micLabel;
        mic.querySelector('span').textContent = micLabel;
        voice?.setMic(!!recording, !!isRecording);
        mic.hidden = !!recording?.audio;
        cancelVoice.hidden = !recording;
        transcribe.hidden = !recording?.audio;
    }
    function dispose() {
        lifetime.abort();
        if (recording) cancelRecording();
    }
    updateControls();

    const tools = el('div', {class:'attachment-tools'},
        file, fileInput, online ? [mic, cancelVoice, transcribe, photo, photoInput] : []);
    function finish() {
        if (textarea.value.trim() || sendPending || processing || recording) {
            setStatus('Сначала завершите ввод и отправьте сообщение.');
            return;
        }
        textarea.value = '/готово';
        textarea.dispatchEvent(new Event('input'));
        send.click();
    }
    return {textarea, finish, send, tools, status, retry, review:reviewPanel, dispose, prefill(text) {
        if (!textarea.value.trim() && !textarea.readOnly) {
            textarea.value = text;
            textarea.dispatchEvent(new Event('input'));
        }
        textarea.focus();
        textarea.setSelectionRange(textarea.value.length, textarea.value.length);
    }};
}

'use strict';

const voicePlayer = new Audio();
const autoSpeechKey = 'bizit-auto-speech';

function preference(key, value) {
    try {
        if (value !== undefined) localStorage.setItem(key, value);
        return localStorage.getItem(key);
    } catch { return null; }
}

let audioContext, analyser, audioSamples;

function unlockSpeech() {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    if (!audioContext) {
        try {
            audioContext = new Context();
            analyser = audioContext.createAnalyser();
            analyser.fftSize = 1024;
            audioSamples = new Float32Array(analyser.fftSize);
            audioContext.createMediaElementSource(voicePlayer).connect(analyser);
            analyser.connect(audioContext.destination);
        } catch { return; }
    }
    if (audioContext.state !== 'running') audioContext.resume().catch(() => {});
}

export function chatVoice(chatId, mascot, speechEnabled) {
    const lifetime = new AbortController();
    const cache = new Map(), pending = new Map(), controls = new Map();
    const work = new Set();
    const preferenceKey = autoSpeechKey + ':' + chatId;
    let automatic = preference(preferenceKey) === 'on';
    let selected = null, lastReply = null, currentUrl = null;
    let micActive = false, recording = false, frame = 0, speechPhase = '';
    const status = el('div', {class:'voice-status', role:'status'});
    status.hidden = true;

    function announce(text = '') {
        status.textContent = text;
        status.hidden = !text;
    }

    function pose(keepDone = false) {
        if (!mascot) return;
        const state = recording ? 'listening'
            : speechPhase === 'speaking' ? 'speaking'
            : speechPhase === 'loading' || work.size ? 'thinking' : 'idle';
        if (state === 'idle' && keepDone && mascot.state === 'done') return;
        mascot.setState(state);
    }

    function setWork(name, running) {
        if (running) work.add(name);
        else work.delete(name);
        pose(!running);
    }

    function quiet() {
        cancelAnimationFrame(frame);
        frame = 0;
        mascot?.setMouthLevel(0);
    }

    function setPhase(phase) {
        speechPhase = phase;
        pose();
    }

    function updateControls() {
        for (const [id, buttons] of controls) {
            const active = selected?.id === id;
            buttons.play.disabled = micActive || active;
            buttons.stop.hidden = !active;
        }
    }

    function stop(complete = false) {
        selected = null;
        quiet();
        voicePlayer.pause();
        voicePlayer.removeAttribute('src');
        voicePlayer.load();
        if (currentUrl) URL.revokeObjectURL(currentUrl);
        currentUrl = null;
        setPhase('');
        announce();
        updateControls();
        if (complete && !work.size && !micActive) mascot?.setState('done');
    }

    function listenForAudio() {
        if (!selected?.lipSync || !currentUrl || voicePlayer.currentSrc !== currentUrl ||
            voicePlayer.paused || voicePlayer.ended || voicePlayer.muted || !voicePlayer.volume) return;
        quiet();
        setPhase('speaking');
        if (!analyser) return;
        const tick = () => {
            analyser.getFloatTimeDomainData(audioSamples);
            let sum = 0;
            for (const sample of audioSamples) sum += sample * sample;
            const volume = Math.sqrt(sum / audioSamples.length) * voicePlayer.volume;
            mascot?.setMouthLevel(Math.min(1, Math.max(0, volume - .008) * 6));
            frame = requestAnimationFrame(tick);
        };
        tick();
    }

    function track(id, brief) {
        const key = id + (brief ? ':brief' : ':full');
        if (cache.has(key)) return cache.get(key);
        if (!pending.has(key)) {
            const pendingAudio = (async () => {
                const url = '/'+chatId+'/messages/'+id+'/speech'+(brief ? '&auto=1' : '');
                for (let attempt = 0; attempt < 22; attempt++) {
                    const response = await request(url, {
                        method:'POST', headers:{'X-BizIT-Request':'1'}, signal:lifetime.signal
                    });
                    if (response.status === 425) {
                        await waitForRetry(2, lifetime.signal);
                        continue;
                    }
                    if (!response.ok || !response.headers.get('Content-Type')?.startsWith('audio/')) break;
                    const audio = {blob:await response.blob(), lipSync:response.headers.get('X-BizIT-Lip-Sync') === '1'};
                    cache.set(key, audio);
                    if (cache.size > 12) cache.delete(cache.keys().next().value);
                    return audio;
                }
                throw new Error('Озвучка временно недоступна.');
            })().finally(() => pending.delete(key));
            pending.set(key, pendingAudio);
        }
        return pending.get(key);
    }

    async function play(id, brief = false) {
        if (micActive || lifetime.signal.aborted || selected?.id === id) return;
        stop();
        unlockSpeech();
        const playback = {id, lipSync:false};
        selected = playback;
        setPhase('loading');
        announce('Готовим озвучку…');
        updateControls();
        try {
            const audio = await track(id, brief);
            if (selected !== playback) return;
            playback.lipSync = audio.lipSync;
            currentUrl = URL.createObjectURL(audio.blob);
            voicePlayer.src = currentUrl;
            if (audioContext && audioContext.state !== 'running') {
                throw new DOMException('Playback needs a gesture', 'NotAllowedError');
            }
            await voicePlayer.play();
            if (selected === playback) announce();
        } catch (error) {
            if (selected !== playback) return;
            stop();
            announce(error.name === 'NotAllowedError'
                ? 'Нажмите «Прослушать», чтобы включить звук.'
                : 'Озвучка временно недоступна.');
        }
    }

    const on = (event, handler) => voicePlayer.addEventListener(event, handler, {signal:lifetime.signal});
    const ownsTrack = () => selected && currentUrl && voicePlayer.currentSrc === currentUrl;
    on('playing', () => {
        if (!ownsTrack() || voicePlayer.paused) return;
        setPhase('');
        announce();
        listenForAudio();
    });
    on('waiting', () => {
        if (ownsTrack()) { quiet(); setPhase('loading'); }
    });
    on('pause', () => {
        if (ownsTrack() && voicePlayer.paused) { quiet(); setPhase(''); }
    });
    on('ended', () => {
        if (ownsTrack() && voicePlayer.ended) stop(!voicePlayer.muted && voicePlayer.volume > 0);
    });
    on('volumechange', () => {
        if (!ownsTrack()) return;
        if (voicePlayer.muted || !voicePlayer.volume) stop();
        else listenForAudio();
    });
    on('error', () => {
        if (ownsTrack()) {
            stop();
            announce('Не удалось воспроизвести ответ.');
        }
    });

    const auto = iconButton('sound', 'Автоозвучка', () => {
        automatic = !automatic;
        preference(preferenceKey, automatic ? 'on' : 'off');
        auto.setAttribute('aria-pressed', String(automatic));
        if (!automatic) stop();
        else {
            unlockSpeech();
            if (lastReply) play(lastReply, true);
        }
    }, 'tool auto-speech');
    auto.setAttribute('aria-pressed', String(automatic));

    return {
        auto, status,
        setWork,
        setMic(active, capturing = false) {
            if (micActive === active && recording === capturing) return;
            if (active && !micActive) stop();
            micActive = active;
            recording = capturing;
            updateControls();
            pose();
        },
        unlockIfAutomatic() { if (automatic && speechEnabled) unlockSpeech(); },
        remember(id) { lastReply = id; },
        reply(id) {
            lastReply = id;
            if (automatic && speechEnabled) play(id, true);
            else if (!selected && !micActive) mascot?.setState('done');
        },
        buttons(id) {
            const playButton = iconButton('play', 'Прослушать', () => play(id), 'speech-button', true);
            const stopButton = iconButton('stop', 'Стоп', () => stop(), 'speech-button', true);
            stopButton.hidden = true;
            controls.set(id, {play:playButton, stop:stopButton});
            updateControls();
            return el('div', {class:'speech-tools'}, playButton, stopButton, el('small', {}, 'Голос ИИ'));
        },
        dispose() {
            lifetime.abort();
            stop();
            controls.clear();
            cache.clear();
        }
    };
}
