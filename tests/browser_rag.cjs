/* Real browser checks against the explicit offline knowledge preview. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const log = fs.readFileSync(process.argv[2], "utf8");
  const url = log.match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const pipeline = process.argv.includes("--pipeline");
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 900}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    await page.locator("#capability-note").filter({hasText: "33 evidence units"}).waitFor();
    await page.locator("#new-session").click();
    await page.locator("#knowledge-mode").selectOption("fresh");
    await page.locator("#prompt").fill("误删 VPN 令牌配置后，直接重新扫码就行吗？");
    await page.locator("#send").click();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    const sources = page.locator(".source-card");
    assert.ok(await sources.count() >= 2);
    await page.getByText("Retrieval details", {exact: true}).click();
    await sources.first().locator("summary").click();
    const sourceText = await sources.first().locator("pre").innerText();
    if (pipeline) assert.ok(sourceText.length > 0);
    else assert.match(sourceText, /解除绑定/);
    assert.match(await sources.first().getByText("Snapshot SHA-256:", {exact: false}).innerText(), /SHA-256/);
    assert.equal(await sources.first().locator("a").count(), 0);
    assert.match(await sources.first().locator(".source-origin").innerText(), /^Source address: https?:/);
    assert.equal(await page.locator("#history .user-content").innerText(), "误删 VPN 令牌配置后，直接重新扫码就行吗？");
    assert.match(await page.locator("#history").innerText(), /Offline retrieval preview/);
    if (process.argv[3]) await page.screenshot({path: process.argv[3], fullPage: true});
    await page.locator("#knowledge-library > summary").click();
    await page.getByRole("button", {name: "Publish local knowledge"}).click();
    await page.locator("#publish-status").filter({hasText: "Already up to date"}).waitFor();
    await page.reload();
    await page.locator(".source-card").first().waitFor({state: "attached"});
    assert.ok(await page.locator(".source-card").count() >= 2);
    await page.locator("#history .run-details > summary").click();
    const stats = await page.locator("#history .run-metrics").innerText();
    assert.match(stats, /Model calls\s+2/);
    assert.match(stats, /Tool calls\s+1/);
    assert.match(stats, /Usage coverage\s+0 of 2 model responses/);
    await page.locator("#prompt").fill("xyzunmatched");
    await page.locator("#send").click();
    await page.locator("#history .user-content").filter({hasText: "xyzunmatched"}).waitFor();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    const noMatch = page.locator("#history .knowledge-turn").last();
    assert.match(await noMatch.innerText(), pipeline ? /Insufficient evidence/ : /No evidence admitted/);
    await page.locator("#new-session").click();
    await page.getByRole("heading", {name: "What are we working on?"}).waitFor();
    assert.equal(await page.locator(".turn-sources").count(), 0, "Sources must clear in a new session");
    await page.locator("#knowledge-mode").selectOption("auto");
    await page.locator("#prompt").fill("hello");
    await page.locator("#send").click();
    await page.locator("#history").getByText("Hello from the offline demo.").waitFor();
    assert.equal(await page.locator(".turn-sources").count(), 0, "General answers need no source block");
    await page.locator("#prompt").fill("wait");
    await page.locator("#send").click();
    await page.locator("#cancel").waitFor();
    await page.locator("#cancel").click();
    await page.locator("#status").filter({hasText: "Cancelled"}).waitFor();
    await page.locator("#history .turn-notice").filter({hasText: "Stopped"}).waitFor();
    await page.reload();
    await page.locator("#history .turn-notice").filter({hasText: "Stopped"}).waitFor();
    assert.equal(await page.locator("#current-turn .turn-notice").count(), 0);

    // Use the same question and evidence ID for two different saved revisions.
    const id = "E1111111111111111";
    const results = [
      ["1".repeat(32), "old-revision", "Old policy", "search"],
      ["2".repeat(32), "new-revision", "New policy", "reuse"],
    ].map(([turnId, revision, text, operation]) => ({
      id: turnId, mode: "required", prompt: "Same question",
      structured_answer: {basis: "knowledge", status: "answered", answer: `Read this [${id}].`,
        citations: [id], missing_information: []},
      retrieval: {status: "evidence", revision, operation, recovery_attempted: operation === "reuse",
        candidates: [], omitted: [], admitted: [{id, title: "Policy", location: "Section 1", text,
          version: revision, url: "https://example.org/policy"}]},
    }));
    let fixtureRun = null;
    await page.route("**/api/sessions/*", async route => {
      if (route.request().method() !== "GET") return route.continue();
      const response = await route.fetch();
      const body = await response.json();
      await route.fulfill({response, json: {...body, run: fixtureRun, knowledge_turns: results}});
    });
    await page.reload();
    await page.setViewportSize({width: 320, height: 900});
    const citationTurns = page.locator("#history .knowledge-turn");
    await citationTurns.nth(1).waitFor();
    for (const [index, expected] of ["Old policy", "New policy"].entries()) {
      const turn = citationTurns.nth(index);
      const citation = turn.getByRole("button", {name: `Show evidence ${id}`});
      await citation.focus();
      await page.keyboard.press("Enter");
      assert.equal(await turn.locator(".source-card[open] pre").innerText(), expected);
      assert.equal(await turn.locator(".source-card summary").evaluate(node => node === document.activeElement), true);
    }
    assert.match(await citationTurns.first().innerText(), /Historical revision/);
    assert.match(await citationTurns.last().innerText(), /Reused.*Searched again after a knowledge update/);
    fixtureRun = {id: "failed-turn", status: "knowledge_conflict", knowledge_mode: "required",
      prompt: "Same question", text: "Discarded draft", events: [
        {kind: "run_finished", termination_reason: "context_invalidated", run_id: "old"},
        {kind: "model_request", run_id: "retry"},
      ]};
    await page.locator("#current-turn .turn-notice").getByText("A fresh attempt started", {exact: false}).waitFor();
    assert.match(await page.locator("#current-turn").innerText(), /Knowledge changed during this turn/);
    assert.doesNotMatch(await page.locator("#current-turn").innerText(), /Discarded draft/);
    fixtureRun = {...fixtureRun, status: "knowledge_unavailable", events: []};
    await page.locator("#current-turn .turn-notice").getByText("Knowledge is unavailable", {exact: true}).waitFor();

    fixtureRun = {...fixtureRun, status: "invalid_knowledge_answer", failure_category: "missing_fields",
      validation_issues: [{field: "citations", code: "missing"}]};
    await page.locator("#current-turn .turn-notice").getByText("The model left out required answer fields.").waitFor();
    await page.locator("#current-turn .turn-details > summary").click();
    assert.match(await page.locator("#current-turn .turn-details").innerText(), /citations.*missing/s);

    for (const width of [320, 768, 1280]) {
      await page.setViewportSize({width, height: 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `Overflow at ${width}px`);
    }
    assert.deepEqual(errors, []);
    console.log("Knowledge browser checks passed: original input, sources, citation labels, refresh, no-match, session isolation, cancellation, responsive layout.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message.replace(/#token=[\w-]+/g, "#token=[redacted]")); process.exitCode = 1; });
