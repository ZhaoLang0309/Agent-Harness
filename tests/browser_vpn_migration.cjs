/* Two services share the read, save and resume conversation flow. */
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
      if (status) assert.equal(await turn.getAttribute("data-lookup-status"), status, text);
      return reply.innerText();
    }

    assert.match(await send("VPN 工单进度如何？"), /请提供一个VPN 工单编号/);
    await page.reload();
    await page.getByText("请提供一个VPN 工单编号", {exact: false}).waitFor();
    assert.match(await send("VPN-1001", "found"), /VPN-1001：处理中/);
    assert.match(await send("保存 VPN-1001，下次确认诊断反馈。", "found"), /已保存VPN事项/);
    assert.match(await send("保存 HT-1001", "found"), /已保存服务器托管事项/);

    const previous = await page.evaluate(() => sessionStorage.getItem("harness-session"));
    await page.locator("#new-session").click();
    await page.waitForFunction(key => sessionStorage.getItem("harness-session") !== key, previous);
    await page.locator("#history .empty").waitFor();
    const resumed = await send("继续 VPN-1001", "found");
    assert.match(resumed, /待用户反馈/);
    assert.match(resumed, /确认诊断反馈/);
    assert.match(resumed, /2026-11-20T10:00:00\+08:00/);

    await send("切换到 HT-1001", "found");
    assert.match(await send("这单现在呢？", "found"), /HT-1001.*已审批通过/);
    await send("切换到 VPN-1001", "found");
    await page.reload();
    await page.locator("#active-hosting-case").filter({hasText: "VPN-1001"}).waitFor();
    assert.match(await send("这单现在呢？", "found"), /VPN-1001.*待用户反馈/);
    assert.match(await send("查 VPN 工单进度，编号 HT-1001"), /请提供一个VPN 工单编号/);

    const unavailable = await send("VPN-1001 进度如何？", "unavailable");
    assert.match(unavailable, /暂时无法核实/);
    assert.doesNotMatch(unavailable, /待用户反馈/);
    const denied = await send("VPN-2001 进度如何？", "not_found");
    assert.doesNotMatch(denied, /处理中|记录更新时间/);
    assert.equal(await send("VPN-9999 进度如何？", "not_found"), denied);
    assert.match(await send("VPN 怎么报障？"), /Offline routing preview/);
    const failedSwitch = await send("切换到 HT-1001", "unavailable");
    assert.match(failedSwitch, /待重试事项：HT-1001/);
    await page.locator("#active-hosting-case").filter({hasText: "VPN-1001"}).waitFor();
    assert.match(await send("重试", "found"), /已切换到服务器托管事项 HT-1001/);
    await page.locator("#active-hosting-case").filter({hasText: "HT-1001"}).waitFor();
    assert.deepEqual(errors, []);
    console.log("VPN migration passed in Chrome: fresh resume, cross-service switching, mismatched identifiers, timeout and authorization.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
