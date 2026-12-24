const library = document.getElementById('library');
const finder = document.getElementById('find-chat');
const list = document.getElementById('chat-list');
const talk = document.getElementById('talk');
let searchTimer;
let requestVersion = 0;

async function accountForm(path, fields = {}) {
    const token = accToken;
    const response = await fetch('/api/' + path, {
        method: 'POST', body: new URLSearchParams({token, ...fields}),
    });
    if (token !== accToken) throw new Error('Аккаунт изменился');
    const data = await response.json();
    if (token !== accToken) throw new Error('Аккаунт изменился');
    if (response.status === 401 && token) {
        accForget();
        location.replace(location.pathname);
        throw new Error('Войдите снова');
    }
    if (!response.ok) throw new Error(data.detail || 'Ошибка сервера');
    return data;
}

async function restoreProfile() {
    const profile = await accountForm('preferences');
    document.getElementById('portrait').value = profile.avatar || '';
    document.getElementById('nickname').value = profile.nickname || '';
    document.getElementById('memory').value = profile.memory || '';
    if (profile.style) setStyle(profile.style);
    if (profile.theme) document.documentElement.dataset.theme = profile.theme;
    updateThemeLabel();
}

async function saveProfile() {
    try {
        await accountForm('preferences', {
            save: true, nickname: document.getElementById('nickname').value,
            avatar: document.getElementById('portrait').value,
            memory: document.getElementById('memory').value,
            theme: document.documentElement.dataset.theme, style: styleSelect.value,
        });
        accMsg('Сохранено в аккаунте', true);
    } catch (error) { accMsg(error.message, false); }
}

async function eraseMemory() {
    if (!confirm('Очистить сохранённые предпочтения?')) return;
    document.getElementById('memory').value = '';
    await saveProfile();
}

function showLibrary() {
    if (!accToken) return openAccount();
    if (isBusy || isRecording) return;
    finder.value = '';
    library.showModal();
    refreshChats();
}

async function createConversation() {
    if (isBusy || isRecording || textInput.disabled) return;
    try {
        const data = await accountForm('chats', {action: 'create'});
        await openSharedChat(data.chat, 'Новый чат');
    } catch (error) { setVoiceStatus(error.message); }
}

async function refreshChats() {
    const version = ++requestVersion;
    try {
        const data = await accountForm('chats', {query: finder.value.trim()});
        if (version !== requestVersion) return;
        list.textContent = data.items.length ? '' : 'Совпадений нет';
        for (const item of data.items) {
            const row = document.createElement('div');
            row.className = 'library-row';
            function button(label, title, action) {
                const control = document.createElement('button');
                control.textContent = label;
                control.title = title;
                control.setAttribute('aria-label', title);
                control.onclick = action;
                row.append(control);
            }
            async function change(action, title = '') {
                try {
                    await accountForm('chats', {action, chat: item.chat, title});
                    if (sharedChatOpen && currentChat === item.chat) {
                        if (action === 'delete') {
                            localStorage.removeItem('gyert_current');
                            await clearLocal();
                        }
                        if (action === 'rename') document.getElementById('shared-chat-label').textContent = title;
                    }
                    await refreshChats();
                } catch (error) { list.textContent = error.message; }
            }
            button((item.project ? item.project + ' · ' : '') + item.title, item.title, () => openSharedChat(item.chat, item.title));
            button(item.pinned ? '★' : '☆', item.pinned ? 'Открепить' : 'Закрепить', () => change('pin'));
            button('▤', 'Проект', () => {
                const name = prompt('Чаты одного проекта делятся последними сообщениями и текстами файлов. Введите название или очистите для выхода.', item.project || '');
                if (name !== null) change('project', name.trim());
            });
            button('✎', 'Переименовать', () => {
                const title = prompt('Название чата', item.title)?.trim();
                if (title) change('rename', title.slice(0, 80));
            });
            button('×', 'Удалить', () => {
                if (confirm('Удалить «' + item.title + '» с сообщениями и вложениями на всех устройствах?')) change('delete');
            });
            list.append(row);
        }
    } catch (error) { list.textContent = error.message; }
}
finder.oninput = () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(refreshChats, 250);
};

let liveSession = null;

async function startTalk() {
    if (temporaryChat) return setVoiceStatus('Во временном чате доступен только текст.');
    if (isBusy || isRecording || textInput.disabled || talk.open) return;
    document.querySelector('.settings-menu').open = false;
    talk.showModal();
    activeVoiceAudio?.pause();
    const session = {turn: 0, state: 'opening'};
    liveSession = session;
    updateTalk('Включаю микрофон…');
    try {
        session.context = new AudioContext();
        await session.context.resume();
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true}
        });
        if (session !== liveSession) {
            stream.getTracks().forEach(track => track.stop());
            return;
        }
        session.stream = stream;
        const analyser = session.context.createAnalyser();
        analyser.fftSize = 1024;
        session.context.createMediaStreamSource(stream).connect(analyser);
        const samples = new Float32Array(analyser.fftSize);
        listen(session);
        session.timer = setInterval(() => {
            analyser.getFloatTimeDomainData(samples);
            const level = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
            const now = performance.now();
            const speaking = level > (session.state === 'playing' ? 0.065 : 0.024);
            if (session.state === 'listening') {
                if (speaking) session.lastSpeech = now;
                if (session.lastSpeech && now - session.lastSpeech > 950) finishTurn(session);
                else if (now - session.started > 45000) {
                    if (session.lastSpeech) finishTurn(session);
                    else listen(session);
                }
            } else if (session.state === 'playing' || session.state === 'waiting') {
                session.loud = speaking ? session.loud + 1 : 0;
                if (session.loud >= 4) listen(session);
            }
        }, 40);
    } catch (error) {
        talk.close();
        setVoiceStatus('Проверьте доступ к микрофону и поддержку записи в браузере.');
    }
}

function updateTalk(status) {
    document.getElementById('talk-status').textContent = status;
    const listening = liveSession?.state === 'listening';
    talk.dataset.active = String(listening || liveSession?.state === 'playing');
    document.getElementById('talk-start').textContent = listening ? 'Отправить' : 'Перебить';
}

function listen(session) {
    if (session !== liveSession || !session.stream) return;
    session.turn++;
    session.request?.abort();
    session.audio?.pause();
    session.audio = null;
    if (session.recorder?.state === 'recording') session.recorder.stop();
    session.state = 'listening';
    session.loud = 0;
    session.lastSpeech = 0;
    session.started = performance.now();
    const recorder = new MediaRecorder(session.stream);
    const chunks = [];
    recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
    session.recorder = recorder;
    session.chunks = chunks;
    recorder.start();
    updateTalk('Слушаю…');
}

function finishTurn(session) {
    if (session.state !== 'listening') return;
    const turn = session.turn;
    session.state = 'waiting';
    session.loud = 0;
    updateTalk('Готовлю ответ…');
    const recorder = session.recorder;
    const chunks = session.chunks;
    recorder.onstop = async () => {
        const current = () => liveSession === session && session.turn === turn;
        if (!current()) return;
        const fd = new FormData();
        fd.append('file', new Blob(chunks, {type: recorder.mimeType}),
                  recorder.mimeType.includes('mp4') ? 'live.m4a' : 'live.webm');
        fd.append('token', accToken);
        fd.append('session_id', sessionId);
        fd.append('defer_audio', '1');
        fd.append('style', styleSelect.value);
        if (sharedChatOpen) {
            fd.append('shared', 'true');
            fd.append('chat', currentChat);
        }
        session.request = new AbortController();
        const caption = document.getElementById('talk-caption');
        try {
            const response = await fetch('/api/voice', {method:'POST', body:fd, signal:session.request.signal});
            const data = await response.json();
            if (!current()) return;
            if (!response.ok || data.error) throw new Error(data.error || data.detail || 'Ошибка записи');
            addMessage(data.user_text, 'user');
            const bubble = addMessage(data.reply, 'ai');
            caption.textContent = data.reply;
            updateTalk('Готовлю озвучку…');
            const url = data.audio_url || '/api/voice/stream/' + data.audio_id;
            if (!current()) return;
            session.audio = renderVoice(url, '', bubble);
            session.audio.playbackRate = speechRate();
            session.audio.addEventListener('ended', () => { if (current()) listen(session); }, {once:true});
            session.audio.onerror = () => {
                if (!current()) return;
                caption.textContent = 'Озвучка недоступна. Ответ сохранён в чате.';
                listen(session);
            };
            await session.audio.play();
            if (!current()) return;
            session.state = 'playing';
            updateTalk('Воспроизведение');
        } catch (error) {
            if (!current()) return;
            caption.textContent = error.message;
            listen(session);
        }
    };
    session.recorder.stop();
}

function talkAction() {
    if (!liveSession?.stream) return;
    if (liveSession.state === 'listening') finishTurn(liveSession);
    else listen(liveSession);
}
talk.onclose = () => {
    const session = liveSession;
    liveSession = null;
    if (!session) return;
    clearInterval(session.timer);
    session.request?.abort();
    session.audio?.pause();
    session.audio = null;
    if (session.recorder?.state === 'recording') session.recorder.stop();
    session.stream?.getTracks().forEach(track => track.stop());
    session.context?.close();
    document.getElementById('talk-caption').textContent = '';
    setVoiceStatus('');
};

let refreshing = false;
async function syncOnReturn() {
    if (!sharedChatOpen || !accToken || document.hidden || refreshing || isBusy || isRecording ||
        textInput.disabled || textInput.value || photo || documentFile || talk.open || library.open) return;
    refreshing = true;
    const chat = currentChat;
    try {
        const {revision} = await accountForm('shared/revision', {chat});
        if (sharedChatOpen && chat === currentChat && !textInput.value && !photo && !documentFile &&
            !isBusy && !isRecording && !document.hidden && revision !== chatRevision) {
            await openSharedChat(chat, document.getElementById('shared-chat-label').textContent);
        }
    } catch (error) { setVoiceStatus(error.message); }
    finally { refreshing = false; }
}
document.addEventListener('visibilitychange', syncOnReturn);
window.addEventListener('focus', syncOnReturn);
window.addEventListener('online', syncOnReturn);
window.addEventListener('storage', event => {
    if ((event.key === 'gyert_token' || event.key === null) && localStorage.getItem('gyert_token') !== (accToken || null)) {
        location.replace(location.pathname);
    }
});
setInterval(syncOnReturn, 15000);

async function resumeAccount() {
    if (!accToken || APP_MODE || location.search.includes('signin=')) return;
    try {
        await restoreProfile();
        const data = await accountForm('chats');
        const last = localStorage.getItem('gyert_current');
        const item = data.items.find(entry => entry.chat === last) || data.items[0];
        if (!chatInner.childElementCount && !textInput.value && item) await openSharedChat(item.chat, item.title);
    } catch (error) { setVoiceStatus(error.message); }
}
resumeAccount();

async function receiveAnswer(form, onDelta, signal) {
    form.set('stream', 'true');
    const response = await fetch('/api/chat_text', {method:'POST', body:form, signal});
    if (!response.headers.get('content-type')?.includes('ndjson')) return response.json();
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    while (true) {
        const {value, done} = await reader.read();
        if (done) throw new Error('Поток прерван');
        pending += value;
        const lines = pending.split('\n');
        pending = lines.pop();
        for (const line of lines) {
            if (!line) continue;
            const event = JSON.parse(line);
            if ('delta' in event) onDelta(event.delta);
            else return event;
        }
    }
}

const canvasDialog = document.getElementById('workspace');
const editor = document.getElementById('draft');
function openCanvas(text) {
    revisions.length=0;
    versions.replaceChildren(new Option('Версии',''));
    checkpoint(text);
    if (editor.readOnly) return;
    document.getElementById('canvas-note').textContent = '';
    document.getElementById('undo-edit').onclick = () => {editor.value = text;};
    editor.value = text;
    document.getElementById('revision').value = '';
    canvasDialog.showModal();
    editor.focus();
}
async function reviseCanvas() {
    const button = document.getElementById('revise');
    const instruction = document.getElementById('revision').value.trim();
    if (!instruction || button.disabled) return;
    const original = editor.value;
    const start = editor.selectionStart;
    const end = editor.selectionEnd;
    const selection = start !== end;
    const body = selection ? original.slice(start, end) : original;
    const fd = new FormData();
    fd.set('text', instruction + '\nВерни только исправленный текст без комментариев.\n' + body);
    fd.set('temporary', 'true');
    fd.set('session_id', 'canvas_' + crypto.randomUUID());
    fd.set('token', accToken);
    button.disabled = true;
    editor.readOnly = true;
    const note = document.getElementById('canvas-note');
    note.textContent = 'Готовлю правку…';
    const replace = value => {
        editor.value = selection ? original.slice(0,start) + value + original.slice(end) : value;
    };
    try {
        let partial = '';
        const data = await receiveAnswer(fd, delta => {partial += delta; replace(partial);});
        if (!data.reply) throw new Error(data.error || 'Не удалось изменить документ');
        checkpoint(original);
        replace(data.reply);
        checkpoint(editor.value);
        document.getElementById('undo-edit').onclick = () => {editor.value = original;};
        note.textContent = 'Правка готова';
    } catch (error) {
        editor.value = original;
        note.textContent = error.message;
    } finally {
        editor.readOnly = false;
        button.disabled = false;
    }
}

function beginTemporary() {
    if (isBusy || isRecording || textInput.disabled) return;
    sharedChatOpen = false;
    temporaryChat = true;
    clearVisibleConversation();
    document.querySelector('.settings-menu').open = false;
    const label = document.getElementById('shared-chat-label');
    label.hidden = false;
    label.textContent = 'Временный чат · текст не сохраняется в истории';
    textInput.focus();
}

function saveBlob(blob, name) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
function downloadDraft() {
    saveBlob(new Blob([editor.value], {type:'text/plain;charset=utf-8'}), 'GyertAI.txt');
}
async function downloadWord() {
    const response = await fetch('/api/export/docx', {method:'POST', body:new URLSearchParams({text:editor.value})});
    if (response.ok) saveBlob(await response.blob(), 'GyertAI.docx');
    else document.getElementById('canvas-note').textContent = 'Проверьте объём документа.';
}
function printDraft() {
    const frame = document.createElement('iframe');
    frame.style.position = 'fixed';
    frame.style.width = '0';
    frame.style.height = '0';
    document.body.append(frame);
    const body = frame.contentDocument.body;
    body.style.cssText = 'font:12pt/1.5 Arial;white-space:pre-wrap;overflow-wrap:anywhere';
    body.textContent = editor.value;
    frame.contentWindow.onafterprint = () => frame.remove();
    frame.contentWindow.print();
}

function speechRate() { return Number(localStorage.getItem('gyert_rate')) || 1; }
document.getElementById('voice-rate').value = String(speechRate());

const styles = {
    standard: ['Обычный','По делу, с примерами по необходимости'],
    detailed: ['Подробно','Шаги, примеры и нюансы'],
    casual: ['Неформальный','Легко и на «ты»'],
    mentor: ['Наставник','От простого к сложному'],
    brief: ['Коротко','Только главное']
};
function setStyle(key) {
    if (!Object.hasOwn(styles,key)) key='standard';
    styleSelect.value=key;
    localStorage.setItem('gyert_style',key);
    document.getElementById('style-trigger').textContent='Стиль · '+styles[key][0];
}
function showStyles() {
    document.querySelector('.settings-menu').open=false;
    const modal=document.getElementById('personalities');
    const host=document.getElementById('style-options');
    host.replaceChildren();
    for (const [key,[name,desc]] of Object.entries(styles)) {
        const button=document.createElement('button');
        button.textContent=name;
        button.setAttribute('aria-pressed',String(styleSelect.value===key));
        const subtitle=document.createElement('small');
        subtitle.textContent=desc;
        button.append(subtitle);
        button.onclick=()=>{setStyle(key);modal.close();};
        host.append(button);
    }
    modal.showModal();
}
setStyle(styleSelect.value);
const versions=document.getElementById('versions');
const revisions=[];
function checkpoint(text) {
    if (!text || revisions.at(-1)===text) return;
    revisions.push(text);
    if(revisions.length>20) revisions.shift();
    versions.replaceChildren(new Option('Версии · '+revisions.length,''));
    revisions.forEach((v,i)=>versions.add(new Option((i+1)+' · '+v.slice(0,22),String(i))));
}
versions.onchange=()=>{
    if(versions.value==='' || editor.readOnly) return;
    const chosen=revisions[Number(versions.value)];
    checkpoint(editor.value);
    editor.value=chosen;
    versions.value='';
};
