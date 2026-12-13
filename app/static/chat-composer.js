import { tabFetch } from './tab-session.js';
import {requestId as makeRequestId} from './request-id.js?v=40';
import { waitForRetry } from './api.js?v=54';
import { VOICE_RECORDING_LIMIT_MS } from './mic-capture.js';
import { btn, el, iconButton, icon, preference } from './ui.js?v=40';

const photoRetryDelays = [2, 5, 10, 10, 15, 15, 20, 20, 25, 30];

async function extractText(chatId, kind, file, mime, signal) {
    const url = '/api/chats/'+chatId+'/attachments/'+kind;
    const headers = {'Content-Type':mime, 'X-BizIT-Request':'1'};
    if (kind !== 'pdf') headers['X-BizIT-Media-Consent'] = 'synthetic';
    for (let attempt = 0; ; attempt++) {
        let delay = 0;
        try {
            const response = await tabFetch(url, {
                method:'POST', headers, body:file, signal
            });
            const result = await response.json().catch(() => null);
            if (response.ok && typeof result?.text === 'string') return result;
            const retryable = result?.retryable ?? (
                !result?.detail && [408, 429, 500, 502, 503, 504].includes(response.status)
            );
            if (kind !== 'photo' || !retryable) {
                const error = new Error(typeof result?.detail === 'string' ? result.detail : 'Не удалось обработать файл.');
                error.retryable = retryable;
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

async function submitMessage(chat, draft, signal) {
    const url = '/api/chats/'+chat.id+'/messages'+(chat.kind === 'diagnostic' ? '?intake=true' : '');
    for (let attempt = 0; ; attempt++) {
        let delay = 0;
        try {
            const response = await tabFetch(url, {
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

function chatComposer(chat, {sent, preview, clearPreview, voice, health, chatDrafts, sendDraft = submitMessage}) {
    const textarea = el('textarea', {placeholder:'Сообщение…','aria-label':'Сообщение',maxlength:12000});
    const textOnly = chat.kind === 'project' || chat.kind === 'demo';
    const lifetime = new AbortController();
    let processing = false, sendPending = false, recording = null, failedVoice = null, remoteAllowed = false;
    let holdPointer = null, suppressTouchClick = false;
    const autoVoiceKey = 'bizit-voice-auto-send';
    let autoVoice = preference(autoVoiceKey) === 'on';
    const sttAvailable = health?.stt_enabled ?? health?.ai_configured;
    function canUseVoice() {
        if (!sttAvailable) {
            setStatus('Распознавание речи не настроено. Проверьте подключение AI в лаунчере.');
            return false;
        }
        return true;
    }

    function confirmMedia() {
        if (!health?.ai_configured) {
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
    async function sendMessage() {
        const text = textarea.value;
        if (sendPending || processing || recording || !text.trim() || !reviewPanel.hidden) return;
        if (!textOnly && ['/готово','/ready'].includes(text.trim().toLowerCase())) {
            setStatus('Черновик обновляется в обычном диалоге. Напишите о задаче или дополните паспорт в форме.');
            return;
        }
        const saved = chatDrafts.get(chat.id);
        const draft = {text, request_id:saved?.text === text && saved.request_id || makeRequestId(),
            automatic_speech:voice?.unlockIfAutomatic() ?? false};
        chatDrafts.set(chat.id, draft);
        sendPending = true;
        setStatus(textOnly ? 'Отправляем…' : 'BizAI готовит ответ…');
        voice?.setWork('message', true);
        preview(text);
        updateControls();
        try {
            const result = await sendDraft(chat, draft, lifetime.signal);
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
                voice?.react?.('error');
                setStatus(error.message);
            }
        } finally {
            sendPending = false;
            if (!lifetime.signal.aborted) {
                voice?.setWork('message', false);
                updateControls();
            }
        }
    }
    const send = iconButton('send', 'Отправить', sendMessage, 'primary send-button');
    textarea.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !matchMedia('(pointer: coarse)').matches) {
            event.preventDefault();
            send.click();
        }
    });

    const status = el('div', {role:'status', class:'foot'});
    status.hidden = true;
    const retry = btn('Повторить расшифровку', () => {
        if (failedVoice && !processing && !recording && !sendPending) {
            processFile('voice', failedVoice.file, failedVoice.mime, false);
        }
    }, 'retry-voice');
    retry.hidden = true;
    const review = el('textarea', {'aria-label':'Распознанный текст'});
    const reviewPanel = el('div', {class:'review-panel'}, review, btn('Добавить в сообщение', () => {
        if (processing || recording || sendPending) return;
        if (insertText(review.value)) {
            review.value = '';
            reviewPanel.hidden = true;
            setStatus('Проверьте текст перед отправкой.');
            updateControls();
        } else {
            setStatus('Сократите текст до 12 000 символов вместе с сообщением.');
        }
    }), btn('Убрать', () => {
        review.value = '';
        reviewPanel.hidden = true;
        setStatus('');
        updateControls();
    }));
    reviewPanel.hidden = true;

    function setStatus(text) {
        status.textContent = text;
        status.hidden = !text;
    }

    function insertText(text) {
        const combined = [textarea.value.trim(), text.trim()].filter(Boolean).join('\n\n');
        if (Array.from(combined).length > 12000) return false;
        textarea.value = combined;
        chatDrafts.set(chat.id, {text:combined});
        return true;
    }

    async function processFile(kind, file, mime, autoSend = false) {
        if (processing || sendPending || recording || lifetime.signal.aborted || !reviewPanel.hidden) return;
        let shouldSend = false;
        failedVoice = null;
        processing = true;
        voice?.setWork(kind, true);
        updateControls();
        setStatus(kind === 'voice' ? 'Расшифровываем запись…' : '');
        try {
            const result = await extractText(chat.id, kind, file, mime, lifetime.signal);
            if (lifetime.signal.aborted) return;
            if (kind === 'photo' || kind === 'pdf') voice?.celebrate(kind);
            if (!result.text.trim()) { voice?.react?.('confused'); setStatus('Речь не распознана. Попробуйте ещё раз.'); return; }
            if (insertText(result.text)) {
                shouldSend = autoSend && !result.truncated;
                setStatus(shouldSend ? '' : [kind === 'voice' ? 'Речь распознана. Текст можно изменить перед отправкой.' : 'Проверьте текст перед отправкой.', result.note].filter(Boolean).join(' '));
                if (!shouldSend && kind === 'voice') textarea.focus();
            } else {
                review.value = result.text;
                reviewPanel.hidden = false;
                setStatus('Сократите распознанный текст перед добавлением в сообщение.');
                review.focus();
            }
        } catch (error) {
            if (!lifetime.signal.aborted) {
                voice?.react?.('error');
                if (kind === 'voice' && (error.retryable || error instanceof TypeError)) failedVoice = {file, mime};
                setStatus(error instanceof TypeError ? 'Связь прервалась.' : error.message);
            }
        } finally {
            processing = false;
            if (!lifetime.signal.aborted) {
                voice?.setWork(kind, false);
                updateControls();
                if (shouldSend) await sendMessage();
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
            if (!Object.hasOwn(types, extension)) { setStatus('Формат файла не поддерживается.'); return; }
            const selectedKind = extension === 'pdf' ? 'pdf' : ['jpg','jpeg','png','webp'].includes(extension) ? 'photo' : 'voice';
            const limit = {pdf:10, photo:8, voice:5}[selectedKind];
            if (!file.size || file.size > limit * 1024 ** 2) {
                setStatus('Файл пуст или больше '+limit+' МБ.');
                return;
            }
            if (selectedKind === 'voice' && !canUseVoice()) return;
            if (selectedKind !== 'pdf' && !confirmMedia()) return;
            processFile(selectedKind, file, types[extension] || file.type);
        });
        return [iconButton('clip', label, () => input.click(), 'tool attach-button'), input];
    }

    function release(session) {
        clearTimeout(session.timer);
        clearInterval(session.clock);
        session.stream?.getTracks().forEach(track => track.stop());
        session.stream = null;
    }

    function finishRecording(session) {
        if (recording !== session || session.recorder?.state !== 'recording') return;
        session.duration = performance.now() - session.startedAt;
        session.finishing = true;
        clearInterval(session.clock);
        clearTimeout(session.timer);
        try { session.recorder.stop(); }
        catch { cancelRecording('Не удалось завершить запись.'); return; }
        // Let MediaRecorder emit the final chunk before closing its stream.
        if (recording === session) {
            setStatus('Завершаем запись…');
            session.timer = setTimeout(() => {
                if (recording === session) cancelRecording('Браузер не завершил запись. Попробуйте ещё раз.');
            }, 5000);
            updateControls();
        }
    }

    async function startRecording(hold = false) {
        if (processing || sendPending || recording || lifetime.signal.aborted || !reviewPanel.hidden || !canUseVoice()) return;
        if (window.isSecureContext === false) {
            setStatus('Микрофон требует HTTPS или localhost. На другом устройстве прикрепите аудиофайл через скрепку.');
            return;
        }
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
            setStatus('Запись недоступна в этом браузере. Можно загрузить аудиофайл.');
            return;
        }
        if (!confirmMedia()) return;
        const session = {chunks:[], hold, autoSend:hold && autoVoice && !textarea.value.trim()};
        failedVoice = null;
        recording = session;
        updateControls();
        setStatus('Разрешите доступ к микрофону.');
        try {
            session.stream = await navigator.mediaDevices.getUserMedia({
                audio:{channelCount:1, echoCancellation:true, noiseSuppression:true, autoGainControl:true}
            });
            if (recording !== session) {
                release(session);
                return;
            }
            const formats = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/webm'];
            const mimeType = formats.find(type => MediaRecorder.isTypeSupported?.(type));
            const options = {audioBitsPerSecond:64000, ...(mimeType ? {mimeType} : {})};
            let recorder;
            try { recorder = new MediaRecorder(session.stream, options); }
            catch { recorder = new MediaRecorder(session.stream); }
            session.recorder = recorder;
            recorder.addEventListener('dataavailable', event => {
                if (event.data.size) session.chunks.push(event.data);
            });
            recorder.addEventListener('error', () => {
                if (recording === session) cancelRecording('Не удалось записать звук.');
            });
            recorder.addEventListener('stop', () => {
                release(session);
                if (recording !== session) return;
                recording = null;
                if (!session.finishing) session.autoSend = false;
                const chunkType = session.chunks[0]?.type;
                const audio = new Blob(session.chunks, {type:chunkType && chunkType !== 'application/octet-stream' ? chunkType : recorder.mimeType || mimeType || ''});
                if ((session.duration ?? (performance.now() - session.startedAt)) < 250) {
                    setStatus('Запись слишком короткая.'); updateControls(); return;
                }
                processAudio(audio, session.autoSend);
            });
            recorder.start();
            session.startedAt = performance.now();
            const showTime = () => {
                const seconds = Math.floor((performance.now() - session.startedAt) / 1000);
                const clock = `${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`;
                setStatus(`Запись ${clock} · ${hold ? (session.autoSend ? 'отпустите для отправки' : 'отпустите для расшифровки') : 'нажмите для остановки'}`);
            };
            session.clock = setInterval(showTime, 250);
            session.timer = setTimeout(() => { session.autoSend = false; finishRecording(session); }, VOICE_RECORDING_LIMIT_MS);
            // Manual recording never stops on silence: pauses must not cut off dictation.
            showTime();
            updateControls();
        } catch (error) {
            if (recording === session) cancelRecording(error?.name === 'NotAllowedError' ? 'Доступ к микрофону запрещён. Разрешите его в браузере или прикрепите аудиофайл.' : 'Микрофон недоступен. Проверьте разрешение или загрузите аудиофайл.');
        }
    }

    const mic = iconButton('mic', 'Голосовой ввод', () => {
        if (suppressTouchClick) { suppressTouchClick = false; return; }
        if (recording?.recorder?.state === 'recording') finishRecording(recording);
        else startRecording();
    }, 'tool mic-button');
    // Touch/pen: capture the pointer so release works even off the button.
    mic.addEventListener('pointerdown', event => {
        if (!['touch','pen'].includes(event.pointerType) || !event.isPrimary || mic.disabled || holdPointer !== null) return;
        event.preventDefault();
        suppressTouchClick = true;
        // Permission dialog can consume the release. Obtain consent first, then hold again.
        if (!canUseVoice()) return;
        if (window.isSecureContext === false) {
            setStatus('Микрофон требует HTTPS или localhost. Прикрепите аудиофайл через скрепку.');
            return;
        }
        if (!remoteAllowed) {
            if (confirmMedia()) { setStatus('Удерживайте микрофон для записи.'); updateControls(); }
            return;
        }
        holdPointer = event.pointerId;
        try { mic.setPointerCapture(event.pointerId); } catch {}
        startRecording(true);
    });
    function endHold(event, cancelled = false) {
        if (event.pointerId !== holdPointer) return;
        holdPointer = null;
        const session = recording;
        if (!session?.hold) return;
        if (cancelled || session.recorder?.state !== 'recording') {
            cancelRecording(cancelled ? 'Запись отменена.' : 'Удерживайте кнопку до начала записи.');
        } else finishRecording(session);
    }
    mic.addEventListener('pointerup', event => endHold(event));
    mic.addEventListener('pointercancel', event => endHold(event, true));
    mic.addEventListener('lostpointercapture', event => endHold(event, true));
    mic.addEventListener('contextmenu', event => event.preventDefault());
    mic.addEventListener('pointerdown', event => { if (event.pointerType === 'mouse') suppressTouchClick = false; });
    mic.addEventListener('keydown', () => { suppressTouchClick = false; });

    function processAudio(audio, autoSend = false) {
        recording = null;
        if (!audio.size || audio.size > 5 * 1024 ** 2) {
            setStatus('Запись пуста или больше 5 МБ.');
            updateControls();
            return;
        }
        const mime = audio.type.split(';')[0].toLowerCase();
        if (!mime) { setStatus('Браузер не указал формат записи. Прикрепите WAV или MP3.'); updateControls(); return; }
        processFile('voice', audio, mime, autoSend);
    }

    function cancelRecording(message = '') {
        const session = recording;
        recording = null;
        holdPointer = null;
        if (session?.recorder?.state === 'recording') { try { session.recorder.stop(); } catch {} }
        if (session) release(session);
        setStatus(message);
        updateControls();
    }

    const autoToggle = el('input', {type:'checkbox', 'aria-label':'Автоотправка голосовых сообщений'});
    autoToggle.checked = autoVoice;
    autoToggle.addEventListener('change', () => {
        autoVoice = autoToggle.checked;
        preference(autoVoiceKey, autoVoice ? 'on' : 'off');
    });
    const voiceOptions = el('label', {class:'voice-options'}, autoToggle, 'Отправлять голос сразу');
    voiceOptions.hidden = true;
    const cancelVoice = iconButton('close', 'Отменить запись', () => cancelRecording('Запись отменена.'), 'tool cancel-voice');
    const [file, fileInput] = fileButton('Прикрепить файл', 'file', '.pdf,.jpg,.jpeg,.png,.webp,.webm,.mp4,.m4a,.ogg,.wav,.mp3,.flac');
    function updateControls() {
        textarea.readOnly = sendPending || processing || !!recording;
        const isRecording = recording?.recorder?.state === 'recording';
        const locked = processing || sendPending || !!recording;
        const reviewing = !reviewPanel.hidden;
        file.disabled = retry.disabled = autoToggle.disabled = locked || reviewing;
        voiceOptions.hidden = !remoteAllowed || !sttAvailable || textOnly || !!textarea.value.trim() || locked;
        reviewPanel.querySelectorAll?.('button').forEach(button => button.disabled = locked);
        send.disabled = locked || reviewing || !textarea.value.trim();
        retry.hidden = !failedVoice;
        mic.classList.toggle('is-recording', !!isRecording);
        mic.replaceChildren(icon(isRecording ? 'stop' : 'mic'));
        mic.disabled = reviewing || processing || sendPending || (!!recording && !isRecording && !recording.hold);
        mic.hidden = !recording && !!textarea.value.trim();
        send.hidden = !textOnly && !textarea.value.trim() && !sendPending;
        mic.setAttribute('aria-pressed',String(!!recording));
        const micLabel = isRecording ? 'Остановить запись' : recording ? 'Подключение микрофона' : 'Голосовой ввод';
        mic.setAttribute('aria-label', micLabel);
        mic.title = micLabel;
        voice?.setMic(!!recording, !!isRecording);
        cancelVoice.hidden = !recording;
    }
    document.addEventListener('visibilitychange', () => {
        if (document.hidden && recording) { holdPointer = null; cancelRecording('Запись отменена.'); }
    }, {signal:lifetime.signal});
    function dispose() {
        lifetime.abort();
        if (recording) cancelRecording();
    }
    updateControls();

    const tools = textOnly ? null : el('div', {class:'attachment-tools'},
        file, fileInput, cancelVoice, mic);
    return {textarea, send, tools, status, retry, voiceOptions, review:reviewPanel, dispose, addAnswer(text) {
        if (sendPending || processing || recording || textarea.readOnly) return false;
        const draft = [textarea.value.trim(),text].filter(Boolean).join('\n\n');
        if (draft.length > textarea.maxLength) {
            setStatus('Сократите черновик, чтобы добавить уточнение.');
            return false;
        }
        textarea.value = draft;
        textarea.dispatchEvent(new Event('input'));
        textarea.focus();
        return true;
    }, prefill(text) {
        if (!textarea.value.trim() && !textarea.readOnly) {
            textarea.value = text;
            textarea.dispatchEvent(new Event('input'));
        }
        textarea.focus();
        textarea.setSelectionRange(textarea.value.length, textarea.value.length);
    }};
}

function followUpCard(followUp, addAnswer) {
    const custom = el('input',{type:'text',required:'',maxlength:'2000'});
    const customForm = el('form',{class:'manualform'},
        el('label',{class:'field'},'Ваш ответ',custom),el('button',{type:'submit'},'Добавить ответ'));
    const other = el('details',{class:'follow-up-custom'},el('summary',{},'Свой вариант'),customForm);
    const card = el('fieldset',{class:'follow-up'},el('legend',{},followUp.question),
        ...followUp.options.map(option => btn(option,() => choose(option))),other);
    customForm.addEventListener('submit',event => {
        event.preventDefault();
        if (custom.value.trim()) choose(custom.value.trim());
    });
    function choose(answer) {
        if (!addAnswer('Уточнение: '+followUp.question+'\nОтвет: '+answer)) return;
        card.disabled = true;
        other.open = false;
        card.append(el('small',{role:'status'},'Ответ добавлен в черновик сообщения.'));
    }
    return card;
}

export { chatComposer, followUpCard };
