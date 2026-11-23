/* Read current, returned, stale and inaccessible hosting acceptance records. */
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

    async function send(text, status) {
      const escaped = text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const user = page.locator(".user-content").filter({hasText: new RegExp(`^${escaped}$`)});
      const turns = page.locator("#history .knowledge-turn").filter({has: user});
      const previous = await turns.count();
      await page.locator("#prompt").fill(text);
      await page.locator("#send").click();
      const turn = turns.nth(previous);
      const reply = turn.locator(".message.assistant");
      await reply.waitFor();
      if (status) assert.equal(await turn.getAttribute("data-acceptance-status"), status, text);
      return reply.innerText();
    }

    assert.match(await send("服务器托管办结了吗？"), /请提供.*申请编号/);
    await page.reload();
    await page.getByText("请提供一个服务器托管申请编号", {exact: false}).waitFor();
    assert.match(await send("HT-1001", "pending"), /已审批通过.*尚未办结/);
    await send("保存 HT-1002");
    await send("继续服务器托管 HT-1002");
    await page.reload();
    await page.locator("#active-hosting-case").filter({hasText: "HT-1002"}).waitFor();
    const accepted = await send("这单办结了吗？", "passed");
    assert.match(accepted, /HT-1002 已办结.*指定机位安装已核验/);
    assert.match(accepted, /2026-11-20T10:30:00\+08:00/);

    const returned = await send("HT-1003 验收结果如何？", "returned");
    assert.match(returned, /指定机位安装记录缺失/);
    assert.match(returned, /请补齐安装确认/);
    const corrected = await send("HT-1003 验收结果如何？", "passed");
    assert.match(corrected, /已办结.*补正后指定机位安装已核验/);

    const stale = await send("HT-1004 办结了吗？", "stale");
    assert.match(stale, /旧实施版本.*暂无法核实/);
    assert.doesNotMatch(stale, /旧机位已核验/);

    await send("保存 HT-1005");
    await send("切换到 HT-1005");
    assert.match(await send("这单办结了吗？", "passed"), /HT-1005 已办结/);
    const timeout = await send("这单办结了吗？", "unavailable");
    assert.match(timeout, /暂时无法核实当前验收结果/);
    assert.doesNotMatch(timeout, /已办结|指定机位/);
    const revoked = await send("这单办结了吗？", "not_found");
    assert.match(revoked, /未找到当前账号可查看的申请/);
    assert.doesNotMatch(revoked, /已办结|验收依据|记录时间/);
    await page.locator("#active-hosting-case").filter({hasText: "HT-1005"}).waitFor();
    await page.reload();
    await page.locator('#history [data-acceptance-status="not_found"]').waitFor();
    assert.deepEqual(errors, []);
    console.log("AC-01 through AC-05 passed in Chrome, including correction, stale evidence, and revoked access.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
