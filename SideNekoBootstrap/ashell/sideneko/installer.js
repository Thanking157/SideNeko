"use strict";

const byId = (id) => document.getElementById(id);
const prompt = byId("prompt");
const content = byId("prompt-content");
const video = byId("pair-video");
const canvas = byId("pair-canvas");
const ctx = canvas.getContext("2d");
let current;
let shownPrompt;
let sending = false;
let checking = false;
let pip = false;
let refresh;

if (canvas.captureStream) video.srcObject = canvas.captureStream(8);

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function button(text, handler, primary = false) {
  const el = node("button", text);
  el.type = "button";
  el.className = primary ? "primary" : "text-button";
  el.addEventListener("click", handler);
  return el;
}

function list(items) {
  const el = document.createElement("ol");
  el.append(...items.map((item) => node("li", item)));
  return el;
}

function notice(text) {
  byId("notice").textContent = text;
  byId("notice").hidden = !text;
}

async function action(name, args = {}) {
  if (sending) return;
  sending = true;
  notice("");
  try {
    const response = await fetch("api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: name, ...args }),
      cache: "no-store"
    });
    if (!response.ok) throw new Error("無法連到安裝器，請再試一次。");
    const data = await response.json();
    if (!data.ok) throw new Error(data.message || "這個提示已失效，請重新操作。");
  } catch (error) {
    const message = error instanceof TypeError || error instanceof SyntaxError
      ? "無法連到安裝器，請再試一次。"
      : error.message;
    notice(message);
    if (prompt.open) {
      const feedback = document.createElement("p");
      feedback.setAttribute("role", "alert");
      feedback.textContent = message;
      content.append(feedback);
    }
  } finally {
    sending = false;
    schedule(100);
  }
}

function drawPairing() {
  ctx.fillStyle = "#352116";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#ffe9ce";
  ctx.font = "bold 32px sans-serif";
  ctx.fillText("SideNeko · 配對這台裝置", 36, 66);
  const code = current?.pairing?.code;
  ctx.font = code ? "bold 88px monospace" : "bold 38px sans-serif";
  ctx.fillText(code || "正在等待「設定」回應", 36, 184);
  ctx.font = "26px sans-serif";
  ctx.fillText("隱私權與安全性 › 開發者模式", 36, 260);
  ctx.fillText("點「與 SideNeko 配對」", 36, 303);
}

function startPip() {
  if (!video.srcObject) return;
  pip = true;
  drawPairing();
  video.play().catch(() => {});
  if (video.webkitSupportsPresentationMode?.("picture-in-picture")) {
    video.webkitSetPresentationMode("picture-in-picture");
  } else {
    video.requestPictureInPicture?.().catch(() => {});
  }
}

function stopPip() {
  if (!pip) return;
  pip = false;
  if (video.webkitPresentationMode === "picture-in-picture") {
    video.webkitSetPresentationMode("inline");
  } else if (document.pictureInPictureElement === video) {
    document.exitPictureInPicture().catch(() => {});
  }
  video.pause();
}

video.addEventListener("webkitpresentationmodechanged", () => {
  if (pip && video.webkitPresentationMode === "fullscreen") {
    video.webkitSetPresentationMode("picture-in-picture");
  }
});
video.addEventListener("pause", () => {
  if (pip && (document.pictureInPictureElement === video ||
      video.webkitPresentationMode === "picture-in-picture")) video.play().catch(() => {});
});
setInterval(() => { if (pip) drawPairing(); }, 250);

function field(form, title, options) {
  const label = node("label", title);
  const input = Object.assign(document.createElement("input"), options, { required: true });
  label.append(input);
  form.append(label);
  return input;
}

function form(content, submitText, submit) {
  const el = document.createElement("form");
  const send = node("button", submitText);
  send.className = "primary";
  send.type = "submit";
  el.addEventListener("submit", (event) => {
    event.preventDefault();
    submit();
  });
  content.append(el);
  return { el, send };
}

function showQuestion(q) {
  const reply = (value) => action("answer", { id: q.id, value });
  byId("prompt-title").textContent = q.title;
  if (q.message) content.append(node("p", q.message));
  if (q.steps.length) content.append(list(q.steps));
  q.notes.forEach((note) => content.append(node("p", note)));
  if (q.kind === "signin") {
    const { el, send } = form(content, "登入", () => {
      const value = { email: email.value.trim(), password: password.value };
      password.value = "";
      reply(value);
    });
    const email = field(el, "Apple 帳號", { type: "email", autocomplete: "off", value: q.email });
    const password = field(el, "密碼", { type: "password", autocomplete: "off" });
    el.append(send);
  } else if (q.kind === "code") {
    const { el, send } = form(content, "驗證", () => {
      const value = code.value;
      code.value = "";
      reply(value);
    });
    const code = field(el, "六位數驗證碼", {
      type: "text", inputMode: "numeric", pattern: "[0-9]{6}", maxLength: 6, autocomplete: "one-time-code"
    });
    el.append(send);
    for (const option of q.options) {
      const [value, label] = option.split("\t");
      content.append(button(label || value, () => reply(value)));
    }
  } else if (q.kind === "choice") {
    q.options.forEach((option) => content.append(button(option, () => reply(option))));
  } else {
    content.append(button(q.button || "繼續", () => {
      if (q.kind === "pairing") startPip();
      reply(true);
    }, true));
  }
  content.append(button("取消", () => reply(null)));
}

function render(state) {
  current = state;
  const tunnel = byId("tunnel");
  tunnel.dataset.state = checking || state.vpn === null ? "checking" : state.vpn ? "on" : "off";
  tunnel.textContent = { checking: "正在檢查通道…", on: "通道已連線", off: "通道未連線" }[tunnel.dataset.state];
  byId("vpn-help").hidden = state.vpn !== false;
  byId("check").disabled = state.busy || checking;
  byId("install").disabled = state.busy || state.vpn !== true;
  byId("install-mobile").disabled = state.busy;

  const run = state.run;
  byId("run").hidden = !run.running;
  byId("stage").textContent = run.status;
  byId("progress").hidden = run.progress === null;
  byId("progress").value = run.progress || 0;
  byId("steps").replaceChildren(...run.steps.map((step) => {
    const item = node("li", step.title);
    item.dataset.state = step.state;
    return item;
  }));
  const result = byId("result");
  result.hidden = !run.error && !run.done;
  if (run.error) {
    const items = [node("h2", run.guide?.title || "安裝已停止"), node("p", run.error)];
    if (run.guide?.steps?.length) items.push(list(run.guide.steps));
    result.replaceChildren(...items);
  } else if (run.done) {
    result.replaceChildren(node("h2", run.done.title), node("p",
      "首次安裝後，請到「設定 › 一般 › VPN 與裝置管理」信任你的 Apple 帳號，再開啟 SideNeko。"));
  }
  const key = state.question ? state.boot + ":" + state.question.id
    : state.pairing ? "pair:" + (state.pairing.code || "") : null;
  if (key !== shownPrompt) {
    shownPrompt = key;
    content.replaceChildren();
    if (state.question) {
      showQuestion(state.question);
    } else if (state.pairing) {
      byId("prompt-title").textContent = state.pairing.code ? "請在「設定」輸入這組配對碼" : "正在等待「設定」回應";
      if (state.pairing.code) {
        const code = node("p", state.pairing.code);
        code.className = "pair-code";
        content.append(code);
      }
      content.append(node("p", "請開啟「設定 › 隱私權與安全性 › 開發者模式」，再點「與 SideNeko 配對」。"),
        button("顯示子母畫面", startPip, true), button("取消", () => action("cancel")));
    }
    if (key && !prompt.open) prompt.showModal();
    if (!key && prompt.open) prompt.close();
  }
  if (!run.running || (state.question && state.question.kind !== "pairing")) stopPip();
}

async function poll() {
  try {
    const response = await fetch("api/state", { cache: "no-store", signal: AbortSignal.timeout(4500) });
    if (!response.ok) throw new Error();
    render(await response.json());
  } catch {
    byId("tunnel").textContent = "正在重新連接 a-Shell…";
    byId("tunnel").dataset.state = "checking";
    byId("install").disabled = true;
    byId("install-mobile").disabled = true;
  }
  schedule(700);
}

function schedule(delay) {
  clearTimeout(refresh);
  refresh = setTimeout(poll, delay);
}

async function check() {
  if (checking || current?.busy) return;
  checking = true;
  if (current) render(current);
  await action("check");
  checking = false;
  schedule(100);
}

prompt.addEventListener("cancel", (event) => {
  event.preventDefault();
  if (current?.question) action("answer", { id: current.question.id, value: null });
  else action("cancel");
});
byId("install").addEventListener("click", () => action("install"));
byId("install-mobile").addEventListener("click", () => action("install-mobile"));
byId("check").addEventListener("click", check);
byId("cancel").addEventListener("click", () => action("cancel"));
byId("copy-log").addEventListener("click", async () => {
  const field = byId("diagnostics");
  const status = byId("log-status");
  try {
    const response = await fetch("api/diagnostics", { cache: "no-store" });
    if (!response.ok) throw new Error();
    field.value = await response.text() || "目前沒有除錯紀錄。";
  } catch {
    status.textContent = "無法讀取除錯紀錄，請重試。";
    return;
  }
  field.focus();
  field.select();
  try {
    if (document.execCommand("copy")) {
      status.textContent = "已複製。";
      return;
    }
  } catch {}
  status.textContent = "請長按文字手動複製。";
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
poll();
