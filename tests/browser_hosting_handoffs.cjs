/* Three separately authenticated employee views on the shared handoff fixture. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

(async () => {
  const log = fs.readFileSync(process.argv[2], "utf8");
  const urls = new Map([...log.matchAll(/^(E-\d{3}) (http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+)$/gm)]
    .map(([, employee, url]) => [employee, url]));
  assert.equal(urls.size, 3);
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  const errors = [];
  try {
    async function actor(employee) {
      const context = await browser.newContext();
      const page = await context.newPage();
      page.on("pageerror", error => errors.push(error.message));
      const url = new URL(urls.get(employee));
      await page.goto(url.href);
      await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
      await page.locator("#hosting-handoff-summary").click();
      const headers = {Authorization: `Bearer ${url.hash.slice("#token=".length)}`};
      return {
        page,
        async api(path, data) {
          return data ? context.request.post(url.origin + path, {headers, data})
            : context.request.get(url.origin + path, {headers});
        },
        cards: page.locator(".hosting-handoff-card"),
      };
    }

    const [sender, recipient, other] = await Promise.all(["E-101", "E-102", "E-103"].map(actor));

    async function prompt({page}, text) {
      const escaped = text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const user = page.locator(".user-content").filter({hasText: new RegExp(`^${escaped}$`)});
      const turns = page.locator("#history .knowledge-turn").filter({has: user});
      const ordinal = await turns.count();
      await page.locator("#prompt").fill(text);
      await page.locator("#send").click();
      const reply = turns.nth(ordinal).locator(".message.assistant");
      await reply.waitFor();
      return reply.innerText();
    }

    async function send(number, note) {
      assert.match(await prompt(sender, `交接 ${number} 给 E-102，备注：${note}`), /请核对交接预览/);
      const preview = sender.page.locator("#handoff-preview-details");
      await preview.filter({hasText: number}).waitFor();
      assert.match(await preview.innerText(), /模拟员工乙.*E-102/);
      assert.ok((await preview.innerText()).includes(note));
      await sender.page.locator("#handoff-send").click();
      const outgoing = sender.cards.filter({hasText: number}).last();
      await outgoing.filter({hasText: "Pending"}).waitFor();
      assert.match(await outgoing.innerText(), /Responsible: E-101/);
      return await outgoing.getAttribute("data-handoff-id");
    }

    assert.match(await prompt(sender, "交接 HT-1001 给 E-102 或 E-103，备注：确认上架安排"), /指定.*员工工号/);
    await sender.page.locator("#handoff-preview").waitFor({state: "hidden"});
    const acceptedId = await send("HT-1001", "确认上架安排");
    const accepted = recipient.cards.filter({hasText: "HT-1001"});
    await accepted.filter({hasText: "确认上架安排"}).waitFor();
    assert.match(await accepted.innerText(), /Responsible: E-101/);
    assert.equal(await other.cards.count(), 0);
    const unrelated = await other.api(`/api/hosting-handoffs/${acceptedId}/decision`, {decision: "accept"});
    assert.equal(unrelated.status(), 404);
    await accepted.getByRole("button", {name: "Accept", exact: true}).click();
    await accepted.filter({hasText: "Responsible: E-102"}).waitFor();
    await sender.cards.filter({hasText: "HT-1001"}).filter({hasText: "Accepted"}).waitFor();
    assert.equal((await recipient.api(`/api/hosting-handoffs/${acceptedId}/decision`, {decision: "accept"})).status(), 200);
    await recipient.page.reload();
    await recipient.page.locator("#hosting-handoff-summary").click();
    await accepted.filter({hasText: "Accepted"}).waitFor();
    assert.match(await prompt(recipient, "HT-1001 进度如何？"), /审批中/);

    const refusedId = await send("HT-1002", "确认机房安排");
    const refused = recipient.cards.filter({hasText: "HT-1002"});
    await refused.getByRole("textbox", {name: "Optional decline reason"}).fill("暂时无法接手");
    await refused.getByRole("button", {name: "Decline", exact: true}).click();
    const declined = sender.cards.filter({hasText: "HT-1002"}).filter({hasText: "Declined"});
    await declined.filter({hasText: "暂时无法接手"}).waitFor();
    assert.match(await declined.innerText(), /Responsible: E-101/);
    assert.equal((await recipient.api(`/api/hosting-handoffs/${refusedId}/decision`, {decision: "accept"})).status(), 409);

    for (const denied of ["HT-1003", "HT-1004"]) {
      assert.match(await prompt(sender, `交接 ${denied} 给 E-102，备注：不应发送`), /无法准备交接/);
      await sender.page.locator("#handoff-preview").waitFor({state: "hidden"});
    }
    assert.equal(await recipient.cards.count(), 2);
    const revokedId = await send("HT-1005", "仅授权时可见");
    const revoked = recipient.page.locator(`[data-handoff-id="${revokedId}"]`);
    await revoked.filter({hasText: "details are unavailable"}).waitFor();
    assert.doesNotMatch(await revoked.innerText(), /HT-1005|仅授权时可见|Responsible/);
    await revoked.getByRole("button", {name: "Accept", exact: true}).waitFor({state: "hidden"});
    assert.equal((await recipient.api(`/api/hosting-handoffs/${revokedId}/decision`, {decision: "accept"})).status(), 403);
    assert.equal(await revoked.getAttribute("data-status"), "pending");
    assert.match(await sender.cards.filter({hasText: "HT-1005"}).innerText(), /Responsible: E-101/);
    assert.equal(await other.cards.count(), 0);
    assert.deepEqual(errors, []);
    console.log("HO-01 through HO-03 passed in Chrome across three independently authenticated identities.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
