const {chromium}=require('playwright'),assert=require('node:assert');
(async()=>{
const browser=await chromium.launch({channel:'chrome',headless:true});
try{
for(const width of [1440,390]){
 const page=await browser.newPage({viewport:{width,height:width===390?844:960},permissions:['clipboard-read','clipboard-write']});
 page.setDefaultTimeout(6000);
 const L=s=>page.locator(s),click=s=>L(s).click(),fill=(name,v)=>L('[name='+name+']').fill(v);
 const shot=async name=>{
 await page.waitForTimeout(300);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:'docs/phase3/'+name+'-'+width+'.png',fullPage:['report','login','track'].includes(name)});
 };
 let posts=0;
 page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/incidents'))posts++});
 page.on('pageerror',e=>console.log(e.name));
 await page.goto('http://127.0.0.1:'+process.env.port);
 await L('#camps option').nth(2).waitFor({state:'attached'});
 await shot('report');
 await click('[data-tab=track]');await shot('track');
 await fill('tracking','invalid');await click('#track-form button');await L('.error').waitFor();
 await click('[data-tab=report]');
 await L('#camps').selectOption('2');
 const title=width===390?'تجمّع مياه عند المدخل الشرقي':'تسرّب مياه عند مدخل المخيم';
 await fill('access_code',process.env.trial);await fill('title',title);await fill('description','تجمعت المياه في الممر الرئيسي قرب نقطة التوزيع.');
 await click('#categories label:first-child');await click('#levels fieldset:first-child label:last-child');
 await click('.danger');
 await L('#report-form').evaluate(f=>{f.requestSubmit();f.requestSubmit()});
 await L('#saved').waitFor();assert.equal(posts,1);
 await click('#copy');await L('#message').filter({hasText:'تم نسخ'}).waitFor();
 await page.reload();await click('[data-tab=track]');await L('#saved').waitFor();
 await click('#track-form button');await L('#result').waitFor();
 await click('[data-tab=staff]');await shot('login');
 await fill('username','invalid-test');await fill('password','invalid-test');await click('#login-form button');await L('.error').waitFor();
 const login=async role=>{
 await fill('username',process.env[role]);await fill('password',process.env.trial);
 await click('#login-form button');await L('summary').first().waitFor();
 };
 const open=async()=>{
 await L('#filter').fill(title);
 await click('summary');await L('details textarea').fill('ملاحظة اختبار');
 };
 const act=async()=>{await click('details .primary');await L('#message').filter({hasText:'تم تحديث'}).waitFor()};
 await login('coordinator');await shot('coordinator');
 await L('#status').selectOption('Submitted');await open();await act();
 await L('#status').selectOption('');await open();await L('details select').selectOption({index:1});await act();
 await click('#logout');await login('team');await shot('team');await open();await act();await open();await act();
 await click('#logout');await login('coordinator');await open();page.once('dialog',d=>d.accept());await act();
 await L('#filter').fill('');await L('#status').selectOption('Submitted');
 await L('summary').first().click();page.once('dialog',d=>d.accept());await L('details[open] .reject').click();
 await L('#message').filter({hasText:'تم تحديث'}).waitFor();
 await page.route('**/api/incidents',r=>r.fulfill({status:401,body:'{}'}));
 await click('#refresh');await L('#login-form').waitFor();assert.equal(await L('details').count(),0);
 await click('[data-tab=track]');await click('#track-form button');await L('#result').filter({hasText:'مغلق'}).waitFor();
 await click('#forget');assert.equal(await L('[name=tracking]').inputValue(),'');
 console.log('OK',width);await page.close();
}
}finally{await browser.close()}
})().catch(e=>{console.log(e.name,e.stack.split('\n').filter(l=>l.includes('phase3_ui.cjs')).join('\n'),e.message.split('\n')[0].slice(0,70));process.exitCode=1})


