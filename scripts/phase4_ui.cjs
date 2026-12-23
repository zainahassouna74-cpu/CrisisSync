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
 await page.screenshot({path:'docs/phase4/'+name+'-'+width+'.png',fullPage:['report','login','track','analytics','teams','coordinator','timeline'].includes(name)});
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
 await click('#categories label:first-child');assert.equal(await L('#levels :checked').count(),0);
 await L('#report-form').evaluate(f=>f.requestSubmit());assert.equal(posts,0);
 for(const group of await L('#levels fieldset').all())await group.locator('label:last-child').click();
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
 await click('#login-form button');await L('#incidents summary').first().waitFor();
 };
 const open=async()=>{
 await L('#filter').fill(title);
 await click('#incidents summary');await L('details textarea').fill('ملاحظة اختبار');
 };
 const act=async()=>{await click('details .primary');await L('#message').filter({hasText:'تم تحديث'}).waitFor()};
 await login('coordinator');await shot('coordinator');assert.equal(await L('#summary b').first().textContent(),width===390?'32':'31');
 await click('[data-view=analytics]');await shot('analytics');
 assert.equal(await L('.graph').count(),4);
 await click('.graph:first-of-type button:first-child');
 assert.equal(await L('#category').inputValue(),'Flooding');
 await L('#from').fill('2099-01-01');await L('#empty').waitFor();
 assert.equal(await L('#summary b').first().textContent(),'0');
 await click('#clear');await click('[data-view=teams]');await shot('teams');
 await click('[data-view=reports]');await shot('reports');
 await L('#status').selectOption('Submitted');await open();await act();
 await L('#status').selectOption('');await open();await L('details select').selectOption({index:1});await act();
 await click('#logout');await login('team');await shot('team');assert.equal(await L('#side').isVisible(),false);await open();await act();await open();await act();
 await click('#logout');await login('coordinator');await click('[data-view=reports]');await open();page.once('dialog',d=>d.accept());await act();
 await L('#filter').fill('');await L('#status').selectOption('Submitted');
 await L('#incidents summary').first().click();page.once('dialog',d=>d.accept());await L('details[open] .reject').click();
 await L('#message').filter({hasText:'تم تحديث'}).waitFor();
 await page.route('**/api/dashboard',r=>r.fulfill({status:401,body:'{}'}));
 await click('#refresh');await L('#login-form').waitFor();assert.equal(await L('#incidents details').count(),0);
 await click('[data-tab=track]');await click('#track-form button');await L('#result').filter({hasText:'مغلق'}).waitFor();
 assert.equal(await L('.timeline li').count(),6);
 
 
 
 
 await page.screenshot({path:'docs/phase4/timeline-'+width+'.png',fullPage:true,mask:[L('#reference'),L('[name=tracking]')],maskColor:'#142B3D'});
 
 await click('#forget');assert.equal(await L('[name=tracking]').inputValue(),'');
 console.log('OK',width);await page.close();
}
}finally{await browser.close()}
})().catch(e=>{console.log(e.name,e.stack.split('\n').filter(l=>l.includes('phase3_ui.cjs')).join('\n'),e.message.split('\n')[0].slice(0,70));process.exitCode=1})




