/* Walk through the real setup UI with an offline provider double. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const [log, calls, scenario] = process.argv.slice(2);
  const url = fs.readFileSync(log, "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const count = () => fs.existsSync(calls) ? fs.readFileSync(calls, "utf8").trim().split("\n").length : 0;
  const initialCalls = count();
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 844}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    const form = page.locator("#model-setup");
    const prompt = page.locator("#prompt");
    if (scenario === "clean") {
      await form.getByRole("heading", {name: "Connect DeepSeek"}).waitFor();
      assert.match(await form.innerText(), /deepseek-flash/);
      assert.equal(await prompt.isVisible(), false);
      assert.equal(count(), initialCalls);
      const key = page.getByLabel("DeepSeek API key");
      const save = page.getByRole("button", {name: "Save and start chatting"});
      await key.fill("invalid key with spaces");
      await save.click();
      await page.getByRole("alert").filter({hasText: "without spaces"}).waitFor();
      await key.fill("browser-fixture-key");
      await save.click();
      await form.waitFor({state: "hidden"});
      assert.equal(await key.inputValue(), "");
    } else {
      assert.ok(["saved", "existing"].includes(scenario));
    }
    await prompt.waitFor();
    await form.waitFor({state: "hidden"});
    assert.equal(await page.getByRole("button", {name: "Model setup", exact: true}).isVisible(), scenario !== "existing");
    assert.equal(count(), initialCalls);
    if (scenario === "saved") {
      await page.locator("#history .assistant").getByText("Hello from the offline model.", {exact: true}).waitFor();
    } else {
      await prompt.fill("Hello");
      await page.locator("#send").click();
      await page.locator("#history .assistant").getByText("Hello from the offline model.", {exact: true}).waitFor();
      assert.equal(count(), initialCalls + 1);
    }
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    assert.deepEqual(errors, []);
    console.log(`First-start Chrome check passed: ${scenario}.`);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
