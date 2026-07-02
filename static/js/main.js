// ==========================================
// RAG 知識庫管理系統 - 主 JavaScript 檔
// ==========================================

// ==========================================
// Part 1: 管理系統的 JavaScript 邏輯
// ==========================================

let isChatLoading = false;
const currentUserId = getUserId();

function uploadFile() {
    let fileInput = document.getElementById("fileInput");
    let resultBox = document.getElementById("uploadResult");
    if (!fileInput.files.length) { alert("請選擇檔案！"); return; }

    resultBox.innerHTML = '<span class="loading">上傳中...</span>';
    let formData = new FormData();
    formData.append("file", fileInput.files[0]);

    fetch("/updatefile", { method: "POST", body: formData })
        .then(res => res.text())
        .then(text => { resultBox.innerText = text; })
        .catch(err => { resultBox.innerText = "上傳失敗: " + err; });
}

function scrapeWeb() {
    let url = document.getElementById("urlInput").value;
    let resultBox = document.getElementById("scrapeResult");
    let btn = document.getElementById("scrapeBtn");
    if (!url) { alert("請輸入網址！"); return; }

    resultBox.innerHTML = '<span class="loading">正在爬取網頁並解析，請稍候...</span>';
    btn.disabled = true; btn.innerText = "爬取中...";

    let formData = new FormData();
    formData.append("url", url);

    fetch("/extractweb", { method: "POST", body: formData })
        .then(res => res.text())
        .then(text => { resultBox.innerText = text; })
        .catch(err => { resultBox.innerText = "發生錯誤: " + err; })
        .finally(() => { btn.disabled = false; btn.innerText = "開始爬取"; });
}

function createdb() {
    let resultBox = document.getElementById("dbResult");
    let btn = document.getElementById("dbBtn");
    resultBox.innerHTML = '<span class="loading">正在建立向量資料庫...</span>';
    btn.disabled = true;

    fetch("/createdb")
        .then(res => res.text())
        .then(text => { resultBox.innerText = text; })
        .catch(err => { resultBox.innerText = "建立失敗: " + err; })
        .finally(() => { btn.disabled = false; });
}

// 頁面中間的測試提問
async function askQuestion() {
    let question = document.getElementById("questionInput").value;
    let resultBox = document.getElementById("answerResult");
    let btn = document.getElementById("askBtn");
    if (!question) { alert("請輸入問題！"); return; }
    if (isChatLoading) { alert("請稍候，系統正在處理中..."); return; }
    document.getElementById("questionInput").value = '';
    btn.disabled = true;
    isChatLoading = true;

    // 特殊指令走原本的 JSON 路由
    if (question === '!check' || question === '!filelist') {
        resultBox.innerHTML = '<span class="loading">查詢中...</span>';
        let formData = new FormData();
        formData.append("question", question);
        formData.append("user_id", currentUserId);
        try {
            const res = await fetch("/question", { method: "POST", body: formData });
            const text = await res.text();
            const data = JSON.parse(text);
            resultBox.innerHTML = '';
            const container = document.createElement('div');
            container.style.display = 'flex';
            container.style.flexDirection = 'column';
            container.style.gap = '8px';
            const items = data.type === 'list' ? data.items : (data.items || []);
            if (items.length === 0) {
                container.textContent = '目前沒有任何資料';
            } else if (data.type === 'list') {
                items.forEach(item => {
                    const btnEl = document.createElement('button');
                    btnEl.textContent = `${item.question.substring(0, 30)}${item.question.length > 30 ? '...' : ''}`;
                    btnEl.style.cssText = 'padding:8px 12px;border:1px solid #3498db;border-radius:8px;background:#fff;color:#3498db;cursor:pointer;text-align:left;';
                    btnEl.onmouseover = () => { btnEl.style.background = '#3498db'; btnEl.style.color = '#fff'; };
                    btnEl.onmouseout = () => { btnEl.style.background = '#fff'; btnEl.style.color = '#3498db'; };
                    btnEl.onclick = () => fetchCheckResult(item.id, resultBox);
                    container.appendChild(btnEl);
                });
            } else {
                items.forEach(filename => {
                    const btnEl = document.createElement('button');
                    btnEl.textContent = `${filename.substring(0, 60)}${filename.length > 60 ? '...' : ''}`;
                    btnEl.style.cssText = 'padding:8px 12px;border:1px solid #3498db;border-radius:8px;background:#fff;color:#3498db;cursor:pointer;text-align:left;';
                    btnEl.onmouseover = () => { btnEl.style.background = '#3498db'; btnEl.style.color = '#fff'; };
                    btnEl.onmouseout = () => { btnEl.style.background = '#fff'; btnEl.style.color = '#3498db'; };
                    btnEl.onclick = () => fetchFilefast(filename);
                    container.appendChild(btnEl);
                });
            }
            resultBox.appendChild(container);
        } catch (err) {
            resultBox.innerText = "發生錯誤: " + err;
        }
        isChatLoading = false;
        btn.disabled = false;
        return;
    }

    // 一般問題走 streaming
    resultBox.textContent = '';
    let rawText = '';
    let buffer = '';
    try {
        const formData = new FormData();
        formData.append("question", question);
        formData.append("user_id", currentUserId);
        const response = await fetch("/question_stream", { method: "POST", body: formData });
        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop();
            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                const data = line.slice(6);
                if (data === '[DONE]') {
                    resultBox.innerHTML = marked.parse(rawText);
                    isChatLoading = false;
                    btn.disabled = false;
                    return;
                }
                try {
                    rawText += JSON.parse(data);
                    resultBox.textContent = rawText;
                } catch (e) {}
            }
        }
    } catch (err) {
        resultBox.innerText = "發生錯誤: " + err;
    }
    isChatLoading = false;
    btn.disabled = false;
}

function fetchFilefast(filename) {
  const ext = (filename.split('.').pop() || '').toLowerCase();
  if (ext !== 'pdf' && ext !== 'txt') {
    loadingDiv.textContent = `不支援的檔案類型: ${filename}`;
    return;
  }

  // 2) 組 URL（永遠 encode）
  const url = `/preview?filename=${encodeURIComponent(filename)}`;

  // 3) PDF：新分頁開啟
    window.open(url, '_blank', 'noopener,noreferrer'); // 安全性較佳
    loadingDiv.textContent = `已開啟預覽: ${filename}`;
}

// 快速提問區的 check 查詢
function fetchCheckResult(id, resultBox) {
    resultBox.innerHTML = '<span class="loading">查詢中...</span>';
    let formData = new FormData();
    formData.append("id", id);

    fetch("/search_id", { method: "POST", body: formData })
        .then(res => res.text())
        .then(text => { resultBox.innerHTML = marked.parse(text); })
        .catch(err => { resultBox.innerText = "錯誤: " + err; });
}

// ==========================================
// Part 2: 懸浮球與聊天視窗邏輯
// ==========================================

const ball = document.getElementById('floating-ball');
const chatWindow = document.getElementById('chat-window');
const messageContainer = document.getElementById('message-container');
const chatInput = document.getElementById('chat-input');

let isDragging = false;
let hasMoved = false; 
let offsetX, offsetY;

// --- 拖曳事件 ---
ball.addEventListener('mousedown', (e) => {
    isDragging = true; hasMoved = false;
    offsetX = e.clientX - ball.getBoundingClientRect().left;
    offsetY = e.clientY - ball.getBoundingClientRect().top;
});
document.addEventListener('mousemove', (e) => {
    if (!isDragging) return;
    hasMoved = true;
    e.preventDefault();
    moveBall(e.clientX, e.clientY);
});
document.addEventListener('mouseup', () => {
    if (isDragging && !hasMoved) toggleChat();
    isDragging = false;
});

// 手機觸控支援
ball.addEventListener('touchstart', (e) => {
    isDragging = true; hasMoved = false;
    const touch = e.touches[0];
    offsetX = touch.clientX - ball.getBoundingClientRect().left;
    offsetY = touch.clientY - ball.getBoundingClientRect().top;
}, { passive: false });
document.addEventListener('touchmove', (e) => {
    if (!isDragging) return;
    hasMoved = true;
    const touch = e.touches[0];
    moveBall(touch.clientX, touch.clientY);
}, { passive: false });
document.addEventListener('touchend', () => {
    if (isDragging && !hasMoved) toggleChat();
    isDragging = false;
});

function moveBall(pageX, pageY) {
    let newLeft = pageX - offsetX;
    let newTop = pageY - offsetY;
    const winWidth = window.innerWidth;
    const winHeight = window.innerHeight;
    const ballWidth = ball.offsetWidth;
    const ballHeight = ball.offsetHeight;
    
    if (newLeft < 0) newLeft = 0;
    if (newLeft > winWidth - ballWidth) newLeft = winWidth - ballWidth;
    if (newTop < 0) newTop = 0;
    if (newTop > winHeight - ballHeight) newTop = winHeight - ballHeight;

    ball.style.left = newLeft + 'px';
    ball.style.top = newTop + 'px';
    ball.style.bottom = 'auto';
    ball.style.right = 'auto';

    updateChatPosition(newLeft, newTop, ballWidth, ballHeight);
}

function updateChatPosition(ballX, ballY, ballW, ballH) {
    const chatWidth = chatWindow.offsetWidth;
    const chatHeight = chatWindow.offsetHeight;
    const winWidth = window.innerWidth;
    const winHeight = window.innerHeight;
    const gap = 10; // 與球的間距
    const margin = 10; // 與螢幕邊緣的最小距離

    let chatLeft, chatTop;

    // === 計算水平位置：球在左半邊 -> 聊天框在右邊，反之亦然 ===
    const ballCenterX = ballX + ballW / 2;

    if (ballCenterX < winWidth / 2) {
        // 球在左半邊，聊天框顯示在球的右邊
        chatLeft = ballX + ballW + gap;
    } else {
        // 球在右半邊，聊天框顯示在球的左邊
        chatLeft = ballX - chatWidth - gap;
    }

    // 確保不超出左右邊界
    if (chatLeft < margin) {
        chatLeft = margin;
    }
    if (chatLeft + chatWidth > winWidth - margin) {
        chatLeft = winWidth - chatWidth - margin;
    }

    // === 計算垂直位置：盡量與球對齊，但不超出螢幕 ===
    chatTop = ballY + ballH / 2 - chatHeight / 2; // 垂直置中對齊球

    // 確保不超出上下邊界
    if (chatTop < margin) {
        chatTop = margin;
    }
    if (chatTop + chatHeight > winHeight - margin) {
        chatTop = winHeight - chatHeight - margin;
    }

    chatWindow.style.left = chatLeft + 'px';
    chatWindow.style.top = chatTop + 'px';
    chatWindow.style.bottom = 'auto';
    chatWindow.style.right = 'auto';
}

function toggleChat() {
    chatWindow.classList.toggle('show');
    if (chatWindow.classList.contains('show')) {
        // 如果球有被移動過，重新計算一次視窗位置以防跑位
        const rect = ball.getBoundingClientRect();
        updateChatPosition(rect.left, rect.top, ball.offsetWidth, ball.offsetHeight);
        setTimeout(() => chatInput.focus(), 300);
    }
}

function handleChatKeyPress(e) {
    if (e.key === 'Enter') sendMessage();
}

function handleChatKey(e) {
    if (e.key === 'Enter') askQuestion();
}

// --- 聊天發送 (已整合後端 API，支援 Streaming) ---
async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text) { alert("請輸入訊息！"); return; }
    if (isChatLoading) { alert("請稍候，系統正在處理中..."); return; }
    chatInput.value = '';
    isChatLoading = true;

    addMessage(text, 'user');
    const loadingDiv = addMessage('', 'bot');

    // 特殊指令走原本的 JSON 路由
    if (text === '!check' || text === '!filelist') {
        let formData = new FormData();
        formData.append("question", text);
        formData.append("user_id", currentUserId);
        try {
            const res = await fetch("/question", { method: "POST", body: formData });
            const resText = await res.text();
            const data = JSON.parse(resText);
            loadingDiv.innerHTML = '';
            const container = document.createElement('div');
            container.style.display = 'flex';
            container.style.flexDirection = 'column';
            container.style.gap = '8px';
            const items = data.items || [];
            if (items.length === 0) {
                container.textContent = '目前沒有任何資料';
            } else if (data.type === 'list') {
                items.forEach(item => {
                    const btn = document.createElement('button');
                    btn.textContent = `${item.question.substring(0, 30)}${item.question.length > 30 ? '...' : ''}`;
                    btn.style.cssText = 'padding:8px 12px;border:1px solid #3498db;border-radius:8px;background:#fff;color:#3498db;cursor:pointer;text-align:left;';
                    btn.onmouseover = () => { btn.style.background = '#3498db'; btn.style.color = '#fff'; };
                    btn.onmouseout = () => { btn.style.background = '#fff'; btn.style.color = '#3498db'; };
                    btn.onclick = () => fetchSearchId(item.id);
                    container.appendChild(btn);
                });
            } else {
                items.forEach(filename => {
                    const btn = document.createElement('button');
                    btn.textContent = `${filename.substring(0, 60)}${filename.length > 60 ? '...' : ''}`;
                    btn.style.cssText = 'padding:8px 12px;border:1px solid #3498db;border-radius:8px;background:#fff;color:#3498db;cursor:pointer;text-align:left;';
                    btn.onmouseover = () => { btn.style.background = '#3498db'; btn.style.color = '#fff'; };
                    btn.onmouseout = () => { btn.style.background = '#fff'; btn.style.color = '#3498db'; };
                    btn.onclick = () => fetchFile(filename);
                    container.appendChild(btn);
                });
            }
            loadingDiv.appendChild(container);
            loadingDiv.classList.add('markdown-body');
        } catch (err) {
            loadingDiv.textContent = "錯誤: " + err;
        }
        isChatLoading = false;
        scrollToBottom();
        return;
    }

    // 一般問題走 streaming
    let rawText = '';
    let buffer = '';
    try {
        const formData = new FormData();
        formData.append("question", text);
        formData.append("user_id", currentUserId);
        const response = await fetch("/question_stream", { method: "POST", body: formData });
        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop();
            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                const data = line.slice(6);
                if (data === '[DONE]') {
                    loadingDiv.innerHTML = marked.parse(rawText);
                    loadingDiv.classList.add('markdown-body');
                    isChatLoading = false;
                    scrollToBottom();
                    return;
                }
                try {
                    rawText += JSON.parse(data);
                    loadingDiv.textContent = rawText;
                    scrollToBottom();
                } catch (e) {}
            }
        }
    } catch (err) {
        loadingDiv.textContent = "錯誤: " + err;
    }
    isChatLoading = false;
    scrollToBottom();
}

function fetchFile(filename) {
  const loadingDiv = addMessage('正在載入檔案...', 'bot');

  // 1) 基本檢查：只允許 .pdf / .txt
  const ext = (filename.split('.').pop() || '').toLowerCase();
  if (ext !== 'pdf' && ext !== 'txt') {
    loadingDiv.textContent = `不支援的檔案類型: ${filename}`;
    return;
  }

  // 2) 組 URL（永遠 encode）
  const url = `/preview?filename=${encodeURIComponent(filename)}`;

  // 3) PDF：新分頁開啟
    window.open(url, '_blank', 'noopener,noreferrer'); // 安全性較佳
    loadingDiv.textContent = `已開啟預覽: ${filename}`;

  

  // 4) TXT：抓內容並用 textContent 顯示（避免 innerHTML）
//   fetch(url, { method: 'GET' })
//     .then(res => {
//       if (!res.ok) throw new Error('檔案取得失敗');
//       // 可選：檢查 Content-Type 是否 text/plain
//       const ct = res.headers.get('content-type') || '';
//       if (!ct.includes('text/plain')) {
//         throw new Error(`回應型態不是 text/plain：${ct}`);
//       }
//       return res.text();
//     })
//     .then(text => {
//       // 標題
//       const title = document.createElement('div');
//       title.textContent = `📄 ${filename}`;
//       title.style.fontWeight = '700';

//       // 內容
//       const pre = document.createElement('pre');
//       pre.style.whiteSpace = 'pre-wrap';
//       pre.style.wordWrap = 'break-word';
//       pre.style.background = '#080000';
//       pre.style.padding = '10px';
//       pre.style.borderRadius = '8px';
//       pre.style.maxHeight = '400px';
//       pre.style.overflowY = 'auto';
//       pre.textContent = text; // 重要：用 textContent，避免 XSS

//       // 清空並塞入
//       loadingDiv.textContent = '';
//       loadingDiv.appendChild(title);
//       loadingDiv.appendChild(pre);

//       loadingDiv.classList.add('markdown-body');
//       scrollToBottom();
//     })
//     .catch(err => {
//       loadingDiv.textContent = `錯誤: ${err.message || err}`;
//     });
}



function fetchSearchId(id) {
    const loadingDiv = addMessage('查詢中...', 'bot');
    
    let formData = new FormData();
    formData.append("id", id);

    fetch("/search_id", {
        method: "POST",
        body: formData
    })
    .then(res => res.text())
    .then(text => {
        loadingDiv.innerHTML = marked.parse(text);
        loadingDiv.classList.add('markdown-body');
        scrollToBottom();
    })
    .catch(err => {
        loadingDiv.textContent = "錯誤: " + err;
    });
}

function addMessage(text, sender) {
    const div = document.createElement('div');
    div.classList.add('message', sender);
    // 如果是 user 還是純文字，bot 則在 fetch 後轉 HTML
    if (sender === 'user') div.textContent = text;
    else div.textContent = text; 
    
    messageContainer.appendChild(div);
    scrollToBottom();
    return div; 
}

function scrollToBottom() {
    messageContainer.scrollTop = messageContainer.scrollHeight;
}

function getUserId() {
    const STORAGE_KEY = 'rag_web_user_id';
    let userId = localStorage.getItem(STORAGE_KEY);
    
    if (!userId) {
        // 生成 UUID (相容性寫法)
        userId = crypto.randomUUID ? crypto.randomUUID() : 'user_' + Date.now();
        localStorage.setItem(STORAGE_KEY, userId);
        console.log("🆕 歡迎新用戶，ID:", userId);
    } else {
        console.log("👋 歡迎回來，ID:", userId);
    }
    return userId;
}