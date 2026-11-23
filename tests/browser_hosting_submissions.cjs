/* WS acceptance against the local UI and synthetic service hall. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const log = fs.readFileSync(process.argv[2], "utf8");
  const url = log.match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const local = new URL(url);
  const token = local.hash.slice("#token=".length);
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();

    const pane = page.locator("#hosting-submission");
    const confirm = page.locator("#hosting-submit-confirm");
    const message = () => page.locator("#hosting-submission-message").innerText();
    const status = name => page.locator(`#hosting-submission[data-status="${name}"]`).waitFor();
    const identifier = () => pane.getAttribute("data-submission-id");
    const sessionId = () => page.evaluate(() => sessionStorage.getItem("harness-session"));
    const headers = {Authorization: `Bearer ${token}`};
    const path = (id, suffix = "") => `${local.origin}/api/sessions/${id}${suffix}`;

    async function newSession() {
      const previous = await sessionId();
      await page.locator("#new-session").click();
      await page.waitForFunction(key => {
        const current = sessionStorage.getItem("harness-session");
        return current && current !== key;
      }, previous);
      await page.locator("#history .empty").waitFor();
    }

    async function submit(prompt) {
      const escaped = prompt.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const user = page.locator(".user-content").filter({hasText: new RegExp(`^${escaped}$`)});
      const turns = page.locator("#history .knowledge-turn").filter({has: user});
      const index = await turns.count();
      await page.locator("#prompt").fill(prompt);
      await page.locator("#send").click();
      const reply = turns.nth(index).locator(".message.assistant");
      await reply.waitFor();
      return reply.innerText();
    }

    async function preview(draft) {
      await submit(`提交草稿 ${draft}`);
      await status("awaiting_confirmation");
      await page.locator("#hosting-submission-preview").filter({hasText: draft}).waitFor();
    }

    await newSession();
    await preview("HD-0001");
    assert.match(await page.locator("#hosting-submission-preview").innerText(), /模拟教学单位/);
    const sid = await sessionId();
    const pending = (await (await page.request.get(path(sid), {headers})).json()).hosting_submission;
    assert.equal(pending.status, "awaiting_confirmation");
    await page.reload();
    await status("awaiting_confirmation");
    await confirm.click();
    await status("accepted");
    const accepted = await message();
    const application = accepted.match(/HT-\d{4}/)[0];
    assert.match(accepted, /申请已受理/);
    assert.match(await submit(`${application} 进度如何？`), /审批中/);

    const decide = () => page.request.post(path(sid, "/hosting-confirmation"), {
      headers, data: {approval_id: pending.confirmation_id, allowed: true},
    });
    const repeats = await Promise.all([decide(), decide()]);
    for (const response of repeats) {
      assert.equal(response.status(), 200);
      assert.match((await response.json()).message, new RegExp(application));
    }

    await newSession();
    assert.match(await submit("提交草稿 HD-0002"), /草稿缺少/);
    assert.match(await submit("提交草稿 HD-0003"), /无权/);
    await pane.waitFor({state: "hidden"});
    await preview("HD-0006");
    await page.locator("#hosting-submit-cancel").click();
    await status("cancelled");
    await confirm.waitFor({state: "hidden"});

    await preview("HD-0006");
    await confirm.click();
    await status("not_accepted");
    assert.match(await message(), /草稿版本已变更/);
    await preview("HD-0007");
    await confirm.click();
    await status("not_accepted");
    assert.match(await message(), /提交权限已变更/);
    await submit("提交草稿 HD-0008");
    await status("expired");
    await confirm.waitFor({state: "hidden"});

    await newSession();
    await preview("HD-0004");
    await confirm.click();
    await status("unknown");
    const lost = await identifier();
    assert.doesNotMatch(await message(), /申请编号/);
    await page.reload();
    await status("unknown");
    assert.equal(await identifier(), lost);
    await page.locator("#hosting-receipt-check").click();
    await status("accepted");
    assert.match(await message(), /申请编号：HT-\d{4}/);

    await newSession();
    await preview("HD-0005");
    const original = await identifier();
    await confirm.click();
    await status("unknown");
    assert.match(await submit(`查询提交回执 ${original}`), /待核实/);
    assert.match(await submit("提交草稿 HD-0005"), /待核实/);
    await confirm.waitFor({state: "hidden"});
    assert.match(await submit(`查询提交回执 ${original}`), /本次未受理/);
    await status("not_accepted");
    await preview("HD-0005");
    assert.equal(await identifier(), original);
    assert.equal(await pane.getAttribute("data-attempt"), "2");
    await confirm.click();
    await status("accepted");
    assert.equal(await identifier(), original);
    assert.deepEqual(errors, []);
    console.log("WS-01 through WS-06 passed in Chrome, including durable confirmation, duplicate requests, and reconciliation.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
