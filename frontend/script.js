// ================================================================
// AI Answer Pre-Grader — frontend (no build step, no dependencies)
// ================================================================

"use strict";

const app = document.getElementById("app");

const state = {
    me: null,
    csrf: null,
    timers: [],
    routeToken: 0,
    statusTimer: null,
    reviewDirty: false
};

const STATUS_LABELS = {
    queued: "In queue",
    processing: "Grading…",
    review: "Needs review",
    graded: "Ready to check",
    finalized: "Finalized",
    error: "Error"
};


// ================================================================
// Helpers
// ================================================================

function esc(value) {
    if (value === null || value === undefined) return "";
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function fmt(value) {
    if (value === null || value === undefined || value === "") return "–";
    const n = Number(value);
    if (!Number.isFinite(n)) return "–";
    return String(Number(n.toFixed(2)));
}

function pct(value) {
    if (value === null || value === undefined) return "–";
    return `${Math.round(Number(value) * 100)}%`;
}

function when(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? "" : d.toLocaleString();
}

function badge(status, extra) {
    const label = STATUS_LABELS[status] || status;
    return `<span class="badge ${esc(status)}">${esc(label)}${extra ? " " + esc(extra) : ""}</span>`;
}

function toast(message, kind) {
    const el = document.getElementById("toast");
    el.textContent = message;
    el.className = "toast" + (kind ? " " + kind : "");
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.add("hidden"), kind === "bad" ? 6000 : 3000);
}

function confirmDialog(title, text, okLabel = "Confirm", danger = true) {
    return new Promise(resolve => {
        const modal = document.getElementById("modal");
        document.getElementById("modal-title").textContent = title;
        document.getElementById("modal-text").textContent = text;
        const ok = document.getElementById("modal-ok");
        const cancel = document.getElementById("modal-cancel");
        ok.textContent = okLabel;
        ok.className = danger ? "danger-btn" : "primary-btn";
        modal.classList.remove("hidden");
        const close = result => {
            modal.classList.add("hidden");
            ok.onclick = cancel.onclick = null;
            resolve(result);
        };
        ok.onclick = () => close(true);
        cancel.onclick = () => close(false);
        ok.focus();
    });
}

function setTimer(fn, ms) {
    const id = setInterval(fn, ms);
    state.timers.push(id);
    return id;
}

function clearTimers() {
    state.timers.forEach(clearInterval);
    state.timers = [];
}

// Parse "Definition - 1 mark" style rubric lines (mirrors the server).
function parseRubric(text) {
    const lines = String(text || "").split("\n").filter(l => l.trim());
    const re = /^\s*(?:[-*\u2022]|\d+[.)])?\s*(.+?)\s*(?:[-\u2013\u2014:=(]\s*)(\d+(?:\.\d+)?)\s*marks?\)?\s*$/i;
    const criteria = [];
    for (const line of lines) {
        const m = line.match(re);
        if (!m) return null;
        criteria.push({ name: m[1], marks: Number(m[2]) });
    }
    return criteria.length ? criteria : null;
}


// ================================================================
// API
// ================================================================

class ApiError extends Error {
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}

async function api(method, path, body, options = {}) {
    const headers = {};
    let payload;

    if (body instanceof FormData) {
        payload = body;
    } else if (body !== undefined) {
        headers["Content-Type"] = "application/json";
        payload = JSON.stringify(body);
    }
    if (method !== "GET" && state.csrf) {
        headers["X-CSRF-Token"] = state.csrf;
    }

    let response;
    try {
        response = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
    } catch {
        throw new ApiError("Can't reach the pre-grader server. Is its window still open?", 0);
    }

    let data = {};
    try {
        data = await response.json();
    } catch {
        data = {};
    }

    if (response.status === 401 && !options.allow401) {
        state.me = null;
        state.csrf = null;
        showHeader();
        location.hash = "#/login";
        throw new ApiError(data.error || "Please sign in.", 401);
    }
    if (!response.ok || data.success === false) {
        throw new ApiError(data.error || `Request failed (${response.status}).`, response.status);
    }
    return data;
}


// ================================================================
// Header & system status
// ================================================================

function showHeader() {
    const right = document.getElementById("header-right");
    if (!state.me) {
        right.classList.add("hidden");
        clearInterval(state.statusTimer);
        state.statusTimer = null;
        return;
    }
    right.classList.remove("hidden");
    document.getElementById("user-name").textContent = state.me.display_name;
    document.getElementById("nav-users").classList.toggle("hidden", state.me.role !== "admin");
    refreshStatus();
    if (!state.statusTimer) state.statusTimer = setInterval(refreshStatus, 20000);
}

async function refreshStatus() {
    const box = document.getElementById("system-status");
    const text = document.getElementById("system-status-text");
    try {
        const s = await api("GET", "/api/status");
        const busy = s.queue.queued + s.queue.processing;
        if (!s.ollama.reachable) {
            box.className = "system-status bad";
            text.textContent = "AI offline";
            box.title = "Ollama is not running on the server computer. Start Ollama, then grading continues automatically.";
        } else if (!s.ollama.model_installed || !s.ollama.vision_model_installed) {
            box.className = "system-status warn";
            text.textContent = "Model missing";
            box.title = `Install the model with: ollama pull ${s.model}`;
        } else {
            box.className = "system-status ok";
            text.textContent = busy ? `Grading · ${busy} in queue` : "AI ready";
            box.title = `Model: ${s.model}`;
        }
    } catch {
        box.className = "system-status bad";
        text.textContent = "Server offline";
    }
}

function setActiveNav(route) {
    document.querySelectorAll(".nav a").forEach(a => {
        a.classList.toggle("active", route.startsWith(a.getAttribute("href").slice(1)));
    });
}

document.getElementById("logout-btn").addEventListener("click", async () => {
    try { await api("POST", "/api/logout"); } catch { /* ignore */ }
    state.me = null;
    state.csrf = null;
    showHeader();
    location.hash = "#/login";
});


// ================================================================
// Router
// ================================================================

// True while the page that started loading is still the one being shown.
function stillCurrent(token) {
    return token === state.routeToken;
}

async function route() {
    const token = ++state.routeToken;
    clearTimers();
    state.reviewDirty = false;
    const hash = location.hash.replace(/^#/, "") || "/exams";
    setActiveNav(hash);

    if (!state.me && !["/login", "/setup"].includes(hash)) {
        location.hash = "#/login";
        return;
    }

    const parts = hash.split("/").filter(Boolean);
    try {
        if (parts[0] === "setup") return await renderSetup();
        if (parts[0] === "login") return state.me ? (location.hash = "#/exams") : renderLogin();
        if (parts[0] === "exams" && parts[1] === "new") return await renderExamEditor(null, token);
        if (parts[0] === "exams" && parts[1]) return await renderExam(Number(parts[1]), parts[2] || "sheets", token);
        if (parts[0] === "review" && parts[1]) return await renderReview(Number(parts[1]), token);
        if (parts[0] === "users") return await renderUsers(token);
        if (parts[0] === "account") return await renderAccount();
        return await renderExams(token);
    } catch (err) {
        if (stillCurrent(token)) renderError(err);
    }
}

function renderError(err) {
    app.innerHTML = `
        <div class="card narrow">
            <h2>Something went wrong</h2>
            <p class="muted">${esc(err.message)}</p>
            <a class="primary-btn block" href="#/exams">Back to exams</a>
        </div>`;
}

function loading() {
    app.innerHTML = `<div class="loading-page"><span class="loader"></span></div>`;
}

window.addEventListener("hashchange", route);


// ================================================================
// Setup & login
// ================================================================

function renderSetup() {
    app.innerHTML = `
        <div class="card narrow">
            <h2>Welcome! Create the administrator account</h2>
            <p class="muted">This first account can add teachers and see every exam.
            You only do this once.</p>
            <form id="setup-form">
                <label for="s-name">Full name</label>
                <input id="s-name" type="text" required maxlength="80" autocomplete="name">
                <label for="s-user">Username <span class="hint">(a short name or your email address)</span></label>
                <input id="s-user" type="text" required minlength="3" maxlength="80" autocomplete="username">
                <label for="s-pass">Password <span class="hint">(at least 8 characters)</span></label>
                <input id="s-pass" type="password" required minlength="8" autocomplete="new-password">
                <label for="s-pass2">Repeat password</label>
                <input id="s-pass2" type="password" required minlength="8" autocomplete="new-password">
                <div id="setup-error" class="form-error"></div>
                <button class="primary-btn block" type="submit">Create account and start</button>
            </form>
        </div>`;

    document.getElementById("setup-form").addEventListener("submit", async e => {
        e.preventDefault();
        const err = document.getElementById("setup-error");
        const pass = document.getElementById("s-pass").value;
        if (pass !== document.getElementById("s-pass2").value) {
            err.textContent = "The passwords don't match.";
            return;
        }
        try {
            const data = await api("POST", "/api/setup", {
                display_name: document.getElementById("s-name").value,
                username: document.getElementById("s-user").value,
                password: pass
            });
            state.me = data.user;
            state.csrf = data.csrf;
            showHeader();
            toast("Administrator account created.", "good");
            location.hash = "#/exams";
        } catch (ex) {
            err.textContent = ex.message;
        }
    });
}

function renderLogin() {
    app.innerHTML = `
        <div class="card narrow">
            <h2>Sign in</h2>
            <p class="muted">Use the account your administrator created for you.</p>
            <form id="login-form">
                <label for="l-user">Username</label>
                <input id="l-user" type="text" required autocomplete="username" autofocus>
                <label for="l-pass">Password</label>
                <input id="l-pass" type="password" required autocomplete="current-password">
                <div id="login-error" class="form-error"></div>
                <button class="primary-btn block" type="submit">Sign in</button>
            </form>
        </div>`;

    document.getElementById("login-form").addEventListener("submit", async e => {
        e.preventDefault();
        const err = document.getElementById("login-error");
        err.textContent = "";
        try {
            const data = await api("POST", "/api/login", {
                username: document.getElementById("l-user").value,
                password: document.getElementById("l-pass").value
            }, { allow401: true });
            state.me = data.user;
            state.csrf = data.csrf;
            showHeader();
            location.hash = "#/exams";
        } catch (ex) {
            err.textContent = ex.message;
        }
    });
}


// ================================================================
// Exams list
// ================================================================

async function renderExams(token = state.routeToken) {
    loading();
    const showAll = state.me.role === "admin" && sessionStorage.getItem("allExams") === "1";
    const data = await api("GET", "/api/exams" + (showAll ? "?all=1" : ""));
    if (!stillCurrent(token)) return;

    const cards = data.exams.map(exam => {
        const c = exam.submission_counts || {};
        const chips = [
            c.review ? badge("review", c.review) : "",
            c.graded ? badge("graded", c.graded) : "",
            c.finalized ? badge("finalized", c.finalized) : "",
            (c.queued || 0) + (c.processing || 0) ? badge("processing", (c.queued || 0) + (c.processing || 0)) : "",
            c.error ? badge("error", c.error) : ""
        ].join("");
        return `
            <a class="exam-card" href="#/exams/${exam.id}">
                <button type="button" class="ghost-btn danger card-delete" data-id="${exam.id}"
                    title="Delete exam" aria-label="Delete ${esc(exam.title)}">🗑</button>
                <h3>${esc(exam.title)}</h3>
                <div class="muted small">${esc(exam.subject || "No subject")} · ${exam.question_count} questions · ${fmt(exam.max_total)} marks</div>
                ${showAll ? `<div class="muted small">Teacher: ${esc(exam.owner_name)}</div>` : ""}
                <div class="counts">${exam.submission_total ? chips : '<span class="muted small">No answer sheets yet</span>'}</div>
            </a>`;
    }).join("");

    app.innerHTML = `
        <div class="page-head">
            <div>
                <h1>Exams</h1>
                <p>Set up an exam once, then upload your class's answer sheets.</p>
            </div>
            <div class="actions">
                ${state.me.role === "admin" ? `
                    <label class="small" style="margin:0;display:flex;gap:6px;align-items:center;font-weight:400">
                        <input type="checkbox" id="all-exams" ${showAll ? "checked" : ""}> Show all teachers' exams
                    </label>` : ""}
                <a class="primary-btn" href="#/exams/new">+ New exam</a>
            </div>
        </div>
        ${data.exams.length ? `<div class="exam-grid">${cards}</div>` : `
            <div class="empty">
                <h3>No exams yet</h3>
                <p>Create an exam with its questions, answer key and marking rubric.</p>
                <p style="margin-top:14px"><a class="primary-btn" href="#/exams/new">+ Create your first exam</a></p>
            </div>`}`;

    app.querySelectorAll(".card-delete").forEach(btn => btn.addEventListener("click", e => {
        e.preventDefault();
        e.stopPropagation();
        const exam = data.exams.find(x => x.id === Number(btn.dataset.id));
        deleteExam(exam, () => renderExams());
    }));

    const all = document.getElementById("all-exams");
    if (all) {
        all.addEventListener("change", () => {
            sessionStorage.setItem("allExams", all.checked ? "1" : "0");
            renderExams();
        });
    }
}


// ================================================================
// Exam editor (questions, answer keys, rubrics)
// ================================================================

function questionEditorHTML(q, index) {
    return `
        <div class="question-card" data-index="${index}">
            <div class="question-card-head">
                <h3>Question <input type="number" class="q-number" value="${esc(q.number)}" min="1" style="width:70px;display:inline-block;padding:4px 8px"></h3>
                <button type="button" class="ghost-btn danger q-remove">Remove</button>
            </div>
            <label>Question</label>
            <textarea class="q-question" rows="2" placeholder="e.g. Explain the CIA triad in information security.">${esc(q.question)}</textarea>
            <label>Answer key <span class="hint">(what a full-marks answer contains)</span></label>
            <textarea class="q-key" rows="3">${esc(q.answer_key)}</textarea>
            <label>Marking rubric <span class="hint">(one criterion per line, ending with its marks)</span></label>
            <textarea class="q-rubric" rows="3" placeholder="Definition of confidentiality - 1 mark&#10;Definition of integrity - 1 mark&#10;Definition of availability - 1 mark">${esc(q.rubric)}</textarea>
            <div class="rubric-preview"></div>
            <label>Maximum marks</label>
            <input type="number" class="q-max" min="0.5" step="0.5" value="${esc(q.max_marks)}" style="max-width:140px">
        </div>`;
}

function readQuestions(container) {
    return [...container.querySelectorAll(".question-card")].map(card => ({
        number: Number(card.querySelector(".q-number").value),
        question: card.querySelector(".q-question").value,
        answer_key: card.querySelector(".q-key").value,
        rubric: card.querySelector(".q-rubric").value,
        max_marks: Number(card.querySelector(".q-max").value)
    }));
}

function updateRubricPreviews(container) {
    container.querySelectorAll(".question-card").forEach(card => {
        const preview = card.querySelector(".rubric-preview");
        const rubric = card.querySelector(".q-rubric").value;
        const max = Number(card.querySelector(".q-max").value);
        if (!rubric.trim()) {
            preview.textContent = "";
            return;
        }
        const parsed = parseRubric(rubric);
        if (!parsed) {
            preview.className = "rubric-preview warn";
            preview.textContent = "Tip: end every line with its marks (e.g. \"Definition - 1 mark\") so each criterion's marks are enforced.";
            return;
        }
        const total = parsed.reduce((s, c) => s + c.marks, 0);
        if (Math.abs(total - max) > 1e-9) {
            preview.className = "rubric-preview warn";
            preview.textContent = `${parsed.length} criteria found, adding up to ${fmt(total)} marks, but maximum marks is ${fmt(max)}.`;
        } else {
            preview.className = "rubric-preview ok";
            preview.textContent = `✓ ${parsed.length} criteria found, adding up to ${fmt(total)} marks.`;
        }
    });
}

function mountQuestionEditor(container, questions) {
    const list = container.querySelector(".q-list");
    const render = qs => {
        list.innerHTML = qs.map(questionEditorHTML).join("");
        updateRubricPreviews(list);
    };
    render(questions.length ? questions : [{ number: 1, question: "", answer_key: "", rubric: "", max_marks: 1 }]);

    list.addEventListener("input", () => updateRubricPreviews(list));
    list.addEventListener("click", e => {
        if (!e.target.classList.contains("q-remove")) return;
        const qs = readQuestions(list);
        if (qs.length === 1) {
            toast("An exam needs at least one question.");
            return;
        }
        qs.splice(Number(e.target.closest(".question-card").dataset.index), 1);
        render(qs);
    });
    container.querySelector(".q-add").addEventListener("click", () => {
        const qs = readQuestions(list);
        const next = qs.reduce((m, q) => Math.max(m, q.number || 0), 0) + 1;
        qs.push({ number: next, question: "", answer_key: "", rubric: "", max_marks: 1 });
        render(qs);
        list.lastElementChild.querySelector(".q-question").focus();
    });
    return () => readQuestions(list);
}

function examFormHTML(exam) {
    return `
        <div class="form-row">
            <div>
                <label for="e-title">Exam title</label>
                <input id="e-title" type="text" maxlength="150" value="${esc(exam.title)}" placeholder="e.g. Cyber Security – Internal Test 1">
            </div>
            <div>
                <label for="e-subject">Subject / class <span class="hint">(optional)</span></label>
                <input id="e-subject" type="text" maxlength="100" value="${esc(exam.subject)}" placeholder="e.g. B.Sc CS – 3rd year">
            </div>
        </div>
        <h2 style="margin-top:22px">Questions</h2>
        <p class="muted">The AI grades strictly against your answer key and rubric. Clear rubrics give fairer marks.</p>
        <div class="q-list" style="margin-top:12px"></div>
        <button type="button" class="secondary-btn q-add">+ Add question</button>
        <div id="exam-error" class="form-error"></div>`;
}

async function renderExamEditor(examId, token = state.routeToken) {
    let exam = { title: "", subject: "", questions: [] };
    if (examId) {
        exam = (await api("GET", `/api/exams/${examId}`)).exam;
    }
    if (!stillCurrent(token)) return;
    app.innerHTML = `
        <div class="page-head">
            <div>
                <div class="breadcrumb"><a href="#/exams">← Exams</a></div>
                <h1>New exam</h1>
            </div>
        </div>
        <div class="card" id="exam-form">
            ${examFormHTML(exam)}
            <div class="actions" style="margin-top:18px">
                <button type="button" class="primary-btn" id="save-exam">Create exam</button>
                <a class="secondary-btn" href="#/exams">Cancel</a>
            </div>
        </div>`;

    const form = document.getElementById("exam-form");
    const getQuestions = mountQuestionEditor(form, exam.questions);
    document.getElementById("save-exam").addEventListener("click", async () => {
        try {
            const data = await api("POST", "/api/exams", {
                title: document.getElementById("e-title").value,
                subject: document.getElementById("e-subject").value,
                questions: getQuestions()
            });
            toast("Exam created. Now upload the answer sheets.", "good");
            location.hash = `#/exams/${data.exam.id}`;
        } catch (ex) {
            document.getElementById("exam-error").textContent = ex.message;
        }
    });
}


// ================================================================
// Exam page: answer sheets + questions
// ================================================================

async function renderExam(examId, tab, token = state.routeToken) {
    loading();
    const exam = (await api("GET", `/api/exams/${examId}`)).exam;
    if (!stillCurrent(token)) return;

    app.innerHTML = `
        <div class="page-head">
            <div>
                <div class="breadcrumb"><a href="#/exams">← Exams</a></div>
                <h1>${esc(exam.title)}</h1>
                <p>${esc(exam.subject || "")}${exam.subject ? " · " : ""}${exam.question_count} questions · ${fmt(exam.max_total)} marks
                ${exam.owner_id !== state.me.id ? ` · Teacher: ${esc(exam.owner_name)}` : ""}</p>
            </div>
            <div class="actions">
                <a class="secondary-btn" href="/api/exams/${exam.id}/export.csv" download>⬇ Download marks (CSV)</a>
                <button type="button" class="ghost-btn danger" id="delete-exam-top">🗑 Delete exam</button>
            </div>
        </div>
        <div class="tabs">
            <button class="tab ${tab === "sheets" ? "active" : ""}" data-tab="sheets">Answer sheets</button>
            <button class="tab ${tab === "questions" ? "active" : ""}" data-tab="questions">Questions & rubric</button>
        </div>
        <div id="tab-body"></div>`;

    document.getElementById("delete-exam-top").addEventListener("click",
        () => deleteExam(exam, () => { location.hash = "#/exams"; }));

    app.querySelectorAll(".tab").forEach(btn => btn.addEventListener("click", () => {
        location.hash = `#/exams/${exam.id}/${btn.dataset.tab}`;
    }));

    if (tab === "questions") return renderExamQuestions(exam);
    return renderSheets(exam);
}

function renderExamQuestions(exam) {
    const body = document.getElementById("tab-body");
    body.innerHTML = `
        <div class="card" id="exam-form">
            ${exam.submission_total ? `<div class="notice warn">This exam already has ${exam.submission_total} answer sheet(s).
                Saving changes does not change their marks. Use <strong>Re-grade all</strong> afterwards to apply the new rubric
                (finalized sheets are kept unless you choose otherwise).</div>` : ""}
            ${examFormHTML(exam)}
            <div class="actions" style="margin-top:18px">
                <button type="button" class="primary-btn" id="save-exam">Save changes</button>
                ${exam.submission_total ? `<button type="button" class="secondary-btn" id="regrade-all">Re-grade all</button>` : ""}
                <span style="flex:1"></span>
                <button type="button" class="ghost-btn danger" id="delete-exam">Delete exam</button>
            </div>
        </div>`;

    const form = document.getElementById("exam-form");
    const getQuestions = mountQuestionEditor(form, exam.questions);

    document.getElementById("save-exam").addEventListener("click", async () => {
        try {
            await api("PUT", `/api/exams/${exam.id}`, {
                title: document.getElementById("e-title").value,
                subject: document.getElementById("e-subject").value,
                questions: getQuestions()
            });
            toast("Exam saved.", "good");
            renderExam(exam.id, "questions");
        } catch (ex) {
            document.getElementById("exam-error").textContent = ex.message;
        }
    });

    const regrade = document.getElementById("regrade-all");
    if (regrade) regrade.addEventListener("click", () => regradeAll(exam));

    document.getElementById("delete-exam").addEventListener("click",
        () => deleteExam(exam, () => { location.hash = "#/exams"; }));
}

async function deleteExam(exam, afterDelete) {
    const count = exam.submission_total || 0;
    const yes = await confirmDialog("Delete this exam?",
        `"${exam.title}"${count ? ` and its ${count} answer sheet(s), scans and marks` : ""} will be permanently deleted. ` +
        "Download the marks (CSV) first if you still need them.",
        "Delete exam");
    if (!yes) return;
    try {
        await api("DELETE", `/api/exams/${exam.id}`);
        toast("Exam deleted.");
        afterDelete();
    } catch (ex) {
        toast(ex.message, "bad");
    }
}

async function regradeAll(exam) {
    const yes = await confirmDialog("Re-grade all answer sheets?",
        "Every answer sheet that is not finalized is graded again with the current questions and rubric. " +
        "Teacher changes on those sheets are replaced by new AI suggestions.", "Re-grade", false);
    if (!yes) return;
    try {
        const data = await api("POST", `/api/exams/${exam.id}/regrade`, {});
        toast(`${data.queued} answer sheet(s) queued for grading.`, "good");
        location.hash = `#/exams/${exam.id}/sheets`;
    } catch (ex) {
        toast(ex.message, "bad");
    }
}

function renderSheets(exam) {
    const body = document.getElementById("tab-body");
    const ui = { mode: "batch", files: [], filter: sessionStorage.getItem("sheetFilter") || "all", search: "" };

    body.innerHTML = `
        <div class="card">
            <h2>Upload answer sheets</h2>
            <div class="upload-modes" style="margin-top:12px">
                <button type="button" class="mode-btn" data-mode="batch">
                    <strong>Whole class</strong>
                    <span>One file per student (photo or PDF). The file name becomes the student's name, e.g. <em>Ravi_Kumar.pdf</em>.</span>
                </button>
                <button type="button" class="mode-btn" data-mode="single">
                    <strong>One student</strong>
                    <span>Several page photos or a PDF for one student.</span>
                </button>
            </div>
            <div id="single-fields" class="form-row hidden">
                <div><label for="u-name">Student name</label><input id="u-name" type="text" maxlength="120"></div>
                <div><label for="u-id">Roll number / ID <span class="hint">(optional)</span></label><input id="u-id" type="text" maxlength="60"></div>
            </div>
            <div class="dropzone" id="dropzone" tabindex="0">
                <strong>Drop files here or click to choose</strong>
                <span class="muted small">JPG, PNG, WEBP, TIFF or PDF</span>
                <input id="file-input" type="file" multiple accept=".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.pdf,image/*,application/pdf" hidden>
            </div>
            <div class="file-list" id="file-list"></div>
            <div class="actions" style="margin-top:14px">
                <button type="button" class="primary-btn" id="upload-btn" disabled>Upload and grade</button>
                <span id="upload-msg" class="muted small"></span>
            </div>
        </div>

        <div class="card">
            <div class="page-head" style="margin-bottom:8px">
                <div><h2>Answer sheets</h2></div>
                <div class="actions">
                    <button type="button" class="secondary-btn" id="regrade-all-2">Re-grade all</button>
                </div>
            </div>
            <div class="progress-wrap" id="progress-wrap"></div>
            <div class="filters">
                <input type="text" id="sheet-search" placeholder="Search student…">
                ${["all", "review", "graded", "finalized", "active", "error"].map(f => `
                    <button type="button" class="chip" data-filter="${f}">${{
                        all: "All", review: "Needs review", graded: "Ready to check",
                        finalized: "Finalized", active: "In queue", error: "Errors"
                    }[f]}</button>`).join("")}
            </div>
            <div class="table-wrap" id="sheet-table"><div class="loading-page"><span class="loader"></span></div></div>
        </div>`;

    // ---- upload
    const modeBtns = body.querySelectorAll(".mode-btn");
    const setMode = mode => {
        ui.mode = mode;
        modeBtns.forEach(b => b.classList.toggle("active", b.dataset.mode === mode));
        document.getElementById("single-fields").classList.toggle("hidden", mode !== "single");
        updateFiles();
    };
    modeBtns.forEach(b => b.addEventListener("click", () => setMode(b.dataset.mode)));

    const input = document.getElementById("file-input");
    const zone = document.getElementById("dropzone");
    const list = document.getElementById("file-list");
    const uploadBtn = document.getElementById("upload-btn");

    function updateFiles() {
        list.innerHTML = ui.files.length
            ? ui.files.map(f => `• ${esc(f.name)} <span class="muted">(${(f.size / 1048576).toFixed(1)} MB)</span>`).join("<br>")
            : "";
        uploadBtn.disabled = !ui.files.length;
        uploadBtn.textContent = ui.mode === "batch" && ui.files.length > 1
            ? `Upload ${ui.files.length} students and grade`
            : "Upload and grade";
    }
    const addFiles = files => {
        ui.files = [...ui.files, ...files];
        updateFiles();
    };
    zone.addEventListener("click", () => input.click());
    zone.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") input.click(); });
    input.addEventListener("change", () => { addFiles([...input.files]); input.value = ""; });
    zone.addEventListener("dragover", e => { e.preventDefault(); zone.classList.add("drag"); });
    zone.addEventListener("dragleave", () => zone.classList.remove("drag"));
    zone.addEventListener("drop", e => {
        e.preventDefault();
        zone.classList.remove("drag");
        addFiles([...e.dataTransfer.files]);
    });

    uploadBtn.addEventListener("click", async () => {
        const msg = document.getElementById("upload-msg");
        const form = new FormData();
        form.append("mode", ui.mode);
        if (ui.mode === "single") {
            const name = document.getElementById("u-name").value.trim();
            if (!name) {
                toast("Enter the student's name.", "bad");
                return;
            }
            form.append("student_name", name);
            form.append("student_id", document.getElementById("u-id").value.trim());
        }
        ui.files.forEach(f => form.append("files", f, f.name));

        uploadBtn.disabled = true;
        msg.innerHTML = `<span class="loader small"></span> Uploading…`;
        try {
            const data = await api("POST", `/api/exams/${exam.id}/submissions`, form);
            ui.files = [];
            updateFiles();
            document.getElementById("u-name").value = "";
            document.getElementById("u-id").value = "";
            msg.textContent = "";
            toast(`${data.created.length} answer sheet(s) added. Grading runs in the background.`, "good");
            if (data.errors.length) {
                toast(`Some files were skipped: ${data.errors.join(" ")}`, "bad");
            }
            loadTable();
        } catch (ex) {
            msg.textContent = "";
            toast(ex.message, "bad");
        } finally {
            uploadBtn.disabled = !ui.files.length;
        }
    });

    setMode("batch");

    // ---- table
    document.getElementById("regrade-all-2").addEventListener("click", () => regradeAll(exam));
    document.getElementById("sheet-search").addEventListener("input", e => {
        ui.search = e.target.value.toLowerCase();
        drawTable();
    });
    body.querySelectorAll(".chip").forEach(c => c.addEventListener("click", () => {
        ui.filter = c.dataset.filter;
        sessionStorage.setItem("sheetFilter", ui.filter);
        drawTable();
    }));

    let rows = [];
    let polling = null;

    const token = state.routeToken;
    async function loadTable() {
        if (!stillCurrent(token)) return;
        try {
            rows = (await api("GET", `/api/exams/${exam.id}/submissions`)).submissions;
        } catch (ex) {
            if (!stillCurrent(token)) return;
            document.getElementById("sheet-table").innerHTML = `<p class="form-error">${esc(ex.message)}</p>`;
            return;
        }
        if (!stillCurrent(token)) return;
        drawTable();
        const active = rows.some(r => r.status === "queued" || r.status === "processing");
        if (active && !polling) {
            polling = setTimer(loadTable, 4000);
        } else if (!active && polling) {
            clearInterval(polling);
            polling = null;
            refreshStatus();
        }
    }

    function drawTable() {
        body.querySelectorAll(".chip").forEach(c => c.classList.toggle("active", c.dataset.filter === ui.filter));

        const total = rows.length;
        const done = rows.filter(r => !["queued", "processing"].includes(r.status)).length;
        const finalized = rows.filter(r => r.status === "finalized").length;
        document.getElementById("progress-wrap").innerHTML = total ? `
            <div class="progress"><div style="width:${total ? (done / total) * 100 : 0}%"></div></div>
            <div class="progress-text">AI graded ${done} of ${total} · Finalized by teacher: ${finalized} of ${total}
            ${done < total ? ' · <span class="loader small"></span> grading in progress' : ""}</div>` : "";

        const visible = rows.filter(r => {
            if (ui.search && !(`${r.student_name} ${r.student_id}`.toLowerCase().includes(ui.search))) return false;
            if (ui.filter === "all") return true;
            if (ui.filter === "active") return r.status === "queued" || r.status === "processing";
            return r.status === ui.filter;
        });

        const table = document.getElementById("sheet-table");
        if (!total) {
            table.innerHTML = `<div class="empty"><h3>No answer sheets yet</h3><p>Upload your class's answer sheets above.</p></div>`;
            return;
        }
        if (!visible.length) {
            table.innerHTML = `<p class="muted" style="padding:14px">No answer sheets match this filter.</p>`;
            return;
        }

        table.innerHTML = `
            <table>
                <thead><tr>
                    <th>Student</th><th>Status</th><th>Pages</th><th>AI marks</th><th>Current marks</th><th>Flags</th><th></th>
                </tr></thead>
                <tbody>
                ${visible.map(r => `
                    <tr class="clickable" data-id="${r.id}" data-status="${esc(r.status)}">
                        <td><strong>${esc(r.student_name)}</strong>${r.student_id ? `<div class="muted small">${esc(r.student_id)}</div>` : ""}</td>
                        <td>${badge(r.status, r.status === "queued" && r.queue_position ? `#${r.queue_position}` : "")}
                            ${r.status === "error" ? `<div class="small" style="color:var(--red)">${esc(r.error)}</div>` : ""}</td>
                        <td class="num">${r.page_count}</td>
                        <td class="num">${r.ai_total === null ? "–" : `${fmt(r.ai_total)} / ${fmt(exam.max_total)}`}</td>
                        <td class="num"><strong>${r.current_total === null ? "–" : `${fmt(r.current_total)} / ${fmt(exam.max_total)}`}</strong></td>
                        <td>${r.review_count ? `<span class="badge review">⚠ ${r.review_count}</span>` : ""}</td>
                        <td style="text-align:right;white-space:nowrap">
                            <a class="ghost-btn" href="#/review/${r.id}">Open</a>
                            <button type="button" class="ghost-btn danger row-delete" title="Delete">✕</button>
                        </td>
                    </tr>`).join("")}
                </tbody>
            </table>`;

        table.querySelectorAll("tr.clickable").forEach(tr => {
            tr.addEventListener("click", async e => {
                if (e.target.closest(".row-delete")) {
                    e.stopPropagation();
                    const row = rows.find(r => r.id === Number(tr.dataset.id));
                    const yes = await confirmDialog("Delete answer sheet?",
                        `${row.student_name}'s scan and marks will be permanently deleted.`, "Delete");
                    if (!yes) return;
                    try {
                        await api("DELETE", `/api/submissions/${row.id}`);
                        toast("Answer sheet deleted.");
                        loadTable();
                    } catch (ex) {
                        toast(ex.message, "bad");
                    }
                    return;
                }
                if (e.target.closest("a")) return;
                location.hash = `#/review/${tr.dataset.id}`;
            });
        });
    }

    loadTable();
}


// ================================================================
// Review one student's answer sheet
// ================================================================

async function renderReview(submissionId, token = state.routeToken) {
    loading();
    const sub = (await api("GET", `/api/submissions/${submissionId}`)).submission;
    if (!stillCurrent(token)) return;
    const maxTotal = sub.questions.reduce((s, q) => s + q.max_marks, 0);
    const questionsByNumber = Object.fromEntries(sub.questions.map(q => [q.number, q]));
    const locked = sub.status === "finalized";
    const waiting = sub.status === "queued" || sub.status === "processing";

    const nav = `
        <div class="actions">
            ${sub.previous_id ? `<button type="button" class="secondary-btn" data-go="${sub.previous_id}">← Previous student</button>` : ""}
            ${sub.next_id ? `<button type="button" class="secondary-btn" data-go="${sub.next_id}">Next student →</button>` : ""}
        </div>`;

    const head = `
        <div class="page-head">
            <div>
                <div class="breadcrumb"><a href="#/exams/${sub.exam_id}">← ${esc(sub.exam_title)}</a></div>
                <h1>${esc(sub.student_name)} ${sub.student_id ? `<span class="muted" style="font-size:16px">· ${esc(sub.student_id)}</span>` : ""}</h1>
                <p>${badge(sub.status)} · ${sub.page_count} page(s)
                ${sub.ocr_engine ? ` · read by ${sub.ocr_engine === "vision" ? "AI vision" : "EasyOCR"} (${pct(sub.ocr_confidence)} legible)` : ""}
                · <button type="button" class="ghost-btn" id="rename-btn" style="padding:0 4px">Edit name</button></p>
            </div>
            ${nav}
        </div>`;

    const pages = Array.from({ length: sub.page_count }, (_, i) => i + 1);
    const scan = `
        <div class="scan-panel">
            <div class="scan-pages">
                ${pages.map(p => `<button type="button" class="secondary-btn ${p === 1 ? "active" : ""}" data-page="${p}">Page ${p}</button>`).join("")}
                <span class="muted small" style="align-self:center">Click the page to zoom</span>
            </div>
            <div class="scan-view" id="scan-view">
                <img id="scan-img" src="/api/submissions/${sub.id}/pages/1" alt="Answer sheet page 1">
            </div>
        </div>`;

    if (waiting || sub.status === "error") {
        app.innerHTML = `
            ${head}
            <div class="review-layout">
                ${scan}
                <div>
                    ${waiting ? `
                        <div class="notice"><span class="loader small"></span>
                            ${sub.status === "queued" ? `Waiting to be graded (position ${sub.queue_position || "?"} in the queue).` : "The AI is reading and grading this answer sheet…"}
                            This page refreshes by itself.</div>` : `
                        <div class="notice bad"><strong>Grading failed:</strong> ${esc(sub.error)}</div>
                        <button type="button" class="primary-btn" id="regrade-btn">Try again</button>`}
                </div>
            </div>`;
        wireCommon();
        if (waiting) {
            setTimer(async () => {
                try {
                    const fresh = (await api("GET", `/api/submissions/${submissionId}`)).submission;
                    if (stillCurrent(token) && (fresh.status !== sub.status || fresh.queue_position !== sub.queue_position)) {
                        renderReview(submissionId, token);
                    }
                } catch { /* keep waiting */ }
            }, 4000);
        }
        return;
    }

    const answerCards = sub.answers.map(a => {
        const q = questionsByNumber[a.question_number] || {};
        const criteria = (a.grading && a.grading.criteria) || [];
        const teacher = a.teacher_criteria;
        const criteriaHTML = criteria.length ? criteria.map((c, i) => {
            const value = teacher ? teacher[i] : c.awarded_marks;
            return `
                <div class="criterion">
                    <div class="criterion-name">${esc(c.name)}</div>
                    <div class="criterion-mark">
                        <input type="number" class="mark-input" min="0" max="${esc(c.max_marks)}" step="0.5"
                            value="${esc(fmt(value))}" data-ai="${esc(c.awarded_marks)}" data-max="${esc(c.max_marks)}"
                            ${locked ? "disabled" : ""} aria-label="Marks for ${esc(c.name)}">
                        <span class="of">/ ${fmt(c.max_marks)}</span>
                    </div>
                    <div class="criterion-evidence">${esc(c.evidence)}
                        <span class="ai-mark">· AI gave ${fmt(c.awarded_marks)}</span></div>
                </div>`;
        }).join("") : `
            <div class="criterion">
                <div class="criterion-name">Marks for this question</div>
                <div class="criterion-mark">
                    <input type="number" class="mark-input whole" min="0" max="${esc(a.max_marks)}" step="0.5"
                        value="${esc(fmt(a.final_score))}" data-ai="${esc(a.ai_score)}" data-max="${esc(a.max_marks)}" ${locked ? "disabled" : ""}>
                    <span class="of">/ ${fmt(a.max_marks)}</span>
                </div>
            </div>`;

        const flags = (a.flags || []).map(f => `<div class="flag">⚠ ${esc(f)}</div>`).join("");
        const missing = (a.grading.missing_concepts || []).length
            ? `<div class="ai-reason"><strong>Missing:</strong> ${a.grading.missing_concepts.map(esc).join(", ")}</div>` : "";
        const repairs = (a.repairs || []).length ? `
            <details class="more"><summary>Reading corrections (${a.repairs.length}): ${a.repairs.map(esc).join(", ")}</summary>
                <pre>${esc(a.original_text)}</pre></details>` : "";

        return `
            <div class="q-card ${a.manual_review ? "flagged" : ""}" data-q="${a.question_number}" data-max="${esc(a.max_marks)}">
                <div class="q-head">
                    <div><strong>Q${esc(a.question_number)}</strong>
                        ${a.manual_review ? `<span class="badge review">⚠ Check this</span>` : ""}
                        <span class="muted small">AI confidence ${pct(a.grading.confidence)}</span></div>
                    <div class="q-score"><span class="q-total">${fmt(a.final_score)}</span> <small>/ ${fmt(a.max_marks)}</small></div>
                </div>
                <div class="q-body">
                    <div class="q-text">${esc(q.question || "")}</div>
                    <div class="student-answer">${a.answer ? esc(a.answer) : '<span class="muted">No answer found for this question.</span>'}</div>
                    ${repairs}
                    ${flags}
                    <div style="margin-top:12px">${criteriaHTML}</div>
                    ${missing}
                    ${a.grading.reason ? `<div class="ai-reason"><strong>AI reasoning:</strong> ${esc(a.grading.reason)}</div>` : ""}
                </div>
            </div>`;
    }).join("");

    app.innerHTML = `
        ${head}
        ${locked ? `<div class="notice good">Finalized by ${esc(sub.finalized_by || "")} on ${esc(when(sub.finalized_at))}.
            Marks are locked; choose <strong>Reopen</strong> to change them.</div>` : ""}
        ${!locked && sub.review_count ? `<div class="notice warn">The AI flagged ${sub.review_count} question(s) for you to check. They are highlighted below.</div>` : ""}
        <div class="score-banner">
            <div><div class="label">Total</div><div class="big"><span id="grand-total">${fmt(sub.current_total)}</span> / ${fmt(maxTotal)}</div></div>
            <div><div class="label">AI suggested</div><div style="font-size:20px;font-weight:600">${fmt(sub.ai_total)} / ${fmt(maxTotal)}</div></div>
            <div><div class="label">Percentage</div><div style="font-size:20px;font-weight:600" id="grand-pct">${maxTotal ? Math.round(sub.current_total / maxTotal * 1000) / 10 : 0}%</div></div>
            ${locked ? "" : `<button type="button" class="success-btn" id="finalize-top">✓ Finalize${sub.next_id ? " & next" : ""}</button>`}
        </div>
        <div class="review-layout">
            ${scan}
            <div>
                ${answerCards}
                <details class="more card" style="padding:14px"><summary>Full transcription of the answer sheet</summary>
                    <pre>${esc(sub.ocr_text)}</pre></details>
                <div class="review-footer">
                    <label for="comment" style="margin-top:0">Teacher comment <span class="hint">(optional, included in the export)</span></label>
                    <textarea id="comment" rows="2" maxlength="4000" ${locked ? "disabled" : ""}>${esc(sub.teacher_comment)}</textarea>
                    <div class="actions" style="margin-top:12px">
                        ${locked ? `
                            <button type="button" class="secondary-btn" id="reopen-btn">Reopen to edit</button>` : `
                            <button type="button" class="success-btn" id="finalize-btn">✓ Finalize${sub.next_id ? " & next" : ""}</button>
                            <button type="button" class="secondary-btn" id="save-btn">Save draft</button>`}
                        <span style="flex:1"></span>
                        <button type="button" class="ghost-btn" id="print-btn">Print</button>
                        <button type="button" class="ghost-btn" id="regrade-btn">Re-grade with AI</button>
                    </div>
                </div>
            </div>
        </div>`;

    wireCommon();

    // ---- live totals
    const recalc = () => {
        let grand = 0;
        app.querySelectorAll(".q-card").forEach(card => {
            const max = Number(card.dataset.max);
            let sum = 0;
            card.querySelectorAll(".mark-input").forEach(input => {
                let v = Number(input.value);
                const m = Number(input.dataset.max);
                if (!Number.isFinite(v)) v = 0;
                v = Math.max(0, Math.min(m, v));
                sum += v;
                input.classList.toggle("changed", Math.abs(v - Number(input.dataset.ai)) > 1e-9);
            });
            sum = Math.min(max, sum);
            card.querySelector(".q-total").textContent = fmt(sum);
            grand += sum;
        });
        document.getElementById("grand-total").textContent = fmt(grand);
        document.getElementById("grand-pct").textContent = maxTotal ? `${Math.round(grand / maxTotal * 1000) / 10}%` : "0%";
    };
    app.querySelectorAll(".mark-input").forEach(input => {
        input.addEventListener("input", () => { state.reviewDirty = true; recalc(); });
        input.addEventListener("change", () => {
            const m = Number(input.dataset.max);
            let v = Number(input.value);
            if (!Number.isFinite(v) || input.value === "") v = 0;
            input.value = fmt(Math.max(0, Math.min(m, v)));
            recalc();
        });
    });
    recalc();
    const comment = document.getElementById("comment");
    comment.addEventListener("input", () => { state.reviewDirty = true; });

    const collect = action => ({
        action,
        teacher_comment: comment.value,
        answers: [...app.querySelectorAll(".q-card")].map(card => {
            const inputs = [...card.querySelectorAll(".mark-input")];
            if (inputs.length === 1 && inputs[0].classList.contains("whole")) {
                const v = Number(inputs[0].value);
                const ai = Number(inputs[0].dataset.ai);
                return { question_number: Number(card.dataset.q), score: Math.abs(v - ai) > 1e-9 ? v : null };
            }
            return { question_number: Number(card.dataset.q), criteria_marks: inputs.map(i => Number(i.value)) };
        })
    });

    async function send(action) {
        try {
            await api("PUT", `/api/submissions/${sub.id}/review`, collect(action));
            state.reviewDirty = false;
            return true;
        } catch (ex) {
            toast(ex.message, "bad");
            return false;
        }
    }

    const save = document.getElementById("save-btn");
    if (save) save.addEventListener("click", async () => {
        if (await send("save")) toast("Draft saved.", "good");
    });
    const finalizeNow = async () => {
        if (!(await send("finalize"))) return;
        toast(`${sub.student_name}: marks finalized.`, "good");
        location.hash = sub.next_id ? `#/review/${sub.next_id}` : `#/exams/${sub.exam_id}`;
    };
    ["finalize-btn", "finalize-top"].forEach(id => {
        const btn = document.getElementById(id);
        if (btn) btn.addEventListener("click", finalizeNow);
    });
    document.getElementById("print-btn").addEventListener("click", () => window.print());
    const reopen = document.getElementById("reopen-btn");
    if (reopen) reopen.addEventListener("click", async () => {
        try {
            await api("PUT", `/api/submissions/${sub.id}/review`, { action: "reopen" });
            renderReview(sub.id);
        } catch (ex) {
            toast(ex.message, "bad");
        }
    });

    function wireCommon() {
        // page switching & zoom
        app.querySelectorAll("[data-page]").forEach(btn => btn.addEventListener("click", () => {
            app.querySelectorAll("[data-page]").forEach(b => b.classList.toggle("active", b === btn));
            const img = document.getElementById("scan-img");
            img.src = `/api/submissions/${sub.id}/pages/${btn.dataset.page}`;
            img.alt = `Answer sheet page ${btn.dataset.page}`;
        }));
        const view = document.getElementById("scan-view");
        view.addEventListener("click", () => view.classList.toggle("zoomed"));

        // previous / next (save a draft first if something changed)
        app.querySelectorAll("[data-go]").forEach(btn => btn.addEventListener("click", async () => {
            if (state.reviewDirty && document.getElementById("save-btn")) {
                if (!(await send("save"))) return;
            }
            location.hash = `#/review/${btn.dataset.go}`;
        }));

        const regrade = document.getElementById("regrade-btn");
        if (regrade) regrade.addEventListener("click", async () => {
            if (sub.status !== "error") {
                const yes = await confirmDialog("Re-grade with AI?",
                    "The AI reads and grades this answer sheet again. Your changes to its marks are replaced.",
                    "Re-grade", false);
                if (!yes) return;
            }
            try {
                await api("POST", `/api/submissions/${sub.id}/regrade`, {});
                renderReview(sub.id);
            } catch (ex) {
                toast(ex.message, "bad");
            }
        });

        document.getElementById("rename-btn").addEventListener("click", () => renameStudent(sub));
    }
}

function renameStudent(sub) {
    const modal = document.getElementById("modal");
    document.getElementById("modal-title").textContent = "Student details";
    const text = document.getElementById("modal-text");
    text.innerHTML = `
        <label for="r-name" style="margin-top:0">Student name</label>
        <input id="r-name" type="text" maxlength="120" value="${esc(sub.student_name)}">
        <label for="r-id">Roll number / ID</label>
        <input id="r-id" type="text" maxlength="60" value="${esc(sub.student_id)}">`;
    const ok = document.getElementById("modal-ok");
    const cancel = document.getElementById("modal-cancel");
    ok.textContent = "Save";
    ok.className = "primary-btn";
    modal.classList.remove("hidden");
    const close = () => {
        modal.classList.add("hidden");
        text.textContent = "";
        ok.onclick = cancel.onclick = null;
    };
    cancel.onclick = close;
    ok.onclick = async () => {
        try {
            await api("PATCH", `/api/submissions/${sub.id}`, {
                student_name: document.getElementById("r-name").value,
                student_id: document.getElementById("r-id").value
            });
            close();
            renderReview(sub.id);
        } catch (ex) {
            toast(ex.message, "bad");
        }
    };
}


// ================================================================
// Teachers (admin)
// ================================================================

async function renderUsers(token = state.routeToken) {
    if (state.me.role !== "admin") {
        location.hash = "#/exams";
        return;
    }
    loading();
    const users = (await api("GET", "/api/users")).users;
    if (!stillCurrent(token)) return;

    app.innerHTML = `
        <div class="page-head">
            <div><h1>Teachers</h1><p>Create an account for each teacher. Teachers only see their own exams.</p></div>
        </div>
        <div class="card">
            <h2>Add a teacher</h2>
            <form id="user-form">
                <div class="form-row">
                    <div><label for="n-name">Full name</label><input id="n-name" type="text" required maxlength="80"></div>
                    <div><label for="n-user">Username <span class="hint">(short name or email)</span></label><input id="n-user" type="text" required minlength="3" maxlength="80" autocomplete="off"></div>
                </div>
                <div class="form-row">
                    <div><label for="n-pass">Temporary password <span class="hint">(8+ characters; they can change it)</span></label>
                        <input id="n-pass" type="text" required minlength="8" autocomplete="off"></div>
                    <div><label for="n-role">Role</label>
                        <select id="n-role"><option value="teacher">Teacher</option><option value="admin">Administrator</option></select></div>
                </div>
                <div id="user-error" class="form-error"></div>
                <div class="actions" style="margin-top:14px"><button class="primary-btn" type="submit">Add account</button></div>
            </form>
        </div>
        <div class="card">
            <h2>Accounts</h2>
            <div class="table-wrap" style="margin-top:10px">
                <table>
                    <thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Status</th><th></th></tr></thead>
                    <tbody>
                    ${users.map(u => `
                        <tr data-id="${u.id}">
                            <td><strong>${esc(u.display_name)}</strong>${u.id === state.me.id ? ' <span class="muted small">(you)</span>' : ""}</td>
                            <td>${esc(u.username)}</td>
                            <td>${u.role === "admin" ? '<span class="badge admin">Administrator</span>' : '<span class="badge">Teacher</span>'}</td>
                            <td>${u.active ? '<span class="badge finalized">Active</span>' : '<span class="badge off">Disabled</span>'}</td>
                            <td style="text-align:right;white-space:nowrap">
                                <button type="button" class="ghost-btn" data-act="password">Reset password</button>
                                ${u.id !== state.me.id ? `
                                    <button type="button" class="ghost-btn" data-act="role">${u.role === "admin" ? "Make teacher" : "Make admin"}</button>
                                    <button type="button" class="ghost-btn ${u.active ? "danger" : ""}" data-act="active">${u.active ? "Disable" : "Enable"}</button>` : ""}
                            </td>
                        </tr>`).join("")}
                    </tbody>
                </table>
            </div>
        </div>`;

    document.getElementById("user-form").addEventListener("submit", async e => {
        e.preventDefault();
        try {
            await api("POST", "/api/users", {
                display_name: document.getElementById("n-name").value,
                username: document.getElementById("n-user").value,
                password: document.getElementById("n-pass").value,
                role: document.getElementById("n-role").value
            });
            toast("Account created. Give the teacher their username and temporary password.", "good");
            renderUsers();
        } catch (ex) {
            document.getElementById("user-error").textContent = ex.message;
        }
    });

    app.querySelectorAll("[data-act]").forEach(btn => btn.addEventListener("click", async () => {
        const id = Number(btn.closest("tr").dataset.id);
        const u = users.find(x => x.id === id);
        try {
            if (btn.dataset.act === "role") {
                await api("PATCH", `/api/users/${id}`, { role: u.role === "admin" ? "teacher" : "admin" });
            } else if (btn.dataset.act === "active") {
                if (u.active && !(await confirmDialog("Disable account?",
                    `${u.display_name} will no longer be able to sign in. Their exams are kept.`, "Disable"))) return;
                await api("PATCH", `/api/users/${id}`, { active: !u.active });
            } else {
                const pass = Array.from(crypto.getRandomValues(new Uint8Array(9)), b => "abcdefghjkmnpqrstuvwxyz23456789"[b % 31]).join("");
                if (!(await confirmDialog("Reset password?",
                    `${u.display_name}'s new temporary password will be: ${pass}  — write it down before confirming.`, "Reset", false))) return;
                await api("PATCH", `/api/users/${id}`, { password: pass });
            }
            toast("Saved.", "good");
            renderUsers();
        } catch (ex) {
            toast(ex.message, "bad");
        }
    }));
}


// ================================================================
// Account
// ================================================================

function renderAccount() {
    app.innerHTML = `
        <div class="card narrow">
            <h2>Your account</h2>
            <p class="muted">${esc(state.me.display_name)} · ${esc(state.me.username)} ·
                ${state.me.role === "admin" ? "Administrator" : "Teacher"}</p>
            <form id="pw-form">
                <label for="p-cur">Current password</label>
                <input id="p-cur" type="password" required autocomplete="current-password">
                <label for="p-new">New password <span class="hint">(at least 8 characters)</span></label>
                <input id="p-new" type="password" required minlength="8" autocomplete="new-password">
                <label for="p-new2">Repeat new password</label>
                <input id="p-new2" type="password" required minlength="8" autocomplete="new-password">
                <div id="pw-error" class="form-error"></div>
                <button class="primary-btn block" type="submit">Change password</button>
            </form>
        </div>`;

    document.getElementById("pw-form").addEventListener("submit", async e => {
        e.preventDefault();
        const err = document.getElementById("pw-error");
        const next = document.getElementById("p-new").value;
        if (next !== document.getElementById("p-new2").value) {
            err.textContent = "The new passwords don't match.";
            return;
        }
        try {
            await api("POST", "/api/account/password", {
                current_password: document.getElementById("p-cur").value,
                new_password: next
            });
            e.target.reset();
            err.textContent = "";
            toast("Password changed.", "good");
        } catch (ex) {
            err.textContent = ex.message;
        }
    });
}


// ================================================================
// Start
// ================================================================

(async function boot() {
    try {
        const setup = await api("GET", "/api/setup");
        if (setup.needed) {
            location.hash = "#/setup";
            route();
            return;
        }
        const me = await api("GET", "/api/me", undefined, { allow401: true });
        state.me = me.user;
        state.csrf = me.csrf;
    } catch {
        state.me = null;
    }
    showHeader();
    if (!state.me && location.hash !== "#/login") {
        location.hash = "#/login";
        return; // hashchange triggers route()
    }
    if (state.me && ["#/login", "#/setup", ""].includes(location.hash)) {
        location.hash = "#/exams";
        return;
    }
    route();
})();
