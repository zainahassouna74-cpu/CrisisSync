const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const demoPassword=process.env.DEMO_SEED_PASSWORD;
if(!demoPassword||demoPassword.length<12)throw new Error("Set DEMO_SEED_PASSWORD (12+ characters) for the isolated local UI test.");

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try{
    for(const width of [1440,390]){
      const page=await browser.newPage({viewport:{width,height:width===390?844:960}});
      page.setDefaultTimeout(7000);
      await page.goto("http://127.0.0.1:"+process.env.port);
      await page.locator("[data-tab=staff]").click();
      await page.locator("[name=username]").fill("org_1");
      await page.locator("[name=password]").fill(demoPassword);
      await page.locator("#login-form button").click();
      await page.locator("#org-dashboard").waitFor();
      const token=await page.evaluate(async password=>{
        const response=await fetch("/api/login",{method:"POST",headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'org_1',password})});
        return (await response.json()).access_token;
      },demoPassword);
      const prepared=await page.evaluate(async token=>{
        const headers={'Content-Type':'application/json','Authorization':'Bearer '+token};
        const dashboard=await (await fetch('/api/org/dashboard',{headers})).json();
        const available=[...dashboard.available];
        if(available.length>=2){
          const active=available[0].incident_id;
          let claim=await (await fetch('/api/org/incidents/'+active+'/claim',{method:'POST',headers})).json();
          await fetch('/api/org/claims/'+claim.claim_id+'/start',{method:'POST',headers});
          const resolved=available[1].incident_id;
          claim=await (await fetch('/api/org/incidents/'+resolved+'/claim',{method:'POST',headers})).json();
          await fetch('/api/org/claims/'+claim.claim_id+'/start',{method:'POST',headers});
          await fetch('/api/org/claims/'+claim.claim_id+'/resolve',{method:'POST',headers});
        }
        return true;
      },token);
      await page.reload();
      await page.locator("[data-tab=staff]").click();
      await page.locator("[name=username]").fill("org_1");
      await page.locator("[name=password]").fill(demoPassword);
      await page.locator("#login-form button").click();
      await page.locator("#org-dashboard").waitFor();
      await page.screenshot({path:`docs/phase6b/org-dashboard-${width}.png`,fullPage:true});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      await page.close();
    }
  }finally{
    await browser.close();
  }
  console.log("Phase 6B UI OK");
})().catch(error=>{console.error(error);process.exitCode=1});
