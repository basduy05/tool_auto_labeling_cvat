from pathlib import Path
import re,subprocess,tempfile,html,time,json,urllib.request,websocket
s=Path("web_client/devtools_snippet.js").read_text(encoding="utf-8")
names=['parseManualReviewFrameIDs','formatManualReviewDuration','buildManualReviewReport','fetchManualReviewPages','initializeManualReview']
methods='\n'.join(re.search(r'(?ms)^    function '+name+r'\(.*?^    \}',s).group() if name!='fetchManualReviewPages' else re.search(r'(?ms)^    async function '+name+r'\(.*?^    \}',s).group() for name in names)
methods=methods.replace('location.origin', "'http://cvat.test'")
start=s.index('<div id="autocvat-qa-view-manual"')
end=s.index('<!-- CHẾ ĐỘ 1:',start)
markup=s[start:end]+'<pre id="test-result"></pre>'
markup+='<div id="autocvat-qa-contract-panel"></div><div id="autocvat-qa-view-job"></div><div id="autocvat-qa-view-golden"></div>'
markup+=''.join('<button id="autocvat-qa-btn-mode-'+mode+'"></button>' for mode in ['job','golden','manual'])
nav=s[s.index('    // All QA modes share one navigation state.'):s.index('    const btnScanJob')]
methods+=nav
js=r"""
const assert=(ok,message)=>{if(!ok)throw Error(message);};
let now=new Date(2026,10,20,23,13).getTime(),jobID='1408',fail=false,slow=false,release;
Date.now=()=>now;
const getJobIdFromUrl=()=>jobID,getTaskIdFromUrl=()=> '359',getCurrentFrameNumber=()=>61;
const getCvatInternalContext=()=>({jobInstance:{id:jobID,frames:{get:async frame=>({filename:'week2-human-pose/G01/G01_'+String(frame).padStart(3,'0')+'.jpg'})}}});
const ownerA={username:'alice',first_name:'Alice'},ownerB={username:'bob',first_name:'Bob'};
const issues=[
 {id:1,job:1408,frame:61,owner:ownerA,resolved:false,comments:{count:2}},
 {id:2,job:1408,frame:64,owner:ownerB,resolved:true,comments:{count:1}}
];
let calls=[],copied='';
Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{copied=text;}}});
const response=value=>({ok:true,json:async()=>value});
window.fetch=async url=>{
 calls.push(String(url));
 if(String(url)==='/api/users/self')return response({username:'reviewer'});
 const u=new URL(url,'http://cvat.test');
 if(u.pathname==='/api/issues'){
  if(fail)return {ok:false,status:403};
  return u.searchParams.has('page')?response({count:2,results:[issues[1]],next:null}):
    response({count:2,results:[issues[0]],next:'http://cvat.test/api/issues?job_id=1408&page=2'});
 }
 if(u.pathname==='/api/comments'){
  if(slow)await new Promise(resolve=>{release=resolve;});
  const id=Number(u.searchParams.get('issue_id'));
  const reply={id:2,issue:1,owner:ownerB,message:'Đã chỉnh vai',created_date:'2026-11-20T20:01:00'};
  const first={id:id===1?1:3,issue:id,owner:id===1?ownerA:ownerB,message:'Kiểm tra point 4',created_date:'2026-11-20T20:00:00'};
  if(u.searchParams.has('page'))return response({count:2,results:[reply],next:null});
  return response({count:id===1?2:1,results:[first],next:id===1?'http://cvat.test/api/comments?issue_id=1&page=2':null});
 }
 throw Error('unexpected URL '+url);
};
const el=name=>document.getElementById('autocvat-review-'+name);
const change=(name,value)=>{el(name).value=value;el(name).dispatchEvent(new Event('input'));};
const wait=async check=>{for(let n=0;n<200;n++){if(check())return;await new Promise(r=>setTimeout(r,10));}throw Error('timeout '+el('status').textContent);};
(async()=>{
 localStorage.clear();initializeManualReview();
 document.getElementById('autocvat-qa-btn-mode-manual').click();
 assert(document.getElementById('autocvat-qa-view-manual').style.display==='block'&&document.getElementById('autocvat-qa-contract-panel').style.display==='none','manual QA mode did not open');
 document.getElementById('autocvat-qa-btn-mode-golden').click();
 assert(document.getElementById('autocvat-qa-view-manual').style.display==='none'&&document.getElementById('autocvat-qa-view-golden').style.display==='block','existing Golden mode regressed');
 document.getElementById('autocvat-qa-btn-mode-manual').click();
 change('name','Nguyễn Bá Duy');
 el('start').click();now+=1389000;el('pause').click();
 assert(el('duration').value==='23:09','timer did not count elapsed time');
 el('time').value='2026-11-20T23:13';el('time').dispatchEvent(new Event('change'));
 el('sync').click();await wait(()=>el('status').textContent.includes('Đã thu thập đủ'));
 assert(document.querySelectorAll('#autocvat-review-groups > section').length===1,'same issue text was not grouped');
 assert(el('report').value.includes('1. week2-human-pose/G01/G01_061.jpg\n2. week2-human-pose/G01/G01_064.jpg'),'filenames not resolved');
 assert(el('report').value.includes('Bob: Đã chỉnh vai')&&el('report').value.includes('Đã xử lý'),'missing other author comments or resolved issues');
 assert(calls.some(url=>url.includes('comments?issue_id=1&page=2')),'comment pagination was skipped');
 change('note','Kiểm tra tai và vai <img src=x onerror=alert(1)>');
 change('images','61\n64,65\n66-68\nframe: 70\nhttps://example.test/image.jpg\nhttps://example.test/image.jpg\nhttp://cvat.test/tasks/359/jobs/1408?frame=69');
 el('copy').click();assert(!copied,'copy silently omitted pending manual notes');
 el('add').click();await wait(()=>document.querySelectorAll('#autocvat-review-groups > section').length===2);
 change('conclusion','Duyệt sau khi chỉnh sửa');
 el('copy').click();await wait(()=>copied.length>0);
 assert(copied.startsWith('Reviewer: Nguyễn Bá Duy\nTime: 23:13 20/11\nDuration: 23:09\nJob id: 1408\nJob link: http://cvat.test/tasks/359/jobs/1408\n\nCác issues:'),'plain text header did not match requested format');
 assert(copied.endsWith('-> Duyệt sau khi chỉnh sửa'),'missing conclusion');
 assert(copied.includes('week2-human-pose/G01/G01_069.jpg'),'pasted frame link did not resolve to image filename');
 for(const frame of [61,64,65,66,67,68,70])assert(copied.includes('G01_'+String(frame).padStart(3,'0')+'.jpg'),'numeric frame ID or range did not resolve: '+frame);
 assert(JSON.stringify(parseManualReviewFrameIDs('0; #2; 4 – 6'))==='[0,2,4,5,6]','zero-based IDs, hash IDs or spaced ranges');
 assert(parseManualReviewFrameIDs('G01_061.jpg')===null,'filename was interpreted as a frame ID');
 let invalid=false;try{parseManualReviewFrameIDs('68-61');}catch{invalid=true;}assert(invalid,'reversed frame range was accepted');
 const manualFiles=document.querySelectorAll('#autocvat-review-groups > section')[1].querySelectorAll('textarea')[1];
 manualFiles.value='frame=72';manualFiles.dispatchEvent(new Event('input'));copied='';
 el('copy').click();await wait(()=>copied.includes('G01_072.jpg'));
 assert(formatManualReviewDuration(3601000)==='01:00:01','hour duration format');
 assert(!document.querySelector('#autocvat-review-groups img'),'unsafe markup from issue text');
 el('sync').click();await wait(()=>el('status').textContent.includes('Đã thu thập đủ'));
 assert(document.querySelectorAll('#autocvat-review-groups > section').length===2,'refresh duplicated groups or dropped manual notes');
 const groupText=document.querySelector('#autocvat-review-groups textarea');
 groupText.value='Nội dung đã sửa';groupText.dispatchEvent(new Event('input'));
 el('sync').click();await wait(()=>el('status').textContent.includes('Đã thu thập đủ'));
 assert(document.querySelector('#autocvat-review-groups textarea').value==='Nội dung đã sửa','sync overwrote reviewer edits');
 fail=true;el('sync').click();await wait(()=>el('status').textContent.includes('Chưa thu thập đầy đủ'));
 assert(document.querySelectorAll('#autocvat-review-groups > section').length===2,'API failure destroyed previous draft');fail=false;
 el('start').click();now+=1000;window.__autocvatManualReviewCleanup();initializeManualReview();now+=2000;el('pause').click();
 assert(el('duration').value==='23:12','timer/draft did not survive reload');
 assert(document.querySelectorAll('#autocvat-review-groups > section').length===2,'draft did not survive reload');
 jobID='1409';el('preview').click();
 assert(el('job').textContent.includes('1409')&&!el('report').value.includes('Nội dung đã sửa'),'job draft leaked to another job');
 jobID='1408';el('preview').click();
 assert(document.querySelectorAll('#autocvat-review-groups > section').length===2,'returning to job lost draft');
 // Delayed fetch must never overwrite a different job's report.
 let pending=[];slow=true;
 window.fetch=(original=>async url=>{
  if(String(url).includes('/api/comments'))await new Promise(resolve=>pending.push(resolve));
  const old=slow;slow=false;try{return await original(url);}finally{slow=old;}
 })(window.fetch);
 el('sync').click();await wait(()=>pending.length>0);jobID='1409';el('preview').click();
 slow=false;for(const resolve of pending)resolve();await new Promise(r=>setTimeout(r,100));
 assert(document.querySelectorAll('#autocvat-review-groups > section').length===0,'late response polluted another job');
 navigator.clipboard.writeText=async()=>{throw Error('denied');};document.execCommand=()=>false;
 el('copy').click();await wait(()=>el('status').textContent.includes('Ctrl+C'));
 window.__autocvatManualReviewCleanup();
 document.getElementById('test-result').textContent='PASS: timer/pause/reload, all issue/comment pages and authors, grouping, plain text, safe edits, refresh/failure, job isolation and clipboard fallback';
})().catch(error=>document.getElementById('test-result').textContent='FAIL: '+error.stack);
"""
root=Path.cwd().resolve()
with tempfile.TemporaryDirectory(prefix='autocvat-review-',dir=root) as tmp:
 folder=Path(tmp).resolve()
 page=folder/'review.html'
 page.write_text('<!doctype html><meta charset="utf-8">'+markup+'<script>'+methods+js+'</script>',encoding='utf-8')
 process=subprocess.Popen([r'C:\Program Files\Google\Chrome\Application\chrome.exe','--headless=new','--disable-gpu','--no-first-run','--window-size=1000,1000','--remote-debugging-port=0','--remote-allow-origins=*','--user-data-dir='+str(folder/'profile'),page.as_uri()],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
 try:
  portfile=folder/'profile'/'DevToolsActivePort'
  for _ in range(100):
   if portfile.exists():break
   time.sleep(.05)
  port=portfile.read_text().splitlines()[0]
  tabs=json.load(urllib.request.urlopen('http://127.0.0.1:'+port+'/json'))
  ws=websocket.create_connection(next(t['webSocketDebuggerUrl'] for t in tabs if t['type']=='page'),timeout=10)
  outcome=''
  for n in range(100):
   ws.send(json.dumps({'id':n+1,'method':'Runtime.evaluate','params':{'expression':"document.getElementById('test-result')?.textContent"}}))
   while True:
    message=json.loads(ws.recv())
    if message.get('id')==n+1:break
   outcome=message.get('result',{}).get('result',{}).get('value','') or ''
   if outcome.startswith(('PASS','FAIL')):break
   time.sleep(.1)
  print(outcome or 'FAIL: no result')
  ws.close()
  assert outcome.startswith('PASS')
 finally:
  process.terminate()
  process.wait(timeout=10)

