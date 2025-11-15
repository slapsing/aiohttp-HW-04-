const API_BASE = window.API_BASE || "";
const WS_URL =
    window.WS_URL ||
    ((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");

let ws = null;
let backoff = 500;
let retryTimer = null;
let metricsTimer = null;

const $ = (id) => document.getElementById(id);
const dot = $("dot");
const statusEl = $("status");
const retriesEl = $("retries");
const btnConnect = $("btnConnect");
const btnDisconnect = $("btnDisconnect");
const btnPing = $("btnPing");
const logEl = $("log");
const feedEl = document.getElementById("feed");

const titleEl = $("titleInput");
const textEl = $("textInput");
const btnSend = $("btnSend");
const sendStatus = $("sendStatus");

const m_clients = $("m_clients");
const m_http = $("m_http");
const m_codes = $("m_codes");
const m_news = $("m_news");
const m_inmem = $("m_inmem");
const m_uptime = $("m_uptime");

function setStatus(ok, text) {
    dot.classList.toggle("ok", !!ok);
    dot.classList.toggle("err", ok === false);
    statusEl.textContent = text;
    if (btnPing && btnDisconnect && btnConnect) {
        btnPing.disabled = !ok;
        btnDisconnect.disabled = !ok;
        btnConnect.disabled = ok;
    }
}

function log(obj, prefix = "<<<") {
    if (!logEl) return;
    const li = document.createElement("li");
    const pre = document.createElement("pre");
    pre.textContent =
        prefix + " " + (typeof obj === "string" ? obj : JSON.stringify(obj));
    li.appendChild(pre);
    logEl.prepend(li);
}

function escapeHtml(s) {
    return String(s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

function renderNews(item) {
    const li = document.createElement("li");
    li.innerHTML = `
    <div class="muted">${new Date(item.ts).toLocaleString()}</div>
    <strong>${escapeHtml(item.title)}</strong>
    <div>${escapeHtml(item.text)}</div>
  `;
    feedEl.prepend(li);
}

async function loadHistory() {
    try {
        const res = await fetch(`${API_BASE}/news?limit=50`);
        const data = await res.json();
        for (const item of data.data || []) renderNews(item);
    } catch (e) {
        log("history error: " + (e?.message || e), "ERR");
    }
}

async function refreshMetrics() {
    try {
        const res = await fetch(`${API_BASE}/metrics`);
        const m = await res.json();
        m_clients.textContent = m.clients ?? 0;
        m_http.textContent = m.http_total ?? 0;
        const g = m.http_grouped || {"2xx": 0, "4xx": 0, "5xx": 0};
        m_codes.textContent = `${g["2xx"]} / ${g["4xx"]} / ${g["5xx"]}`;
        m_news.textContent = m.news_created ?? 0;
        m_inmem.textContent = m.in_memory ?? 0;
        const up = Math.max(
            0,
            m.uptime_sec ??
            (m.now && m.started
                ? Math.floor(Date.parse(m.now) / 1000 - m.started)
                : 0)
        );
        m_uptime.textContent =
            up < 3600 ? `${up}s` : `${Math.floor(up / 60)}m ${up % 60}s`;
    } catch (e) {
        log("metrics error: " + (e?.message || e), "WARN");
    }
}

function connect() {
    clearTimeout(retryTimer);
    ws = new WebSocket(WS_URL);

    ws.onopen = () => {
        setStatus(true, "подключено");
        if (retriesEl) retriesEl.textContent = "";
        backoff = 500;
        log("open");
    };

    ws.onmessage = (e) => {
        try {
            const obj = JSON.parse(e.data);
            if (obj.type === "news") {
                renderNews(obj);
            } else if (obj.type === "event") {
                log({event: obj.kind, id: obj.id, status: obj.status, ts: obj.ts}, "EVENT");
            } else {
                log(obj);
            }
        } catch {
            log(e.data);
        }
    };

    ws.onclose = (ev) => {
        setStatus(false, "соединение закрыто");
        log(`close code=${ev.code}`, ">>>");
        scheduleReconnect();
    };

    ws.onerror = () => {
        setStatus(false, "ошибка соединения");
        log("error", ">>>");
    };
}

function scheduleReconnect() {
    if (retriesEl) {
        retriesEl.textContent = `реконнект через ${Math.round(backoff / 100) / 10}s`;
    }
    retryTimer = setTimeout(() => {
        backoff = Math.min(backoff * 2, 8000);
        connect();
    }, backoff);
}

if (btnConnect) btnConnect.onclick = () => connect();
if (btnDisconnect) btnDisconnect.onclick = () => {
    clearTimeout(retryTimer);
    if (retriesEl) retriesEl.textContent = "";
    ws && ws.close(1000, "client disconnect");
};
if (btnPing) btnPing.onclick = () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send("ping");
        log("ping", ">>>");
    }
};

async function sendNews() {
    const title = (titleEl?.value || "").trim();
    const text = (textEl?.value || "").trim();
    if (!title || !text) {
        if (sendStatus) sendStatus.textContent = "Заполните заголовок и текст";
        return;
    }
    if (btnSend) btnSend.disabled = true;
    if (sendStatus) sendStatus.textContent = "Отправка...";
    try {
        const res = await fetch(`${API_BASE}/news`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({title, text}),
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.error || `HTTP ${res.status}`);
        }
        if (titleEl) titleEl.value = "";
        if (textEl) textEl.value = "";
        if (sendStatus) sendStatus.textContent = "Готово ✓";
    } catch (e) {
        if (sendStatus) sendStatus.textContent = "Ошибка: " + (e?.message || e);
    } finally {
        if (btnSend) btnSend.disabled = false;
        setTimeout(() => sendStatus && (sendStatus.textContent = ""), 2000);
    }
}

if (btnSend) btnSend.onclick = () => sendNews();
if (textEl) {
    textEl.addEventListener("keydown", (e) => {
        if (e.ctrlKey && e.key === "Enter") sendNews();
    });
}

connect();
loadHistory();
refreshMetrics();
metricsTimer = setInterval(refreshMetrics, 3000);
