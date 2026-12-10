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
    if (!response.ok) throw new Error("Could not reach the installer. Try again.");
    const data = await response.json();
    if (!data.ok) throw new Error(data.message || "This prompt is no longer active.");
  } catch (error) {
    notice(error.message);
    if (prompt.open) {
      const feedback = document.createElement("p");
      feedback.setAttribute("role", "alert");
      feedback.textContent = error.message;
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
  ctx.fillText("SideNeko · Pair this device", 36, 66);
  const code = current?.pairing?.code;
  ctx.font = code ? "bold 88px monospace" : "bold 38px sans-serif";
  ctx.fillText(code || "Waiting for Settings", 36, 184);
  ctx.font = "26px sans-serif";
  ctx.fillText("Privacy & Security › Developer Mode", 36, 260);
  ctx.fillText("Tap Pair with SideNeko", 36, 303);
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
    const { el, send } = form(content, "Sign in", () => {
      const value = { email: email.value.trim(), password: password.value };
      password.value = "";
      reply(value);
    });
    const email = field(el, "Apple Account", { type: "email", autocomplete: "off", value: q.email });
    const password = field(el, "Password", { type: "password", autocomplete: "off" });
    el.append(send);
  } else if (q.kind === "code") {
    const { el, send } = form(content, "Verify", () => {
      const value = code.value;
      code.value = "";
      reply(value);
    });
    const code = field(el, "6-digit verification code", {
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
    content.append(button(q.button || "Continue", () => {
      if (q.kind === "pairing") startPip();
      reply(true);
    }, true));
  }
  content.append(button(q.kind === "mobile" ? "取消" : "Cancel", () => reply(null)));
}

function render(state) {
  current = state;
  const tunnel = byId("tunnel");
  tunnel.dataset.state = checking || state.vpn === null ? "checking" : state.vpn ? "on" : "off";
  tunnel.textContent = { checking: "Checking tunnel…", on: "Tunnel connected", off: "Tunnel off" }[tunnel.dataset.state];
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
    const items = [node("h2", run.guide?.title || "Installation stopped"), node("p", run.error)];
    if (run.guide?.steps?.length) items.push(list(run.guide.steps));
    result.replaceChildren(...items);
  } else if (run.done) {
    result.replaceChildren(node("h2", run.done.title), node("p",
      "For the first install, open Settings › General › VPN & Device Management and trust your Apple Account, then open SideNeko."));
  }
  const key = state.question ? state.boot + ":" + state.question.id
    : state.pairing ? "pair:" + (state.pairing.code || "") : null;
  if (key !== shownPrompt) {
    shownPrompt = key;
    content.replaceChildren();
    if (state.question) {
      showQuestion(state.question);
    } else if (state.pairing) {
      byId("prompt-title").textContent = state.pairing.code ? "Enter this code in Settings" : "Waiting for Settings";
      if (state.pairing.code) {
        const code = node("p", state.pairing.code);
        code.className = "pair-code";
        content.append(code);
      }
      content.append(node("p", "Open Settings › Privacy & Security › Developer Mode › Pair with SideNeko."),
        button("Show Picture in Picture", startPip, true), button("Cancel", () => action("cancel")));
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
    byId("tunnel").textContent = "Reconnecting to a-Shell…";
    byId("tunnel").dataset.state = "checking";
    byId("install").disabled = true;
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
document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
poll();
