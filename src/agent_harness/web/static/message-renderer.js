"use strict";

/* Marked tokenizes Markdown; only explicitly allowed DOM nodes are constructed. */
window.HarnessMessages = (() => {
  function element(tag, className = "", text = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function copyButton(text, label) {
    const button = element("button", "copy-button", "Copy");
    button.type = "button";
    button.setAttribute("aria-label", label);
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = "Copied";
      } catch {
        button.textContent = "Copy unavailable";
      }
      setTimeout(() => {button.textContent = "Copy";}, 1800);
    });
    return button;
  }

  function codeBlock(token) {
    const block = element("div", "code-block");
    const toolbar = element("div", "code-toolbar");
    toolbar.append(element("span", "code-language", token.lang?.split(/\s+/)[0] || "text"), copyButton(token.text, "Copy code"));
    const pre = element("pre");
    pre.append(element("code", "", token.text));
    block.append(toolbar, pre);
    return block;
  }

  function renderTokens(tokens, parent, depth = 0) {
    for (const token of tokens) {
      if (depth > 30) {
        parent.append(document.createTextNode(token.raw || token.text || ""));
        continue;
      }
      let node;
      switch (token.type) {
        case "space": case "def": continue;
        case "code": parent.append(codeBlock(token)); continue;
        case "heading": node = element(`h${Math.min(token.depth + 1, 6)}`); break;
        case "paragraph": node = element("p"); break;
        case "strong": node = element("strong"); break;
        case "em": node = element("em"); break;
        case "del": node = element("del"); break;
        case "blockquote": node = element("blockquote"); break;
        case "codespan": parent.append(element("code", "inline-code", token.text)); continue;
        case "br": parent.append(element("br")); continue;
        case "hr": parent.append(element("hr")); continue;
        case "list": {
          node = element(token.ordered ? "ol" : "ul");
          if (token.ordered) node.start = token.start;
          for (const item of token.items) {
            const li = element("li");
            if (item.task) {
              const box = element("input");
              box.type = "checkbox";
              box.disabled = true;
              box.checked = item.checked;
              box.setAttribute("aria-label", item.checked ? "Completed item" : "Incomplete item");
              li.append(box);
            }
            renderTokens(item.tokens, li, depth + 1);
            node.append(li);
          }
          parent.append(node);
          continue;
        }
        case "table": {
          const wrapper = element("div", "table-scroll");
          const table = element("table");
          const head = element("thead"), body = element("tbody");
          for (const [index, cells] of [token.header, ...token.rows].entries()) {
            const row = element("tr");
            cells.forEach((cell, column) => {
              const td = element(index === 0 ? "th" : "td", `align-${token.align[column] || "left"}`);
              if (index === 0) td.scope = "col";
              renderTokens(cell.tokens, td, depth + 1);
              row.append(td);
            });
            (index === 0 ? head : body).append(row);
          }
          table.append(head, body);
          wrapper.append(table);
          parent.append(wrapper);
          continue;
        }
        case "link": {
          try {
            const url = new URL(token.href);
            if (!["https:", "http:", "mailto:"].includes(url.protocol)) throw new Error("Unsupported link");
            node = element("a");
            node.href = url.href;
            node.target = "_blank";
            node.rel = "noopener noreferrer";
          } catch { node = element("span"); }
          break;
        }
        case "image": parent.append(element("span", "image-placeholder", `[Image: ${token.text || "not loaded"}]`)); continue;
        case "html": parent.append(document.createTextNode(token.raw)); continue;
        default:
          if (token.tokens) renderTokens(token.tokens, parent, depth + 1);
          else parent.append(document.createTextNode(token.text || token.raw || ""));
          continue;
      }
      renderTokens(token.tokens || [{type: "text", text: token.text || ""}], node, depth + 1);
      parent.append(node);
    }
  }

  function renderMarkdown(content) {
    const body = element("div", "prose");
    try { renderTokens(marked.lexer(content, {gfm: true}), body); }
    catch { body.append(element("p", "plain-text", content)); }
    return body;
  }

  function createMessage(role, content, provisional = false, {copyText = content} = {}) {
    const article = element("article", `message ${role}`);
    const header = element("div", "message-header");
    header.append(element("h2", "message-author", role === "user" ? "You" : "Assistant"));
    if (provisional) header.append(element("span", "provisional-badge", "Provisional"));
    article.append(header, role === "user" ? element("div", "user-content", content) : renderMarkdown(content));
    if (role === "assistant" && !provisional) {
      const actions = element("div", "message-actions");
      actions.append(copyButton(copyText, "Copy response"));
      article.append(actions);
    }
    return article;
  }

  function parseJSON(content) {
    try { return JSON.parse(content); }
    catch { return null; }
  }

  function toolCard(call, result, key) {
    const tool = call.function || {name: "tool", arguments: "{}"};
    const args = parseJSON(tool.arguments);
    const payload = result ? parseJSON(result.content) : null;
    const code = payload?.error?.code;
    const status = code === "tool_denied" ? "Denied" : code === "cancelled" ? "Cancelled"
      : payload?.success === false ? "Failed" : payload?.success === true ? "Completed"
      : result ? "Result available" : "No result";
    const card = element("details", "tool-card");
    card.dataset.disclosure = key;
    card.dataset.status = status.toLowerCase().replaceAll(" ", "-");
    const summary = element("summary");
    summary.append(element("span", "tool-symbol", "⌘"), element("span", "tool-name", tool.name),
      element("span", "tool-target", args?.path || args?.command || "Tool operation"), element("span", "tool-state", status));
    const body = element("div", "tool-body");
    body.append(element("h3", "detail-label", "Arguments"), element("pre", "tool-arguments", args ? JSON.stringify(args, null, 2) : tool.arguments));
    if (result) {
      const content = payload?.result?.content;
      body.append(element("h3", "detail-label", "Observation"), element("pre", "tool-output", typeof content === "string"
        ? content : payload ? JSON.stringify(payload, null, 2) : result.content));
    } else body.append(element("p", "muted", "No observation was recorded for this call."));
    card.append(summary, body);
    return card;
  }

  function renderThread(messages, container, prefix = "history") {
    const open = new Set([...container.querySelectorAll("details[open]")].map((node) => node.dataset.disclosure));
    const fragment = document.createDocumentFragment();
    for (let index = 0; index < messages.length; index++) {
      const message = messages[index];
      if (message.role === "user") fragment.append(createMessage("user", message.content || ""));
      if (message.role === "assistant") {
        if (message.content) fragment.append(createMessage("assistant", message.content));
        const groupIndex = index;
        const results = new Map();
        if (message.tool_calls) {
          while (messages[index + 1]?.role === "tool") {
            const result = messages[++index];
            results.set(result.tool_call_id, result);
          }
          const group = element("div", "tool-group");
          for (const call of message.tool_calls) group.append(toolCard(call, results.get(call.id), `${prefix}-${groupIndex}-${call.id}`));
          fragment.append(group);
        }
      }
      if (message.role === "tool") fragment.append(toolCard({id: message.tool_call_id}, message, `${prefix}-${index}`));
    }
    container.replaceChildren(fragment);
    for (const node of container.querySelectorAll("details")) node.open = open.has(node.dataset.disclosure);
  }

  return {renderThread, renderMarkdown, createMessage};
})();
