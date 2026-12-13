import { tabFetch } from './tab-session.js';
import { waitForRetry } from './api.js?v=54';
import { activityCloud, el, iconButton, preference } from './ui.js?v=40';

const voicePlayer = new Audio();
const autoSpeechKey = 'bizit-auto-speech';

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

export function chatVoice(chatId, userId, mascot, mascotMotion, health) {
    const lifetime = new AbortController();
    const cache = new Map(), pending = new Map(), controls = new Map();
    const work = new Set();
    const preferenceKey = autoSpeechKey + ':' + userId;
    let automatic = preference(preferenceKey) === 'on';
    let selected = null, lastReply = null, currentUrl = null;
    let micActive = false, recording = false, frame = 0, speechPhase = '';
    let celebration = '', celebrationTimer;
    let reaction = '', reactionTimer;
    const status = el('div', {class:'voice-status', role:'status'});
    status.hidden = true;
    const cloud = activityCloud();
    const cloudLabel = cloud.querySelector('.activity-label');

    function announce(text = '') {
        status.textContent = text;
        status.hidden = !text;
    }

    function pose(keepDone = false) {
        if (!mascot) return;
        const state = recording ? 'listening'
            : speechPhase === 'speaking' ? 'speaking'
            : celebration ? 'done'
            : speechPhase === 'loading' || work.has('message') ? 'thinking'
            : work.has('photo') ? 'photo' : work.has('pdf') ? 'file' : work.has('voice') ? 'voice'
            : work.size ? 'thinking' : reaction || 'idle';
        if (state === mascot.state) return;
        if (state === 'idle' && keepDone && mascot.state === 'done') return;
        mascot.setState(state);
    }

    function setWork(name, running) {
        if (running) {
            clearTimeout(reactionTimer);reaction='';
            endCelebration(true);
            work.add(name);
        }
        else work.delete(name);
        showActivity();
        pose(!running);
    }

    function quiet() {
        cancelAnimationFrame(frame);
        frame = 0;
        mascot?.setMouthLevel(0);
    }

    const activeLabels = {
        answer:'Ассистент готовит ответ.', speech:'Готовится голосовой ответ.',
        photo:'Распознаём фото…', pdf:'Извлекаем текст из PDF…',
    };
    const successLabels = {answer:'Ответ готов.',photo:'Фото обработано.',pdf:'Текст PDF извлечён.'};

    function showActivity() {
        const kind = celebration || (speechPhase === 'loading' ? 'speech' :
            work.has('message') ? 'answer' : work.has('photo') ? 'photo' : work.has('pdf') ? 'pdf' : '');
        const stage = celebration ? 'success' : kind ? 'active' : 'closing';
        if (cloud.dataset.stage === stage && (!kind || cloud.dataset.kind === kind)) return;
        if (kind) {
            cloud.dataset.kind = kind;
            cloud.toggleAttribute('data-completed', stage === 'success');
        }
        cloud.dataset.stage = stage;
        cloud.setAttribute('aria-hidden', String(!kind));
        cloudLabel.textContent = celebration ? successLabels[celebration] : activeLabels[kind] || '';
    }

    function endCelebration(interrupted = false) {
        if (!celebration) return;
        clearTimeout(celebrationTimer);
        celebration = '';
        if (interrupted) mascotMotion?.cancelCelebration();
        showActivity();
        pose();
    }

    function react(state) {
        if (state==='concern'||state==='error'||state==='confused') endCelebration(true);
        clearTimeout(reactionTimer);reaction=state;pose();
        reactionTimer=setTimeout(()=>{reaction='';pose();},2200);
    }

    function celebrate(kind) {
        if (recording || speechPhase === 'speaking') return;
        clearTimeout(celebrationTimer);
        celebration = kind;
        mascot?.setState('done');
        mascotMotion?.celebrate();
        showActivity();
        celebrationTimer = setTimeout(endCelebration, 1360);
    }

    function setPhase(phase) {
        speechPhase = phase;
        if (phase === 'speaking') endCelebration(true);
        showActivity();
        pose();
    }

    function updateControls() {
        for (const [id, buttons] of controls) {
            const active = selected?.id === id;
            buttons.play.disabled = micActive || active;
            buttons.play.hidden = active;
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
        if (complete && !work.size && !micActive) react('done');
    }

    function listenForAudio() {
        if (!selected?.lipSync || !currentUrl || voicePlayer.currentSrc !== currentUrl ||
            voicePlayer.paused || voicePlayer.ended || voicePlayer.muted || !voicePlayer.volume) return;
        quiet();
        setPhase('speaking');
        if (!analyser) return true;
        const tick = () => {
            analyser.getFloatTimeDomainData(audioSamples);
            let sum = 0;
            for (const sample of audioSamples) sum += sample * sample;
            const volume = Math.sqrt(sum / audioSamples.length) * voicePlayer.volume;
            mascot?.setMouthLevel(Math.min(1, Math.max(0, volume - .008) * 6));
            frame = requestAnimationFrame(tick);
        };
        tick();
        return true;
    }

    function track(id, brief) {
        const key = id + (brief ? ':brief' : ':full');
        if (cache.has(key)) return cache.get(key);
        if (!pending.has(key)) {
            const request = (async () => {
                const url = '/api/chats/'+chatId+'/messages/'+id+'/speech?automatic='+brief;
                for (let attempt = 0; attempt < 22; attempt++) {
                    const response = await tabFetch(url, {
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
            pending.set(key, request);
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
            react('error');
            announce(error.name === 'NotAllowedError'
                ? 'Нажмите «Прослушать», чтобы включить звук.'
                : 'Озвучка временно недоступна.');
        }
    }

    const on = (event, handler) => voicePlayer.addEventListener(event, handler, {signal:lifetime.signal});
    const ownsTrack = () => selected && currentUrl && voicePlayer.currentSrc === currentUrl;
    on('playing', () => {
        if (!ownsTrack() || voicePlayer.paused) return;
        announce();
        if (!listenForAudio()) setPhase('');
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
            react('error');
            announce('Не удалось воспроизвести ответ.');
        }
    });

    const auto = iconButton('sound', 'Автоозвучка', () => {
        automatic = !automatic;
        preference(preferenceKey, automatic ? 'on' : 'off');
        auto.setAttribute('aria-pressed', String(automatic));
        if (!automatic) {
            endCelebration(true);
            stop();
        }
        else {
            unlockSpeech();
            if (lastReply) play(lastReply, true);
        }
    }, 'tool auto-speech');
    auto.setAttribute('aria-pressed', String(automatic));

    return {
        auto, status, cloud,
        setWork, celebrate, react,
        setMic(active, capturing = false) {
            if (micActive === active && recording === capturing) return;
            if (active && !micActive) {
                endCelebration(true);
                stop();
            }
            micActive = active;
            recording = capturing;
            updateControls();
            pose();
        },
        unlockIfAutomatic() {
            if (!automatic || !health?.speech_enabled) return false;
            unlockSpeech();
            return true;
        },
        remember(id) { lastReply = id; },
        reply(id) {
            lastReply = id;
            celebrate('answer');
            if (automatic && health?.speech_enabled) play(id, true);
        },
        buttons(id) {
            const playButton = iconButton('play', 'Прослушать', () => { endCelebration(true); play(id); }, 'speech-button');
            const stopButton = iconButton('stop', 'Стоп', () => { endCelebration(true); stop(); }, 'speech-button');
            stopButton.hidden = true;
            controls.set(id, {play:playButton, stop:stopButton});
            updateControls();
            return el('div', {class:'speech-tools'}, playButton, stopButton);
        },
        dispose() {
            lifetime.abort();
            clearTimeout(reactionTimer);reaction='';
            endCelebration(true);
            stop();
            controls.clear();
            cache.clear();
        }
    };
}
