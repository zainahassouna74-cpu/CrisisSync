const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const demoCampCode=process.env.DEMO_CAMP_ACCESS_CODE;
if(!demoCampCode)throw new Error("Set DEMO_CAMP_ACCESS_CODE for the isolated local UI test.");

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try{
    for(const width of [1440,390]){
      const context=await browser.newContext({viewport:{width,height:width===390?844:960}});
      const page=await context.newPage();
      page.setDefaultTimeout(8000);
      await page.goto("http://127.0.0.1:"+process.env.port);
      await page.locator("#camps option").nth(2).waitFor({state:"attached"});
      await context.setOffline(true);
      await page.locator("#camps").selectOption("2");
      await page.locator("[name=access_code]").fill(demoCampCode);
      await page.locator("[name=title]").fill("بلاغ Offline للاختبار");
      await page.locator("[name=description]").fill("تم حفظه أثناء انقطاع الاتصل للاختبار المعزول.");
      await page.locator("#categories label").filter({hasText:"فيضانات"}).click();
      for(const group of await page.locator("#levels fieldset").all())await group.locator("label").nth(2).click();
      await page.locator("#submit").click();
      await page.locator("#pending-reports").waitFor();
      await page.screenshot({path:`docs/phase7/offline-${width}.png`,fullPage:true});
      await page.waitForTimeout(700);
      await page.close();
      await context.setOffline(false);
      const reopened=await context.newPage();
      reopened.setDefaultTimeout(8000);
      await reopened.goto("http://127.0.0.1:"+process.env.port);
      await reopened.locator("#pending-reports").waitFor();
      assert((await reopened.locator("#pending-list").textContent()).includes("Offline"));
      const cacheRequests=await reopened.evaluate(async()=>{
        const names=await caches.keys();
        const requests=[];
        for(const name of names)for(const request of await (await caches.open(name)).keys())requests.push(new URL(request.url).pathname);
        return requests;
      });
      assert(!cacheRequests.some(path=>path.startsWith("/api/")));
      await reopened.waitForTimeout(3000);
      console.log("pending",await reopened.locator("#pending-list").textContent(), "message",await reopened.locator("#message").textContent());
      await reopened.locator("[data-tab=track]").click();
      await reopened.locator("#saved").waitFor({timeout:12000});
      await reopened.screenshot({path:`docs/phase7/synced-${width}.png`,fullPage:true});
      assert.equal(await reopened.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      await context.close();
    }
  }finally{await browser.close();}
  console.log("Phase 7 UI OK");
})().catch(error=>{console.error(error);process.exitCode=1});
