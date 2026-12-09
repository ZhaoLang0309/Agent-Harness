"use strict";

const $ = (id) => document.getElementById(id);
const fragment = new URLSearchParams(location.hash.slice(1));
const desktopSurface = new URLSearchParams(location.search).get("surface") === "desktop";
if (desktopSurface) document.documentElement.dataset.surface = "desktop";
if (fragment.has("token")) {
  sessionStorage.setItem("harness-token", fragment.get("token"));
  history.replaceState(null, "", location.pathname + location.search);
}
const token = sessionStorage.getItem("harness-token") || "";
let selected = sessionStorage.getItem("harness-session");
let state = null, current = null, connected = false, submitting = false;
let messagesKey = "", currentKey = "", sessionsKey = "", networkError = false;
let followLatest = true;
let publishing = false;
let preferenceProfile = null, preferenceBusy = false, preferenceLoaded = false;
let modelSettingsOpen = false, savingModel = false;
const preferenceLabels = {numbered_steps: "Numbered steps", short_paragraphs: "Short paragraphs"};
const view = window.HarnessMessages;
const knowledgeView = window.HarnessKnowledge;
const activeStates = new Set(["running", "waiting_confirmation", "stopping"]);

async function api(path, data) {
  const file = data instanceof File;
  const response = await fetch(path, {
    method: data === undefined ? "GET" : "POST",
    headers: {"Authorization": `Bearer ${token}`, "Content-Type": file ? "application/octet-stream" : "application/json"},
    body: file ? data : data === undefined ? undefined : JSON.stringify(data),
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
  const records = current?.knowledge_turns || [];
  const structured = state.documents ? records.length > 0 : Boolean(state.knowledge);
  const key = JSON.stringify([selected, structured ? [records, state.knowledge?.fingerprint, current?.prior_chat] : messages, Boolean(run)]);
  if (key !== messagesKey) {
    messagesKey = key;
    changed = true;
    if (structured) {
      knowledgeView.render(records, state.knowledge?.fingerprint, $("history"));
      if (current?.prior_chat?.length) {
        const prior = document.createElement("div");
        view.renderThread(current.prior_chat, prior, "prior-chat");
        $("history").prepend(prior);
      }
    } else view.renderThread(messages, $("history"));
    if (!(structured ? records.length : messages.length) && !run) {
      const empty = document.createElement("div");
      empty.className = "empty";
      const eyebrow = document.createElement("span");
      eyebrow.className = "empty-eyebrow";
      eyebrow.textContent = "YOUR LOCAL WORKSPACE";
      const heading = document.createElement("h1");
      heading.textContent = "What are we working on?";
      const description = document.createElement("p");
      description.textContent = state.knowledge
        ? "Ask about local knowledge or follow up on an earlier answer. Open citations to read the exact passages."
        : state.mode === "demo"
        ? "Offline demo. Try “read README.md” to inspect a file, or “wait” to test stopping."
        : "Inspect files, work through a task, and review each operation before it runs.";
      if (desktopSurface) {
        heading.textContent = state.knowledge ? "Ask your knowledge base" : "Start a conversation";
        empty.append(heading, description);
      } else {
        empty.append(eyebrow, heading, description);
      }
      $("history").append(empty);
    }
  }
  const inHistory = state.knowledge && records.some(record => record.id === run?.id);
  const activeKey = JSON.stringify(run && run.status !== "completed" && !inHistory
    ? [run.id, run.status, state.knowledge ? [run.error, run.events] : [run.text, run.result?.messages]]
    : null);
  if (activeKey !== currentKey) {
    currentKey = activeKey;
    changed = true;
    const container = $("current-turn");
    if (state.knowledge) {
      const open = container.querySelector("details[open]")?.dataset.disclosure;
      container.replaceChildren();
      if (run && run.status !== "completed" && !inHistory) {
        const turn = knowledgeView.pending(run, activeStates.has(run.status));
        const details = turn.querySelector("details");
        if (details) details.open = details.dataset.disclosure === open;
        container.append(turn);
      }
      return changed;
    }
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

let hostingSubmissionBusy = false;
let uploadingDocument = false;
let changingHybrid = false;

function renderHybrid(available, enabled) {
  $("hybrid-setup").hidden = !available;
  if (!available) return false;
  const {blockers, job} = available;
  const busy = ["running", "cancelling"].includes(job?.status);
  const stages = {checking: "Checking model files…", downloading: "Downloading models…",
    verifying: "Verifying model files…", starting: "Starting the local models…", indexing: "Building and checking the index…"};
  const size = new Intl.NumberFormat(undefined, {maximumFractionDigits: 1, style: "unit",
    unit: "megabyte"}).format(available.missing_bytes / 1000000);
  write("hybrid-status", enabled ? "Hybrid search is enabled."
    : blockers.length ? blockers.join(" ")
    : job?.status === "cancelling" ? "Cancelling model setup…"
    : busy ? stages[job.stage] || "Preparing hybrid search…"
    : job?.status === "failed" ? job.error
    : job?.status === "cancelled" ? "Setup cancelled. Verified files are kept."
    : available.missing_bytes ? `${size} of model files to download.` : "Local model files are ready to check.");
  $("hybrid-enable").hidden = enabled || busy || Boolean(blockers.length);
  $("hybrid-enable").disabled = changingHybrid || state.documents?.job?.status === "processing";
  $("hybrid-enable").textContent = job?.status === "failed" || job?.status === "cancelled"
    ? "Retry hybrid setup" : "Enable hybrid search";
  $("hybrid-cancel").hidden = !busy;
  $("hybrid-cancel").disabled = changingHybrid || job?.status === "cancelling";
  const progress = $("hybrid-progress");
  progress.hidden = !busy || job?.stage !== "downloading" || !job?.total_bytes;
  if (!progress.hidden) {
    progress.max = job.total_bytes;
    progress.value = job.downloaded_bytes;
  }
  return busy;
}
let handoffItems = [], handoffItemsKey = "";

function renderHostingSubmission() {
  const submission = current?.hosting_submission;
  const pane = $("hosting-submission");
  pane.hidden = !submission;
  pane.dataset.status = submission?.status || "";
  pane.dataset.submissionId = submission?.submission_id || "";
  pane.dataset.attempt = submission?.attempt || "";
  write("hosting-submission-message", submission?.message || "");
  const preview = submission?.preview;
  const details = $("hosting-submission-preview");
  details.hidden = !preview;
  const previewKey = JSON.stringify(preview || null);
  if (previewKey !== details.dataset.key) {
    details.dataset.key = previewKey;
    details.replaceChildren();
    if (preview) {
      const labels = {purpose: "Purpose", responsible_contact: "Responsible contact",
        administrator_contact: "Administrator contact", device_parameters: "Device parameters", environment: "Environment"};
      const rows = [["Draft", preview.draft_id], ["Revision", preview.revision], ["Applying unit", preview.unit],
        ...Object.entries(preview.details).map(([name, value]) => [labels[name] || name, value])];
      for (const [name, value] of rows) {
        const label = document.createElement("dt"), item = document.createElement("dd");
        label.textContent = name;
        item.textContent = value;
        details.append(label, item);
      }
    }
  }
  for (const id of ["hosting-submit-confirm", "hosting-submit-cancel"]) {
    $(id).hidden = !submission?.confirmation_id;
    $(id).disabled = !connected || hostingSubmissionBusy;
  }
  $("hosting-receipt-check").hidden = submission?.status !== "unknown";
  $("hosting-receipt-check").disabled = !connected || hostingSubmissionBusy || Boolean(state.active);
}

function renderHostingHandoffs() {
  const preview = current?.handoff_preview;
  $("handoff-preview").hidden = !preview;
  $("handoff-send").hidden = !preview?.application_number;
  $("handoff-send").disabled = !connected;
  write("handoff-preview-details", preview?.application_number
    ? `${preview.application_number} → ${preview.recipient_name} (${preview.recipient}) · ${preview.note}`
    : "The handoff details are unavailable under your current access.");
  $("hosting-handoffs").hidden = !state.hosting_handoffs;
  const pending = handoffItems.filter(item => item.direction === "incoming" && item.status === "pending").length;
  write("hosting-handoff-summary", pending ? `Hosting handoffs · ${pending} incoming pending` : "Hosting handoffs");
  const key = JSON.stringify([handoffItems, connected]);
  if (key === handoffItemsKey) return;
  handoffItemsKey = key;
  const list = $("hosting-handoff-list");
  list.replaceChildren();
  if (!handoffItems.length) list.textContent = "No handoff invitations.";
  const statuses = {pending: "Pending", accepted: "Accepted", declined: "Declined"};
  for (const item of handoffItems) {
    const card = document.createElement("article");
    card.className = "hosting-handoff-card";
    card.dataset.handoffId = item.id;
    card.dataset.status = item.status;
    const title = document.createElement("strong");
    title.textContent = `${item.direction === "incoming" ? "Incoming" : "Outgoing"} · ${statuses[item.status]}`;
    card.append(title);
    const detail = document.createElement("p");
    detail.textContent = item.application_number
      ? `${item.application_number} · ${item.sender} → ${item.recipient} · Responsible: ${item.responsible}`
      : "Application details are unavailable under your current access.";
    card.append(detail);
    for (const value of [item.note, item.reason ? `Decline reason: ${item.reason}` : null]) {
      if (!value) continue;
      const text = document.createElement("p");
      text.textContent = value;
      card.append(text);
    }
    if (item.can_decline) {
      const actions = document.createElement("div");
      actions.className = "actions";
      const reason = document.createElement("input");
      reason.className = "handoff-reason";
      reason.setAttribute("aria-label", "Optional decline reason");
      reason.placeholder = "Optional decline reason";
      reason.maxLength = 300;
      actions.append(reason);
      const choices = item.can_accept ? [["accept", "Accept"], ["decline", "Decline"]] : [["decline", "Decline"]];
      for (const [decision, label] of choices) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = !connected;
        button.addEventListener("click", () => action(async () => {
          for (const control of actions.querySelectorAll("button")) control.disabled = true;
          try {
            await api(`/api/hosting-handoffs/${item.id}/decision`, {
              decision, reason: decision === "decline" ? reason.value.trim() || null : null,
            });
          } finally {
            handoffItemsKey = "";
            await refresh();
          }
        }));
        actions.append(button);
      }
      card.append(actions);
    }
    list.append(card);
  }
}

function render() {
  const setup = state.model_setup;
  const setupRequired = setup?.configured === false;
  const setupVisible = Boolean(setup?.managed && (setupRequired || modelSettingsOpen));
  $("model-setup").hidden = !setupVisible;
  $("model-settings").hidden = !(setup?.managed && setup.configured);
  $("model-settings").setAttribute("aria-expanded", String(setupVisible));
  $("model-setup-save").disabled = savingModel || Boolean(state.active) || state.experience_processing;
  $("model-setup-save").textContent = setupRequired ? "Save and start chatting" : "Save new key";
  if (setupVisible) write("model-setup-description", `Model: ${setup.model}`);
  $("thread-scroll").hidden = $("composer-area").hidden = setupRequired;
  const run = current?.run;
  renderHostingSubmission();
  renderHostingHandoffs();
  const caseNumber = current?.active_case_number;
  $("active-hosting-case").hidden = !caseNumber;
  write("active-hosting-case", caseNumber ? `Active case · ${current.active_case_service || ""} ${caseNumber}` : "");
  window.HarnessExperiences.renderHistory(current?.experience_history || []);
  const proposal = run?.pending?.name === "propose_preference" ? run.pending : null;
  $("preference-proposal").hidden = !proposal;
  if (proposal) write("preference-proposed-value", "Procedure format: " + preferenceLabels[proposal.arguments.procedure_format]);
  $("preference-confirm").disabled = $("preference-deny").disabled = !connected || preferenceBusy;
  write("preference-history", JSON.stringify(current?.preference_history || [], null, 2));
  const active = run && activeStates.has(run.status);
  const labels = {running: "Running", waiting_confirmation: "Waiting for confirmation", stopping: "Stopping…", completed: "Completed", cancelled: "Cancelled", error: "Failed"};
  write("status", !connected ? "Connection unavailable" : setupRequired ? "Model setup required" : state.experience_processing ? "Processing experience"
    : state.active && !active
    ? "Another conversation is running" : (labels[run?.status] || run?.status?.replaceAll("_", " ") || "Ready"));
  $("send").disabled = !connected || setupRequired || submitting || Boolean(state.active) || state.experience_processing;
  $("prompt").disabled = $("send").disabled;
  $("new-session").disabled = !connected || setupRequired || submitting;
  $("cancel").hidden = !active;
  $("cancel").disabled = !connected || run?.status === "stopping";
  write("mode", state.mode === "demo" ? "OFFLINE DEMO · no model API" : "LOCAL · live model");
  write("workspace", state.workspace);
  $("knowledge-mode-label").hidden = $("knowledge-mode-help").hidden = !state.knowledge;
  $("knowledge-library").hidden = !state.knowledge && !state.documents;
  $("document-import").hidden = !state.documents;
  const documentJob = state.documents?.job;
  const hybridBusy = renderHybrid(state.hybrid_setup, state.documents?.backend === "hybrid");
  $("document-import-button").disabled = uploadingDocument || hybridBusy || documentJob?.status === "processing";
  $("document-import-button").textContent = state.documents?.filename ? "Replace document" : "Import document";
  write("document-status", documentJob?.status === "processing" ? "Preparing document…"
    : documentJob?.status === "failed" ? documentJob.error
    : state.documents?.filename ? `Ready · ${state.documents.filename} · ${state.documents.backend === "hybrid" ? "Hybrid search" : "Keyword search"}` : "");
  $("saved-preferences").hidden = setupRequired || Boolean(state.read_only);
  $("work-experience").hidden = setupRequired || Boolean(state.read_only);
  write("knowledge-mode-help", knowledgeView.modes[$("knowledge-mode").value].help);
  $("knowledge-mode").disabled = $("prompt").disabled;
  $("publish-knowledge").hidden = !state.knowledge?.can_publish;
  $("publish-knowledge").disabled = !connected || publishing;
  write("publish-knowledge", publishing ? "Preparing local knowledge…" : "Publish local knowledge");
  if (state.knowledge) {
    write("assistant-title", "Knowledge assistant");
    write("assistant-subtitle", "Ask questions and inspect the evidence.");
    write("knowledge-version", `Current revision ${state.knowledge.fingerprint.slice(0, 12)} · ${state.knowledge.units} passages`);
    write("capability-note", `Local knowledge · ${state.knowledge.units} evidence units · read-only answers`);
    $("prompt").placeholder = "Ask about local knowledge or follow up…";
    document.querySelector(".composer-note").textContent = "Check the cited text and its conditions. Retrieval does not guarantee a supported answer.";
  }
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
  $("execution").hidden = !run || Boolean(state.knowledge);
  if (run && !state.knowledge) {
    const completedAttempts = run.events.filter((event) => event.kind === "run_finished");
    const modelSteps = completedAttempts.reduce((total, event) => total + event.model_calls, 0);
    const toolCalls = completedAttempts.reduce((total, event) => total + event.tool_calls, 0);
    const tool = run.events.findLast((event) => event.kind === "tool_started" || event.kind === "tool_finished");
    const activity = run.pending ? "Waiting for your permission"
      : run.status === "stopping" ? "Stopping and cleaning up…"
      : active ? tool?.kind === "tool_started" ? `Using ${tool.name}…` : "Generating a response…"
      : completedAttempts.length ? `${labels[run.status] || run.status.replaceAll("_", " ")} · ${modelSteps} model steps · ${toolCalls} tool calls`
      : labels[run.status] || run.status.replaceAll("_", " ");
    write("activity", activity);
    $("activity").classList.toggle("is-running", Boolean(active));
    write("events", run.events.map((event) => JSON.stringify(event)).join("\n"));
    $("diagnostics").hidden = !run.events.length;
    $("approval").hidden = !run.pending || run.pending.name === "propose_preference";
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
    if (state.model_setup?.configured === false) {
      connected = true;
      if (networkError) $("error").hidden = true;
      networkError = false;
      render();
      return;
    }
    if (!state.sessions.length) {
      const session = await api("/api/sessions", {});
      state.sessions.push(session);
    }
    if (!state.sessions.some((session) => session.id === selected)) choose(state.active?.session_id || state.sessions[0].id);
    const requested = selected;
    const session = await api(`/api/sessions/${requested}`);
    const items = state.hosting_handoffs ? await api("/api/hosting-handoffs") : [];
    if (selected !== requested) return;
    current = session;
    handoffItems = items;
    connected = true;
    if (networkError) $("error").hidden = true;
    networkError = false;
    render();
  } catch (error) {
    connected = false;
    networkError = true;
    showError(error);
    $("send").disabled = $("prompt").disabled = $("approve").disabled = $("deny").disabled = $("cancel").disabled = true;
    $("publish-knowledge").disabled = true;
    $("preference-confirm").disabled = $("preference-deny").disabled = true;
    $("status").textContent = "Connection unavailable · outcome unknown";
  }
}

$("model-settings").addEventListener("click", () => {
  modelSettingsOpen = !modelSettingsOpen;
  $("model-api-key").value = "";
  render();
  if (modelSettingsOpen) $("model-api-key").focus();
});
$("document-import").addEventListener("submit", event => {
  event.preventDefault();
  const input = $("document-file");
  const file = input.files[0];
  if (!connected || !file || uploadingDocument || state.documents?.job?.status === "processing") return;
  if (state.documents.filename && !window.confirm("Replace the active document? Existing citations remain in your conversations.")) return;
  const query = new URLSearchParams({filename: file.name, revision: state.knowledge?.fingerprint || ""});
  uploadingDocument = true;
  render();
  action(async () => {
    try {
      await api(`/api/knowledge/import?${query}`, file);
      input.value = "";
      await refresh();
    } finally {
      uploadingDocument = false;
      render();
    }
  });
});
async function changeHybrid(path, data) {
  if (!connected || changingHybrid) return;
  changingHybrid = true;
  render();
  await action(async () => {
    try {
      await api(path, data);
      await refresh();
    } finally {
      changingHybrid = false;
      render();
    }
  });
}
$("hybrid-enable").addEventListener("click", () => {
  const bytes = state.hybrid_setup?.missing_bytes;
  if (bytes === undefined) return;
  if (bytes > 0 && !window.confirm(`Download ${(bytes / 1000000).toFixed(1)} MB of local model files from ModelScope?`)) return;
  changeHybrid("/api/knowledge/hybrid/setup", {confirmed_bytes: bytes});
});
$("hybrid-cancel").addEventListener("click", () => {
  const job = state.hybrid_setup?.job;
  if (job) changeHybrid(`/api/knowledge/hybrid/setup/${job.id}/cancel`, {});
});
$("model-setup-form").addEventListener("submit", event => {
  event.preventDefault();
  if (!connected || savingModel) return;
  const input = $("model-api-key");
  savingModel = true;
  render();
  action(async () => {
    try {
      await api("/api/model/setup", {api_key: input.value});
      input.value = "";
      modelSettingsOpen = false;
      await refresh();
      if (!$("prompt").disabled) $("prompt").focus();
    } finally {
      savingModel = false;
      render();
    }
  });
});
$("new-session").addEventListener("click", () => action(async () => {
  choose((await api("/api/sessions", {})).id);
  await refresh();
  $("prompt").focus();
}));
$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  if (submitting || !connected || state.model_setup?.configured === false || state.active || state.experience_processing) return;
  const prompt = $("prompt").value;
  if (!prompt.trim()) return;
  submitting = true;
  followLatest = true;
  render();
  action(async () => {
    try {
      await api(`/api/sessions/${selected}/runs`, state.knowledge
        ? {prompt, knowledge_mode: $("knowledge-mode").value} : {prompt});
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
for (const [id, allowed] of [["hosting-submit-confirm", true], ["hosting-submit-cancel", false]]) {
  $(id).addEventListener("click", () => action(async () => {
    const approval_id = current?.hosting_submission?.confirmation_id;
    if (!approval_id || hostingSubmissionBusy) return;
    hostingSubmissionBusy = true;
    renderHostingSubmission();
    try {
      await api(`/api/sessions/${selected}/hosting-confirmation`, {approval_id, allowed});
    } finally {
      hostingSubmissionBusy = false;
      await refresh();
    }
  }));
}
$("hosting-receipt-check").addEventListener("click", () => {
  const identifier = current?.hosting_submission?.submission_id;
  if (!identifier) return;
  $("prompt").value = `查询提交回执 ${identifier}`;
  $("composer").requestSubmit();
});
$("handoff-send").addEventListener("click", () => action(async () => {
  const preview_id = current?.handoff_preview?.id;
  if (!preview_id) return;
  $("handoff-send").disabled = true;
  try {
    await api(`/api/sessions/${selected}/handoff-confirmation`, {preview_id});
  } finally {
    await refresh();
  }
}));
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
window.HarnessExperiences.init(api);

async function loadPreferences() {
  preferenceProfile = await api("/api/preferences");
  write("preference-current", (preferenceLabels[preferenceProfile.procedure_format] || "No saved preference")
    + (preferenceProfile.updated_at ? " · Updated " + new Date(preferenceProfile.updated_at).toLocaleString() : "")
    + (preferenceProfile.origin ? (preferenceProfile.origin === "management"
      ? " · Edited in settings" : " · Saved from chat") : ""));
  if (!preferenceLoaded && preferenceProfile.procedure_format) $("procedure-format").value = preferenceProfile.procedure_format;
  preferenceLoaded = true;
}
$("saved-preferences").addEventListener("toggle", () => {
  if ($("saved-preferences").open) {
    preferenceLoaded = false;
    action(loadPreferences);
  }
});
for (const [id, remove] of [["preference-save", false], ["preference-delete", true]]) {
  $(id).addEventListener("click", () => action(async () => {
    if (!preferenceProfile || preferenceBusy) return;
    preferenceBusy = true;
    $("preference-save").disabled = $("preference-delete").disabled = true;
    write("preference-feedback", "");
    try {
      await api("/api/preferences", {
        procedure_format: remove ? null : $("procedure-format").value,
        revision: preferenceProfile.revision, operation_id: crypto.randomUUID(),
      });
      write("preference-feedback", remove ? "Preference deleted." : "Preference saved.");
    } finally {
      preferenceBusy = false;
      $("preference-save").disabled = $("preference-delete").disabled = false;
      await loadPreferences();
    }
  }));
}
for (const [id, allowed] of [["preference-confirm", true], ["preference-deny", false]]) {
  $(id).addEventListener("click", () => action(async () => {
    const run = current?.run;
    if (preferenceBusy || run?.pending?.name !== "propose_preference") return;
    preferenceBusy = true;
    render();
    write("preference-feedback", "");
    try {
      await api(`/api/runs/${run.id}/approve`, {approval_id: run.pending.id, allowed});
      write("preference-feedback", allowed ? "Preference saved." : "Preference was not saved.");
      await loadPreferences();
    } finally {
      preferenceBusy = false;
      await refresh();
    }
  }));
}


$("knowledge-mode").addEventListener("change", () => {
  write("knowledge-mode-help", knowledgeView.modes[$("knowledge-mode").value].help);
});

$("publish-knowledge").addEventListener("click", async () => {
  const previousRevision = state.knowledge.fingerprint;
  publishing = true;
  $("publish-status").hidden = false;
  write("publish-status", "Validating sources and preparing the index…");
  render();
  try {
    const {revision} = await api("/api/knowledge/publish", {});
    await refresh();
    write("publish-status", revision === previousRevision ? "Already up to date." : `Published revision ${revision.slice(0, 12)}.`);
  } catch (error) {
    write("publish-status", error.message);
  } finally {
    publishing = false;
    render();
  }
});
