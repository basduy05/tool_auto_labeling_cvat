const {signIn,confirmAction,confirmDraft,openStudio}=require('./studio_helpers.cjs');
// Replay an existing PAL5 assessment on an isolated COPY; no inference or CVAT writes.
// ACE_SAVE_FIXTURE_DATASET=ds_... must contain the reported image and a completed assessment.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {chromium}=require(path.resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5001';
(async()=>{
 const fixture=process.env.ACE_SAVE_FIXTURE_DATASET;
 assert.match(fixture || '',/^ds_\d{8}-\d{6}_[a-f0-9]{6}$/,'Set ACE_SAVE_FIXTURE_DATASET to the local replay fixture');
 const source=path.join('runs/ace_datasets',fixture),iid='6d971d30-a7b342ee';
 const originals=['annotations_original.json',`items/${iid}__annotation.json`,`drafts/${iid}__annotation.json`];
 const digest=f=>crypto.createHash('sha256').update(fs.readFileSync(path.join(source,f))).digest('hex');
 const protectedHashes=originals.map(digest);
 const stamp=new Date().toISOString().replace(/[-:T]/g,'').slice(0,14),ds=`ds_${stamp.slice(0,8)}-${stamp.slice(8)}_${crypto.randomBytes(3).toString('hex')}`;
 const dest=path.join('runs/ace_datasets',ds);fs.mkdirSync(dest);
 for(const name of ['dataset.json','annotations_original.json','images','items'])fs.cpSync(path.join(source,name),path.join(dest,name),{recursive:true});
 const manifest=JSON.parse(fs.readFileSync(path.join(dest,'dataset.json'),'utf8'));
 manifest.dataset_id=ds;manifest.name='[TEST] Save missing regions replay';fs.writeFileSync(path.join(dest,'dataset.json'),JSON.stringify(manifest));
 const browser=await chromium.launch({headless:true,executablePath:process.env.ACE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{
  const page=await browser.newPage({viewport:{width:1700,height:1050}}),errors=[],writes=[],cvat=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.method()==='PUT'&&r.url().endsWith('/draft'))writes.push(r.postDataJSON());if(r.url().includes('/cvat/'))cvat.push(r.url());});
  await page.addInitScript(id=>localStorage.setItem('ace_app_last_ds',id),ds);
  const idle=()=>page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  const open=async()=>{await page.locator('.image-tile').filter({hasText:iid}).click();await page.waitForFunction(id=>document.querySelector('#img-title').textContent.includes(id),iid);await idle();};
  const get=async()=>{const r=await page.request.get(`${BASE}/m31/ace/ds/${ds}/item/${iid}`);assert.equal(r.status(),200);return (await r.json()).results.annotation;};
  await signIn(page,BASE);
  await openStudio(page,BASE);await page.locator('#sec-image').waitFor({state:'visible'});await idle();await open();
  assert.equal(await page.locator('#route').inputValue(),'Manual');
  const initial=await get(),candidates=initial.missing_candidates;assert.ok(candidates.length>=2);
  const missing=page.locator('[data-review-section="missing"]');
  const review=page.locator('[data-review-section="draft"]');
  const add=async id=>{
   await missing.click();
   await page.locator(`[data-candidate-id="${id}"]`).getByRole('button',{name:'Thêm vào nháp',exact:true}).click();
   await review.click();
  };
  await add(candidates[0].candidate_id);
  assert.equal(await page.locator('#box-filter option[value="__flagged"]').innerText(),'Có cảnh báo');
  assert.equal(await page.locator('#box-filter option[value="__excluded"]').innerText(),'Chưa chọn gửi');
  const warnings=initial.decision.boxes.filter(b=>b.decision!=='keep'||b.requires_edit_review).map(b=>b.box_id).sort();
  await page.locator('#box-filter').selectOption('__flagged');
  assert.deepEqual((await page.locator('#boxes .brow').evaluateAll(rows=>rows.map(r=>r.dataset.boxId))).sort(),warnings);
  await page.locator('#box-filter').selectOption('__excluded');
  assert.equal(await page.locator('#boxes .brow').count(),initial.decision.boxes.length,'All originals are unselected; only a missing candidate was chosen');
  await page.locator('#box-filter').selectOption('');
  assert.equal(await page.locator('#route').inputValue(),'Hybrid');assert.ok((await page.locator('#preview-caption').innerText()).includes('1 box sẽ gửi'));
  assert.ok(await page.locator('#btn-save-draft').isEnabled());assert.ok(await page.locator('#btn-save-next').isEnabled());
  // A validation failure stays on the image and is actionable next to BOTH save buttons.
  const noteDialog=page.locator('#save-draft-dialog');
  await page.locator('#btn-save-draft').click();await noteDialog.waitFor();
  await noteDialog.locator('button[value="save"]').click();
  assert.equal(writes.length,0);
  assert.ok(await noteDialog.isVisible());
  assert.equal(await noteDialog.locator('#override-reason').evaluate(input=>input.validity.valueMissing),true);
  await noteDialog.locator('button[value="cancel"]').click();await idle();
  await confirmDraft(page,()=>page.locator('#btn-save-draft').click(),'Đã xem và chọn thêm vùng nghi thiếu, không dùng các box gốc.');await idle();assert.equal(writes.length,1);
  assert.deepEqual(writes[0].selected_box_ids,[]);assert.deepEqual(writes[0].added_candidate_ids,[candidates[0].candidate_id]);
  assert.ok((await page.locator('#draft-status').innerText()).includes('Đã duyệt'));assert.equal((await get()).draft.n_sent,1);
  await page.reload({waitUntil:'domcontentloaded'});await page.waitForFunction(()=>document.body.dataset.aceReady==='true');await idle();await open();
  await missing.click();
  assert.equal(await page.locator('#missing-candidates').getByRole('button',{name:'Bỏ chọn thêm',exact:true}).count(),1);
  await add(candidates[1].candidate_id);await page.locator('#save-menu > summary').click();
  await confirmDraft(page,()=>page.locator('#btn-save-next').click());await idle();
  assert.ok(!(await page.locator('#img-title').innerText()).includes(iid));assert.equal((await get()).draft.n_sent,2);
  await open();
  // Explicitly choose the policy Hybrid defaults: pending repairs MUST still prevent saving.
  await page.locator('button[data-route="Manual"]').click();await page.locator('button[data-route="Hybrid"]').click();
  await add(candidates[0].candidate_id);
  const before=writes.length;await page.locator('#btn-save-draft').click();await idle();assert.equal(writes.length,before);
  assert.ok((await page.locator('#draft-save-error').innerText()).includes('chưa duyệt'));
  assert.ok((await page.locator('#img-title').innerText()).includes(iid));await page.locator('#btn-review-pending').click();
  assert.ok(await page.locator('#boxes .brow[data-active=true]').isVisible());
  const repairs=initial.decision.boxes.filter(b=>b.requires_edit_review&&initial.decision.draft.Hybrid.includes(b.box_id));assert.equal(repairs.length,3);
  for(const b of repairs)await confirmAction(page,()=>page.locator(`[data-box-id="${b.box_id}"].brow`).getByRole('button',{name:'Dùng gợi ý sửa',exact:true}).click());
  // API failures are also shown at the footer, retain all choices, and allow retry.
  await page.route('**/item/*/draft',route=>route.fulfill({status:503,json:{detail:{message:'TEST: máy chủ tạm thời bận'}}}),{times:1});
  await confirmDraft(page,()=>page.locator('#btn-save-draft').click(),'Duyệt riêng từng gợi ý sửa.');await idle();assert.ok((await page.locator('#draft-save-error').innerText()).includes('máy chủ tạm thời bận'));
  assert.ok(await page.locator('#btn-save-draft').isEnabled());await page.screenshot({path:'scratch/ace_save_missing_error.png',fullPage:true});
  await confirmDraft(page,()=>page.locator('#btn-save-draft').click());await idle();assert.ok((await page.locator('#draft-status').innerText()).includes('Đã duyệt'));
  const final=await get();assert.equal(final.draft.pending_edit_box_ids.length,0);assert.equal(final.draft.n_added,1);
  await page.screenshot({path:'scratch/ace_save_missing_success.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.locator('#btn-save-draft').scrollIntoViewIfNeeded();
  assert.ok(await page.locator('#btn-save-draft').isEnabled());assert.ok(await page.locator('#btn-save-next').isEnabled());
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:'scratch/ace_save_missing_mobile.png'});
  assert.deepEqual(errors,[]);assert.deepEqual(cvat,[]);assert.deepEqual(originals.map(digest),protectedHashes);
  const evidence={status:'passed',dataset_id:ds,original_preserved:true,CVAT_writes:0,checks:['Manual adds only chosen candidates','visible inline validation','save current','candidate reload persistence','save and next','pending repairs block without navigation','review repair shortcut','API failure and retry'],errors};
  fs.writeFileSync('scratch/ace_save_missing.json',JSON.stringify(evidence,null,2));console.log(JSON.stringify(evidence));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
