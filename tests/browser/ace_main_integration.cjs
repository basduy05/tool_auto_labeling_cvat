// New main shell/login/dialogs + restored features + success-only telemetry. Synthetic CVAT responses only.
const {signIn,openStudio}=require('./studio_helpers.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require(path.resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5002';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{
  const page=await browser.newPage({viewport:{width:1700,height:1000}}),events=[],errors=[];
  const unauth=await page.request.get(BASE+'/m31/ace/app',{maxRedirects:0});assert.equal(unauth.status(),307,'Login guard from main is preserved');
  const ds=JSON.parse(fs.readFileSync('scratch/pal5_suggestions_browser.json','utf8')).dataset_id;
  await page.addInitScript(id=>localStorage.setItem('ace_app_last_ds',id),ds);
  await page.route('**/api/studio/event',route=>{events.push(route.request().postDataJSON());return route.fulfill({json:{ok:true}});});
  page.on('pageerror',e=>errors.push(e.message));await signIn(page,BASE);await openStudio(page,BASE);
  assert.ok(await page.locator('.topbar-wrap').isVisible());assert.ok(await page.locator('#profile-menu').isVisible());
  assert.ok(await page.locator('#presence-rail').isVisible());assert.equal(await page.locator('.sidebar').count(),0,'Do not restore the old sidebar UI');
  await page.locator('#sec-image').waitFor({state:'visible'});
  assert.ok(await page.locator('#btn-suggestions').isVisible());assert.ok(await page.locator('#btn-save-draft').isVisible());
  await page.screenshot({path:'scratch/main_ui_integration.png',fullPage:false});
  // A dirty draft cannot be lost by clicking another image before asynchronous confirmation resolves.
  await page.locator('button[data-route=Manual]').click();const current=await page.locator('#img-title').innerText();
  await page.locator('.image-tile').filter({hasText:'162813cf'}).click();const dialog=page.locator('.acv-dlg-bg');
  await dialog.waitFor({state:'visible'});assert.equal(await page.locator('#img-title').innerText(),current);
  await dialog.getByRole('button',{name:'Huỷ',exact:true}).click();assert.equal(await page.locator('#img-title').innerText(),current);
  await page.locator('.image-tile').filter({hasText:'162813cf'}).click();
  await dialog.getByRole('button',{name:'Bỏ thay đổi',exact:true}).click();await dialog.waitFor({state:'detached'});
  await page.waitForFunction(()=>document.querySelector('#img-title').textContent.includes('162813cf'));
  const target=BASE+`/m31/ace/ds/${ds}/item/fake/process`;
  async function responseEvent(url,data,action,method='POST'){
   const before=events.length;await page.route(url,r=>r.fulfill({json:data}),{times:1});
   await page.evaluate(async ({url,method})=>{await fetch(url,{method,headers:{'Content-Type':'application/json','X-CVAT-Token':'fixture-private-token'},body:JSON.stringify({source:'detector',route:'Hybrid'})});},{url,method});
   await page.waitForFunction(({before,action})=>window.__testEvents?.slice(before).some(e=>e.action===action),{before,action}).catch(()=>{});
   // Wait for the asynchronous fetch clone handler to emit the matching telemetry request.
   const deadline=Date.now()+3000;while(Date.now()<deadline&&!events.slice(before).some(e=>e.action===action))await new Promise(r=>setTimeout(r,25));
   const e=events.slice(before).find(e=>e.action===action);assert.ok(e,'Expected telemetry '+action);return e;
  }
  // Keep a browser-side read-only mirror for deterministic event waits.
  await page.route('**/api/studio/event',async route=>{const e=route.request().postDataJSON();events.push(e);await page.evaluate(e=>(window.__testEvents ||= []).push(e),e);return route.fulfill({json:{ok:true}});});
  await page.evaluate(()=>window.__testEvents=[]);events.length=0;
  assert.equal((await responseEvent(target,{stages:{scoring:{status:'unsupported'}}},'Chấm điểm ảnh')).status,'unknown');
  assert.equal((await responseEvent(target,{stages:{scoring:{status:'ok'}}},'Chấm điểm ảnh')).status,'ok');
  const apply=BASE+`/m31/ace/ds/${ds}/cvat/apply`;
  for(const phase of ['intent','task_created','pending','unknown','failed','verified']){
   const e=await responseEvent(apply,{phase},'Gửi CVAT');assert.equal(e.status,phase==='verified'?'ok':phase==='failed'?'error':'unknown');
  }
  const approve=BASE+`/m31/ace/ds/${ds}/suggestions/approve`;
  assert.equal((await responseEvent(approve,{saved:1,requested:2},'Duyệt gợi ý PAL5')).status,'unknown');
  assert.equal((await responseEvent(approve,{saved:2,requested:2},'Duyệt gợi ý PAL5')).status,'ok');
  const before=events.length;await page.evaluate(()=>window.acvTrack('Lưu bản nháp','click only','',undefined,'ok'));
  await page.waitForFunction(()=>window.__testEvents.some(e=>e.detail==='click only'));
  assert.equal(events.slice(before).find(e=>e.detail==='click only').status,'unknown');
  assert.ok(!JSON.stringify(events).includes('fixture-private-token'));assert.deepEqual(errors,[]);
  const result={status:'passed',login_guard:true,new_main_layout:true,async_cancel_preserves_draft:true,success_only_telemetry:true,CVAT_real_writes:0,errors};
  fs.writeFileSync('scratch/ace_main_integration.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
