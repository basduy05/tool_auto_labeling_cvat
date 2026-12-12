const {signIn,confirmAction,confirmDraft,openStudio}=require('./studio_helpers.cjs');
// Real local images + uploaded XML + PAL5; all CVAT target/write endpoints mocked.
// Fixture: scratch/ace_review_fixture/{images/*.jpg,annotations.xml} (2 local demo images).
const {chromium}=require(require('node:path').resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5001';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ACE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{
  const context=await browser.newContext({viewport:{width:1700,height:1100}}),page=await context.newPage(),errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requests.push(r.url()));
  const idle=()=>page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  await signIn(page,BASE);
  await openStudio(page,BASE);
  await page.locator('#image-files').setInputFiles(fs.readdirSync('scratch/ace_review_fixture/images').map(f=>path.join('scratch/ace_review_fixture/images',f)));
  await page.locator('#annotation-files').setInputFiles('scratch/ace_review_fixture/annotations.xml');
  await page.locator('#ds-name').fill('[TEST] PAL5 suggestions and CVAT transfer');
  const upload=page.waitForResponse(r=>r.url()===BASE+'/m31/ace/ds'&&r.request().method()==='POST');
  await page.locator('#btn-upload').click();const ds=(await (await upload).json()).dataset.dataset_id;
  await page.locator('#sec-image').waitFor({state:'visible'});await idle();
  await page.locator('#btn-process-all').click();await idle();
  assert.ok((await page.locator('#batch-status').innerText()).includes('2/2'));
  const iid='64b61d94-ba8d05ce';
  await page.locator('.image-tile').filter({hasText:iid}).click();await page.waitForFunction(id=>document.querySelector('#img-title').textContent.includes(id),iid);
  assert.ok((await page.locator('#badge').innerText()).includes('Manual'));
  const getItem=async id=>(await (await page.request.get(BASE+`/m31/ace/ds/${ds}/item/${id}`)).json()).results.annotation;
  const original=await getItem(iid);assert.equal(original.decision.boxes.length,25);
  let preview=page.waitForResponse(r=>r.url().endsWith('/suggestions')&&r.request().method()==='POST');
  await page.locator('#btn-suggestions').click();const first=await (await preview).json();await idle();
  await page.locator('#suggestions-dialog').waitFor({state:'visible'});
  assert.equal(first.counts.exclude,16);assert.equal(first.counts.sent,13);assert.equal(first.items[0].body.route,'Hybrid');
  await page.screenshot({path:'scratch/pal5_suggestions_dialog.png',fullPage:true});
  await page.locator('#btn-cancel-suggestions').click();assert.equal((await getItem(iid)).draft.saved,false,'Cancel never approves');
  await page.locator('#btn-suggestions').click();await idle();
  await page.locator('#suggestions-list').getByRole('button',{name:'Xem bản nháp',exact:true}).click();await idle();
  assert.equal(await page.locator('#route').inputValue(),'Hybrid');
  assert.equal(await page.locator('#canvas rect[data-box-id]').count(),13,'Draft preview shows exactly the boxes to send');
  await page.locator('#show-excluded').check();assert.equal(await page.locator('#canvas rect[data-box-id]').count(),29);
  await page.locator('#show-excluded').uncheck();
  await page.locator('.segmented label').filter({hasText:'Nhãn gốc'}).click();assert.equal(await page.locator('#canvas rect[data-box-id]').count(),25);
  await page.locator('.segmented label').filter({hasText:'Bản nháp'}).click();assert.equal(await page.locator('#canvas rect[data-box-id]').count(),13);
  assert.equal((await getItem(iid)).draft.saved,false,'Inspecting a proposed draft does not save it');
  await page.screenshot({path:'scratch/pal5_suggestions_draft.png',fullPage:true});
  await page.locator('#save-menu > summary').click();
  await confirmDraft(page,()=>page.locator('#btn-save-next').click());await idle();assert.ok((await page.locator('#img-title').innerText()).includes('162813cf'));
  assert.equal((await getItem(iid)).draft.n_sent,13);
  await page.locator('.segmented label').filter({hasText:'Nhãn gốc'}).click();
  await page.locator('#suggestions-scope').selectOption('all');
  preview=page.waitForResponse(r=>r.url().endsWith('/suggestions')&&r.request().method()==='POST');
  await page.locator('#btn-batch-suggestions').click();const batch=await (await preview).json();await idle();
  assert.equal(batch.preserved_images,1);assert.equal(batch.ready_images,1);
  await confirmAction(page,()=>page.locator('#btn-approve-suggestions').click());await idle();
  assert.ok(await page.locator('input[name=view][value=draft]').isChecked(),'Approval switches to the accepted draft preview');
  assert.ok((await page.locator('#global-status').innerText()).includes('1/1'));
  const summary=await (await page.request.get(BASE+`/m31/ace/ds/${ds}?scoring_method=annotation`)).json();
  assert.ok(summary.items.every(i=>i.sources.annotation.draft_saved));
  const stored={};for(const row of summary.items)stored[row.image_id]=await getItem(row.image_id);
  assert.equal(requests.filter(u=>u.includes('/cvat/')).length,0,'Approving suggestions never writes CVAT');
  await page.locator('#btn-transfer').click();
  await page.locator('#job-id').fill('777');await page.locator('#cvat-token').fill('fake-review-token');
  let writes=0,polls=0,lastPlan;const selected=[];
  await page.route('**/m31/ace/cvat/connect',route=>route.fulfill({json:{cvat_url:'http://localhost:8080',username:'demo',auth_scheme:'Token',read_only:null,job:{job_id:777,task_id:333,n_frames:2,labels:['car','truck'],ambiguous_names:[]}}}));
  await page.route('**/m31/ace/ds/*/cvat/**',async route=>{
   const req=route.request(),url=req.url();assert.equal(req.headers()['x-cvat-token'] || '','fake-review-token'.repeat(req.method()!=='GET'));
   if(url.includes('/journal/')){polls++;return route.fulfill({json:{phase:'processing_images',message:'MOCK CVAT processing images'}});}
   const b=req.postDataJSON();
   if(url.endsWith('/plan')){
    selected.push(b.image_ids);assert.equal(b.skip_existing,true);
    const items=b.image_ids.map(id=>({image_id:id,file_name:id+'.jpg',route:'Hybrid',status:'ok',frame:id===iid?0:1,problems:[],
     boxes:stored[id].draft.sent_boxes.map((box,i)=>({...box,operation:i===0?'skip_existing':'add'}))}));
    lastPlan={dataset_id:ds,ready:true,plan_id:'mock-approve-transfer',cvat_url:'http://localhost:8080',target:{mode:'existing_job',task_id:333,job_id:777},items,
     counts:{images:items.length,boxes_to_send:items.reduce((n,i)=>n+i.boxes.length-1,0),boxes_already_present:items.length,images_manual:0,images_blocked:0}};
    return route.fulfill({json:lastPlan});
   }
   if(url.endsWith('/apply')){assert.equal(b.confirm,true);writes++;await new Promise(resolve=>setTimeout(resolve,1900));
    return route.fulfill({json:{phase:'verified',message:'MOCK verified',target:{task_id:333,job_id:777},created:[{id:100}],counts:{verified_new:lastPlan.counts.boxes_to_send,already_present:lastPlan.counts.boxes_already_present}}});}
   if(url.endsWith('/undo'))return route.fulfill({json:{phase:'undone',message:'MOCK undo verified'}});
   throw Error('Unexpected CVAT request '+url);
  });
  await page.locator('#btn-check-cvat').click();await idle();assert.ok((await page.locator('#cvat-connection').innerText()).includes('Job #777'));
  await page.getByRole('checkbox',{name:'Gửi ảnh '+iid+'.jpg',exact:true}).uncheck();
  await page.locator('#btn-plan').click();await idle();assert.equal(selected.at(-1).length,1);
  await page.locator('#confirm-transfer').check();assert.ok(await page.locator('#btn-apply').isEnabled());
  await page.getByRole('checkbox',{name:'Gửi ảnh '+iid+'.jpg',exact:true}).check();assert.ok(await page.locator('#btn-apply').isDisabled(),'Changing image selection invalidates the plan');
  await page.locator('#btn-plan').click();await idle();assert.equal(selected.at(-1).length,2);
  assert.ok((await page.locator('#plan').innerText()).includes('2 box đã có'));
  assert.ok(await page.locator('#btn-apply').isDisabled());await page.locator('#confirm-transfer').check();
  await confirmAction(page,()=>page.locator('#btn-apply').click(),false);await idle();assert.equal(writes,0,'Cancelling CVAT confirmation never writes');
  await confirmAction(page,()=>page.locator('#btn-apply').click());await idle();
  assert.equal(writes,1);assert.ok(polls>=1,'Progress is polled read-only while transfer runs');
  assert.ok(await page.locator('#btn-apply').isDisabled());assert.ok(await page.locator('#btn-undo').isEnabled());
  assert.ok((await page.locator('#apply-status a').getAttribute('href')).endsWith('/tasks/333/jobs/777'));
  assert.ok(!(await page.evaluate(()=>JSON.stringify(localStorage))).includes('fake-review-token'));
  await page.screenshot({path:'scratch/pal5_suggestions_transfer.png',fullPage:true});
  await confirmAction(page,()=>page.locator('#btn-undo').click());await idle();assert.ok((await page.locator('#apply-status').innerText()).includes('Đã hoàn tác'));
  assert.ok(await page.locator('#btn-undo').isDisabled());
  await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:'scratch/pal5_suggestions_mobile.png',fullPage:true});
  assert.deepEqual(errors,[]);assert.ok(requests.every(u=>new URL(u).origin===new URL(BASE).origin));
  const evidence={status:'passed',dataset_id:ds,original_boxes:25,accepted_draft_boxes:13,CVAT_real_writes:0,CVAT_mock_apply_requests:writes,
   tests:['cancel suggestions','preview original vs draft','keep repairs and missing candidates','save and next','bulk preserve reviewed',
    'target connection check','image selection','skip existing counts','plan invalidation','explicit confirmation','read-only progress polling',
    'verified Job link','no duplicate apply','undo guard','mobile','no token persistence'],errors};
  fs.writeFileSync('scratch/pal5_suggestions_browser.json',JSON.stringify(evidence,null,2));console.log(JSON.stringify(evidence));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
