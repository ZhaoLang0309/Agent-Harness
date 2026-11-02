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
    await page.locator("#prompt").fill("误删 VPN 令牌配置后，直接重新扫码就行吗？");
    await page.locator("#send").click();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    const sources = page.locator(".source-card");
    assert.ok(await sources.count() >= 2);
    await sources.first().locator("summary").click();
    const sourceText = await sources.first().locator("pre").innerText();
    if (pipeline) assert.ok(sourceText.length > 0);
    else assert.match(sourceText, /解除绑定/);
    assert.match(await sources.first().locator("small").innerText(), /SHA-256/);
    assert.equal(await page.locator("#history .user-content").innerText(), "误删 VPN 令牌配置后，直接重新扫码就行吗？");
    assert.match(await page.locator("#history").innerText(), /Offline retrieval preview only/);
    if (process.argv[3]) await page.screenshot({path: process.argv[3], fullPage: true});
    await page.reload();
    await page.locator(".source-card").first().waitFor();
    assert.ok(await page.locator(".source-card").count() >= 2);
    await page.locator("#prompt").fill("xyzunmatched");
    await page.locator("#send").click();
    await page.locator("#history .user-content").filter({hasText: "xyzunmatched"}).waitFor();
    await page.locator("#status").filter({hasText: "Completed"}).waitFor();
    assert.match(await page.locator("#knowledge").innerText(),
      pipeline ? /answer reports insufficient evidence/ : /No evidence admitted/);
    await page.locator("#new-session").click();
    await page.getByRole("heading", {name: "What are we working on?"}).waitFor();
    assert.equal(await page.locator("#knowledge").isVisible(), false, "Sources must clear in a new session");
    await page.locator("#prompt").fill("wait");
    await page.locator("#send").click();
    await page.locator("#cancel").waitFor();
    await page.locator("#cancel").click();
    await page.locator("#status").filter({hasText: "Cancelled"}).waitFor();
    for (const width of [320, 768, 1280]) {
      await page.setViewportSize({width, height: 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `Overflow at ${width}px`);
    }
    assert.deepEqual(errors, []);
    console.log("Knowledge browser checks passed: original input, sources, citation labels, refresh, no-match, session isolation, cancellation, responsive layout.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message.replace(/#token=[\w-]+/g, "#token=[redacted]")); process.exitCode = 1; });
