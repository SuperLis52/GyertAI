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
    if (!response.ok) throw new Error(data.detail || 'Ошибка сервера');
    return data;
}

async function restoreProfile() {
    const profile = await accountForm('preferences');
    document.getElementById('portrait').value = profile.avatar || '';
    document.getElementById('nickname').value = profile.nickname || '';
    document.getElementById('memory').value = profile.memory || '';
    if (profile.style) styleSelect.value = profile.style;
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
            button(item.title, item.title, () => openSharedChat(item.chat, item.title));
            button(item.pinned ? '★' : '☆', item.pinned ? 'Открепить' : 'Закрепить', () => change('pin'));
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

function startTalk() {
    document.querySelector('.settings-menu').open = false;
    talk.showModal();
    updateTalk('');
}
function updateTalk(status) {
    document.getElementById('talk-status').textContent = status || 'Нажмите «Говорить»';
    const playing = status === 'Воспроизведение';
    talk.dataset.active = String(isRecording || playing);
    document.getElementById('talk-start').textContent = isRecording ? 'Стоп' : playing ? 'Перебить' : 'Говорить';
}
function talkAction() {
    activeVoiceAudio?.pause();
    if (!isRecording) document.getElementById('talk-caption').textContent = '';
    toggleVoice();
}
talk.onclose = () => {
    activeVoiceAudio?.pause();
    if (isRecording) {
        mediaRecorder.onstop = null;
        mediaRecorder.stop();
        stopStream();
        stopRecordingMeter();
        isRecording = false;
        audioChunks = [];
        setVoiceStatus('');
    }
};

let refreshing = false;
async function syncOnReturn() {
    if (!sharedChatOpen || !accToken || document.hidden || refreshing || isBusy || isRecording ||
        textInput.disabled || textInput.value || photo || documentFile || talk.open || library.open) return;
    refreshing = true;
    const chat = currentChat;
    try {
        const {turns} = await accountForm('shared/history', {chat});
        const latest = chatInner.querySelector('.row.ai:last-child')?.dataset.message;
        if (sharedChatOpen && chat === currentChat && !textInput.value && !photo && !documentFile &&
            (latest !== turns.at(-1)?.reply ||
             chatInner.querySelectorAll('.row.ai[data-message]').length !== turns.length)) {
            await openSharedChat(chat, document.getElementById('shared-chat-label').textContent);
        }
    } catch (error) { setVoiceStatus(error.message); }
    finally { refreshing = false; }
}
document.addEventListener('visibilitychange', syncOnReturn);
window.addEventListener('focus', syncOnReturn);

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
