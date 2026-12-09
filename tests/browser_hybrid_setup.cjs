/* Exercise download consent, publication and a grounded reply on the new revision. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const url = fs.readFileSync(process.argv[2], "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
    await page.getByText("Knowledge base", {exact: true}).click();
    await page.locator("#document-file").setInputFiles({name: "guide.md", mimeType: "text/plain",
      buffer: Buffer.from("Asset code: ZX-14")});
    await page.getByRole("button", {name: "Import document", exact: true}).click();
    await page.locator("#document-status").filter({hasText: "Keyword search"}).waitFor();
    const original = await page.locator("#knowledge-version").innerText();
    const enable = page.getByRole("button", {name: "Enable hybrid search", exact: true});
    let confirmations = 0;
    page.on("dialog", dialog => {
      confirmations++;
      return confirmations === 1 ? dialog.dismiss() : dialog.accept();
    });
    await enable.click();
    await page.locator("#document-status").filter({hasText: "Keyword search"}).waitFor();
    assert.equal(await page.locator("#knowledge-version").innerText(), original);
    await enable.click();
    await page.locator("#document-status").filter({hasText: "Hybrid search"}).waitFor();
    assert.equal(confirmations, 2);
    assert.notEqual(await page.locator("#knowledge-version").innerText(), original);
    await page.locator("#knowledge-mode").selectOption("required");
    await page.locator("#prompt").fill("Asset code");
    await page.locator("#send").click();
    await page.getByRole("button", {name: /Show evidence/}).first().click();
    assert.match(await page.locator("details.source-card[open]").first().innerText(), /Asset code: ZX-14/);
    assert.deepEqual(errors, []);
    console.log("Hybrid setup Chrome acceptance passed with local download and scripted model.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
