"""Regression for the LiDAR display filter using real Three.js/WebGL in headless Chrome.
Requires websocket-client and Chrome. Three.js 0.184.0 is downloaded from npm CDN into a temporary fixture.
"""
from pathlib import Path
import functools,json,re,subprocess,tempfile,threading,time,urllib.request,websocket
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
source=Path('web_client/devtools_snippet.js').read_text(encoding='utf-8')
names=['attachCvatOverlay','removeCvatOverlay','layoutCvatOverlay','projectLidarRangeRing','createLidarRadiusMaterial','initializeLidarRangeFilter','initializeDisplayFilters','drawFilteredRoadImage','lidarReferenceScope','parseLidarReferencePoint','measureLidarReference','sameLidarReferencePair','normalizeLidarReferenceSample','projectLidarReferencePoint','initializeLidarReference']
methods='\n'.join(re.search(r'(?ms)^    function '+name+r'\(.*?^    \}',source).group() for name in names)
a=source.index('<section id="autocvat-lidar-range-controls"')
b=source.index('</section>',a)+len('</section>')
markup=source[a:b]+'<div data-display-controls></div><button id="autocvat-display-reset"></button><p id="autocvat-display-status"></p><pre id="test-result"></pre>'
js=r"""
const assert=(ok,message)=>{if(!ok)throw Error(message);};
let taskID='42',frameNumber=1;const getTaskIdFromUrl=()=>taskID,getJobIdFromUrl=()=> '40',getCurrentFrameNumber=()=>frameNumber;
const el=name=>document.getElementById('autocvat-lidar-'+name);
const wait=async condition=>{for(let n=0;n<200;n++){if(condition())return;await new Promise(r=>setTimeout(r,10));}throw Error('timeout '+el('status').textContent);};
const geometry=new THREE.BufferGeometry();
geometry.setAttribute('position',new THREE.Float32BufferAttribute([5,0,0,15,0,0],3));
const original=new THREE.PointsMaterial({color:0x00ff00,size:20,sizeAttenuation:false});
const cloud=new THREE.Points(geometry,original);
const nativeRaycast=function(rc,hits){hits.push({point:new THREE.Vector3(5,0,0)},{point:new THREE.Vector3(15,0,0)});};
cloud.raycast=nativeRaycast;
const makeView=(scene)=>{
 const renderer=new THREE.WebGLRenderer({preserveDrawingBuffer:true,antialias:false});
 renderer.setSize(200,200);const tile=document.createElement('div');tile.className='cvat-canvas-grid-item';document.body.append(tile);tile.append(renderer.domElement);
 const camera=new THREE.OrthographicCamera(-20,20,20,-20,.1,100);
 camera.position.set(0,0,30);camera.lookAt(0,0,0);camera.updateMatrixWorld();
 return {scene,camera,renderer,rayCaster:{renderer:new THREE.Raycaster()}};
};
const scene=new THREE.Scene();scene.add(cloud);
const topScene=new THREE.Scene();const topCloud=cloud.clone();topScene.add(topCloud);
const views={perspective:makeView(scene),top:makeView(topScene)};
const getCvatInternalContext=()=>({reduxStore:{getState:()=>({annotation:{canvas:{instance:{view:{views}}}}})}});
const render=()=>{for(const view of Object.values(views))view.renderer.render(view.scene,view.camera);};
const green=x=>{
 const gl=views.perspective.renderer.getContext(),pixel=new Uint8Array(4);
 gl.readPixels(x,100,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
 return pixel[1]>200&&pixel[0]<20;
};
const positionsBefore=Array.from(geometry.attributes.position.array).join();
(async()=>{
 localStorage.clear();initializeLidarRangeFilter();
 await wait(()=>document.querySelectorAll('[id^=autocvat-lidar-range-layer-]').length===2);
 render();assert(green(125)&&green(175),'baseline cloud not visible');
 el('radius').value='10';el('radius').dispatchEvent(new Event('input'));
 el('enabled').click();await wait(()=>cloud.material!==original);
 render();assert(green(125)&&!green(175),'GPU radius clipping did not hide only the outer point');
 assert(!views.perspective.renderer.info.programs.some(p=>p.diagnostics?.runnable===false),'shader compilation failed');
 const hits=[];cloud.raycast(null,hits);assert(hits.length===1&&hits[0].point.x===5,'hidden points are still picked');
 assert(Array.from(geometry.attributes.position.array).join()===positionsBefore,'filter mutated source points');
 await wait(()=>document.querySelector('[id^=autocvat-lidar-range-layer-] path'));
 const first=document.querySelector('[id^=autocvat-lidar-range-layer-]'),before=first.querySelector('path').getAttribute('d');
 assert(first.parentElement===views.perspective.renderer.domElement.parentElement,'range overlay escaped its viewport');
 el('meters-per-unit').value='.5';el('meters-per-unit').dispatchEvent(new Event('change'));
 await wait(()=>el('status').textContent.includes('0.5 m'));render();assert(green(175),'metres-per-unit conversion did not change GPU radius');
 taskID='43';await wait(()=>el('meters-per-unit').value==='1');
 taskID='42';await wait(()=>el('meters-per-unit').value==='0.5');
 el('meters-per-unit').value='1';el('meters-per-unit').dispatchEvent(new Event('change'));
 await wait(()=>el('status').textContent.includes('1 m'));render();assert(!green(175),'returning to metre units did not restore radius');
 const cameraTile=document.createElement('div');cameraTile.className='cvat-canvas-grid-fullscreen-item';
 cameraTile.innerHTML='<div class="cvat-context-image-wrapper"></div>';document.body.append(cameraTile);
 await wait(()=>!document.querySelector('[id^=autocvat-lidar-range-layer-]'));
 assert(document.getElementById('autocvat-lidar-range-controls').hidden,'radius controls stayed visible over fullscreen 2D');
 cameraTile.remove();await wait(()=>document.querySelectorAll('[id^=autocvat-lidar-range-layer-]').length===2);
 const currentFirst=document.querySelector('[id^=autocvat-lidar-range-layer-]');
 views.perspective.camera.zoom=2;views.perspective.camera.updateProjectionMatrix();
 await wait(()=>currentFirst.querySelector('path').getAttribute('d')!==before);
 el('enabled').click();await wait(()=>cloud.material===original);
 views.perspective.camera.zoom=1;views.perspective.camera.updateProjectionMatrix();
 render();assert(green(175),'disabling did not restore outer points');
 assert(cloud.raycast===nativeRaycast,'native raycast was not restored');
 el('radius-number').value='300';el('radius-number').dispatchEvent(new Event('input'));
 assert(el('radius').value==='200','radius was not clamped');
 document.querySelector('[data-lidar-radius="30"]').click();
 assert(el('radius-number').value==='30','preset did not sync number/range');
 el('enabled').click();await wait(()=>cloud.material!==original);
 const replacement=new THREE.Points(geometry,original);scene.remove(cloud);scene.add(replacement);
 await wait(()=>cloud.material===original&&replacement.material!==original);
 assert(replacement.material!==cloud.material,'new frame cloud not filtered');
 const hidden=document.createElement('style');hidden.id='autocvat-extension-widget-visibility';document.head.append(hidden);
 await wait(()=>replacement.material===original&&!document.querySelector('[id^=autocvat-lidar-range-layer-]'));
 hidden.remove();await wait(()=>replacement.material!==original);
 el('rings').click();await wait(()=>!document.querySelector('[id^=autocvat-lidar-range-layer-]'));
 assert(replacement.material!==original,'ring toggle disabled point filtering');
 const activeMaterial=replacement.material;let disposed=false;activeMaterial.addEventListener('dispose',()=>disposed=true);
 window.__autocvatLidarRangeCleanup();
 assert(replacement.material===original&&disposed,'cleanup did not restore/dispose its material');
 initializeLidarRangeFilter();await wait(()=>replacement.material!==original);
 assert(el('radius').value==='30'&&!el('rings').checked,'settings not restored');
 el('reset').click();await wait(()=>replacement.material===original);
 assert(el('radius').value==='50'&&!el('enabled').checked,'reset failed');
 // Actual renderer pixels must change for cloud points only, not annotation meshes.
 original.color.set(0x404040);
 const labelMesh=new THREE.Mesh(new THREE.PlaneGeometry(3,3),new THREE.MeshBasicMaterial({color:0xb94f35}));
 labelMesh.position.set(-5,0,1);scene.add(labelMesh);
 const pixel=x=>{const value=new Uint8Array(4);const gl=views.perspective.renderer.getContext();gl.readPixels(x,100,1,1,gl.RGBA,gl.UNSIGNED_BYTE,value);return [...value];};
 render();const pointBefore=pixel(125),labelBefore=pixel(75);
 initializeDisplayFilters();
 const sections=document.querySelectorAll('[data-display-controls] > section');
 const toggle=sections[1].querySelector('input[type=checkbox]');toggle.click();
 const brightness=sections[1].querySelector('input[type=range]');brightness.value='200';brightness.dispatchEvent(new Event('input'));
 await wait(()=>replacement.material!==original);render();
 assert(pixel(125)[0]>pointBefore[0]+30,'brightness did not affect cloud points');
 assert(JSON.stringify(pixel(75))===JSON.stringify(labelBefore),'brightness changed annotation mesh color');
 assert(getComputedStyle(views.perspective.renderer.domElement).filter==='none','whole 3D canvas is still filtered');
 toggle.click();await wait(()=>replacement.material===original);render();
 assert(JSON.stringify(pixel(125))===JSON.stringify(pointBefore),'point color did not restore');
 const camera=document.createElement('div');camera.className='cvat-context-image-wrapper';
 camera.innerHTML='<canvas width="20" height="20"></canvas><svg><path stroke="#b94f35"/></svg>';document.body.append(camera);
 sections[0].querySelector('input[type=checkbox]').click();
 assert(getComputedStyle(camera.querySelector('canvas')).filter!=='none'&&getComputedStyle(camera.querySelector('svg')).filter==='none','image filter leaked onto annotation layer');
 const bitmap=document.createElement('canvas');bitmap.width=20;bitmap.height=20;bitmap.getContext('2d').fillStyle='#404040';bitmap.getContext('2d').fillRect(0,0,20,20);
 const painted=document.createElement('canvas');painted.width=20;painted.height=20;const ctx=painted.getContext('2d');
 window.__autocvatImageDisplay={enabled:true,brightness:200,contrast:100,saturation:100};drawFilteredRoadImage(ctx,bitmap);
 assert(ctx.getImageData(15,15,1,1).data[0]>100&&ctx.filter==='none','workbench image filter did not restore drawing context');
 ctx.fillStyle='#b94f35';ctx.fillRect(0,0,5,5);assert(ctx.getImageData(2,2,1,1).data[0]===185,'workbench annotation color changed');
 assert(!document.getElementById('autocvat-display-filter-style').textContent.includes('road-guide-dialog'),'composite workbench canvas was CSS filtered');
 window.__autocvatLidarRangeCleanup();
 assert(!document.querySelector('[id^=autocvat-lidar-range-layer-]'),'overlay leaked on cleanup');
 initializeLidarRangeFilter();initializeLidarReference();
 const ref=name=>document.getElementById('autocvat-lidar-reference-'+name);
 const coordinates=(a,b,known)=>{ref('a').value=a;ref('b').value=b;ref('known').value=known;};
 ref('source').value='Measured steel reference, survey 2026-11-26';
 coordinates('0,0,0','3,4,0','10');ref('calibrate').click();
 assert(el('meters-per-unit').value==='2','two-point calibration did not apply derived scale');
 assert(ref('evidence').textContent.includes('5 đơn vị ↔ 10 m'),'calibration evidence missing');
 ref('validate').click();assert(ref('status').textContent.includes('Cặp mốc này đã dùng'),'calibration pair counted as independent validation');
 coordinates('0,0,0','0,0,3','6');ref('validate').click();
 assert(ref('evidence').textContent.includes('TRONG NGƯỠNG'),'independent 3D reference not validated');
 coordinates('0,0,0','0,4,0','20');ref('validate').click();
 assert(ref('summary').textContent.includes('VƯỢT NGƯỠNG')&&ref('evidence').textContent.includes('60%'),'bad reference did not report actual error');
 let exported=null;const create=URL.createObjectURL,nativeClick=HTMLAnchorElement.prototype.click;
 URL.createObjectURL=blob=>{exported=blob;return create(blob);};HTMLAnchorElement.prototype.click=function(){};
 ref('export').click();URL.createObjectURL=create;HTMLAnchorElement.prototype.click=nativeClick;
 const portable=JSON.parse(await exported.text());assert(portable.checks.length===2&&portable.calibration.knownMeters===10,'portable reference lost evidence');
 el('meters-per-unit').value='1';el('meters-per-unit').dispatchEvent(new Event('change'));
 assert(ref('summary').textContent.includes('Đã sửa tỷ lệ'),'manual scale edit kept old accuracy claim');
 taskID='43';await wait(()=>ref('source').value==='');
 const dataTransfer=new DataTransfer();dataTransfer.items.add(new File([JSON.stringify(portable)],'reference.json',{type:'application/json'}));
 ref('import').files=dataTransfer.files;ref('import').dispatchEvent(new Event('change'));
 await wait(()=>ref('status').textContent.includes('Đã nhập tỷ lệ'));
 assert(el('meters-per-unit').value==='2'&&!ref('evidence').textContent.includes('Kiểm tra 1:'),'imported checks wrongly validated another task');
 const broken=new DataTransfer();broken.items.add(new File([JSON.stringify({...portable,calibration:{...portable.calibration,mode:'invalid'}})],'broken.json'));
 ref('import').files=broken.files;ref('import').dispatchEvent(new Event('change'));
 await wait(()=>ref('status').textContent.includes('kiểu đo'));
 assert(el('meters-per-unit').value==='2','bad import changed active unit scale');
 coordinates('0,0,0','0,1,0','2');ref('validate').click();
 assert(ref('summary').textContent.includes('1 mốc trong ngưỡng'),'new project could not validate an imported scale');
 initializeLidarReference();assert(ref('summary').textContent.includes('1 mốc trong ngưỡng'),'reference did not survive reload');
 render();const pickCanvas=views.perspective.renderer.domElement,screen=pickCanvas.getBoundingClientRect();
 ref('pick-a').click();const pickA=new PointerEvent('pointerdown',{bubbles:true,cancelable:true,button:0,clientX:screen.left+125,clientY:screen.top+100});
 pickCanvas.dispatchEvent(pickA);assert(pickA.defaultPrevented&&ref('a').value==='5, 0, 0','A was not picked from the actual LiDAR vertex');
 ref('pick-b').click();pickCanvas.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,cancelable:true,button:0,clientX:screen.left+175,clientY:screen.top+100}));
 assert(ref('b').value==='15, 0, 0','B was not picked from the actual LiDAR vertex');
 await wait(()=>document.querySelectorAll('[id^=autocvat-lidar-reference-layer-]').length===2);
 assert(document.querySelector('[id^=autocvat-lidar-reference-layer-] path'),'reference segment not visible on the cloud');
 frameNumber=2;await wait(()=>ref('a').value===''&&ref('b').value==='');
 await wait(()=>!document.querySelector('[id^=autocvat-lidar-reference-layer-]'));
 assert(ref('summary').textContent.includes('1 mốc trong ngưỡng'),'changing frame lost task reference');
 window.__autocvatLidarReferenceCleanup();window.__autocvatLidarRangeCleanup();
 assert(Array.from(geometry.attributes.position.array).join()===positionsBefore,'reference picking changed source points');
 for(const view of Object.values(views))view.renderer.dispose();
 document.getElementById('test-result').textContent='PASS: real WebGL filter/label isolation, actual vertex picks and A/B markers, scale calibration, independent pass/fail checks, evidence export/import, task/frame isolation and restore';
})().catch(error=>document.getElementById('test-result').textContent='FAIL: '+error.stack);
"""
class QuietHandler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
root=Path.cwd().resolve()
with tempfile.TemporaryDirectory(prefix='autocvat-range-',ignore_cleanup_errors=True) as tmp:
 folder=Path(tmp)
 for module in ['three.module.js','three.core.js']:
  (folder/module).write_bytes(urllib.request.urlopen('https://cdn.jsdelivr.net/npm/three@0.184.0/build/'+module,timeout=30).read())
 (folder/'range.html').write_text('<!doctype html><meta charset="utf-8">'+markup+'<script type="module">import * as THREE from "./three.module.js";'+methods+js+'</script>',encoding='utf-8')
 server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(QuietHandler,directory=str(folder)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 process=subprocess.Popen([r'C:\Program Files\Google\Chrome\Application\chrome.exe','--headless=new','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run','--window-size=1000,1000','--remote-debugging-port=0','--remote-allow-origins=*','--user-data-dir='+str(folder/'profile'),'http://127.0.0.1:'+str(server.server_port)+'/range.html'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
 try:
  portfile=folder/'profile'/'DevToolsActivePort'
  for _ in range(100):
   if portfile.exists():break
   time.sleep(.05)
  port=portfile.read_text().splitlines()[0]
  tabs=json.load(urllib.request.urlopen('http://127.0.0.1:'+port+'/json'))
  ws=websocket.create_connection(next(t['webSocketDebuggerUrl'] for t in tabs if t['type']=='page'),timeout=10)
  outcome=''
  for n in range(150):
   ws.send(json.dumps({'id':n+1,'method':'Runtime.evaluate','params':{'expression':"document.getElementById('test-result')?.textContent"}}))
   while True:
    message=json.loads(ws.recv())
    if message.get('id')==n+1:break
   outcome=message.get('result',{}).get('result',{}).get('value','') or ''
   if outcome.startswith(('PASS','FAIL')):break
   time.sleep(.1)
  print(outcome or 'FAIL: no browser result')
  ws.send(json.dumps({'id':999,'method':'Browser.close'}))
  ws.close()
  assert outcome.startswith('PASS')
 finally:
  try:process.wait(timeout=5)
  except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=10)
  server.shutdown();server.server_close()

