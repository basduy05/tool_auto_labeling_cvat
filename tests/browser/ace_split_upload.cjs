const {signIn,confirmAction,openStudio}=require('./studio_helpers.cjs');
// Upload UI only: real local input files, no inference and no CVAT requests.
const {chromium}=require(require('node:path').resolve(process.env.ACE_PLAYWRIGHT_MODULE || 'scratch/ace_web_browser/node_modules/playwright-core'));
const assert=require('node:assert/strict');
const BASE=process.env.ACE_WEB_URL || 'http://127.0.0.1:5001';
const image='data/local/BDD_Random20_NotTrainedPAL_20261210/images/162813cf-490517d3.jpg';
const xml='scratch/ace_web_fixture/annotations.xml';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ACE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requests.push(r.url()));
  await signIn(page,BASE);
  await openStudio(page,BASE);
  await page.locator('#annotation-files').setInputFiles(xml);
  await page.locator('#btn-upload').click();await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.ok((await page.locator('#global-status').innerText()).includes('1. Image'));
  await page.locator('#image-files').setInputFiles(xml);
  assert.ok((await page.locator('#global-status').innerText()).includes('Annotation'));
  assert.equal(await page.locator('#selected-image-files .file-chip').count(),0);
  await page.locator('#image-files').setInputFiles(image);
  await page.locator('#image-files').setInputFiles(image);
  assert.equal(await page.locator('#selected-image-files .file-chip').count(),1,'No duplicate selection');
  await page.getByRole('button',{name:'Bỏ tệp 162813cf-490517d3.jpg',exact:true}).click();
  assert.equal(await page.locator('#selected-image-files .file-chip').count(),0);
  // Independent drop areas retain the other group's selection.
  await page.locator('#image-drop-zone').evaluate(zone=>{
   const dt=new DataTransfer();dt.items.add(new File(['zip fixture'],'images.zip',{type:'application/zip'}));
   zone.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));
  });
  assert.equal(await page.locator('#selected-image-files .file-chip').count(),1);
  assert.equal(await page.locator('#selected-annotation-files .file-chip').count(),1);
  await page.getByRole('button',{name:'Bỏ tệp images.zip',exact:true}).click();
  await page.locator('#image-files').setInputFiles(image);
  await page.screenshot({path:'scratch/ace_split_upload_desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:'scratch/ace_split_upload_mobile.png',fullPage:true});
  await page.setViewportSize({width:1440,height:1000});
  await page.locator('#ds-name').fill('[TEST] Split images and annotations');
  const uploaded=page.waitForResponse(r=>r.url()===BASE+'/m31/ace/ds'&&r.request().method()==='POST');
  await page.locator('#btn-upload').click();const response=await uploaded;assert.equal(response.status(),200);
  const r=await response.json();assert.equal(r.dataset.validation.n_images,1);assert.equal(r.dataset.validation.n_boxes,7);
  await page.locator('#sec-image').waitFor({state:'visible'});
  await page.locator('[data-step=import]').click();
  await page.getByRole('button',{name:'Bỏ tệp annotations.xml',exact:true}).click();
  const imageOnly=page.waitForResponse(r=>r.url()===BASE+'/m31/ace/ds'&&r.request().method()==='POST');
  await page.locator('#btn-upload').click();const only=await (await imageOnly).json();
  assert.equal(only.dataset.validation.n_annotated,0);
  await page.waitForFunction(()=>document.body.getAttribute('aria-busy')!=='true');
  assert.equal(await page.locator('#source').inputValue(),'detector');
  assert.ok(!requests.some(u=>u.includes('/process')||u.includes('/cvat/')),'No inference or CVAT writes');
  assert.deepEqual(errors,[]);
  console.log('PASS: separate inputs, wrong-file validation, remove/reselect, deduplication, drag-drop, mobile, real image+XML upload and annotation optional; no inference or CVAT writes');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
