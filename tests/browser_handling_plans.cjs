/* E4 handling-plan acceptance against the scripted demo and local GDUT index. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");
const cases = require("./fixtures/gdut_handling_plans.json");

(async () => {
  const log = fs.readFileSync(process.argv[2], "utf8");
  const url = log.match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();

    async function submit(prompt, selector) {
      await page.locator("#prompt").fill(prompt);
      await page.locator("#send").click();
      const turn = page.locator("#history .knowledge-turn").filter({hasText: prompt}).last();
      await turn.locator(selector).waitFor();
      return turn;
    }

    for (const item of cases) {
      await page.locator("#new-session").click();
      let turn = await submit(item.prompt, item.failure ? ".turn-notice" :
        item.clarification ? ".message.assistant" : ".handling-plan");
      if (item.clarification) {
        assert.ok((await turn.locator(".message.assistant").innerText()).includes(item.clarification), item.id);
        assert.equal(await turn.locator(".handling-plan").count(), 0, item.id);
        await page.reload();
        await page.locator("#history .message.assistant").filter({hasText: item.clarification}).waitFor();
        turn = await submit(item.followup, ".handling-plan");
      }
      assert.equal(await turn.locator(".service-route").textContent(), item.service, item.id);
      if (item.failure) {
        assert.match(await turn.locator(".turn-notice").innerText(), /Knowledge is unavailable/, item.id);
        assert.equal(await turn.locator(".handling-plan").count(), 0, item.id);
        continue;
      }
      assert.equal(await turn.locator(".plan-step").count(), item.steps.length, item.id);
      assert.equal(await turn.locator('.plan-step[data-status="proposed"]').count(),
        item.blocked ? 0 : item.steps.length, item.id);
      if (item.gap) assert.ok((await turn.locator(".plan-gaps").innerText()).includes(item.gap), item.id);
      if (item.blocked) {
        assert.match(await turn.locator(".plan-blocked").innerText(), /Blocked/, item.id);
        assert.ok(!(await turn.locator(".handling-plan").innerText()).includes("重新扫码"), item.id);
        assert.equal(await turn.locator(".citation").count(), 0, item.id);
      } else {
        const sources = turn.locator(".source-card summary");
        for (const location of item.locations) {
          await sources.filter({hasText: `${location} · Cited`}).waitFor();
        }
        const citation = turn.locator(".plan-step .citation").first();
        const sourceId = await citation.getAttribute("aria-controls");
        await citation.click();
        assert.equal(await page.locator(`[id="${sourceId}"]`).getAttribute("open"), "", item.id);
      }
      if (item.id === "HP-02") {
        const actions = await turn.locator(".plan-action").allTextContents();
        assert.match(actions[3], /网上办事大厅/);
        assert.match(actions[4], /确认审批/);
        assert.match(actions[5], /审批通过后/);
        assert.match(await turn.locator(".plan-prerequisites").last().textContent(), /Requires steps 5/);
        const checks = await turn.locator(".plan-checkpoint").allTextContents();
        assert.deepEqual(checks.map(check => check.split(" · ")[0]), ["Suggested check", "Source requirement"]);
      }
      await page.reload();
      await page.locator("#history .handling-plan").waitFor();
    }
    assert.deepEqual(errors, []);
    console.log("HP-01 through HP-07 passed in Chrome, including reload and evidence faults.");
  } finally { await browser.close(); }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
