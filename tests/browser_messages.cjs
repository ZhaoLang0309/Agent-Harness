/* Offline presentation regression checks; fixtures never call a model. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const url = fs.readFileSync(process.argv[2], "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 900}});
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
    assert.equal(await page.evaluate(() => typeof window.HarnessMessages), "object");

    const markdown = "## Workspace summary\n\nThe service is **ready**. Review `app.py` before continuing.\n\n- Read the configuration\n- Run offline checks\n\n| Check | Result |\n| --- | --- |\n| Tests | Passed |\n\n```python\nprint('<safe>')\n```\n\n[Documentation](https://example.com/docs)\n\n[Unsafe](javascript:alert(1))\n\n<img src=x onerror=alert(1)>\n\n![Remote image](https://example.com/tracker.png)";
    let session = {id: "fixture", messages: [
      {role: "user", content: "Inspect the workspace and explain what I should do next."},
      {role: "assistant", content: "I’ll inspect the project configuration first.", tool_calls: [
        {id: "read-1", function: {name: "read", arguments: '{"path":"app.py"}'}},
      ]},
      {role: "tool", tool_call_id: "read-1", content: JSON.stringify({success: true, result: {path: "app.py", content: "1: # Application entry point\n2: ready = True"}})},
      {role: "assistant", content: markdown},
    ], run: null};
    await page.route("**/api/state", (route) => route.fulfill({json: {mode: "demo", workspace: "/local/demo", sessions: [{id: "fixture", title: "Workspace review"}], active: null, unreadable_sessions: 0}}));
    await page.route("**/api/sessions/fixture", (route) => route.fulfill({json: session}));
    await page.reload();
    await page.locator("#history .prose table").waitFor();
    assert.equal(await page.locator("#history .message.user").count(), 1);
    assert.equal(await page.locator("#history .tool-card").count(), 1);
    assert.equal(await page.locator(".tool-state").innerText(), "Completed");
    assert.equal(await page.locator(".tool-card").evaluate((node) => node.open), false);
    await page.locator(".tool-card > summary").click();
    await page.waitForTimeout(1500);
    assert.equal(await page.locator(".tool-card").evaluate((node) => node.open), true);
    assert.equal(await page.locator(".prose img, .prose script, .prose iframe").count(), 0);
    assert.equal(await page.locator(".prose a[href^='javascript:']").count(), 0);
    assert.equal(await page.locator(".code-block code").innerText(), "print('<safe>')");
    await page.evaluate(() => Object.defineProperty(navigator, "clipboard", {configurable: true, value: {writeText: async (text) => {window.copiedFixture = text;}}}));
    await page.getByRole("button", {name: "Copy code"}).click();
    assert.equal(await page.evaluate(() => window.copiedFixture), "print('<safe>')");

    const history = session.messages;
    session = {...session, run: {id: "run-fixture", prompt: "Summarize the next step", status: "running", text: "Start with **offline tests**.", pending: null, events: [], result: null}};
    await page.locator("#current-turn .prose strong").waitFor();
    assert.equal(await page.locator("#current-turn .message.user").count(), 1);
    assert.match(await page.locator("#current-turn").innerText(), /Provisional/);
    assert.equal(await page.locator("#history .message.user").count(), 1);
    session = {...session, messages: [...history, {role: "user", content: session.run.prompt}, {role: "assistant", content: session.run.text}], run: {...session.run, status: "completed", result: {termination_reason: "completed", messages: [], answer: session.run.text}}};
    await page.locator("#history .message.user").nth(1).waitFor();
    assert.equal(await page.locator("#current-turn .message").count(), 0);
    assert.equal(await page.locator("#history .message.user").count(), 2);

    // A persistence failure can carry a complete model result without replacing history.
    const completedMessages = session.messages;
    session = {...session, messages: history, run: {...session.run, status: "error", error: "Unable to save this turn.", result: {...session.run.result, messages: completedMessages}}};
    await page.locator("#outcome").filter({hasText: "Unable to save"}).waitFor();
    assert.equal(await page.locator("#current-turn .message.assistant").count(), 1);
    assert.equal(await page.locator("#current-turn .provisional-badge").count(), 0);
    session = {...session, messages: completedMessages, run: {...session.run, status: "completed", error: null}};

    // Streaming must not steal the scroll position while reading older output.
    session = {...session, messages: [...session.messages, {role: "assistant", content: Array(35).fill("A paragraph to review without forced scrolling.").join("\n\n")} ]};
    await page.waitForTimeout(900);
    await page.locator("#thread-scroll").evaluate((node) => {node.scrollTop = 0;});
    session = {...session, run: {...session.run, prompt: "Continue", status: "running", text: "New output", result: null}};
    await page.locator("#current-turn .prose").waitFor();
    assert.equal(await page.locator("#thread-scroll").evaluate((node) => node.scrollTop), 0);
    await page.locator("#jump-latest").waitFor();
    await page.locator("#jump-latest").click();
    await page.waitForFunction(() => document.getElementById("thread-scroll").scrollTop > 0);
    assert.ok(await page.locator("#thread-scroll").evaluate((node) => node.scrollTop > 0));
    session = {...session, run: {...session.run, text: "New output\n\n" + Array(10).fill("Continue following the latest output.").join("\n\n")}};
    await page.waitForTimeout(1000);
    assert.ok(await page.locator("#thread-scroll").evaluate((node) => node.scrollHeight - node.clientHeight - node.scrollTop < 80));

    session = {...session, messages: history, run: null};
    await page.waitForTimeout(900);
    for (const width of [320, 768, 1280]) {
      await page.setViewportSize({width, height: 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    }
    await page.setViewportSize({width: 1280, height: 900});
    for (const summary of await page.locator(".tool-card[open] > summary").all()) await summary.click();
    await page.locator("#thread-scroll").evaluate((node) => {node.scrollTop = 0;});
    const sent = [];
    await page.route("**/api/sessions/fixture/runs", (route) => {
      sent.push(route.request().postDataJSON().prompt);
      return route.fulfill({status: 202, json: {id: "keyboard-fixture"}});
    });
    await page.locator("#prompt").fill("A multiline task");
    await page.locator("#prompt").press("Shift+Enter");
    assert.match(await page.locator("#prompt").inputValue(), /\n/);
    await page.locator("#prompt").dispatchEvent("keydown", {key: "Enter", isComposing: true});
    assert.equal(sent.length, 0);
    const posted = page.waitForResponse((response) => response.url().endsWith("/runs") && response.request().method() === "POST");
    await page.locator("#prompt").press("Enter");
    await posted;
    assert.equal(sent.length, 1);
    await page.waitForTimeout(200);
    if (process.argv[3]) await page.screenshot({path: process.argv[3]});
    assert.deepEqual(errors, []);
    console.log("Message checks passed: Markdown, safe content, grouped tools, copy, provisional output, no duplicate turns, scroll preservation and responsive layout.");
  } finally { await browser.close(); }
})().catch((error) => {console.error(error.message.replace(/#token=[\w-]+/g, "#token=[redacted]")); process.exitCode = 1;});
