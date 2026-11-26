from pathlib import Path
import re, subprocess, tempfile, html
s=Path("web_client/devtools_snippet.js").read_text(encoding="utf-8")
names=['cameraLensRadiusLimit','parseCameraCalibration','clipCameraImageEdge','projectCameraCuboid','cameraCuboidViewScore','initializeCameraProjection']
methods='\n'.join(re.search(r'(?ms)^    function '+name+r'\(.*?^    \}',s).group() for name in names)
vf=re.search(r'    const VF_CAMERA_CALIBRATIONS = .*;',s).group()
markup='<input type="checkbox" id="autocvat-camera-enabled" checked><input type="checkbox" id="autocvat-camera-names" checked><input type="checkbox" id="autocvat-camera-follow" checked><p id="autocvat-camera-status"></p><select id="autocvat-camera-choice"></select><input type="file" id="autocvat-camera-file"><button id="autocvat-camera-clear"></button><pre></pre>'
for cam in ['cam01','cam03','cam05']:
 markup+='<div class="cvat-context-image-wrapper" style="position:relative;width:320px;height:240px"><div class="cvat-context-image-title">'+cam+'</div><canvas width="1920" height="1020" style="width:320px;height:240px;object-fit:contain"></canvas></div>'
js="""
const assert=(ok,message)=>{if(!ok)throw Error(message);};
const CONFIG={cvatLabels:[]};
let frame=1, callbacks=new Set(), requests=[];
const annotation={job:{instance:null},player:{frame:{number:1}},annotations:{states:[]}};
let cameraReads=0, cameraSwitches=0;
const job={id:40,frames:{get:async n=>{requests.push(n);return {filename:n===2?'pointcloud/s02f05.pcd':'pointcloud/s01f18.pcd'};},
contextImage:async()=>{cameraReads++;return Object.fromEntries(Object.keys(VF_CAMERA_CALIBRATIONS.sequence_01).map(name=>[name,{width:1920,height:1020}]));}}};
annotation.job.instance=job;
const store={getState:()=>({annotation}),subscribe:fn=>{callbacks.add(fn);return()=>callbacks.delete(fn);}};
const getCvatInternalContext=()=>({jobInstance:job,reduxStore:store});
const getJobIdFromUrl=()=> '40',getTaskIdFromUrl=()=> '42',getCurrentFrameNumber=()=>frame;
const isCurrentRoadFrame=(job,n)=>job==='40'&&n===frame;
const update=()=>callbacks.forEach(fn=>fn());
const status=document.getElementById('autocvat-camera-status');
const wait=async condition=>{for(let n=0;n<150;n++){if(condition())return;await new Promise(r=>setTimeout(r,10));}throw Error('timeout '+status.textContent);};
const shape={clientID:10,shapeType:'cuboid',points:[2,-15,-.5,0,0,1.57,4,2,1.7],label:{name:'car',color:'#ffcc00'}};
(async()=>{
localStorage.setItem('autocvat_camera_inline_options',JSON.stringify({follow:false}));
initializeCameraProjection();
await wait(()=>status.textContent.includes('VF sequence_01')&&status.textContent.includes('0 cuboid'));
assert(document.querySelectorAll('[id^=autocvat-camera-layer-]').length===3,'did not attach all native panels');
assert(!document.querySelector('dialog'),'opened a separate viewer');
annotation.annotations.states=[shape];update();
await wait(()=>document.querySelector('[id^=autocvat-camera-layer-] path'));
const first=document.querySelector('[id^=autocvat-camera-layer-]'), path=first.querySelector('path');
const previous=path.getAttribute('d');
const rect=first.getBoundingClientRect(), canvas=document.querySelector('.cvat-context-image-wrapper canvas').getBoundingClientRect();
assert(Math.abs(rect.width-320)<1&&Math.abs(rect.height-170)<1&&Math.abs(rect.top-(canvas.top+35))<1,'letterbox projection misaligned');
assert(getComputedStyle(first).pointerEvents==='none','overlay blocks native controls');
annotation.annotations.states=[{...shape,points:[3,-15,-.5,0,0,1.57,4,2,1.7]}];update();
await wait(()=>first.querySelector('path').getAttribute('d')!==previous);
annotation.annotations.states=[{...shape,hidden:true}];update();
await wait(()=>first.querySelectorAll('path').length===0);
annotation.annotations.states=[shape];
annotation.player.frame.fetching=true;update();
await wait(()=>!document.querySelector('[id^=autocvat-camera-layer-]'));
annotation.player.frame.fetching=false;
frame=2;annotation.player.frame.number=2;update();
await wait(()=>status.textContent.includes('Frame 2')&&status.textContent.includes('VF sequence_02'));
assert(requests.join()==='1,2','fetched frame metadata on each box edit');
const wrapper=document.querySelector('.cvat-context-image-wrapper');
const gear=document.createElement('button');gear.className='cvat-context-image-setup-button';wrapper.append(gear);
gear.onclick=()=>{
 const gallery=document.createElement('div');gallery.className='cvat-context-image-overlay';
 const close=document.createElement('button');close.className='cvat-context-image-close-button';close.onclick=()=>gallery.remove();gallery.append(close);
 for(const name of Object.keys(VF_CAMERA_CALIBRATIONS.sequence_01)){
  const item=document.createElement('div');item.className='cvat-context-image-gallery-item';
  const title=document.createElement('span');title.className='cvat-context-image-gallery-item-name';title.textContent=name;
  const thumbnail=document.createElement('canvas');thumbnail.onclick=()=>{wrapper.querySelector('.cvat-context-image-title').textContent=name;cameraSwitches++;gallery.remove();};
  item.append(title,thumbnail);gallery.append(item);
 }
 document.body.append(gallery);
};
const follow=document.getElementById('autocvat-camera-follow');
annotation.annotations.activatedStateID=10;
annotation.annotations.states=[{...shape,points:[0,15,-.5,0,0,0,4,2,1.7]}];
follow.click();update();
await wait(()=>wrapper.querySelector('.cvat-context-image-title').textContent==='cam09');
assert(!document.querySelector('.cvat-context-image-overlay'),'automatic switch left a gallery open');
assert(cameraReads===1&&cameraSwitches===1,'did not cache camera list or repeated switches');
follow.click();
annotation.annotations.states=[shape];update();
await new Promise(r=>setTimeout(r,100));
assert(cameraSwitches===1,'follow switched while disabled');
follow.click();
await wait(()=>wrapper.querySelector('.cvat-context-image-title').textContent!=='cam09');
assert(cameraSwitches===2,'front box did not switch back to a forward camera');
annotation.annotations.states=[{...shape,points:[2.01,-15,-.5,0,0,1.57,4,2,1.7]}];update();
await new Promise(r=>setTimeout(r,100));
assert(cameraSwitches===2,'small box movement oscillated cameras');
// No camera can see a box several kilometres above the rig. Keep the user's view.
annotation.annotations.states=[{...shape,points:[0,0,10000,0,0,0,4,2,1.7]}];update();
await wait(()=>status.textContent.includes('Box nằm ngoài'));
assert(cameraSwitches===2,'switched to an invisible box');
annotation.annotations.states=[shape,{...shape,clientID:11,points:[0,15,-.5,0,0,0,4,2,1.7]}];update();
await wait(()=>wrapper.querySelector('.cvat-context-image-title').textContent==='cam09');
assert(cameraSwitches===3,'newly placed box did not override old selection');
const manual=document.createElement('div');manual.className='cvat-context-image-overlay';document.body.append(manual);
annotation.annotations.activatedStateID=null;update();
await new Promise(r=>setTimeout(r,50));
annotation.annotations.activatedStateID=10;update();
await new Promise(r=>setTimeout(r,100));
assert(manual.isConnected&&cameraSwitches===3,'automatic follow interfered with manual camera gallery');
manual.remove();
const off=document.getElementById('autocvat-camera-enabled');
off.click();await wait(()=>!document.querySelector('[id^=autocvat-camera-layer-]'));
off.click();await wait(()=>document.querySelectorAll('[id^=autocvat-camera-layer-]').length===3);
document.querySelector('.cvat-context-image-wrapper').remove();update();
await wait(()=>document.querySelectorAll('[id^=autocvat-camera-layer-]').length===2);
assert(callbacks.size===1,'duplicate Redux subscriptions');
window.__autocvatCameraProjectionCleanup();
assert(callbacks.size===0&&!document.querySelector('[id^=autocvat-camera-layer-]'),'cleanup leaked');
document.querySelector('pre').textContent='PASS: native overlays, live edits, frame sync, auto camera for selected/new boxes, front/rear switching, invisible boxes, toggles and cleanup';
})().catch(e=>document.querySelector('pre').textContent='FAIL: '+e.stack);
"""
root=Path.cwd().resolve()
with tempfile.TemporaryDirectory(prefix='autocvat-inline-',dir=root) as tmp:
 folder=Path(tmp).resolve();assert folder.parent==root
 page=folder/'cvat.html'
 page.write_text('<!doctype html><meta charset="utf-8">'+markup+'<script>'+vf+methods+js+'</script>',encoding='utf-8')

 import time,json,urllib.request,websocket
 process=subprocess.Popen([r'C:\Program Files\Google\Chrome\Application\chrome.exe','--headless=new','--disable-gpu','--no-first-run','--window-size=1200,1000','--remote-debugging-port=0','--remote-allow-origins=*','--user-data-dir='+str(folder/'profile'),page.as_uri()],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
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
   ws.send(json.dumps({'id':n+1,'method':'Runtime.evaluate','params':{'expression':"document.querySelector('pre')?.textContent"}}))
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

