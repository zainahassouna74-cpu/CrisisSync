const {chromium}=require("playwright");
const assert=require("node:assert/strict");

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try{
    for(const width of [1440,390]){
      const page=await browser.newPage({viewport:{width,height:width===390?844:960}});
      page.setDefaultTimeout(7000);
      await page.goto("http://127.0.0.1:"+process.env.port);
      await page.locator("[data-tab=report]").click();
      await page.locator("#camps").selectOption("2");
      await page.locator("[name=access_code]").fill(process.env.trial);
      for(let n=0;n<2;n++){
        await page.locator("[name=title]").fill("تسرب مياه عند المدخل الشرقي");
        await page.locator("[name=description]").fill("تجمع مياه الأمطار في الممر قرب الخيام الشمالية");
        await page.locator("#categories label").filter({hasText:"فيضانات"}).click();
        for(const group of await page.locator("#levels fieldset").all()) await group.locator("label").nth(3).click();
        await page.locator("#submit").click();
        await page.locator("#saved").waitFor();
        await page.locator("[data-tab=report]").click();
        await page.locator("#camps").selectOption("2");
        await page.locator("[name=access_code]").fill(process.env.trial);
      }
      await page.locator("[data-tab=staff]").click();
      await page.locator("[name=username]").fill(process.env.coordinator);
      await page.locator("[name=password]").fill(process.env.trial);
      await page.locator("#login-form button").click();
      await page.locator("#incidents details").first().waitFor();
      await page.locator("#filter").fill("تسرب مياه عند المدخل الشرقي");
      await page.locator("#incidents details").first().click();
      await page.locator(".duplicate-alert").first().waitFor();
      await page.screenshot({path:`docs/phase6a/duplicate-${width}.png`,fullPage:true});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      await page.close();
    }
  }finally{
    await browser.close();
  }
  console.log("Phase 6A UI OK");
})().catch(error=>{console.error(error);process.exitCode=1});
