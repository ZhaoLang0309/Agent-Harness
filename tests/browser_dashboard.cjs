/* Exercise only presentation state; assert that the page cannot start work. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const url = fs.readFileSync(process.argv[2], "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    const errors = [], requests = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => requests.push([request.method(), request.url()]));
    await page.goto(url);
    await page.getByRole("heading", {name: "Agent Harness", exact: true}).waitFor();
    assert.equal(await page.locator("#sidebar-version").innerText(), "BASELINE " + (process.env.DASHBOARD_REVISION || "41d43fd"));
    assert.doesNotMatch(await page.locator("#content").innerText(), /Uncommitted RAG|Development previews/);
    if (process.argv[3]) await page.screenshot({path: process.argv[3], fullPage: true});
    await page.getByRole("navigation").getByRole("link", {name: /Architecture/}).click();
    await page.getByLabel("Scenario").selectOption("rag");
    await page.getByRole("button", {name: "Control flow", exact: true}).click();
    await page.getByRole("button", {name: /Rerank before cutoff/}).click();
    assert.match(await page.locator("#content").innerText(), /ranks 7 \/ 4/);
    await page.getByRole("navigation").getByRole("link", {name: /Modules/}).click();
    await page.getByLabel("Filter modules by status").selectOption("development");
    assert.equal(await page.locator("#content .card").count(), 0);
    assert.match(await page.locator("#content").innerText(), /No modules in this status/);
    await page.getByLabel("Filter modules by status").selectOption("implemented");
    assert.equal(await page.locator("#content .card").count(), 15);
    await page.locator("#content .card").filter({hasText: "Local RAG pipeline"}).click();
    await page.getByRole("heading", {name: "Local RAG pipeline", exact: true, level: 1}).waitFor();
    assert.match(await page.locator("#content").innerText(), /4000 estimated tokens/);
    await page.getByRole("link", {name: "Open RAG walkthrough"}).click();
    await page.getByRole("button", {name: "Next step →", exact: true}).click();
    await page.getByRole("heading", {name: "Use structural evidence", exact: true}).waitFor();
    assert.match(await page.locator("#content").innerText(), /33 source-located/);
    await page.keyboard.press("Enter");
    await page.getByRole("heading", {name: "Find candidates", exact: true}).waitFor();
    await page.getByRole("button", {name: "Play simulation", exact: true}).click();
    await page.getByRole("button", {name: "Pause", exact: true}).waitFor();
    await page.getByRole("button", {name: "Pause", exact: true}).click();
    await page.getByRole("button", {name: "Reset", exact: true}).click();
    assert.equal(await page.getByRole("button", {name: "← Back", exact: true}).isDisabled(), true);
    await page.getByLabel("Scenario").selectOption("hosting");
    await page.getByRole("button", {name: /Verify completion/}).click();
    assert.match(await page.locator("#content").innerText(), /current revision and acceptance evidence/);
    await page.getByLabel("Scenario").selectOption("concurrent-reads");
    await page.getByRole("button", {name: /Reject overload/}).click();
    assert.match(await page.locator("#content").innerText(), /HTTP 429/);
    await page.getByRole("navigation").getByRole("link", {name: /Evaluation/}).click();
    await page.getByRole("heading", {name: "Evaluation evidence", exact: true, level: 1}).waitFor();
    assert.match(await page.locator("#content").innerText(), /not measured/);
    assert.match(await page.locator("#content").innerText(), /0.9151/);
    assert.match(await page.locator("#content").innerText(), /1\.072 s/);
    assert.match(await page.locator("#content").innerText(), /0\.9177/);
    await page.reload();
    await page.getByRole("heading", {name: "Evaluation evidence", exact: true}).waitFor();
    await page.getByRole("navigation").getByRole("link", {name: /Roadmap/}).click();
    await page.getByRole("heading", {name: "Capability roadmap", exact: true, level: 1}).waitFor();
    assert.equal(await page.locator(".plan-card").count(), 2);
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({width, height: 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `Overflow at ${width}`);
    }
    assert.deepEqual(errors, []);
    assert.ok(requests.every(([method, address]) => method === "GET" && address.startsWith(new URL(url).origin)), requests);
    console.log("Dashboard checks passed: version/status boundaries, architecture, modules, simulation controls, evidence, refresh, responsive layout; local GET requests only.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message.replace(/#token=[\w-]+/g, "#token=[redacted]")); process.exitCode = 1; });
