/* Browse a saved conversation and cite the uploaded bytes in the real UI. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const [log, scenario = "import"] = process.argv.slice(2);
  const url = fs.readFileSync(log, "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("dialog", dialog => dialog.accept());
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
    const send = async text => {
      await page.locator("#prompt").fill(text);
      await page.locator("#send").click();
    };
    const history = page.locator("#history");
    if (scenario === "import") {
      await send("hello before import");
      await history.getByText("hello before import", {exact: true}).waitFor();
      await page.getByText("Knowledge base", {exact: true}).click();
      const upload = async (name, bytes, button) => {
        await page.locator("#document-file").setInputFiles({name, mimeType: "text/plain", buffer: Buffer.from(bytes)});
        await page.getByRole("button", {name: button, exact: true}).click();
      };
      await upload("guide.md", "Heading\n\nAsset code: ZX-14\nKeep the receipt.", "Import document");
      await page.locator("#document-status").filter({hasText: "Ready · guide.md · Keyword search"}).waitFor();
      await page.locator("#knowledge-mode").selectOption("required");
      await send("Asset code");
      await history.getByRole("button", {name: /Show evidence/}).first().click();
      const source = history.locator("details.source-card[open]").first();
      assert.match(await source.innerText(), /guide.md · Lines 3–4/);
      assert.match(await source.innerText(), /Asset code: ZX-14/);
      assert.equal(await source.locator("a").count(), 0);
      await history.getByText("hello before import", {exact: true}).waitFor();
      await upload("invalid.md", Buffer.from([0xff]), "Replace document");
      await page.locator("#document-status").filter({hasText: "UTF-8"}).waitFor();
      await upload("new.md", "Asset code: ZX-16", "Replace document");
      await page.locator("#document-status").filter({hasText: "Ready · new.md"}).waitFor();
      await send("星际宇宙超新星");
      await history.getByText("No evidence was admitted for this query.", {exact: true}).waitFor();
    } else {
      await history.getByText("hello before import", {exact: true}).waitFor();
      await history.getByRole("button", {name: /Show evidence/}).first().click();
      assert.match(await history.locator("details.source-card[open]").first().innerText(), /Asset code: ZX-14/);
      await page.getByText("Knowledge base", {exact: true}).click();
      await page.locator("#document-status").filter({hasText: "Ready · new.md"}).waitFor();
    }
    assert.deepEqual(errors, []);
    console.log(`Browser document acceptance passed: ${scenario}.`);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
