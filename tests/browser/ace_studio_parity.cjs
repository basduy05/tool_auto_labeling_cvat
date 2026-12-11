const {signIn,confirmAction,openStudio}=require('./studio_helpers.cjs');
// Additional extension -> web parity checks. Real saved local fixture, mocked CVAT import.
// All CVAT endpoints are intercepted; never contacts or writes a real CVAT Job.
const {chromium}=require(require('node:path').resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const assert=require('node:assert/strict'),fs=require('node:fs');
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5001';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ACE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try {
  const ctx=await browser.newContext({viewport:{width:1700,height:1100}}),page=await ctx.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const ds=JSON.parse(fs.readFileSync('scratch/ace_studio_e2e.json','utf8')).dataset_id;
  const summary=await (await page.request.get(BASE+'/m31/ace/ds/'+ds+'?scoring_method=annotation')).json();
  let cvatImport=0;
  await page.route('**/m31/ace/ds/from-cvat',async route=>{
   const req=route.request(),b=req.postDataJSON();
   assert.equal(req.headers()['x-cvat-token'],'mock-import-token');
   assert.equal(b.job_id,999001);assert.ok(b.xml_text.includes('<annotations>'));
   cvatImport++;await route.fulfill({json:summary});
  });
  await signIn(page,BASE);
  await openStudio(page,BASE);
  await page.locator('summary').filter({hasText:'Lấy ảnh và nhãn từ CVAT'}).click();
  await page.locator('#import-cvat-token').fill('mock-import-token');await page.locator('#import-job-id').fill('999001');
  await page.locator('#import-xml').setInputFiles('scratch/ace_web_fixture/annotations.xml');
  await page.locator('#btn-import-cvat').click();await page.locator('#sec-image').waitFor({state:'visible'});
  await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');assert.equal(cvatImport,1);
  assert.equal(await page.locator('#scorecards .score-card').count(),6);
  assert.equal(await page.locator('[data-effort-label]').count(),1);
  assert.ok((await page.locator('#dataset-effort').innerText()).includes('trước khi lọc'));
  assert.ok(!(await page.evaluate(()=>JSON.stringify(localStorage))).includes('mock-import-token'));
  await page.locator('#image-sort').selectOption('quality_asc');
  await page.locator('#image-search').fill('definitely_missing');assert.equal(await page.locator('.image-tile').count(),0);
  await page.locator('#image-search').fill('');assert.equal(await page.locator('.image-tile').count(),1);
  await page.locator('#box-filter').selectOption('__flagged');
  await page.locator('#btn-next-box').click();assert.equal(await page.locator('#canvas rect[data-box-id]').count(),1);
  await page.locator('#box-filter').selectOption('');
  for(const part of ['original','scores','report']){
   await page.locator('#export-part').selectOption(part);
   const downloaded=page.waitForEvent('download');await page.locator('#btn-export').click();
   const file=await downloaded;await file.saveAs('scratch/ace_parity_'+part+(part==='original'?'.xml':'.json'));
   assert.ok(fs.readFileSync(await file.path(),'utf8').length>0);
   await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  }
  page.on('dialog',d=>d.accept());
  const reset=page.waitForResponse(r=>r.url().includes('/draft?source=annotation')&&r.request().method()==='DELETE');
  await confirmAction(page,()=>page.locator('#btn-reset-draft').click());assert.equal((await reset).status(),200);
  await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.ok(!(await page.locator('#draft-status').innerText()).includes('Đã duyệt'));
  await page.locator('#source').selectOption('detector');await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.ok((await page.locator('#generator-ready').innerText()).includes('YOLO11s'));
  assert.equal(await page.locator('#scoring-method').inputValue(),'annotation');
  assert.deepEqual(await page.locator('#scoring-method option').allTextContents(),['PAL5']);
  assert.deepEqual(await page.locator('#prelabel-pipeline option').evaluateAll(options=>options.map(o=>o.value)),['yolo11s_pal5','pal5_prelabel']);
  await page.locator('#prelabel-pipeline').selectOption('pal5_prelabel');
  await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.ok(await page.locator('#scoring-method').isDisabled());
  assert.equal(await page.locator('#scorecards .score-card:visible').count(),0,'A different pipeline must hide the old score');
  let processRequest;
  await page.route('**/m31/ace/ds/*/item/*/process',route=>{
   processRequest=route.request().postDataJSON();return route.fulfill({status:409,json:{detail:{message:'Fixture: chưa chạy PAL5 ở browser test'}}});
  });
  await page.locator('#btn-process').click();await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.equal(processRequest.prelabel_pipeline,'pal5_prelabel');assert.equal(processRequest.scoring_method,'annotation');
  assert.ok((await page.locator('#global-status').innerText()).includes('chưa chạy PAL5'));
  await page.unroute('**/m31/ace/ds/*/item/*/process');
  await page.route('**/m31/ace/ds/*/item/*/process',route=>route.fulfill({json:{outcome:'PREDICTION_UNSCORED',
   stages:{scoring:{status:'unsupported',message:'Fixture: PAL5 chưa đánh giá được'}}}}));
  await page.locator('#btn-process').click();await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.ok((await page.locator('#global-status').innerText()).includes('Chưa chấm được ảnh'),'HTTP 200 cannot imply a scored result');
  await page.locator('#prelabel-pipeline').selectOption('yolo11s_pal5');await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.equal(await page.locator('#scoring-method').inputValue(),'annotation');
  assert.deepEqual(errors,[]);
  await page.screenshot({path:'scratch/ace_studio_parity.png',fullPage:true});
  const result={status:'passed',CVAT_real_writes:0,tests:['CVAT import UI with XML','shared effort band','dataset original effort',
   'search and sorting','box filter and focus','XML / scores / report download','reset draft API','pipeline selection','old score isolation','error shown','HTTP 200 unscored is not success'],errors};
  fs.writeFileSync('scratch/ace_studio_parity.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
