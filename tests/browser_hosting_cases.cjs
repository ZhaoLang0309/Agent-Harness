/* Offline CR acceptance through the normal Web conversation flow. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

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
    const selected = page.locator("#active-hosting-case");

    async function expectSelection(number) {
      if (number) await selected.filter({hasText: number}).waitFor();
      else await selected.waitFor({state: "hidden"});
    }

    async function submit(prompt, outcome, action) {
      const escaped = prompt.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const user = page.locator(".user-content").filter({hasText: new RegExp(`^${escaped}$`)});
      const turns = page.locator("#history .knowledge-turn").filter({has: user});
      const index = await turns.count();
      await page.locator("#prompt").fill(prompt);
      await page.locator("#send").click();
      const turn = turns.nth(index);
      const reply = turn.locator(".message.assistant");
      await reply.waitFor();
      if (outcome) assert.equal(await turn.getAttribute("data-lookup-status"), outcome, prompt);
      if (action) assert.equal(await turn.getAttribute("data-case-action"), action, prompt);
      return reply.innerText();
    }

    async function newSession() {
      const previous = await page.evaluate(() => sessionStorage.getItem("harness-session"));
      await page.locator("#new-session").click();
      await page.waitForFunction(key => {
        const current = sessionStorage.getItem("harness-session");
        return current && current !== key;
      }, previous);
      await page.locator("#history .empty").waitFor();
    }
    await newSession();
    await submit("HT-1001 进度如何？", "found");
    const saved = await submit("保存这项，下次确认上架安排。", "found", "case_save");
    assert.match(saved, /已保存服务器托管事项 HT-1001/);
    assert.match(saved, /审批中/);
    assert.match(await submit("保存 HT-1001", "found", "case_save"), /确认上架安排/);
    await submit("保存 HT-1002", "found", "case_save");
    await expectSelection(null);
    await page.reload();
    await page.locator('#history [data-case-action="case_save"]').last().waitFor();

    await newSession();
    await expectSelection(null);
    const resumed = await submit("继续服务器托管 HT-1001", "found", "case_resume");
    assert.match(resumed, /已审批通过/);
    assert.match(resumed, /2026-11-20T10:30:00\+08:00/);
    assert.match(resumed, /等待网络中心安排托管/);
    assert.match(resumed, /确认上架安排/);
    await expectSelection("HT-1001");

    await newSession();
    assert.match(await submit("继续服务器托管"), /请提供一个服务器托管申请编号/);
    await expectSelection(null);
    await page.reload();
    await page.getByText("请提供一个服务器托管申请编号", {exact: false}).waitFor();
    await submit("HT-1001", "found", "case_resume");
    await expectSelection("HT-1001");

    assert.match(await submit("切换到 HT-1002", "found", "case_switch"), /已切换到服务器托管事项 HT-1002/);
    await expectSelection("HT-1002");
    assert.match(await submit("这单现在呢？", "found"), /HT-1002.*已审批通过/);
    await page.reload();
    await expectSelection("HT-1002");

    await newSession();
    let failed = await submit("继续服务器托管 HT-1001", "unavailable", "case_resume");
    assert.match(failed, /暂时无法核实当前进度/);
    assert.doesNotMatch(failed, /已审批通过|确认上架安排/);
    await expectSelection(null);
    await page.reload();
    await page.locator('#history [data-lookup-status="unavailable"]').waitFor();
    await submit("重试", "found", "case_resume");
    await expectSelection("HT-1001");
    failed = await submit("切换到 HT-1002", "unavailable", "case_switch");
    assert.match(failed, /待重试事项：HT-1002/);
    assert.match(failed, /当前事项仍为 HT-1001/);
    await expectSelection("HT-1001");
    assert.match(await submit("重试", "found", "case_switch"), /已切换到服务器托管事项 HT-1002/);
    await expectSelection("HT-1002");

    await newSession();
    const denied = await submit("继续服务器托管 HT-1001", "not_found", "case_resume");
    assert.match(denied, /未找到当前账号可查看的申请/);
    assert.doesNotMatch(denied, /已审批通过|确认上架安排|记录更新时间/);
    await expectSelection(null);
    assert.deepEqual(errors, []);
    console.log("CR-01 through CR-05 passed in Chrome, including reload, switching, retry targeting, and access revocation.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
