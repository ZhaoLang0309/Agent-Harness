"use strict";

const $ = (id) => document.getElementById(id);
const fragment = new URLSearchParams(location.hash.slice(1));
if (fragment.has("token")) {
  sessionStorage.setItem("harness-token", fragment.get("token"));
  history.replaceState(null, "", location.pathname);
}
const token = sessionStorage.getItem("harness-token") || "";
let selected = sessionStorage.getItem("harness-session");
let state = null, current = null, connected = false, submitting = false;
let messagesKey = "", currentKey = "", sessionsKey = "", networkError = false;
let followLatest = true;
const view = window.HarnessMessages;
const activeStates = new Set(["running", "waiting_confirmation", "stopping"]);

async function api(path, data) {
  const response = await fetch(path, {
    method: data === undefined ? "GET" : "POST",
    headers: {"Authorization": `Bearer ${token}`, "Content-Type": "application/json"},
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
  return result;
}

function showError(error) {
  $("error").textContent = error.message;
  $("error").hidden = false;
}

async function action(operation) {
  $("error").hidden = true;
  try { await operation(); }
  catch (error) { showError(error); }
}

function choose(id) {
  selected = id;
  sessionStorage.setItem("harness-session", id);
  current = null;
  messagesKey = currentKey = "";
  followLatest = true;
}

function write(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

function updateScroll(changed) {
  if (!changed) return;
  requestAnimationFrame(() => {
    const scroller = $("thread-scroll");
    if (followLatest) scroller.scrollTop = scroller.scrollHeight;
    $("jump-latest").hidden = followLatest || scroller.scrollHeight <= scroller.clientHeight + 80;
  });
}

function renderMessages(messages, run) {
  let changed = false;
  const key = JSON.stringify([messages, Boolean(run)]);
  if (key !== messagesKey) {
    messagesKey = key;
    changed = true;
    view.renderThread(messages, $("history"));
    if (!messages.length && !run) {
      const empty = document.createElement("div");
      empty.className = "empty";
      const eyebrow = document.createElement("span");
      eyebrow.className = "empty-eyebrow";
      eyebrow.textContent = "YOUR LOCAL WORKSPACE";
      const heading = document.createElement("h1");
      heading.textContent = "What are we working on?";
      const description = document.createElement("p");
      description.textContent = state.mode === "demo"
        ? "Offline demo. Try “read README.md” to inspect a file, or “wait” to test stopping."
        : "Inspect files, work through a task, and review each operation before it runs.";
      empty.append(eyebrow, heading, description);
      $("history").append(empty);
    }
  }
  const activeKey = JSON.stringify(run ? [run.id, run.status, run.prompt, run.text, run.result?.messages] : null);
  if (activeKey !== currentKey) {
    currentKey = activeKey;
    changed = true;
    const container = $("current-turn");
    container.replaceChildren();
    if (run && run.status !== "completed") {
      let pendingText = run.text;
      if (run.result?.messages?.length) {
        const messages = run.result.messages;
        const index = messages.findLastIndex((message) => message.role === "user" && message.content === run.prompt);
        const turn = index >= 0 ? messages.slice(index) : [];
        view.renderThread(turn, container, run.id);
        const committedText = turn.filter((message) => message.role === "assistant").map((message) => message.content || "").join("");
        if (pendingText.startsWith(committedText)) pendingText = pendingText.slice(committedText.length);
      }
      if (!container.children.length) container.append(view.createMessage("user", run.prompt));
      if (pendingText) container.append(view.createMessage("assistant", pendingText, true));
    }
  }
  return changed;
}

function render() {
  const run = current?.run;
  const active = run && activeStates.has(run.status);
  const labels = {running: "Running", waiting_confirmation: "Waiting for confirmation", stopping: "Stopping…", completed: "Completed", cancelled: "Cancelled", error: "Failed"};
  write("status", !connected ? "Connection unavailable" : state.active && !active
    ? "Another conversation is running" : (labels[run?.status] || run?.status?.replaceAll("_", " ") || "Ready"));
  $("send").disabled = !connected || submitting || Boolean(state.active);
  $("prompt").disabled = !connected || submitting || Boolean(state.active);
  $("new-session").disabled = !connected || submitting;
  $("cancel").hidden = !active;
  $("cancel").disabled = !connected || run?.status === "stopping";
  write("mode", state.mode === "demo" ? "OFFLINE DEMO · no model API" : "LOCAL · live model");
  write("workspace", state.workspace);
  const navKey = JSON.stringify([state.sessions, selected, state.active?.session_id]);
  if (navKey !== sessionsKey) {
    sessionsKey = navKey;
    $("sessions").replaceChildren();
    for (const session of state.sessions) {
      const button = document.createElement("button");
      button.textContent = session.title + (state.active?.session_id === session.id ? " · active" : "");
      button.setAttribute("aria-current", String(session.id === selected));
      button.addEventListener("click", () => action(async () => { choose(session.id); await refresh(); }));
      $("sessions").append(button);
    }
  }
  const changed = renderMessages(current?.messages || [], run);
  $("execution").hidden = !run;
  if (run) {
    const finished = run.events.findLast((event) => event.kind === "run_finished");
    const tool = run.events.findLast((event) => event.kind === "tool_started" || event.kind === "tool_finished");
    const activity = run.pending ? "Waiting for your permission"
      : run.status === "stopping" ? "Stopping and cleaning up…"
      : active ? tool?.kind === "tool_started" ? `Using ${tool.name}…` : "Generating a response…"
      : finished ? `${labels[run.status] || run.status.replaceAll("_", " ")} · ${finished.model_calls} model steps · ${finished.tool_calls} tool calls`
      : labels[run.status] || run.status.replaceAll("_", " ");
    write("activity", activity);
    $("activity").classList.toggle("is-running", Boolean(active));
    write("events", run.events.map((event) => JSON.stringify(event)).join("\n"));
    $("diagnostics").hidden = !run.events.length;
    $("approval").hidden = !run.pending;
    write("request", run.pending ? `${run.pending.name}\n${JSON.stringify(run.pending.arguments, null, 2)}` : "");
    $("approve").disabled = $("deny").disabled = !connected || !run.pending;
    const outcome = run.error || (!active && run.status !== "completed"
      ? "This turn did not complete. Previously saved conversation history is unchanged." : "");
    write("outcome", outcome);
    $("outcome").hidden = !outcome;
  }
  updateScroll(changed);
}

async function refresh() {
  try {
    state = await api("/api/state");
    if (!state.sessions.length) {
      const session = await api("/api/sessions", {});
      state.sessions.push(session);
    }
    if (!state.sessions.some((session) => session.id === selected)) choose(state.active?.session_id || state.sessions[0].id);
    const requested = selected;
    const session = await api(`/api/sessions/${requested}`);
    if (selected !== requested) return;
    current = session;
    connected = true;
    if (networkError) $("error").hidden = true;
    networkError = false;
    render();
  } catch (error) {
    connected = false;
    networkError = true;
    showError(error);
    $("send").disabled = $("prompt").disabled = $("approve").disabled = $("deny").disabled = $("cancel").disabled = true;
    $("status").textContent = "Connection unavailable · outcome unknown";
  }
}

$("new-session").addEventListener("click", () => action(async () => {
  choose((await api("/api/sessions", {})).id);
  await refresh();
  $("prompt").focus();
}));
$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  if (submitting || !connected || state.active) return;
  const prompt = $("prompt").value;
  if (!prompt.trim()) return;
  submitting = true;
  followLatest = true;
  render();
  action(async () => {
    try {
      await api(`/api/sessions/${selected}/runs`, {prompt});
      $("prompt").value = "";
    } finally {
      submitting = false;
      await refresh();
    }
  });
});
for (const [id, allowed] of [["approve", true], ["deny", false]]) {
  $(id).addEventListener("click", () => action(async () => {
    const run = current?.run;
    if (!run?.pending) return;
    const approval_id = run.pending.id;
    $("approve").disabled = $("deny").disabled = true;
    await api(`/api/runs/${run.id}/approve`, {approval_id, allowed});
    await refresh();
  }));
}
$("cancel").addEventListener("click", () => action(async () => {
  $("cancel").disabled = true;
  await api(`/api/runs/${current.run.id}/cancel`, {});
  await refresh();
}));

$("prompt").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
});
$("thread-scroll").addEventListener("scroll", () => {
  const scroller = $("thread-scroll");
  followLatest = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80;
  $("jump-latest").hidden = followLatest;
}, {passive: true});
$("jump-latest").addEventListener("click", () => {
  followLatest = true;
  updateScroll(true);
});

async function poll() {
  await refresh();
  setTimeout(poll, 700);
}
poll();
