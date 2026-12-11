const {signIn,confirmAction,openStudio}=require('./studio_helpers.cjs');
// Real ACE UI, simulated local and online CVAT. No credentials or writes to a real CVAT.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5001';
(async()=>{
 const ds=JSON.parse(fs.readFileSync('scratch/pal5_suggestions_browser.json','utf8')).dataset_id;
 const browser=await chromium.launch({headless:true,executablePath:process.env.ACE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{
  const page=await browser.newPage({viewport:{width:1600,height:1050}}),errors=[],connections=[],plans=[],applies=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(id=>{localStorage.setItem('ace_app_last_ds',id);localStorage.removeItem('ace_web_transfer_'+id);},ds);
  const idle=()=>page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  let lastPlan,seq=0;
  const connection=(body,scheme)=>({cvat_url:body.cvat_url,username:scheme==='Bearer'?'online-user':'local-user',auth_scheme:scheme,
   organization:body.organization,read_only:false,...(body.target?.mode==='existing_job'?{job:{job_id:body.target.job_id,n_frames:2,labels:['car','truck']}}:{})});
  await page.route('**/m31/ace/cvat/connect',route=>{
   const req=route.request(),b=req.postDataJSON();connections.push(b);
   assert.equal(req.headers()['x-cvat-auth-type'],'auto');
   const online=b.cvat_url==='https://app.cvat.ai';
   if(req.headers()['x-cvat-token']!==(online?'fake-online-token':'fake-local-token'))
    return route.fulfill({status:401,json:{detail:{error_code:'CVAT_HTTP_401',message:'Token không hợp lệ trên máy chủ đã chọn. Local và Online dùng token riêng.'}}});
   return route.fulfill({json:connection(b,online?'Bearer':'Token')});
  });
  await page.route('**/m31/ace/ds/*/cvat/**',route=>{
   const req=route.request(),b=req.method()==='POST'?req.postDataJSON():null;
   if(req.url().endsWith('/plan')){
    plans.push(b);const online=b.cvat_url==='https://app.cvat.ai';
    assert.equal(req.headers()['x-cvat-token'],online?'fake-online-token':'fake-local-token');
    lastPlan={plan_id:'mock-destination-'+(++seq),dataset_id:ds,cvat_url:b.cvat_url,organization:b.organization,
     connection:connection(b,online?'Bearer':'Token'),ready:true,target:{...b.target,...(b.target.mode==='existing_job'?{task_id:222}:{})},
     items:[],counts:{images:b.image_ids.length,images_manual:0,images_blocked:0,boxes_to_send:3,boxes_already_present:0}};
    return route.fulfill({json:lastPlan});
   }
   if(req.url().endsWith('/apply')){
    applies.push(b);assert.equal(b.cvat_url,lastPlan.cvat_url);assert.equal(b.organization,lastPlan.organization);
    return route.fulfill({json:{phase:'verified',message:'MOCK verified',task_id:lastPlan.target.task_id || 333,
     job_ids:[444],target:lastPlan.target,created:[{id:100}],counts:{verified_new:3,already_present:0}}});
   }
   if(req.url().endsWith('/undo'))return route.fulfill({json:{phase:'undone',message:'MOCK undo'}});
   throw Error('Unexpected transfer call '+req.url());
  });
  await signIn(page,BASE);
  await openStudio(page,BASE);await idle();await page.locator('#sec-image').waitFor({state:'visible'});
  await page.locator('#btn-transfer').click();
  // Local -> new Task: connection check remains available without a Job ID.
  await page.locator('#cvat-environment').selectOption('local');await page.locator('input[name=target][value=new_task]').check();
  await page.locator('#cvat-token').fill('fake-local-token');await page.locator('#task-name').fill('Local demo');
  assert.ok(await page.locator('#btn-check-cvat').isVisible());await page.locator('#btn-check-cvat').click();await idle();
  assert.ok((await page.locator('#cvat-connection').innerText()).includes('local-user'));
  await page.locator('#btn-plan').click();await idle();assert.equal(plans.at(-1).target.mode,'new_task');
  await page.locator('#confirm-transfer').check();assert.ok(await page.locator('#btn-apply').isEnabled());
  // Changing token invalidates the plan even when address and selection stay the same.
  await page.locator('#cvat-token').fill('changed-token');assert.ok(await page.locator('#btn-apply').isDisabled());
  await page.locator('#cvat-token').fill('fake-local-token');await page.locator('#btn-plan').click();await idle();
  await page.locator('#confirm-transfer').check();await confirmAction(page,()=>page.locator('#btn-apply').click());await idle();
  assert.equal(applies.length,1);assert.ok((await page.locator('#apply-status a').getAttribute('href')).startsWith('http://localhost:8080/tasks/333'));
  // Online switch cannot reuse local credentials or IDs.
  await page.locator('input[name=target][value=existing_job]').check();await page.locator('#job-id').fill('777');await page.locator('#cvat-environment').selectOption('online');
  assert.equal(await page.locator('#cvat-url').inputValue(),'https://app.cvat.ai');assert.equal(await page.locator('#cvat-token').inputValue(),'');
  assert.equal(await page.locator('#job-id').inputValue(),'');assert.ok(await page.locator('#btn-apply').isDisabled());
  await page.locator('#cvat-token').fill('fake-local-token');await page.locator('#btn-check-cvat').click();await idle();
  assert.ok(await page.locator('#transfer-error').isVisible());assert.ok((await page.locator('#transfer-error').innerText()).includes('token riêng'));
  assert.equal(applies.length,1);
  await page.locator('#cvat-token').fill('fake-online-token');await page.locator('input[name=target][value=existing_job]').check();
  await page.locator('#job-id').fill('123');
  await page.locator('#sec-cvat summary').filter({hasText:'Lấy token'}).click();await page.locator('#cvat-org').fill('test-team');
  await page.locator('#btn-check-cvat').click();await idle();assert.ok((await page.locator('#cvat-connection').innerText()).includes('online-user'));
  assert.ok((await page.locator('#cvat-connection').innerText()).includes('Bearer'));assert.ok((await page.locator('#cvat-connection').innerText()).includes('Job #123'));
  await page.locator('#btn-plan').click();await idle();assert.equal(plans.at(-1).organization,'test-team');
  await page.locator('#confirm-transfer').check();await confirmAction(page,()=>page.locator('#btn-apply').click());await idle();assert.equal(applies.length,2);
  assert.ok((await page.locator('#apply-status a').getAttribute('href')).startsWith('https://app.cvat.ai/tasks/222/jobs/123'));
  // Undo/reconcile cannot send online credentials to a previously selected local server.
  await page.locator('#cvat-environment').selectOption('local');await page.locator('#cvat-token').fill('fake-local-token');
  await page.locator('#btn-undo').click();await idle();assert.ok((await page.locator('#transfer-error').innerText()).includes('đúng máy chủ'));
  assert.ok(!(await page.evaluate(()=>JSON.stringify(localStorage))).includes('fake-online-token'));
  assert.ok(!(await page.evaluate(()=>JSON.stringify(localStorage))).includes('fake-local-token'));
  await page.locator('#cvat-environment').selectOption('custom');await page.locator('#cvat-url').fill('https://cvat.example.test');
  assert.equal(await page.locator('#cvat-environment').inputValue(),'custom');
  await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.locator('#sec-cvat').screenshot({path:'scratch/ace_cvat_destinations_mobile.png'});
  assert.deepEqual(errors,[]);
  const evidence={status:'passed',CVAT_real_writes:0,mock_applies:applies.length,checks:['Local new Task connection','Online Bearer identity and existing Job',
   'token rejection inline','credential clearing on environment switch','token changes invalidate plan','organization','correct Job links','undo destination guard','no token storage','mobile'],errors};
  fs.writeFileSync('scratch/ace_cvat_destinations.json',JSON.stringify(evidence,null,2));console.log(JSON.stringify(evidence));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
