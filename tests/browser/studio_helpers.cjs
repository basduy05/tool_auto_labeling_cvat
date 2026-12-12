// Use only with the isolated fixture server. Never creates or changes a production account.
const assert=require('node:assert/strict');
async function signIn(page,base){
 if(process.env.ACE_STUDIO_FIXTURE_LOGIN!=='1')return;
 const r=await page.request.post(base+'/api/login',{data:{username:'studio-test',password:'fixture-pass-not-a-real-password'}});
 assert.equal(r.status(),200,'Isolated Studio fixture account must sign in through the real login API');
}
async function confirmAction(page,action,accept=true){
 await action();const dialog=page.locator('.acv-dlg-box[open]');await dialog.waitFor({state:'visible'});
 const buttons=dialog.locator('.acv-dlg-foot button');await (accept?buttons.last():buttons.first()).click();
 await dialog.waitFor({state:'detached'});
}
async function openStudio(page,base){
 await page.goto(base+'/m31/ace/app',{waitUntil:'domcontentloaded'});
 await page.waitForFunction(()=>!!document.body.dataset.aceReady);
 assert.equal(await page.locator('body').getAttribute('data-ace-ready'),'true',await page.locator('#global-status').textContent());
}
module.exports={signIn,confirmAction,openStudio};
