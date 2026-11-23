/* Offline RSI mechanism acceptance. No live-model benefit claim is made. */
const fs = require("node:fs");
const assert = require("node:assert/strict");
const {chromium} = require("playwright");

(async () => {
  const url = fs.readFileSync(process.argv[2], "utf8").match(/http:\/\/127\.0\.0\.1:\d+\/#token=[\w-]+/)[0];
  const origin = new URL(url).origin, token = url.split("#token=")[1];
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_EXECUTABLE});
  try {
    const page = await browser.newPage({viewport: {width:1280,height:900}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    async function get(path) {
      const res = await page.request.get(origin + path, {headers:{Authorization:"Bearer " + token}});
      assert.ok(res.ok()); return res.json();
    }
    async function panel() {
      if (!await page.locator("#work-experience").evaluate(node=>node.open))
        await page.locator("#work-experience > summary").click();
    }
    async function ask(expected) {
      await page.locator("#work-experience > summary").click();
      const created = page.waitForResponse(res=>res.request().method()==="POST" && new URL(res.url()).pathname==="/api/sessions");
      await page.locator("#new-session").click();
      const id = (await (await created).json()).id;
      await page.locator("#prompt").fill("修改文件中的状态");
      await page.locator("#send").click();
      await page.locator("#status").filter({hasText:"Completed"}).waitFor();
      const saved = await get("/api/sessions/" + id);
      assert.equal(Boolean(saved.run.experience), expected);
      assert.equal(Boolean(saved.experience_history[0].experience), expected);
      await page.reload();
      await page.locator("#history .user-content").getByText("修改文件中的状态",{exact:true}).waitFor();
      await panel();
      await page.getByText("Use in this conversation",{exact:true}).click();
      await page.locator("#experience-history").filter({hasText:expected ? "edit-conflict-2026-11-23" : '"experience": null'}).waitFor();
    }
    await page.goto(url);
    await page.locator("#mode").filter({hasText:"OFFLINE DEMO"}).waitFor();
    await panel();
    if (process.argv.includes("--restored")) {
      await page.locator("#experience-status").filter({hasText:"deleted"}).waitFor();
      assert.equal(await page.locator("#experience-extract").isDisabled(),true);
      await ask(false);
      assert.deepEqual(errors,[]);
      console.log("RSI tombstone and no-reuse survived server restart.");
      return;
    }
    await page.locator("#experience-status").filter({hasText:"No extracted experience"}).waitFor();
    await page.getByText("Verified source",{exact:true}).click();
    await page.locator("#experience-source").filter({hasText:"real_model_with_injected_concurrency"}).waitFor();

    await page.route("**/api/experiences",route=>route.request().method()==="POST"
      ? route.fulfill({status:503,contentType:"application/json",body:'{"error":"Experience processing is unavailable."}'})
      : route.continue());
    await page.locator("#experience-extract").click();
    await page.locator("#experience-error").filter({hasText:"unavailable"}).waitFor();
    assert.equal((await get("/api/experiences")).record,null);
    await page.unroute("**/api/experiences");
    await page.locator("#experience-extract").click();
    await page.locator("#experience-status").filter({hasText:"active"}).waitFor();
    await page.getByText("Mechanism verified · Actual benefit not evaluated.",{exact:true}).waitFor();
    assert.equal(await page.locator("#experience-extract").isDisabled(),true);
    const active = (await get("/api/experiences")).record;
    const repeated = await page.request.post(origin + "/api/experiences",{
      headers:{Authorization:"Bearer "+token},data:{action:"extract"}});
    assert.equal(repeated.status(),200);
    assert.equal((await get("/api/experiences")).record.revision,active.revision);
    await ask(true);

    await page.locator("#experience-stop").click();
    await page.locator("#experience-status").filter({hasText:"inactive"}).waitFor();
    await ask(false);
    await page.locator("#experience-revalidate").click();
    await page.locator("#experience-status").filter({hasText:/state: active$/}).waitFor();
    await page.getByText("Mechanism verified · Actual benefit not evaluated.",{exact:true}).waitFor();
    await page.locator("#experience-delete").click();
    await page.locator("#experience-status").filter({hasText:"deleted"}).waitFor();
    await ask(false);
    const deleted = (await get("/api/experiences")).record;
    assert.equal(deleted.state,"deleted");
    assert.equal(deleted.benefit,"not_evaluated");
    for (const width of [320,768,1280]) {
      await page.setViewportSize({width,height:900});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    }
    assert.deepEqual(errors,[]);
    console.log("RSI mechanism passed: source, extraction, validation, reuse, stop, revalidate, delete, reload, failure feedback, responsive layout.");
  } finally { await browser.close(); }
})().catch(error=>{console.error(error.message.replace(/token=[\w-]+/g,"token=REDACTED"));process.exitCode=1;});
