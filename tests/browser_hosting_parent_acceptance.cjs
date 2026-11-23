/* Verify independent child outcomes and the separate parent acceptance in Chrome. */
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
      if (status) assert.equal(await turn.getAttribute("data-acceptance-status"), status);
      return reply.innerText();
    }

    await send("保存 HT-1001");
    await send("继续服务器托管 HT-1001");
    const question = "这单办结了吗？";
    const returned = await send(question, "returned");
    assert.match(returned, /HT-1001：待补正/);
    assert.match(returned, /指定机位安装确认：已通过/);
    assert.match(returned, /网络连通确认：已退回/);
    assert.match(returned, /补齐网络连通测试记录/);

    await page.reload();
    await page.locator("#active-hosting-case").filter({hasText: "HT-1001"}).waitFor();
    await page.locator('#history [data-acceptance-status="returned"]').waitFor();
    const waiting = await send(question, "awaiting_parent");
    assert.match(waiting, /HT-1001：待整单验收/);
    assert.match(waiting, /指定机位安装确认：已通过/);
    assert.match(waiting, /网络连通确认：已通过/);
    assert.doesNotMatch(waiting, /已办结|补齐网络连通测试记录/);

    const staleParent = await send(question, "awaiting_parent");
    assert.match(staleParent, /现有整单结论未覆盖当前子事项结果/);
    assert.doesNotMatch(staleParent, /已办结|WHOLE-OLD/);
    const passed = await send(question, "passed");
    assert.match(passed, /HT-1001：已办结/);
    assert.match(passed, /模拟网络中心整单验收.*WHOLE-R2.*2026-11-20T11:30:00\+08:00/);

    const staleChild = await send(question, "unavailable");
    assert.match(staleChild, /指定机位安装确认：已通过/);
    assert.match(staleChild, /网络连通确认：仅有旧版本验收结果/);
    assert.doesNotMatch(staleChild, /已办结|网络连通已核验|WHOLE-R2/);
    const outage = await send(question, "unavailable");
    assert.match(outage, /暂时无法核实当前验收结果/);
    assert.doesNotMatch(outage, /待补正|已办结|网络连通确认/);
    await page.locator("#active-hosting-case").filter({hasText: "HT-1001"}).waitFor();
    assert.deepEqual(errors, []);
    console.log("PC-01 through PC-04 passed in Chrome: independent child results, current parent binding and outage.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
