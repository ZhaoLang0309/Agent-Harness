/* Verify same-process read admission and isolation through three browser contexts. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");

const log = fs.readFileSync(process.argv[2], "utf8");
const urls = Object.fromEntries(Array.from(log.matchAll(/^([ABC]) (http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+)$/gm),
  ([, label, url]) => [label, new URL(url)]));

(async () => {
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  const errors = [];
  try {
    const actors = {};
    for (const label of ["A", "B", "C"]) {
      const url = urls[label];
      assert.ok(url, `Missing launch URL for ${label}`);
      assert.equal(url.origin, urls.A.origin);
      const context = await browser.newContext();
      const page = await context.newPage();
      page.on("pageerror", error => errors.push(error.message));
      await page.goto(url.href);
      await page.locator("#mode").filter({hasText: "OFFLINE DEMO"}).waitFor();
      await page.locator("#saved-preferences").waitFor({state: "hidden"});
      await page.locator("#work-experience").waitFor({state: "hidden"});
      await page.waitForFunction(() => sessionStorage.getItem("harness-session"));
      const session = await page.evaluate(() => sessionStorage.getItem("harness-session"));
      async function api(path, status, data) {
        const response = await context.request.fetch(url.origin + "/api" + path, {
          method: data === undefined ? "GET" : "POST",
          headers: {Authorization: `Bearer ${url.hash.slice(7)}`},
          data,
        });
        assert.equal(response.status(), status, `${label} ${path}`);
        return response.json();
      }
      async function submit(prompt) {
        await page.locator("#prompt").fill(prompt);
        await page.locator("#send").click();
      }
      actors[label] = {
        page, api, submit, session,
        snapshot: () => api(`/sessions/${session}`, 200),
        start: (prompt, status) => api(`/sessions/${session}/runs`, status, {prompt}),
        status: text => page.locator("#status").filter({hasText: text}),
      };
    }

    const {A, B, C} = actors;
    const hosting = "HT-1001 进度如何？";
    const vpn = "VPN-2001 进度如何？";

    await A.submit(hosting);
    await A.status("Running").waitFor();
    const aRun = (await A.snapshot()).run;
    await B.submit(vpn);
    await B.status("Completed").waitFor();
    assert.equal((await A.snapshot()).run.status, "running");
    const bState = await B.snapshot();
    assert.notEqual(bState.run.id, aRun.id);
    assert.ok(bState.run.events.length);
    assert.doesNotMatch(JSON.stringify(bState.run.events), /HT-1001/);
    await B.page.locator("#history .assistant").filter({hasText: "VPN-2001"}).waitFor();
    await B.api(`/sessions/${A.session}`, 404);
    await B.api(`/runs/${aRun.id}/cancel`, 404, {});
    await A.status("Completed").waitFor();
    await A.page.locator("#history .assistant").filter({hasText: "HT-1001"}).waitFor();

    await A.submit(hosting);
    await A.status("Running").waitFor();
    await B.submit(vpn);
    await B.status("Running").waitFor();
    await A.start(hosting, 409);
    await C.submit(hosting);
    await C.page.locator("#error").filter({hasText: "Read capacity is full"}).waitFor();
    assert.equal((await C.snapshot()).run, null);

    await A.page.locator("#cancel").click();
    await A.status("Stopping").waitFor();
    await C.start(hosting, 429);
    await A.status("Cancelled").waitFor();
    await C.page.locator("#send").click();
    await C.status("Completed").waitFor();
    assert.equal((await C.snapshot()).knowledge_turns.at(-1).business_lookup.status, "not_found");
    await B.status("Completed").waitFor();
    assert.equal((await B.snapshot()).knowledge_turns.at(-1).business_lookup.status, "found");
    assert.deepEqual(errors, []);
    console.log("CC-01 to CC-03 passed in Chrome: isolated reads, capacity rejection, cancellation and explicit retry.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message.replace(/token=[\w-]+/g, "token=REDACTED"));
  process.exitCode = 1;
});
