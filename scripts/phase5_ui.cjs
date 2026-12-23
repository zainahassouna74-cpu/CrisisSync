const {chromium}=require("playwright");
const assert=require("node:assert/strict");

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try{
    for(const width of [1440,390]){
      const page=await browser.newPage({viewport:{width,height:width===390?844:960}});
      page.setDefaultTimeout(6000);
      await page.goto("http://127.0.0.1:"+process.env.port);
      await page.locator("#camps option").nth(2).waitFor({state:"attached"});
      await page.locator("[data-tab=staff]").click();
      await page.locator("[name=username]").fill(process.env.coordinator);
      await page.locator("[name=password]").fill(process.env.trial);
      await page.locator("#login-form button").click();
      await page.locator("#incidents details").first().waitFor();
      await page.locator("[data-view=analytics]").click();
      assert((await page.locator(".phase-chart").count())>=2);
      await page.locator("details#definitions").evaluate(e=>e.scrollIntoView());
      await page.screenshot({path:`docs/phase5/analytics-${width}.png`,fullPage:true});
      await page.locator("[data-view=reports]").click();
      const verified=page.locator("#incidents details").filter({hasText:"تم التحقق"});
      if(await verified.count()){
        await verified.first().click();
        const edit=verified.first().locator(".priority-edit");
        await edit.waitFor();
        const select=edit.locator("select");
        const previous=await select.inputValue();
        const next=previous==="Low"?"High":"Low";
        await select.selectOption(next);
        await edit.locator("textarea").fill("مراجعة ميدانية للاختبار المعزول");
        await edit.locator("button.primary").click();
        await page.locator("#message").filter({hasText:"تم تعديل الأولوية"}).waitFor();
        await verified.first().evaluate(e=>e.open=true);
      }else{
        await page.locator("#incidents details").first().click();
      }
      await page.locator("details[open] .priority-summary").first().waitFor({state:"attached"});
      assert((await page.locator("details[open] .priority-summary").first().textContent()).includes("الدرجة الكلية"));
      await page.screenshot({path:`docs/phase5/priority-${width}.png`,fullPage:true});
      if(width===390){
        await page.locator("#toggleFilters").click();
        assert.equal(await page.locator("#toggleFilters").getAttribute("aria-expanded"),"true");
        assert.equal((await page.locator("#toggleFilters").textContent()).trim(),"إخفاء الفلاتر");
        await page.locator("#toggleFilters").click();
        assert.equal(await page.locator("#toggleFilters").getAttribute("aria-expanded"),"false");
        assert.equal((await page.locator("#toggleFilters").textContent()).trim(),"إظهار الفلاتر");
        await page.locator("#toggleFilters").click();
        await page.screenshot({path:"docs/phase5/filters-390.png",fullPage:true});
      }
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      await page.close();
    }
  }finally{
    await browser.close();
  }
  console.log("Phase 5 UI OK");
})().catch(error=>{console.error(error);process.exitCode=1});
