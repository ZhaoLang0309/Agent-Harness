/* Offline preference acceptance through real browser controls and local storage. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const url = fs.readFileSync(process.argv[2], "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
    async function ask(prompt) {
      await page.locator("#new-session").click();
      await page.locator("#prompt").fill(prompt);
      await page.locator("#send").click();
    }
    async function panel() {
      if (!await page.locator("#saved-preferences").evaluate(node => node.open))
        await page.locator("#saved-preferences > summary").click();
      await page.locator("#preference-current").filter({hasNotText: "Loading"}).waitFor();
    }
    if (process.argv.includes("--restored")) {
      await panel();
      await page.locator("#preference-current").filter({hasText: "Numbered steps"}).waitFor();
      await page.locator("#saved-preferences > summary").click();
      await ask("demo procedure");
      await page.locator("#status").filter({hasText: "Completed"}).waitFor();
      assert.equal(await page.locator("#history .message.assistant ol li").count(), 2);
      assert.deepEqual(errors, []);
      console.log("Preference restored and applied after server restart.");
      return;
    }
    await ask("以后操作说明默认用编号步骤");
    await page.locator("#preference-proposal").waitFor();
    assert.equal(await page.locator("#approval").isVisible(), false);
    await panel();
    await page.locator("#preference-current").filter({hasText: "No saved preference"}).waitFor();
    await page.reload();
    await page.locator("#preference-proposal").waitFor();
    await page.locator("#preference-confirm").click();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    await panel();
    await page.locator("#preference-current").filter({hasText: "Numbered steps"}).waitFor();
    await page.locator("#saved-preferences > summary").click();
    await ask("demo procedure");
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    assert.equal(await page.locator("#history .message.assistant ol li").count(), 2);
    await panel();
    await page.getByText("Preference use in this conversation", {exact: true}).click();
    await page.locator("#preference-history").filter({hasText: "numbered_steps"}).waitFor();
    await page.locator("#procedure-format").selectOption("short_paragraphs");
    await page.locator("#preference-save").click();
    await page.locator("#preference-current").filter({hasText: "Short paragraphs"}).waitFor();
    await page.reload();
    await panel();
    await page.locator("#preference-current").filter({hasText: "Short paragraphs"}).waitFor();

    // Server-side conflict while a chat proposal is waiting.
    await page.locator("#saved-preferences > summary").click();
    await ask("以后操作说明默认用编号步骤");
    await page.locator("#preference-proposal").waitFor();
    await panel();
    await page.locator("#preference-delete").click();
    await page.locator("#preference-current").filter({hasText: "No saved preference"}).waitFor();
    await page.locator("#saved-preferences > summary").click();
    await page.locator("#preference-confirm").click();
    await page.locator("#error").filter({hasText: "Preferences changed"}).waitFor();
    await page.locator("#cancel").click();
    await page.locator("#status").filter({hasText: "Cancelled"}).waitFor();

    // A failed management save must leave the successful profile intact.
    await panel();
    await page.route("**/api/preferences", async route => {
      if (route.request().method() === "POST")
        return route.fulfill({status: 503, contentType: "application/json", body: '{"error":"Preferences are unavailable."}'});
      return route.continue();
    });
    await page.locator("#preference-save").click();
    await page.locator("#error").filter({hasText: "Preferences are unavailable"}).waitFor();
    await page.locator("#preference-current").filter({hasText: "No saved preference"}).waitFor();
    assert.equal(await page.locator("#preference-feedback").innerText(), "");
    await page.unroute("**/api/preferences");
    await page.locator("#saved-preferences > summary").click();

    await ask("记住以后操作说明用编号步骤");
    await page.locator("#preference-proposal").waitFor();
    await page.locator("#preference-deny").click();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    await ask("这次用编号步骤");
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    assert.equal(await page.locator("#preference-proposal").isVisible(), false);
    await panel();
    await page.locator("#preference-current").filter({hasText: "No saved preference"}).waitFor();
    for (const width of [320, 768, 1280]) {
      await page.setViewportSize({width, height: 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    }
    assert.deepEqual(errors, []);
    await page.locator("#procedure-format").selectOption("numbered_steps");
    await page.locator("#preference-save").click();
    await page.locator("#preference-current").filter({hasText: "Numbered steps"}).waitFor();
    console.log("Preferences passed: confirmation, deny, cancellation, stale proposal, edit, delete, refresh, format recall, failed save, responsive UI.");
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED")); process.exitCode=1;});
