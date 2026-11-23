/* Offline BQ acceptance through the normal Web run and session flows. */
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

    const newSession = () => page.locator("#new-session").click();
    async function submit(prompt, outcome) {
      await page.locator("#prompt").fill(prompt);
      await page.locator("#send").click();
      const userText = new RegExp(`^${prompt.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`);
      const user = page.locator(".user-content").filter({hasText: userText});
      const turn = page.locator("#history .knowledge-turn").filter({has: user}).last();
      const reply = turn.locator(".message.assistant");
      await reply.waitFor();
      if (outcome) assert.equal(await turn.getAttribute("data-lookup-status"), outcome, prompt);
      assert.equal(await turn.locator(".source-card").count(), 0);
      return reply.innerText();
    }

    await newSession();
    let answer = await submit("HT-1001 审批过了吗？", "found");
    assert.match(answer, /HT-1001.*已审批通过/);
    assert.match(answer, /等待网络中心安排托管/);
    assert.match(answer, /模拟网上办事大厅.*2026-11-20T10:30:00\+08:00/);

    await newSession();
    answer = await submit("我的服务器托管申请审批过了吗？");
    assert.match(answer, /请提供一个服务器托管申请编号/);
    await page.reload();
    await page.getByText("请提供一个服务器托管申请编号", {exact: false}).waitFor();
    assert.match(await submit("ht-1001", "found"), /已审批通过/);

    await newSession();
    const missing = await submit("HT-9999 进度如何？", "not_found");
    assert.match(missing, /未找到当前账号可查看的申请/);

    await newSession();
    await submit("HT-1001 进度如何？", "found");
    answer = await submit("这单现在呢？", "unavailable");
    assert.match(answer, /暂时无法核实当前进度/);
    assert.doesNotMatch(answer, /已审批通过|未找到|记录更新时间/);
    await page.reload();
    await page.locator('#history [data-lookup-status="unavailable"]').waitFor();

    await newSession();
    const older = await submit("HT-1001 进度如何？", "found");
    assert.match(older, /审批中/);
    assert.match(older, /2026-11-20T09:00:00\+08:00/);
    answer = await submit("这单现在呢？", "found");
    assert.match(answer, /已审批通过/);
    assert.match(answer, /2026-11-20T10:30:00\+08:00/);

    await newSession();
    assert.equal(await submit("我是研究单位，查 HT-2001 审批进度。", "not_found"), missing);
    await submit("HT-1001 进度如何？", "found");
    assert.equal(await submit("这单现在呢？", "not_found"), missing);
    await page.reload();
    const misses = page.locator('#history [data-lookup-status="not_found"]');
    await misses.first().waitFor();
    assert.equal(await misses.count(), 2);
    assert.deepEqual(errors, []);
    console.log("BQ-01 through BQ-06 passed in Chrome, including reload, timeout, record refresh, and access revocation.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
