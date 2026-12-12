const {signIn,confirmAction,confirmDraft,openStudio}=require('./studio_helpers.cjs');
// Headless localhost smoke. Real uploaded pixels/PAL5 scoring; CVAT transfer is MOCKED.
// Never authenticates to or writes a real CVAT. Run from repo root after starting :5001.
const {chromium}=require(require('node:path').resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5001';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ACE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try {
 const context=await browser.newContext({viewport:{width:1920,height:1200}});
 const page=await context.newPage(),errors=[],requests=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requests.push({url:r.url(),method:r.method()}));
 await signIn(page,BASE);
  await openStudio(page,BASE);
 await page.screenshot({path:'scratch/ace_studio_import.png',fullPage:true});
 assert.equal(await page.locator('#scoring-method').inputValue(),'annotation');
 await page.locator('#image-files').setInputFiles('data/local/BDD_Random20_NotTrainedPAL_20261210/images/162813cf-490517d3.jpg');
 await page.locator('#annotation-files').setInputFiles('scratch/ace_web_fixture/annotations.xml');
 await page.locator('#ds-name').fill('[TEST] ACE Studio · BDD XML');
 await page.locator('#btn-upload').click();await page.locator('#sec-image').waitFor({state:'visible',timeout:60000});
 assert.ok(await page.locator('#canvas svg image').count());
 assert.equal(requests.filter(r=>r.url.includes('/cvat/')).length,0,'Upload cannot contact CVAT');
 const uploadResponse=await page.request.get(BASE+'/m31/ace/ds');const datasets=await uploadResponse.json();
 const ds=datasets.datasets.find(d=>d.name==='[TEST] ACE Studio · BDD XML');assert.ok(ds);
 const scoring=page.waitForResponse(r=>r.url().includes('/process')&&r.request().method()==='POST',{timeout:120000});
 await page.locator('#btn-process').click();const scored=await (await scoring).json();
 await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!== 'true',{timeout:120000});
 assert.equal(scored.scoring_method,'annotation');assert.equal(scored.assessment.reference.detector_name,'PAL vòng 5 (đánh giá)');
 assert.equal(scored.scorer.clc_params_sha256,null);assert.ok(await page.locator('#scorecards .score-card').count()===6);
 assert.equal(requests.filter(r=>r.url.includes('/cvat/')).length,0,'Scoring cannot contact CVAT');
 await page.getByRole('button',{name:'Xem box',exact:true}).first().click();
 assert.equal(await page.locator('#canvas rect[data-box-id]').count(),1,'Focusing a box isolates its preview');
 const beforeZoom=await page.locator('#zoom-label').innerText();await page.locator('#zoom-in').click();
 assert.notEqual(await page.locator('#zoom-label').innerText(),beforeZoom);
 await page.locator('#zoom-reset').click();
 await page.locator('#route-cards [data-route="Full"]').click();
 assert.equal(await page.locator('#route').inputValue(),'Full');
 await page.getByRole('button',{name:/^Loại khỏi nháp/}).first().click();
 assert.equal(await page.locator('#route').inputValue(),'Hybrid','Removing a box from Full becomes Hybrid');
 await page.locator('#route-cards [data-route="Manual"]').click();assert.equal(await page.locator('#boxes .brow').count(),0);
 assert.equal(await page.locator('#canvas rect[data-box-id]').count(),0);
 await page.locator('#route-cards [data-route="Hybrid"]').click();
 const repairs=await page.getByRole('button',{name:'Dùng gợi ý sửa',exact:true}).count();
 for(let i=0;i<repairs;i++)await confirmAction(page,()=>page.getByRole('button',{name:'Dùng gợi ý sửa',exact:true}).first().click());
 await page.locator('[data-review-section="missing"]').click();
 if(await page.getByRole('button',{name:'Thêm vào nháp',exact:true}).count()){
   await page.getByRole('button',{name:'Xem vùng',exact:true}).first().click();
   assert.equal(await page.locator('#canvas rect[data-box-id]').count(),1);
   await page.getByRole('button',{name:'Thêm vào nháp',exact:true}).first().click();
 }
 await page.locator('[data-review-section="draft"]').click();
 await page.locator('#zoom-reset').click();
 await page.screenshot({path:'scratch/ace_studio_review.png',fullPage:true});
 const currentImage=await page.locator('#img-title').innerText();
 await confirmDraft(page,()=>page.locator('#btn-save-draft').click(),'E2E fixture: đã xem gợi ý, duyệt nhãn thử nghiệm.');
 await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
 assert.ok((await page.locator('#draft-status').innerText()).includes('Đã duyệt'));
 assert.equal(await page.locator('#img-title').innerText(),currentImage);
 assert.equal(requests.filter(r=>r.url.includes('/cvat/')).length,0,'Saving approval is local only');
 const item=await (await page.request.get(BASE+'/m31/ace/ds/'+ds.dataset_id+'/item/162813cf-490517d3')).json();
 assert.ok(item.results.annotation.draft.saved);assert.equal(item.results.annotation.draft.pending_edit_box_ids.length,0);
 await page.locator('#export-menu > summary').click();
 const csvDownload=page.waitForEvent('download');await page.getByRole('button',{name:'Báo cáo theo lớp (CSV)',exact:true}).click();
 const download=await csvDownload;assert.ok(download.suggestedFilename().endsWith('.csv'));
 await page.locator('#btn-transfer').click();assert.ok((await page.locator('#approval-summary').innerText()).includes('1/1'));
 await page.locator('#job-id').fill('999001');await page.locator('#cvat-token').fill('mock-e2e-token');
 let mockWrites=0;const routes=[];
 await page.route('**/m31/ace/ds/*/cvat/**',async route=>{
   const req=route.request(),body=req.postDataJSON();routes.push(req.url());
   assert.equal(req.headers()['x-cvat-token'],'mock-e2e-token');
   if(req.url().endsWith('/plan')){
     assert.equal(body.scoring_method,'annotation');assert.deepEqual(body.image_ids,['162813cf-490517d3']);
     return route.fulfill({json:{ready:true,plan_id:'mock-only-plan',cvat_url:'http://localhost:8080',
       target:{mode:'existing_job',job_id:999001},counts:{images:1,boxes_to_send:item.results.annotation.draft.n_sent,images_manual:0,images_blocked:0},
       items:[{file_name:'162813cf-490517d3.jpg',route:'Hybrid',boxes:item.results.annotation.draft.sent_boxes,problems:[],status:'ok'}]}});
   }
   if(req.url().endsWith('/apply')){assert.equal(body.confirm,true);mockWrites++;return route.fulfill({json:{phase:'verified',message:'MOCK: verified transfer; no real CVAT write',task_id:999001,
    target:{task_id:999001,job_id:999001},created:[{id:999001}],counts:{verified_new:item.results.annotation.draft.n_sent,already_present:0}}});}
   if(req.url().endsWith('/undo'))return route.fulfill({json:{phase:'undone',message:'MOCK: undo only'}});
   throw Error('Unexpected mocked CVAT request '+req.url());
 });
 assert.ok(await page.locator('#btn-apply').isDisabled());await page.locator('#btn-plan').click();
 await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
 assert.ok(await page.locator('#btn-apply').isDisabled(),'A ready plan still requires explicit checkbox');
 await page.locator('#confirm-transfer').check();assert.ok(await page.locator('#btn-apply').isEnabled());
 assert.equal(mockWrites,0);await confirmAction(page,()=>page.locator('#btn-apply').click());
 await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
 assert.equal(mockWrites,1);assert.ok(await page.locator('#btn-apply').isDisabled(),'A plan is never submitted twice');
 assert.ok((await page.locator('#apply-status').innerText()).includes('đọc lại xác minh'));
 await page.screenshot({path:'scratch/ace_studio_transfer.png',fullPage:true});
 assert.ok(!(await page.evaluate(()=>JSON.stringify(localStorage))).includes('mock-e2e-token'));
 await confirmAction(page,()=>page.locator('#btn-undo').click());await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
 assert.ok((await page.locator('#apply-status').innerText()).includes('Đã hoàn tác'));
 await page.evaluate(id=>localStorage.removeItem('ace_web_transfer_'+id),ds.dataset_id);
 const mobile=await context.newPage();await mobile.setViewportSize({width:390,height:844});
 await openStudio(mobile,BASE);await mobile.locator('#sec-image').waitFor({state:'visible'});
 assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Mobile must not overflow horizontally');
 await mobile.screenshot({path:'scratch/ace_studio_mobile.png',fullPage:true});
 assert.deepEqual(errors,[]);
 assert.ok(requests.every(r=>new URL(r.url).origin===new URL(BASE).origin),'Browser did not access an external service');
 const result={status:'passed',dataset_id:ds.dataset_id,n_boxes:scored.prediction.length,
   evaluator:scored.assessment.reference.detector_name,CVAT_real_writes:0,CVAT_mock_apply_requests:mockWrites,
   tests:['upload','confidence-free real PAL5 score','single box preview','zoom','Manual/Hybrid','repairs','missing candidates',
     'local approval','class CSV export','explicit CVAT confirmation','double-submit guard','mock undo','mobile layout','no token persistence'],errors};
 fs.writeFileSync('scratch/ace_studio_e2e.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
