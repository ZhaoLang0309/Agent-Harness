/* Follow the application returned by one confirmed write through a second employee's new session. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const log = fs.readFileSync(process.argv[2], "utf8");
  const recover = process.argv.includes("--recover");
  const verifyResult = process.argv.includes("--verify-result");
  const urls = new Map([...log.matchAll(/^(E-\d{3}) (http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+)$/gm)]
    .map(([, employee, url]) => [employee, url]));
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  const errors = [];
  try {
    async function open(employee) {
      const page = await (await browser.newContext()).newPage();
      page.on("pageerror", error => errors.push(error.message));
      await page.goto(urls.get(employee));
      await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
      return page;
    }
    async function send(page, text, acceptanceStatus) {
      const escaped = text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const turns = page.locator("#history .knowledge-turn").filter({
        has: page.locator(".user-content").filter({hasText: new RegExp(`^${escaped}$`)}),
      });
      const previous = await turns.count();
      await page.locator("#prompt").fill(text);
      await page.locator("#send").click();
      const turn = turns.nth(previous);
      const reply = turn.locator(".message.assistant");
      await reply.waitFor();
      if (acceptanceStatus) assert.equal(await turn.getAttribute("data-acceptance-status"), acceptanceStatus);
      return reply.innerText();
    }
    async function newConversation(page) {
      const previous = await page.evaluate(() => sessionStorage.getItem("harness-session"));
      await page.locator("#new-session").click();
      await page.waitForFunction(key => sessionStorage.getItem("harness-session") !== key, previous);
      await page.locator("#history .empty").waitFor();
    }

    const [sender, recipient] = await Promise.all([open("E-101"), open("E-102")]);
    const plan = await send(sender, "我们是校内二级单位，要托管一台用于全校教学的服务器，给我办理计划。");
    assert.match(plan, /服务器托管办理计划/);
    assert.match(plan, /网上办事大厅/);
    const planTurn = sender.locator("#history .knowledge-turn").last();
    assert.equal(await planTurn.locator(".service-route").textContent(), "服务器托管");
    assert.ok(await planTurn.locator(".plan-step .citation").count());

    assert.match(await send(sender, "提交草稿 HD-0001"), /核对草稿/);
    const submission = sender.locator("#hosting-submission");
    const preview = sender.locator('#hosting-submission[data-status="awaiting_confirmation"]');
    await preview.waitFor();
    const submissionId = await submission.getAttribute("data-submission-id");
    assert.match(submissionId, /^SUB-[a-f0-9]{32}$/);
    await sender.locator("#hosting-submit-confirm").click();
    if (recover) {
      const unknown = sender.locator('#hosting-submission[data-status="unknown"]');
      const check = sender.locator("#hosting-receipt-check");
      await unknown.waitFor();
      await sender.waitForFunction(() => !document.getElementById("hosting-receipt-check").disabled);
      assert.match(await unknown.innerText(), /待核实/);
      assert.doesNotMatch(await unknown.innerText(), /申请编号/);
      await sender.reload();
      await unknown.waitFor();
      assert.equal(await unknown.getAttribute("data-submission-id"), submissionId);
      assert.match(await send(sender, "提交草稿 HD-0001"), /待核实/);
      await sender.locator("#hosting-submit-confirm").waitFor({state: "hidden"});
      await check.click();
    }
    const accepted = sender.locator('#hosting-submission[data-status="accepted"]');
    await accepted.waitFor();
    assert.equal(await accepted.getAttribute("data-submission-id"), submissionId);
    assert.equal(await accepted.getAttribute("data-attempt"), "1");
    const number = (await accepted.innerText()).match(/申请编号：(HT-\d{4})/)[1];
    assert.match(await send(sender, `${number} 进度如何？`), /审批中/);
    assert.match(await send(sender, `保存 ${number}，下次确认上架安排。`), /已保存/);
    await newConversation(sender);
    assert.ok((await send(sender, `继续服务器托管 ${number}`)).includes(number));
    await sender.locator("#active-hosting-case").filter({hasText: number}).waitFor();

    assert.match(await send(sender, `交接 ${number} 给 E-102，备注：确认上架安排`), /核对交接预览/);
    await sender.locator("#handoff-send").click();
    await recipient.locator("#hosting-handoff-summary").click();
    const incoming = recipient.locator(".hosting-handoff-card").filter({hasText: number});
    await incoming.filter({hasText: "Responsible: E-101"}).waitFor();
    await incoming.getByRole("button", {name: "Accept", exact: true}).click();
    await incoming.filter({hasText: "Responsible: E-102"}).waitFor();
    assert.match(await send(recipient, `${number} 进度如何？`), /审批中/);
    assert.match(await send(recipient, `保存 ${number}，下次确认上架安排。`), /已保存/);
    await newConversation(recipient);
    const resumed = await send(recipient, `继续服务器托管 ${number}`);
    assert.ok(resumed.includes(number));
    assert.match(resumed, /确认上架安排/);
    await recipient.locator("#active-hosting-case").filter({hasText: number}).waitFor();
    if (verifyResult) {
      const question = "这单办结了吗？";
      const pending = await send(recipient, question, "pending");
      assert.ok(pending.includes(number));
      assert.match(pending, /已审批通过.*等待验收.*尚未办结/);

      const returned = await send(recipient, question, "returned");
      assert.ok(returned.includes(number));
      assert.match(returned, /指定机位安装记录缺失/);
      assert.match(returned, /请补齐安装确认/);
      const returnedAt = returned.match(/AC-WORKFLOW-R1.*记录时间：(\S+)/)[1];

      await recipient.reload();
      await recipient.locator("#active-hosting-case").filter({hasText: number}).waitFor();
      await recipient.locator('#history [data-acceptance-status="returned"]').waitFor();
      const passed = await send(recipient, question, "passed");
      assert.ok(passed.includes(number));
      assert.match(passed, /已办结.*补正后指定机位安装已核验/);
      const passedAt = passed.match(/AC-WORKFLOW-R2.*记录时间：(\S+)/)[1];
      assert.ok(Date.parse(passedAt) > Date.parse(returnedAt));
      assert.doesNotMatch(passed, /指定机位安装记录缺失/);
    }
    assert.deepEqual(errors, []);
    const scenario = recover ? "after post-commit response loss" : "with the original submit response";
    console.log(`Full hosting workflow passed for ${number} ${scenario} across two employees and new conversations.`);
    if (verifyResult) console.log(`${number}: pending, returned, corrected, and verified complete.`);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
