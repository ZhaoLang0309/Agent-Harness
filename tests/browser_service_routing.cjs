/* Service-routing acceptance through the offline GDUT browser demo. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");
const cases = require("./fixtures/gdut_service_routes.json");

(async () => {
  const url = fs.readFileSync(process.argv[2], "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText:"OFFLINE DEMO"}).waitFor();
    async function submit(prompt) {
      await page.locator("#prompt").fill(prompt);
      await page.locator("#send").click();
      const turn = page.locator("#history .knowledge-turn").filter({hasText:prompt}).last();
      await turn.locator(".message.assistant").waitFor();
      return turn;
    }
    for (const item of cases) {
      await page.locator("#new-session").click();
      let turn = await submit(item.prompt);
      if (item.reply) {
        assert.match(await turn.locator(".message.assistant").innerText(), new RegExp(item.reply));
        assert.equal(await turn.locator(".source-card").count(), 0);
        if (!item.followup) continue;
        await page.reload();
        await page.locator("#history .message.assistant").filter({hasText:item.reply}).waitFor();
        turn = await submit(item.followup);
      }
      assert.equal(await turn.locator(".service-route").textContent(), item.service);
      assert.match(await turn.locator(".message.assistant").innerText(), new RegExp(item.answer));
      if (item.sources.length) {
        assert.ok(await turn.locator(".source-card").count());
        assert.ok(await turn.locator(".citation").count() >= item.sources.length);
      } else {
        assert.match(await turn.locator(".turn-notice").innerText(), /Insufficient evidence/);
      }
    }
    assert.deepEqual(errors, []);
    console.log("SR-01 through SR-08 passed in Chrome, including reload while awaiting priority.");
  } finally { await browser.close(); }
})().catch(error => {console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));process.exitCode=1;});
