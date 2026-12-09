"use strict";

window.HarnessKnowledge = (() => {
  const view = window.HarnessMessages;
  const modes = {
    auto: {label: "Auto", help: "The Agent decides whether to look up local knowledge."},
    required: {label: "Require evidence", help: "Citations are required. Current evidence from this conversation may be reused."},
    fresh: {label: "Search again", help: "A new search and citations are required for the answer."},
  };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function sourceCard(unit, cited, key) {
    const card = element("details", "source-card");
    card.dataset.disclosure = key;
    const summary = element("summary", "", `${unit.title} · ${unit.location}${cited ? " · Cited" : ""}`);
    card.append(summary, element("small", "", "Local evidence excerpt"), element("pre", "", unit.text), element("small", "", `Snapshot SHA-256: ${unit.version}`));
    if (unit.url) card.append(element("small", "source-origin", `Source address: ${unit.url}`));
    return card;
  }

  function citationButton(id, cards) {
    const button = element("button", "citation", `[${id}]`);
    button.type = "button";
    button.setAttribute("aria-label", `Show evidence ${id}`);
    button.setAttribute("aria-controls", cards.get(id).id);
    button.addEventListener("click", () => {
      const card = cards.get(id);
      for (let parent = card; parent; parent = parent.parentElement) {
        if (parent instanceof HTMLDetailsElement) parent.open = true;
      }
      card.querySelector("summary").focus();
    });
    return button;
  }

  function linkCitations(prose, cards, cited) {
    const walker = document.createTreeWalker(prose, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (!node.parentElement.closest("a, code, pre")) nodes.push(node);
    }
    const linked = new Set();
    for (const node of nodes) {
      const text = node.nodeValue;
      const matches = [...text.matchAll(/\[(E[a-f0-9]{16})\]/g)].filter(match => cited.has(match[1]));
      if (!matches.length) continue;
      const parts = document.createDocumentFragment();
      let start = 0;
      for (const match of matches) {
        parts.append(text.slice(start, match.index), citationButton(match[1], cards));
        linked.add(match[1]);
        start = match.index + match[0].length;
      }
      parts.append(text.slice(start));
      node.replaceWith(parts);
    }
    return linked;
  }

  function addSources(turn, reply, record, currentRevision) {
    const data = record.retrieval;
    if (data.status === "not_requested") return;
    const box = element("section", "turn-sources");
    box.setAttribute("aria-label", "Evidence for this answer");
    const units = data.admitted || [];
    const cited = new Set(record.plan
      ? record.plan.steps.flatMap(step => step.evidence_ids)
      : record.structured_answer.citations);
    const cards = new Map();
    const lead = data.status === "no_admitted_evidence" ? "No evidence admitted"
      : data.status === "no_usable_evidence" ? "No usable evidence activated"
      : data.operation === "reuse" ? `Reused ${units.length} evidence passages`
      : `Searched local knowledge · ${units.length} passages`;
    const notes = [lead];
    if (data.recovery_attempted) notes.push("Searched again after a knowledge update");
    if (data.revision) {
      notes.push(data.revision === currentRevision ? `Revision ${data.revision.slice(0, 12)}`
        : `Historical revision ${data.revision.slice(0, 12)}`);
    }
    box.append(element("p", "knowledge-summary", notes.join(" · ")));
    const extra = element("details", "turn-details");
    extra.dataset.disclosure = `${record.id}-retrieval`;
    extra.append(element("summary", "", "Retrieval details"));
    for (const unit of units) {
      const key = `${record.id}-${unit.id}`;
      const card = sourceCard(unit, cited.has(unit.id), key);
      card.id = `source-${key}`;
      cards.set(unit.id, card);
      (cited.has(unit.id) ? box : extra).append(card);
    }
    extra.append(element("pre", "", JSON.stringify({candidates: data.candidates, omitted: data.omitted}, null, 2)));
    box.append(extra);
    const available = new Set([...cited].filter(id => cards.has(id)));
    if (record.plan) {
      reply.querySelectorAll(".plan-step").forEach((item, index) => {
        const buttons = element("div", "turn-citations");
        for (const id of record.plan.steps[index].evidence_ids) {
          if (available.has(id)) buttons.append(citationButton(id, cards));
        }
        if (buttons.children.length) item.append(buttons);
      });
      turn.append(box);
      return;
    }
    const linked = linkCitations(reply.querySelector(".prose"), cards, available);
    const buttons = element("div", "turn-citations");
    for (const id of available) if (!linked.has(id)) buttons.append(citationButton(id, cards));
    if (buttons.children.length) reply.append(buttons);
    turn.append(box);
  }

  function handlingPlan(plan) {
    const section = element("section", "handling-plan");
    section.setAttribute("aria-label", "Handling plan");
    const numbers = new Map(plan.steps.map((step, index) => [step.id, index + 1]));
    if (plan.steps.length) {
      const steps = element("ol", "plan-steps");
      for (const step of plan.steps) {
        const item = element("li", "plan-step");
        item.dataset.status = step.status;
        if (step.status === "blocked") item.append(element("strong", "plan-blocked", "Blocked"));
        item.append(element("p", "plan-action", `${step.actor} — ${step.action}`));
        if (step.prerequisite_ids.length) {
          item.append(element("p", "plan-prerequisites",
            `Requires steps ${step.prerequisite_ids.map(id => numbers.get(id)).join(", ")}`));
        }
        if (step.checkpoint) {
          const basis = step.checkpoint.basis === "source" ? "Source requirement" : "Suggested check";
          item.append(element("p", "plan-checkpoint", `${basis} · ${step.checkpoint.text}`));
        }
        steps.append(item);
      }
      section.append(steps);
    }
    if (plan.gaps.length) {
      const notice = element("div", "turn-notice plan-gaps");
      const gaps = element("ul", "");
      for (const gap of plan.gaps) {
        const affected = gap.affected_step_ids.map(id => numbers.get(id));
        const label = affected.length ? `Steps ${affected.join(", ")} · ` : "";
        gaps.append(element("li", "", label + gap.detail));
      }
      notice.append(element("strong", "", "Evidence gaps"), gaps);
      section.append(notice);
    }
    return section;
  }

  function runDetails(record, events = []) {
    const details = element("details", "turn-details run-details");
    details.dataset.disclosure = `${record.id}-events`;
    details.append(element("summary", "", "Run details"));
    const metrics = record.metrics;
    if (metrics) {
      const counts = element("dl", "run-metrics");
      const add = (label, value) => {
        counts.append(element("dt", "", label), element("dd", "", String(value)));
      };
      const duration = seconds => seconds == null ? "Not recorded" : `${seconds.toFixed(3)} s`;
      add("Model calls", metrics.model_calls);
      if (metrics.model_attempts != null) add("Model attempts", metrics.model_attempts);
      add("Tool calls", metrics.tool_calls);
      add("Observed model time", duration(metrics.model_seconds));
      add("Observed tool time", duration(metrics.tool_seconds));
      const usage = metrics.usage;
      if (usage?.reported_calls) {
        add("Input tokens", usage.prompt_tokens.toLocaleString());
        add("Output tokens", usage.completion_tokens.toLocaleString());
        add("Reported total tokens", usage.total_tokens.toLocaleString());
      }
      add("Usage coverage", usage ? `${usage.reported_calls} of ${metrics.model_calls} model responses` : "Not recorded");
      details.append(counts);
    } else if (!events.length && !record.validation_issues?.length) {
      details.append(element("p", "knowledge-summary", "Run statistics were not recorded for this turn."));
    }
    if (record.validation_issues?.length) {
      details.append(element("pre", "", JSON.stringify(record.validation_issues, null, 2)));
    }
    if (events.length) details.append(element("pre", "", events.map(event => JSON.stringify(event)).join("\n")));
    return details;
  }

  function completed(record, currentRevision) {
    const turn = element("section", "knowledge-turn");
    turn.dataset.turnId = record.id;
    const question = view.createMessage("user", record.prompt);
    if (record.mode) question.querySelector(".message-header").append(element("span", "turn-mode", modes[record.mode].label));
    if (record.service_name) question.querySelector(".message-header").append(element("span", "turn-mode service-route", record.service_name));
    const answer = record.structured_answer;
    const plan = record.plan;
    const planText = plan && [plan.goal, ...plan.steps.map((step, index) =>
      [`${index + 1}. ${step.status === "blocked" ? "Blocked · " : ""}${step.actor} — ${step.action}`,
        step.prerequisite_ids.length ? `Requires steps ${step.prerequisite_ids.map(id =>
          plan.steps.findIndex(item => item.id === id) + 1).join(", ")}` : "",
        step.checkpoint ? `${step.checkpoint.basis === "source" ? "Source requirement" : "Suggested check"} · ${step.checkpoint.text}` : "",
        step.evidence_ids.map(id => `[${id}]`).join(" ")].filter(Boolean).join("\n")),
      ...plan.gaps.map(gap => `Evidence gap · ${gap.detail}`)].join("\n\n");
    const reply = view.createMessage("assistant", answer.answer, false, {
      copyText: planText || [answer.answer, answer.citations.map(id => `[${id}]`).join(" "),
        answer.missing_information.length ? `Missing information:\n- ${answer.missing_information.join("\n- ")}` : ""]
        .filter(Boolean).join("\n\n"),
    });
    turn.append(question, reply);
    if (plan) {
      reply.querySelector(".prose").after(handlingPlan(plan));
    } else if (answer.status !== "answered") {
      const gap = element("div", "turn-notice");
      gap.append(element("strong", "", answer.status === "needs_clarification" ? "Clarification needed" : "Insufficient evidence"));
      const list = element("ul");
      for (const item of answer.missing_information) list.append(element("li", "", item));
      gap.append(list);
      reply.querySelector(".prose").after(gap);
    }
    addSources(turn, reply, record, currentRevision);
    turn.append(runDetails(record));
    return turn;
  }

  function pending(run, active) {
    const turn = element("section", "knowledge-turn");
    turn.dataset.turnId = run.id;
    const question = view.createMessage("user", run.prompt);
    question.querySelector(".message-header").append(element("span", "turn-mode", modes[run.knowledge_mode || "auto"].label));
    if (run.service_name) question.querySelector(".message-header").append(element("span", "turn-mode service-route", run.service_name));
    turn.append(question);
    const notice = element("div", "turn-notice");
    notice.setAttribute("role", "status");
    const labels = {
      cancelled: "Stopped", knowledge_conflict: "Knowledge changed during this turn",
      knowledge_unavailable: "Knowledge is unavailable", invalid_knowledge_answer: "Answer could not be verified",
      invalid_service_route: "Service route could not be verified",
    };
    const events = run.events || [];
    const tool = events.findLast(event => ["tool_started", "tool_finished"].includes(event.kind));
    const label = active ? run.status === "stopping" ? "Stopping…" : tool?.kind === "tool_started"
      ? "Looking up local knowledge…" : "Preparing a response…" : labels[run.status] || "Turn did not complete";
    notice.append(element("strong", "", label));
    if (!active && (run.status !== "cancelled" || run.error)) {
      const advice = {
        knowledge_unavailable: "Check the configured local knowledge base before trying again.",
        knowledge_conflict: "Wait for publication to finish, then send the question again.",
      };
      const reasons = {
        invalid_output: "The model returned an invalid answer format.",
        invalid_json: "The model returned invalid JSON.",
        missing_fields: "The model left out required answer fields.",
        invalid_field_values: "The model returned invalid answer field values.",
        invalid_citations: "The model did not provide valid citations for this turn’s evidence.",
        lookup_required: "The model reported insufficient evidence before completing a lookup.",
        grounding_required: "The model answered without the required evidence.",
        fresh_search_required: "The model did not complete the required fresh search.",
      };
      notice.append(element("p", "", run.error || reasons[run.failure_category] || advice[run.status] || "Try sending the question again."));
    }
    const conflict = events.find(event => event.termination_reason === "context_invalidated");
    if (run.recovery_attempted || (conflict && events.some(event => event.kind === "model_request" && event.run_id !== conflict.run_id))) {
      notice.append(element("p", "", "A fresh attempt started after the knowledge update."));
    }
    turn.append(notice);
    if (!active || events.length) turn.append(runDetails(run, events));
    return turn;
  }

  function serviceReply(record, text, label) {
    const turn = element("section", "knowledge-turn");
    turn.dataset.turnId = record.id;
    const question = view.createMessage("user", record.prompt);
    if (record.service_name) {
      question.querySelector(".message-header").append(element("span", "turn-mode service-route", record.service_name));
    }
    const reply = view.createMessage("assistant", text);
    reply.querySelector(".message-header").append(element("span", "turn-mode", label));
    turn.append(question, reply, runDetails(record));
    return turn;
  }

  function render(records, revision, container) {
    const opened = new Set([...container.querySelectorAll("details[open]")].map(node => node.dataset.disclosure));
    const focused = container.contains(document.activeElement) ? document.activeElement : null;
    const focusedCard = focused?.closest("details")?.dataset.disclosure;
    const focusedCitation = focused?.getAttribute("aria-controls");
    container.replaceChildren(...records.map(record => {
      if (record.structured_answer) return completed(record, revision);
      if (record.business_lookup) {
        const labels = {found: "Application status", not_found: "No visible application", unavailable: "Lookup unavailable"};
        const caseLabels = {case_save: "Case saved", case_resume: "Case resumed", case_switch: "Case switched"};
        const status = record.business_lookup.status;
        const label = status === "found" && record.case_action ? caseLabels[record.case_action] : labels[status];
        const turn = serviceReply(record, record.business_reply, label);
        turn.dataset.lookupStatus = record.business_lookup.status;
        if (record.case_action) turn.dataset.caseAction = record.case_action;
        return turn;
      }
      if (record.acceptance) {
        const labels = {passed: "Completed", returned: "Returned for correction", pending: "Acceptance pending",
          awaiting_parent: "Parent acceptance pending",
          stale: "Acceptance needs verification", unavailable: "Acceptance unavailable", not_found: "No visible application"};
        const turn = serviceReply(record, record.route_reply, labels[record.acceptance.status]);
        turn.dataset.acceptanceStatus = record.acceptance.status;
        return turn;
      }
      if (record.route_reply) {
        const label = record.routing.status === "needs_clarification" ? "Clarification needed"
          : record.routing.intent?.startsWith("case_") ? "Case continuation"
          : record.routing.intent?.startsWith("submission_") ? "Hosting submission"
          : record.routing.intent === "handoff_preview" ? "Hosting handoff" : "Outside service scope";
        return serviceReply(record, record.route_reply, label);
      }
      return pending({...record, knowledge_mode: record.mode}, false);
    }));
    for (const card of container.querySelectorAll("details")) {
      card.open = opened.has(card.dataset.disclosure);
      if (focusedCard === card.dataset.disclosure) card.querySelector("summary").focus({preventScroll: true});
    }
    if (focusedCitation) {
      container.querySelector(`[aria-controls="${CSS.escape(focusedCitation)}"]`)?.focus({preventScroll: true});
    }
  }

  return {modes, pending, render};
})();
