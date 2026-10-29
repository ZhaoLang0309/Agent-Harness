/* Offline browser smoke test. Pass the demo server's launch log as argument. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const log = fs.readFileSync(process.argv[2], "utf8");
  const url = log.match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true,
    executablePath: process.env.CHROME_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 900}});
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
    await page.locator("#new-session").click();
    await page.locator("#status").filter({hasText: "Ready"}).waitFor();
    assert.match(await page.locator("#mode").innerText(), /OFFLINE DEMO/);
    assert.equal(await page.evaluate(() => location.hash), "");
    await page.locator("#prompt").fill("read README.md");
    await page.locator("#send").click();
    await page.locator("#approval").waitFor();
    await page.reload();
    await page.locator("#approval").waitFor();
    await page.locator("#approve").click();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    assert.match(await page.locator("#conversation").innerText(), /Agent Harness/);
    const history = await page.locator("#conversation").innerText();
    await page.locator("#prompt").fill("read README.md");
    await page.locator("#send").click();
    await page.locator("#approval").waitFor();
    await page.locator("#deny").click();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    assert.match(await page.locator("#conversation").innerText(), /tool_denied/);
    await page.locator("#new-session").click();
    await page.getByRole("heading", {name: "What are we working on?"}).waitFor();
    await page.locator("#prompt").fill("wait");
    await page.locator("#send").click();
    await page.locator("#cancel").waitFor();
    await page.locator("#cancel").click();
    await page.locator("#status").filter({hasText: "Cancelled"}).waitFor();
    await page.locator("#sessions button").filter({hasText: "read README.md"}).last().click();
    await page.locator("#history .user-content").filter({hasText: "read README.md"}).first().waitFor();
    assert.ok((await page.locator("#conversation").innerText()).includes(history));
    await page.reload();
    await page.locator("#history .user-content").filter({hasText: "read README.md"}).first().waitFor();
    for (const width of [320, 768, 1280]) {
      await page.setViewportSize({width, height: 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    }
    await page.setViewportSize({width: 1280, height: 900});
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    if (process.argv[3]) await page.screenshot({path: process.argv[3], fullPage: true});
    assert.deepEqual(errors, []);
    console.log("Browser checks passed: approve, deny, cancel, refresh, sessions, responsive layout; no page errors.");
  } finally {
    await browser.close();
  }
})().catch((error) => {console.error(error.message.replace(/#token=[\w-]+/g, "#token=[redacted]")); process.exitCode = 1;});
