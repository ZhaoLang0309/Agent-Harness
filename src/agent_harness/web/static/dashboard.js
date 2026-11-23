"use strict";

const $ = id => document.getElementById(id);
const labels = {implemented: "Implemented", development: "In development", planned: "Planned"};
const sections = [["overview", "Overview"], ["architecture", "Architecture"], ["modules", "Modules"], ["walkthrough", "Walkthroughs"], ["evaluation", "Evaluation"], ["roadmap", "Roadmap"]];
let data, selectedFlow = "tool", selectedStep = 0, diagramView = "business", timer = null;
const fragment = new URLSearchParams(location.hash.slice(1));
if (fragment.has("token")) {
  sessionStorage.setItem("harness-dashboard-token", fragment.get("token"));
  history.replaceState(null, "", location.pathname + "#overview");
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function group(...nodes) { const node = el("div"); node.append(...nodes); return node; }
function link(text, hash, className) { const node = el("a", text, className); node.href = "#" + hash; return node; }
function badge(status) { return el("span", labels[status], "badge " + status); }
function heading(title, subtitle) {
  const head = el("div", null, "page-head");
  head.append(el("span", "ENGINEERING ATLAS / " + title.toUpperCase(), "eyebrow"), el("h1", title), el("p", subtitle, "muted"));
  return head;
}
function section(title, action) {
  const node = el("div", null, "section-heading"); node.append(el("h2", title));
  if (action) node.append(link(action[0], action[1]));
  return node;
}
function notice(text) { return el("div", text, "notice"); }
function list(items) { const ul = el("ul", null, "facts"); items.forEach(text => ul.append(el("li", text))); return ul; }
function panel(title, ...children) { const node = el("section", null, "panel"); node.append(el("h2", title), ...children); return node; }
function moduleCard(module) {
  const node = link("", "module/" + module.id, "card" + (module.status === "planned" ? " plan-card" : ""));
  node.append(badge(module.status), el("h3", module.name), el("p", module.description, "description"), el("span", module.layer + "  ↗", "caption"));
  return node;
}
function cards(modules) { const node = el("div", null, "cards"); modules.forEach(m => node.append(moduleCard(m))); return node; }
function metric(title, value, caption) { const node = el("div", null, "card"); node.append(el("div", title, "metric-label"), el("div", value, "metric"), el("div", caption, "caption")); return node; }
function button(text, action, className) { const node = el("button", text, className); node.type = "button"; node.addEventListener("click", action); return node; }
function select(items, value, action, label) {
  const node = el("select"); node.setAttribute("aria-label", label);
  items.forEach(([key, text]) => { const option = el("option", text); option.value = key; node.append(option); });
  node.value = value; node.addEventListener("change", () => action(node.value)); return node;
}
function overview(root) {
  root.append(heading("Agent Harness", "Explore the current architecture, understand the boundaries, and follow the evidence behind each decision."));
  const summary = el("div", null, "cards");
  summary.append(metric("COMMITTED BASELINE", data.revision.slice(0, 7), "Git revision · versioned implementation"),
    metric("DELIVERED MODULES", String(data.modules.filter(m => m.status === "implemented").length), "Within the selected commit"),
    metric("RAG nDCG@8", (data.evidence.default_replay?.ndcg_at_8 ?? data.evidence.metrics[0].after).toFixed(4), "Local retrieval replay · 59 answerable cases"),
    metric("OFFLINE TEST RECORD", data.evidence.tests.development === null ? String(data.evidence.tests.committed) : `${data.evidence.tests.committed} / ${data.evidence.tests.development}`, data.evidence.tests.development === null ? `Committed verification record · ${data.evidence.tests.committed_date}` : `Commit record / development record (${data.evidence.tests.development_date})`));
  root.append(summary, notice("The selected Git commit defines the delivered implementation. Planned capabilities remain separate. Simulations explain the design and never execute models or tools."));
  root.append(section("The execution architecture", ["Explore the full architecture", "architecture"]));
  const architectural = panel("A shared runtime, clear ownership", el("p", "Applications assemble dependencies. The runtime advances one model–tool loop. Context, permission and persistence retain their own boundaries.", "muted"));
  architectural.append(flowNodes(data.flows[0], false)); root.append(architectural);
  root.append(section("Current modules", ["Browse all modules", "modules"]), cards(data.modules.filter(m => m.status === "implemented")));
  const previews = data.modules.filter(m => m.status === "development");
  if (previews.length) root.append(section("Development previews"), cards(previews));
}
function flowNodes(flow, interactive) {
  const node = el("div", null, "flow");
  flow.steps.forEach((step, index) => {
    const module = data.modules.find(m => m.id === step.module);
    const item = interactive ? button("", () => { selectedStep = index; render(); }, "node" + (selectedStep === index ? " active" : "")) : link("", "module/" + module.id, "node");
    item.append(el("span", String(index + 1).padStart(2, "0")), el("strong", interactive ? step.title : module.name));
    node.append(item); if (index < flow.steps.length - 1) node.append(el("span", "→", "arrow"));
  }); return node;
}
function flowPicker() { return select(data.flows.map(f => [f.id, f.name]), selectedFlow, value => { stop(); selectedFlow = value; selectedStep = 0; if (location.hash.startsWith("#walkthrough")) history.replaceState(null, "", "#walkthrough/" + value); render(); }, "Scenario"); }
function architecture(root) {
  root.append(heading("Architecture", "Follow business intent, data movement and control decisions through the same implemented boundaries."));
  const toolbar = el("div", null, "toolbar"); toolbar.append(flowPicker());
  for (const [key, name] of [["business", "Business flow"], ["data", "Data flow"], ["control", "Control flow"]]) {
    const tab = button(name, () => { diagramView = key; render(); }, "tab" + (diagramView === key ? " active" : ""));
    tab.setAttribute("aria-pressed", String(diagramView === key)); toolbar.append(tab);
  }
  const flow = data.flows.find(f => f.id === selectedFlow), step = flow.steps[selectedStep], module = data.modules.find(m => m.id === step.module);
  root.append(toolbar, notice(flow.kind + ". " + flow.description), flowNodes(flow, true));
  const details = panel(step.title, badge(module.status), el("p", diagramView === "business" ? module.purpose : diagramView === "data" ? step.input + " → " + step.output : step.action), link("Explore " + module.name + " ↗", "module/" + module.id, "small"));
  root.append(details, section("Planned capabilities · outside the current execution path"), cards(data.modules.filter(m => m.status === "planned")));
}
function modules(root) {
  root.append(heading("Modules", "Responsibilities, components, parameters and design decisions, organized by capability."));
  const toolbar = el("div", null, "toolbar"), grid = el("div", null, "cards");
  const filter = value => { const matches = data.modules.filter(m => value === "all" || m.status === value); grid.replaceChildren(...matches.map(moduleCard)); if (!matches.length) grid.append(el("p", "No modules in this status for the selected commit.", "muted")); };
  toolbar.append(select([["all", "All modules"], ...Object.entries(labels)], "all", filter, "Filter modules by status"));
  filter("all"); root.append(toolbar, grid);
}
function modulePage(root, id) {
  const module = data.modules.find(m => m.id === id);
  if (!module) { root.append(heading("Module not found", "Choose a module from the navigation.")); return; }
  root.append(heading(module.name, module.description), badge(module.status), el("p", module.purpose, "muted"));
  if (module.status === "planned") { root.append(notice("This capability is planned. No implementation, parameters or measured results are claimed."), panel("Scope", list(module.limits))); return; }
  if (module.status === "development") root.append(notice("Development preview: this implementation has not been included in the selected Git commit."));
  const split = el("div", null, "split"), left = el("div", null, "stack"), right = el("div", null, "stack");
  left.append(panel("Components & responsibility", list(module.components)), panel("Design decisions", list(module.decisions)), panel("Limits & verification boundaries", list(module.limits)));
  const table = el("table", null, "parameter-table"), tr = el("tr"); ["Parameter", "Value", "Scope"].forEach(t => tr.append(el("th", t))); const thead = el("thead"); thead.append(tr); table.append(thead);
  const tbody = el("tbody"); module.parameters.forEach(row => { const tr = el("tr"); row.forEach(text => tr.append(el("td", text))); tbody.append(tr); }); table.append(tbody);
  const scroll = el("div", null, "table-scroll"); scroll.append(table); right.append(panel("Declared configuration", el("p", "Versioned documentation values, not live environment inspection.", "caption"), scroll));
  const sources = panel("Implementation locations");
  module.sources.forEach(path => { const row = el("div", null, "file-row"); row.append(el("code", path), button("Copy", async event => { const target = event.currentTarget; try { await navigator.clipboard.writeText(path); target.textContent = "Copied"; } catch { target.textContent = "Select path"; } })); sources.append(row); });
  right.append(sources); split.append(left, right); root.append(section("Inside the module"), split);
  if (id === "rag") root.append(section("Recorded retrieval case", ["Open RAG walkthrough", "walkthrough/rag"]), flowNodes(data.flows.find(f => f.id === "rag"), false), link("View retrieval evaluation ↗", "evaluation", "small"));
}
function stop() { if (timer !== null) clearInterval(timer); timer = null; }
function walkthrough(root) {
  const flow = data.flows.find(f => f.id === selectedFlow), step = flow.steps[selectedStep], module = data.modules.find(m => m.id === step.module);
  root.append(heading("Workflow walkthroughs", "Step through preset scenarios. These transitions explain the design; they do not run the Agent."));
  const toolbar = el("div", null, "toolbar"); toolbar.append(flowPicker(), el("span", flow.kind, "caption")); root.append(toolbar);
  const split = el("div", null, "split"), detail = panel(step.title), rail = el("ol", null, "timeline");
  flow.steps.forEach((s, index) => { const li = el("li"), b = button("", () => { stop(); selectedStep = index; render(); }, index === selectedStep ? "active" : ""); b.append(el("span", String(index + 1).padStart(2, "0"), "step-number"), el("span", s.title)); b.setAttribute("aria-current", index === selectedStep ? "step" : "false"); li.append(b); rail.append(li); });
  detail.append(badge(module.status), el("p", flow.description, "caption"));
  for (const [label, content] of [["Input data", step.input], ["Processing / control", step.action], ["Output data", step.output]]) {
    detail.append(el("div", label, "flow-label"), group(el("div", content, "data-box")));
  }
  detail.append(link("Inspect " + module.name + " ↗", "module/" + module.id, "small"));
  const controls = el("div", null, "toolbar");
  const back = button("← Back", () => { stop(); selectedStep--; render(); }); back.disabled = selectedStep === 0;
  const next = button("Next step →", () => { stop(); selectedStep++; render(); }, "primary"); next.disabled = selectedStep === flow.steps.length - 1;
  controls.append(back, next, button(timer === null ? "Play simulation" : "Pause", () => {
    if (timer !== null) stop(); else { if (selectedStep === flow.steps.length - 1) selectedStep = 0; timer = setInterval(() => { if (selectedStep >= flow.steps.length - 1) stop(); else selectedStep++; render(); }, 1600); } render();
  }), button("Reset", () => { stop(); selectedStep = 0; render(); }), el("span", `${selectedStep + 1} / ${flow.steps.length}`, "caption"));
  detail.append(controls); split.append(panel("Scenario stages", rail), detail); root.append(split);
}
function evaluation(root) {
  const evidence = data.evidence;
  root.append(heading("Evaluation evidence", "Local retrieval replays and the earlier ranking experiment have separate evidence records."));
  const replay = evidence.default_replay;
  if (replay) {
    const current = el("div", null, "cards");
    current.append(metric("REQUIRED EVIDENCE COMPLETE", replay.required_complete, "59 answerable questions"),
      metric("WARM PREPARATION p95", replay.warm_p95_seconds.toFixed(3) + " s", "Retrieval + reranking + packing"),
      metric("ADMITTED-CONTEXT nDCG@8", replay.ndcg_at_8.toFixed(4), "Recorded retrieval quality"));
    root.append(section(replay.label), notice(replay.note), current);
  }
  root.append(section("Historical retrieval experiment"), notice(evidence.scope + ". Recorded " + evidence.date + "."));
  const summary = el("div", null, "cards");
  summary.append(metric("REQUIRED EVIDENCE COMPLETE", "59 / 59", "Answerable subset · 68 total queries"), metric("PREPARATION p95", evidence.p95.toFixed(3) + " s", "Retrieval + reranking + packing"), metric("PROCESS PEAK RSS", evidence.rss.toFixed(2) + " GiB", "Not added to MLX allocation")); root.append(summary);
  root.append(section("Before and after reranking · the same pipeline"));
  const grid = el("div", null, "cards");
  evidence.metrics.forEach(m => { const card = panel(m.name, el("p", m.note, "caption")); for (const [label, value, before] of [["RRF top-8", m.before, true], ["Reranked top-8", m.after, false]]) { const row = el("div", null, "bar-row"), bar = el("div", null, "bar"), fill = el("div", null, "bar-fill" + (before ? " before" : "")); fill.style.width = (value * 100) + "%"; bar.append(fill); row.append(el("span", label), bar, el("strong", value.toFixed(4))); card.append(row); } grid.append(card); }); root.append(grid);
  root.append(section("A concrete failure, traced through the stages"), panel("P02 · mandatory policy clauses", el("p", "Both required clauses were in the candidate union, but RRF placed them at ranks 9 and 17. Reranking placed them at 7 and 4; both entered the final context.", "muted"), link("Replay the illustrative RAG flow ↗", "walkthrough/rag", "small")));
  root.append(section("Interpretation boundaries"), panel("What these numbers establish", list(evidence.limitations)), section("Evidence locations"), panel("Recorded evaluation artifacts", list(evidence.sources)));
}
function roadmap(root) {
  root.append(heading("Capability roadmap", "Confirmed future capabilities, separated from delivered implementation."), notice("Planned modules are not part of the current execution path. No placeholder APIs or simulated implementation are presented as delivered."), cards(data.modules.filter(m => m.status === "planned")));
}
function render() {
  const focusText = document.activeElement?.tagName === "BUTTON" ? document.activeElement.textContent : null;
  const route = location.hash.slice(1) || "overview", [page, id] = route.split("/");
  if (page !== "walkthrough") stop();
  const current = page === "module" ? "modules" : page;
  $("navigation").replaceChildren(...sections.map(([key, title], index) => { const a = link("", key); a.append(el("span", String(index + 1).padStart(2, "0"), "nav-index"), el("span", title)); if (key === current) a.setAttribute("aria-current", "page"); return a; }));
  $("breadcrumb").textContent = "Project / " + (sections.find(s => s[0] === current)?.[1] || "Overview");
  const root = $("content"); root.replaceChildren();
  const handlers = {overview, architecture, modules, walkthrough, evaluation, roadmap};
  if (page === "module") modulePage(root, id); else (handlers[page] || overview)(root);
  if (focusText) [...root.querySelectorAll("button")].find(b => b.textContent === focusText && !b.disabled)?.focus({preventScroll: true});
}
function routeChanged() {
  stop(); selectedStep = 0;
  const [page, id] = location.hash.slice(1).split("/");
  if (page === "walkthrough" && data.flows.some(f => f.id === id)) selectedFlow = id;
  render();
}
window.addEventListener("hashchange", routeChanged);
window.addEventListener("pagehide", stop);
(async () => {
  try {
    const response = await fetch("/api/dashboard", {headers: {Authorization: "Bearer " + (sessionStorage.getItem("harness-dashboard-token") || "")}});
    if (!response.ok) throw new Error("Open the authenticated launch URL to view this showcase.");
    data = await response.json(); $("sidebar-version").textContent = "BASELINE " + data.revision.slice(0, 7);
    $("footer-version").textContent = "Snapshot prepared " + data.prepared; routeChanged();
  } catch (error) { $("error").hidden = false; $("error").textContent = error.message; }
})();
