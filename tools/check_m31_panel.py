"""Kiểm thử end-to-end tab M31 của widget AutoCVAT trên trang CVAT giả lập (headless Chrome).

Nạp NGUYÊN web_client/devtools_snippet.js (không trích hàm) vào một trang mô phỏng CVAT:
canvas nền, ô chọn frame, window.cvat.job và REST /api/jobs/<id>/annotations giả lập.
Kiểm tra: 3 chế độ, lỗi rõ khi thiếu API, cache/fixture, cảnh báo uncalibrated/zero-box/scope,
preview bắt buộc trước apply, không ghi đè annotation có sẵn, undo chỉ xóa shape M31 còn nguyên,
telemetry khớp docs/m31/telemetry_schema.json. Chụp ảnh vào docs/m31/screenshots/.

Giới hạn: đây KHÔNG phải CVAT thật. Chạy: python tools/check_m31_panel.py
"""
import base64
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNIPPET = ROOT / 'web_client' / 'devtools_snippet.js'
FIXTURE = ROOT / 'web_client' / 'm31' / 'fixtures' / 'estimate_frames.fixture.json'
SCHEMA = ROOT / 'docs' / 'm31' / 'telemetry_schema.json'
SHOTS = ROOT / 'docs' / 'm31' / 'screenshots'
CHROME = os.environ.get('CHROME', r'C:\Program Files\Google\Chrome\Application\chrome.exe')


class CDP:
    """Client Chrome DevTools Protocol tối giản (stdlib, không cần websocket-client)."""

    def __init__(self, ws_url):
        host, port, path = re.match(r'ws://([^:/]+):(\d+)(/.*)', ws_url).groups()
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(('GET ' + path + ' HTTP/1.1\r\nHost: ' + host + ':' + port + '\r\nUpgrade: websocket\r\n'
                           'Connection: Upgrade\r\nSec-WebSocket-Key: ' + key + '\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        head = b''
        while b'\r\n\r\n' not in head:
            head += self.sock.recv(1)
        assert b' 101 ' in head.split(b'\r\n')[0], head
        self.next_id = 0

    def _read(self, n):
        data = b''
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError('CDP closed')
            data += chunk
        return data

    def _recv(self):
        message = b''
        while True:
            b1, b2 = self._read(2)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack('>H', self._read(2))[0]
            elif length == 127:
                length = struct.unpack('>Q', self._read(8))[0]
            message += self._read(length)
            if b1 & 0x80:
                return message.decode('utf-8')

    def call(self, method, **params):
        self.next_id += 1
        payload = json.dumps({'id': self.next_id, 'method': method, 'params': params}).encode()
        mask = os.urandom(4)
        header = bytes([0x81])
        n = len(payload)
        header += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else bytes([0x80 | 127]) + struct.pack('>Q', n))
        self.sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
        while True:
            message = json.loads(self._recv())
            if message.get('id') == self.next_id:
                if 'error' in message:
                    raise RuntimeError(message['error'])
                return message.get('result', {})

    def eval(self, expression):
        result = self.call('Runtime.evaluate', expression=expression, awaitPromise=True, returnByValue=True)
        if 'exceptionDetails' in result:
            raise RuntimeError(result['exceptionDetails'].get('exception', {}).get('description') or result['exceptionDetails'])
        return result['result'].get('value')


def validate(instance, schema, path='$'):
    """Validator JSON Schema tối giản cho tập từ khóa dùng trong telemetry_schema.json."""
    errors = []
    types = {'string': str, 'integer': int, 'number': (int, float), 'boolean': bool, 'object': dict, 'array': list, 'null': type(None)}

    def is_type(value, name):
        if name in ('integer', 'number') and isinstance(value, bool):
            return False
        if name == 'integer' and isinstance(value, float):
            return value.is_integer()
        return isinstance(value, types[name])

    if 'const' in schema and instance != schema['const']:
        errors.append(path + ' != ' + repr(schema['const']))
    if 'enum' in schema and instance not in schema['enum']:
        errors.append(path + ' không thuộc enum: ' + repr(instance))
    if 'type' in schema:
        allowed = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        if not any(is_type(instance, name) for name in allowed):
            errors.append(path + ' sai kiểu ' + type(instance).__name__ + ', cần ' + '/'.join(allowed))
            return errors
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if 'minimum' in schema and instance < schema['minimum']:
            errors.append(path + ' < minimum')
        if 'maximum' in schema and instance > schema['maximum']:
            errors.append(path + ' > maximum')
    if isinstance(instance, str) and 'pattern' in schema and not re.search(schema['pattern'], instance):
        errors.append(path + ' không khớp pattern')
    if isinstance(instance, dict):
        for key in schema.get('required', []):
            if key not in instance:
                errors.append(path + ' thiếu ' + key)
        props = schema.get('properties', {})
        for key, value in instance.items():
            if key in props:
                errors += validate(value, props[key], path + '.' + key)
            elif schema.get('additionalProperties') is False:
                errors.append(path + ' có thuộc tính lạ ' + key)
    if isinstance(instance, list) and 'items' in schema:
        for i, item in enumerate(instance):
            errors += validate(item, schema['items'], path + '[' + str(i) + ']')
    for sub in schema.get('allOf', []):
        if not validate(instance, sub['if'], path) and 'then' in sub:
            errors += validate(instance, sub['then'], path)
    return errors


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>CVAT mock · job 42</title>
<style>body{margin:0;background:#1f2937;font-family:sans-serif}.cvat-canvas-container{position:absolute;left:20px;top:60px;width:860px;height:484px}
#cvat_canvas_background{width:860px;height:484px;display:block}.bar{position:absolute;left:20px;top:14px;color:#e5e7eb;font-size:13px}
.bar input{width:60px}</style></head><body>
<div class="bar">CVAT mock — task 7 / job 42 · frame <span class="cvat-player-frame-selector"><input value="0" aria-label="Frame"></span></div>
<div class="cvat-canvas-container"><canvas id="cvat_canvas_background" width="1280" height="720"></canvas></div>
<script>
(function(){
 const c=document.getElementById('cvat_canvas_background').getContext('2d');
 window.__drawFrame=f=>{const g=c.createLinearGradient(0,0,0,720);g.addColorStop(0,f===1?'#0f172a':'#93c5fd');g.addColorStop(.55,f===1?'#1e293b':'#cbd5e1');g.addColorStop(.56,'#475569');g.addColorStop(1,'#334155');
  c.fillStyle=g;c.fillRect(0,0,1280,720);c.strokeStyle='#f8fafc';c.setLineDash([40,30]);c.lineWidth=6;c.beginPath();c.moveTo(640,720);c.lineTo(640,400);c.stroke();c.setLineDash([]);
  c.fillStyle='#e2e8f0';c.font='28px sans-serif';c.fillText('mock frame '+f,24,44);};
 window.__drawFrame(0);
 history.replaceState(null,'','#/tasks/7/jobs/42');
 const T=window.__T={unsaved:false,api:'down',apiBody:null,calls:[],store:{version:1,tags:[],tracks:[],shapes:[
   {id:101,type:'rectangle',frame:0,label_id:1,points:[10,10,90,90],attributes:[],occluded:false,source:'manual',group:0,z_order:0,rotation:0},
   {id:102,type:'rectangle',frame:3,label_id:2,points:[5,5,50,50],attributes:[],occluded:false,source:'manual',group:0,z_order:0,rotation:0}]},nextId:500};
 T.original=JSON.stringify(T.store.shapes);
 const labels=[{id:1,name:'car',type:'rectangle',color:'#22c55e',attributes:[]},{id:2,name:'person',type:'rectangle',color:'#ef4444',attributes:[]},
   {id:3,name:'truck',type:'rectangle',color:'#3b82f6',attributes:[]},{id:4,name:'motor',type:'any',color:'#a855f7',attributes:[]}];
 window.cvat={job:{id:42,startFrame:0,stopFrame:9,labels,frames:{get:async f=>({filename:(T.nameOverride||{})[f]||window.__FIX?.frames.find(x=>x.frame===f)?.image_name||'bdd_demo/frame_'+String(f).padStart(3,'0')+'.jpg'})},
   annotations:{hasUnsavedChanges:()=>T.unsaved,clear:async()=>{},get:async()=>[],import:async()=>{}},actions:{get:async()=>({undo:[],redo:[]})}}};
 const input=document.querySelector('.cvat-player-frame-selector input');
 input.addEventListener('change',()=>window.__drawFrame(Number(input.value)));
 const json=(v,s=200)=>new Response(JSON.stringify(v),{status:s,headers:{'Content-Type':'application/json'}});
 window.fetch=async(url,opt={})=>{
  url=String(url);const method=(opt.method||'GET').toUpperCase();T.calls.push(method+' '+url);
  if(url==='http://127.0.0.1:5000/m31/audit'){T.lastForm=Object.fromEntries(opt.body.entries());
    if(T.api==='down')throw new TypeError('Failed to fetch');
    if(T.api==='500')return new Response('model not loaded',{status:500});
    return json(T.apiBody);
  }
  if(url.startsWith('http://127.0.0.1:5000'))throw new TypeError('Failed to fetch');
  if(url.startsWith('/api/jobs/42/annotations/')){
    if(method==='GET')return json(JSON.parse(JSON.stringify(T.store)));
    const action=new URL(url,'http://x').searchParams.get('action'),body=JSON.parse(opt.body);
    if(action==='create'){const created=body.shapes.map(s=>({...s,id:T.nextId++}));T.store.shapes.push(...created);return json({...body,shapes:created});}
    if(action==='delete'){const ids=new Set(body.shapes.map(s=>s.id));T.store.shapes=T.store.shapes.filter(s=>!ids.has(s.id));return json(body);}
    return json({detail:'unsupported'},400);
  }
  if(url.startsWith('/api/jobs/42/data'))return new Response(new Blob(['jpg'],{type:'image/jpeg'}));
  if(url.includes('/api/jobs/42/labels')||url.includes('/api/labels'))return json({count:labels.length,results:labels,next:null});
  return json({detail:'not mocked'},404);
 };
})();
</script>
<script src="snippet.js"></script>
<pre id="test-result" style="position:absolute;left:20px;top:560px;color:#fff;white-space:pre-wrap;max-width:860px"></pre>
</body></html>"""

TEST = r"""
(async()=>{
 const T=window.__T,assert=(ok,m)=>{if(!ok)throw Error(m);};
 const $=id=>document.getElementById('autocvat-m31-'+id);
 const wait=async(check,label)=>{for(let i=0;i<300;i++){if(check())return;await new Promise(r=>setTimeout(r,20));}throw Error('timeout: '+label+' · status='+$('status').textContent+' · error='+$('error').textContent);};
 const setFrame=async f=>{const i=document.querySelector('.cvat-player-frame-selector input');i.value=String(f);i.dispatchEvent(new Event('change'));await new Promise(r=>setTimeout(r,1200));};
 const patches=()=>T.calls.filter(c=>c.startsWith('PATCH'));
 const warnCodes=()=>[...document.querySelectorAll('#autocvat-m31-warnings li')].map(li=>li.dataset.code);
 const steps=[];
 // 0. Widget mở rộng, tab M31 tồn tại và tách biệt
 await wait(()=>document.querySelector('[data-tab="m31"]'),'tab button');
 const root=document.getElementById('autocvat-widget-root');
 document.querySelector('[data-tab="m31"]').click();
 assert(document.getElementById('autocvat-tab-m31').style.display==='block'&&document.getElementById('autocvat-tab-qa').style.display==='none','tab switch');
 assert(document.querySelectorAll('[data-m31-mode]').length===3,'3 modes');
 steps.push('tab+3 modes');
 // 1. Thiếu API: lỗi rõ, không ghi CVAT, không tự fallback
 $('fetch').click();await wait(()=>!$('error').hidden,'api down error');
 assert($('error').textContent.includes('M31 API không khả dụng')&&$('error').textContent.includes('KHÔNG tự chuyển'),'api down message');
 assert(!window.__autocvatM31.state.estimate&&$('source-badge').dataset.source==='none'&&patches().length===0,'no fallback / no write');
 assert($('apply').disabled&&$('preview').disabled,'actions disabled without data');
 window.__shotTarget='autocvat-m31-fetch';window.__shot='01_api_missing_error';await new Promise(r=>window.__shotDone=r);
 T.api='500';$('fetch').click();await wait(()=>$('error').textContent.includes('HTTP 500'),'http 500');
 $('cache').click();assert($('error').textContent.includes('Không có cache'),'no cache error');
 steps.push('missing API -> clear error');
 // 2. API trả sai hợp đồng
 T.api='ok';T.apiBody={...window.__FIX.frames[0],quality_score:2,boxes:[{label:'car',bbox:[5,5,1,1]}]};
 $('fetch').click();await wait(()=>$('error').textContent.includes('quality_score'),'schema error');
 assert($('error').textContent.includes('bbox')&&!window.__autocvatM31.state.estimate,'schema rejected');
 // 3. API hợp lệ -> nguồn API, lưu cache
 T.apiBody=JSON.parse(JSON.stringify(window.__FIX.frames[0]));delete T.apiBody.latency_ms;
 $('fetch').click();await wait(()=>$('source-badge').dataset.source==='api','api ok');
 assert($('score').textContent.includes('yolo11m')&&$('score').textContent.includes('HYBRID_ASSISTED')&&$('score').textContent.includes('edit-units'),'score table');
 T.api='down';$('cache').click();await wait(()=>$('source-badge').dataset.source==='cache','cache');
 assert(warnCodes().includes('cache'),'cache warning');
 steps.push('api+schema+cache');
 // 3b. Quy ước trong kế hoạch: interval null hợp lệ, thang điểm 0..1, model thực phải đúng model yêu cầu, đọc được route tên cũ
 T.api='ok';const variant=async change=>{T.apiBody=JSON.parse(JSON.stringify(window.__FIX.frames[0]));change(T.apiBody);$('fetch').click();await wait(()=>!document.getElementById('autocvat-tab-m31').dataset.busy,'variant');};
 await variant(f=>{f.boxes[0].conf=95;});
 assert($('error').textContent.includes('0..100')&&!window.__autocvatM31.state.estimate,'0..100 scale rejected');
 await variant(f=>{f.effort.interval=null;f.effort.interval_status='uncalibrated';f.route='PARTIAL_HYBRID';});
 assert(warnCodes().includes('uncalibrated')&&window.__autocvatM31.state.estimate.route==='HYBRID_ASSISTED','interval null + legacy route accepted');
 await variant(f=>{f.effort={expected_time_sec:48,interval:[35,66],manual_time_sec:160};});
 assert($('score').textContent.includes('48s [35s – 66s]')&&!$('preview').disabled,'seconds-only fixture still works');
 await variant(f=>{f.model.resolved='yolo11n';});
 await wait(()=>warnCodes().includes('model_mismatch'),'model mismatch');
 assert($('preview').disabled&&$('score').textContent.includes('yolo11n'),'model mismatch blocks');
 steps.push('plan contract');
 // 3c. Phản hồi thật của /m31/audit (m31.core_output.v1): ghép box theo box_id, đổi thang điểm, giữ heuristic
 const metaSel=[...document.querySelectorAll('[data-m31-meta]')];['clear','highway','daytime'].forEach((v,i)=>{metaSel[i].value=v;});
 const id0=window.__FIX.frames[0].image_name.split('/').pop().replace('.jpg','');
 const audit=(over={},pred={})=>({status:'success',prediction:{image_id:id0,model_requested:'weights/bdd10_best.pt',model_resolved:'bdd10_best.pt',weights_sha256:'a'.repeat(64),scope_id:'bdd10',latency_ms:270,
   boxes:[{box_id:'b0',xyxy:[120,300,420,520],confidence:.82,class_canonical:'car'},{box_id:'b1',xyxy:[640,320,820,450],confidence:.45,class_canonical:'car'},{box_id:'b2',xyxy:[10,10,60,60],confidence:.27,class_canonical:'truck'}],...pred},
  m31_audit:{schema_version:'m31.core_output.v1',image_id:id0,quality_score:51.3,score_kind:'heuristic',expected_edit_burden:1.46,estimated_n_gt_supported:3,interval:null,interval_status:'uncalibrated',route:'Hybrid-assisted',qc_flag:true,
   reasons:['uncalibrated_heuristic_mode','autoqc:b1:small_box','autoqc:b2:small_box'],box_decisions:[{box_id:'b2',action:'drop_candidate',p_tp_or_score:.27},{box_id:'b0',action:'keep',p_tp_or_score:.82},{box_id:'b1',action:'review',p_tp_or_score:.45}],
   artifact_versions:{estimator_id:'heuristic_b1_t09_v1',policy_id:'rules_t09_v1_draft'},...over}});
 const call=async body=>{T.apiBody=body;$('fetch').click();await wait(()=>!document.getElementById('autocvat-tab-m31').dataset.busy,'audit');};
 await call(audit());
 const real=window.__autocvatM31.state.estimate;
 assert(real&&real.route==='HYBRID_ASSISTED'&&Math.abs(real.quality_score-.513)<1e-9&&real.boxes.map(b=>b.zone).join()==='keep,grey,delete'&&real.boxes.every(b=>b.p_tp===null),'core output mapped');
 assert(T.lastForm.model_name==='weights/bdd10_best.pt'&&T.lastForm.scope_id==='bdd10'&&T.lastForm.image_id===id0&&T.lastForm.file&&JSON.parse(T.lastForm.image_metadata).scene==='highway','request matches T-05 contract');
 assert(real.qc_flags.includes('small_box ×2')&&!warnCodes().includes('schema')&&!warnCodes().includes('model_mismatch')&&warnCodes().includes('heuristic'),'core output warnings');
 await call(audit({route:'Manual',quality_score:null,expected_edit_burden:null,estimated_n_gt_supported:null,reasons:['no_predictions'],box_decisions:[]},{boxes:[]}));
 assert(window.__autocvatM31.state.estimate?.effort.b_full===null&&$('score').textContent.includes('không có')&&warnCodes().includes('zero_box'),'effort unavailable accepted');
 await call(audit({image_id:'other'}));
 assert($('error').textContent.includes('other')&&!window.__autocvatM31.state.estimate,'wrong image_id rejected');
 steps.push('m31.core_output.v1');
 // 4. Fixture frame 0 ở chế độ M31: raw đóng băng, vùng xám hiện để review, đỏ mặc định bỏ
 $('fixture').click();await wait(()=>$('source-badge').dataset.source==='fixture','fixture');
 assert(warnCodes().includes('fixture')&&$('source-badge').textContent.includes('nạp từ file'),'fixture badge');
 const est=window.__autocvatM31.state.estimate,rawBefore=JSON.stringify(est);
 assert(Object.isFrozen(est)&&Object.isFrozen(est.boxes[0])&&Object.isFrozen(est.boxes[0].bbox),'raw frozen');
 const rows=[...document.querySelectorAll('#autocvat-m31-boxes li')];
 assert(rows.length===4,'4 boxes listed');
 const zone=z=>rows.find(li=>li.dataset.zone===z);
 assert(zone('grey').querySelector('input').checked&&!zone('delete').querySelector('input').checked,'grey shown+included, red excluded');
 assert($('apply').disabled,'apply requires preview');
 $('preview').click();await wait(()=>document.getElementById('autocvat-m31-overlay'),'overlay');
 await wait(()=>!$('apply').disabled,'apply enabled after preview');
 assert(document.querySelectorAll('#autocvat-m31-overlay rect').length===4,'overlay shows all raw boxes incl grey+red');
 assert($('preview-note').textContent.includes('frame đang có 1 annotation'),'existing annotation count');
 window.__shotTarget='autocvat-m31-score';window.__shot='02_m31_preview_overlay';await new Promise(r=>window.__shotDone=r);
 // đổi lựa chọn -> phải xem trước lại
 document.querySelector('#autocvat-m31-boxes li[data-zone="delete"] input').click();assert($('apply').disabled,'selection change invalidates preview');
 document.querySelector('#autocvat-m31-boxes li[data-zone="delete"] input').click();
 $('preview').click();await wait(()=>!$('apply').disabled,'re-preview');
 // 5. Có thay đổi chưa lưu -> chặn apply
 T.unsaved=true;$('apply').click();await wait(()=>$('error').textContent.includes('chưa lưu'),'unsaved block');
 assert(patches().length===0,'no write when unsaved');T.unsaved=false;
 // 6. Apply chỉ tạo mới
 $('apply').click();await wait(()=>patches().length===1,'apply patch');
 assert(patches()[0].includes('action=create'),'create only');
 await wait(()=>$('actions').textContent.includes('tạo 3 box'),'action log');
 const after=T.store.shapes;
 assert(after.length===5&&JSON.stringify(after.slice(0,2))===T.original,'existing annotations untouched');
 assert(JSON.stringify(window.__autocvatM31.state.estimate||est)===rawBefore,'raw unchanged after apply');
 await wait(()=>$('plan').textContent.includes('đã áp dụng 3 box'),'duplicate apply notice');
 assert($('preview').disabled&&$('apply').disabled,'second apply on same frame blocked');
 // người dùng sửa 1 box M31 rồi hoàn tác
 const edited=after.find(s=>s.id===T.nextId-1);edited.points=edited.points.map(v=>v+15);
 $('undo').click();await wait(()=>patches().length===2,'undo patch');
 assert(patches()[1].includes('action=delete'),'undo uses delete');
 await wait(()=>$('status').textContent.includes('giữ 1 box'),'undo kept edited');
 assert(T.store.shapes.length===3&&T.store.shapes.some(s=>s.id===edited.id)&&JSON.stringify(T.store.shapes.slice(0,2))===T.original,'undo removed only untouched M31 shapes');
 assert($('undo').disabled,'nothing more to undo');
 window.__shotTarget='autocvat-m31-boxes';window.__shot='03_apply_then_undo';await new Promise(r=>window.__shotDone=r);
 steps.push('preview->apply->undo safe');
 // 7. Lỗi/trạng thái của frame cũ phải tự xóa khi đổi frame
 T.api='down';$('fetch').click();await wait(()=>!$('error').hidden,'api down again');
 await setFrame(1);
 assert($('error').hidden&&!$('status').textContent.includes('thất bại'),'stale error/status cleared on frame change');
 // Frame 1: zero-box + clean-slate
 assert(window.__autocvatM31.state.estimate?.frame===1,'frame 1 estimate');
 assert(warnCodes().includes('zero_box'),'zero-box warning');
 assert($('preview').disabled&&$('plan').textContent.includes('Route Manual'),'clean-slate blocked');
 window.__shotTarget='autocvat-m31-score';window.__shot='04_zero_box_clean_slate';await new Promise(r=>window.__shotDone=r);
 // 8. Frame 2: uncalibrated + out-of-scope + unmapped
 await setFrame(2);
 ['uncalibrated','out_of_scope','unmapped_label'].forEach(c=>assert(warnCodes().includes(c),'warning '+c));
 assert($('score').textContent.includes('UNCALIBRATED')&&$('score').textContent.includes('NGOÀI scope'),'score shows calibration/scope');
 window.__shotTarget='autocvat-m31-score';window.__shot='05_uncalibrated_out_of_scope';await new Promise(r=>window.__shotDone=r);
 steps.push('zero-box/uncalibrated/scope warnings');
 // 8b. Ảnh CVAT khác image_name của dữ liệu M31 -> cảnh báo đỏ, chặn xem trước/áp dụng
 T.nameOverride={0:'other_set/zzz_9999.jpg'};window.__autocvatM31.state.fileNames.clear();
 await setFrame(0);
 await wait(()=>warnCodes().includes('image_mismatch'),'image mismatch warning');
 assert($('preview').disabled&&$('apply').disabled&&$('score').textContent.includes('zzz_9999.jpg'),'image mismatch blocks preview/apply');
 const writesBefore=patches().length;
 T.nameOverride={};window.__autocvatM31.state.fileNames.clear();
 await setFrame(3);
 assert(patches().length===writesBefore,'no write on image mismatch');
 steps.push('image mismatch blocks apply · stale msg cleared');
 // 9. Pilot: Base, log condition/image/person/start/end/pause
 await setFrame(0);
 document.querySelector('[data-m31-mode="base"]').click();
 assert([...document.querySelectorAll('#autocvat-m31-boxes input')].every(i=>i.checked),'base includes every raw box');
 $('start').click();await new Promise(r=>setTimeout(r,50));
 assert($('status').textContent.includes('person'),'person required');
 const k=$('block');k.value='A';k.dispatchEvent(new Event('input'));
 const p=$('person');p.value='A005-03';p.dispatchEvent(new Event('input'));
 $('start').click();await wait(()=>window.__autocvatM31.state.session&&document.querySelector('[data-m31-mode="m31"]').disabled,'session + condition locked');
 await wait(()=>$('score').textContent.includes('ẩn score'),'base session blinded');
 assert(!$('score').textContent.includes('HYBRID')&&!$('boxes').textContent.includes('P(TP)')&&!$('frames').children.length,'base session hides M31 info');
 await setFrame(3);$('pause').click();$('start').click();
 window.__shotTarget='autocvat-m31-mode-title';window.__shot='06_pilot_base_session';await new Promise(r=>window.__shotDone=r);
 $('end').click();await setFrame(0);
 document.querySelector('[data-m31-mode="manual"]').click();
 assert($('plan').textContent.includes('Manual'),'manual blocks pre-label');
 const ev=window.__autocvatM31.telemetry();
 const names=ev.map(e=>e.event);
 ['session_start','image_start','image_end','pause','resume','session_end','apply','undo','preview','estimate_error','estimate_loaded','mode_change'].forEach(n=>assert(names.includes(n),'telemetry '+n));
 const ends=ev.filter(e=>e.event==='image_end');
 assert(ends.length===2&&ends.every(e=>e.person==='A005-03'&&e.condition==='base'&&e.block_id==='A'&&e.image),'image_end has person/condition/image');
 steps.push('pilot telemetry');
 // 10. Phiên Manual: không thấy prelabel, không nạp được dữ liệu M31; kết thúc ngay vẫn ghi log đúng phiên
 $('start').click();await wait(()=>window.__autocvatM31.state.session?.condition==='manual','manual session');
 await wait(()=>$('fetch').disabled&&$('fixture').disabled&&$('fixture-pick').disabled,'manual session locks sources');
 assert(!$('boxes').children.length&&$('score').textContent.includes('ẩn score')&&!document.getElementById('autocvat-m31-overlay'),'manual hides prelabels');
 $('end').click();await new Promise(r=>setTimeout(r,200));
 steps.push('pilot blinding');
 window.__telemetry=window.__autocvatM31.telemetry();
 document.getElementById('test-result').textContent='PASS: '+steps.join(' · ');
})().catch(e=>{document.getElementById('test-result').textContent='FAIL: '+(e.stack||e);});
"""


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
    snippet = SNIPPET.read_text(encoding='utf-8')
    inline = re.search(r'const M31_FIXTURE = (\{.*?\});\r?\n', snippet).group(1)
    assert json.loads(inline) == fixture, 'Fixture nhúng trong snippet lệch với file fixture'
    with tempfile.TemporaryDirectory(prefix='autocvat-m31-', ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        (folder / 'snippet.js').write_text(snippet, encoding='utf-8')
        (folder / 'page.html').write_text(PAGE.replace('<script src="snippet.js">', '<script>window.__FIX=' + json.dumps(fixture, ensure_ascii=False) + ';</script><script src="snippet.js">'), encoding='utf-8')
        proc = subprocess.Popen([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars', '--window-size=1600,1000',
                                 '--remote-debugging-port=0', '--remote-allow-origins=*', '--user-data-dir=' + str(folder / 'profile'),
                                 (folder / 'page.html').as_uri()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            portfile = folder / 'profile' / 'DevToolsActivePort'
            for _ in range(200):
                if portfile.exists() and portfile.read_text().strip():
                    break
                time.sleep(0.05)
            port = portfile.read_text().splitlines()[0]
            tabs = json.load(urllib.request.urlopen('http://127.0.0.1:' + port + '/json'))
            cdp = CDP(next(t['webSocketDebuggerUrl'] for t in tabs if t['type'] == 'page'))
            cdp.call('Emulation.setDeviceMetricsOverride', width=1600, height=1000, deviceScaleFactor=1, mobile=False)
            for _ in range(200):
                if cdp.eval("!!document.querySelector('[data-tab=\"m31\"]')"):
                    break
                time.sleep(0.05)
            # Đặt widget cạnh canvas để ảnh chụp thấy cả hai.
            cdp.eval("(()=>{const r=document.getElementById('autocvat-widget-root');if(r){r.style.left=(1600-r.offsetWidth-12)+'px';r.style.top='10px';r.style.right='auto';r.style.bottom='auto';}})()")
            cdp.eval('void ' + TEST.strip())
            result, shots = '', []
            for _ in range(600):
                shot = cdp.eval('window.__shot||""')
                if shot:
                    cdp.eval("(()=>{const t=document.getElementById(window.__shotTarget);if(t){t.closest('section,div').scrollIntoView({block:'start'});}window.__shot='';})()")
                    time.sleep(0.25)
                    png = cdp.call('Page.captureScreenshot', format='png')['data']
                    (SHOTS / (shot + '.png')).write_bytes(base64.b64decode(png))
                    shots.append(shot)
                    cdp.eval('window.__shotDone&&window.__shotDone()')
                result = cdp.eval("document.getElementById('test-result').textContent") or ''
                if result.startswith(('PASS', 'FAIL')):
                    break
                time.sleep(0.1)
            print(result or 'FAIL: không có kết quả')
            if not result.startswith('PASS'):
                sys.exit(1)
            telemetry = cdp.eval('window.__telemetry')
            schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
            problems = [str(i) + ' ' + row['event'] + ': ' + err for i, row in enumerate(telemetry) for err in validate(row, schema)]
            if problems:
                print('FAIL telemetry schema:\n  ' + '\n  '.join(problems[:20]))
                sys.exit(1)
            print('PASS telemetry: %d sự kiện khớp %s' % (len(telemetry), SCHEMA.relative_to(ROOT)))
            print('Screenshots: ' + ', '.join(shots))
        finally:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True) if sys.platform == 'win32' else proc.kill()
            proc.wait(timeout=30)


if __name__ == '__main__':
    main()
