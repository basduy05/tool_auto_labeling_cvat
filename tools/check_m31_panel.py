"""Kiểm thử end-to-end tab M31 đã thiết kế lại (Neo-Brutalist, 100% nối Backend) trên trang CVAT giả lập.

Nạp NGUYÊN web_client/devtools_snippet.js (không trích hàm) vào một trang mô phỏng CVAT:
canvas nền, ô chọn frame, window.cvat.job và REST /api/jobs/<id> giả lập.
Kiểm tra: đã xóa bỏ hoàn toàn Log Pilot / Fixture / 3 chế độ Pilot; sync model /health;
3 sub-tabs (Frame này, Toàn Job, Upload .ZIP); lỗi rõ khi thiếu API; cache thực;
cảnh báo heuristic/uncalibrated/zero-box/model_mismatch/image_mismatch;
preview bắt buộc trước apply, không ghi đè annotation có sẵn, undo chỉ xóa shape M31 còn nguyên;
audit toàn Job CVAT (/m31/job/audit_batch) & upload ZIP (/m31/dataset/upload_audit) + /hub.
Chụp ảnh vào docs/m31/screenshots/.

Chạy: python tools/check_m31_panel.py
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
 window.cvat={job:{id:42,startFrame:0,stopFrame:9,labels,frames:{get:async f=>({filename:(T.nameOverride||{})[f]||'bdd_demo/frame_'+String(f).padStart(3,'0')+'.jpg'})},
   annotations:{hasUnsavedChanges:()=>T.unsaved,clear:async()=>{},get:async()=>[],import:async()=>{}},actions:{get:async()=>({undo:[],redo:[]})}}};
 window.__opened=[];window.open=(u,t,f)=>{const i=window.__opened.push(u)-1;return {closed:false,location:{replace(v){window.__opened[i]=v;}}};};
 const input=document.querySelector('.cvat-player-frame-selector input');
 input.addEventListener('change',()=>window.__drawFrame(Number(input.value)));
 const json=(v,s=200)=>new Response(JSON.stringify(v),{status:s,headers:{'Content-Type':'application/json'}});
 window.fetch=async(url,opt={})=>{
  url=String(url);const method=(opt.method||'GET').toUpperCase();T.calls.push(method+' '+url);
  if(url==='http://127.0.0.1:5000/health'){
    return json({status:'ok',installed_models:['bdd10_best.pt','yolo11m.pt']});
  }
  if(url==='http://127.0.0.1:5000/m31/critic/catalog'){
    return json({
      status:'success',mobilesam_available:true,
      recommended_committee:['weights/bdd10_best.pt','weights/yolo11n.pt'],
      sam3_status:{enabled:!!T.sam3Enabled,active_mode:T.sam3Enabled?'remote':'off',can_run_local_fp16:false,gpu_name:'Quadro P1000',vram_gb:4.0,offline_cache_count:0,remote_url:T.sam3Url||'',local_worker_8001_online:true},
      critics:[
        {model_name:'weights/bdd10_best.pt',basename:'bdd10_best.pt',family:'yolo26s_bdd10',paradigm:'detector'},
        {model_name:'weights/yolo11n.pt',basename:'yolo11n.pt',family:'yolo11_coco',paradigm:'detector'},
        {model_name:'yolo11m.pt',basename:'yolo11m.pt',family:'yolo11_coco',paradigm:'detector'}
      ]
    });
  }
  if(url.startsWith('http://127.0.0.1:5000/m31/sam3/colab_info')){
    const eff=T.directColabUrl||'https://colab.research.google.com/';
    return json({status:'success',notebook_exists:true,has_direct_colab_url:!!T.directColabUrl,direct_colab_url:T.directColabUrl||'',effective_colab_url:eff,direct_source:T.directColabUrl?'custom':'upload',colab_upload_url:'https://colab.research.google.com/'});
  }
  if(url==='http://127.0.0.1:5000/m31/sam3/colab_url'){
    const b=JSON.parse(opt.body||'{}');
    let u=(b.direct_colab_url||'').trim();
    const m=u.match(/^https?:\/\/drive\.google\.com\/file\/d\/([A-Za-z0-9_-]+)/i);
    if(m)u='https://colab.research.google.com/drive/'+m[1];
    T.directColabUrl=u;
    const eff=u||'https://colab.research.google.com/';
    return json({status:'success',direct_colab_url:u,has_direct_colab_url:!!u,effective_colab_url:eff,direct_source:u?'custom':'upload'});
  }
  if(url==='http://127.0.0.1:5000/m31/sam3/sync_shared'){
    T.sam3Url='https://shared-host.trycloudflare.com';T.sam3Enabled=true;
    return json({status:'success',discovery:{configured:true,online:true,gpu_name:'Tesla T4'},sam3_status:{enabled:true,active_mode:'remote',connection_source:'shared_registry',remote_url:T.sam3Url,remote_gpu_name:'Tesla T4',local_worker_8001_online:true}});
  }
  if(url==='http://127.0.0.1:5000/m31/sam3/toggle'){
    const b=JSON.parse(opt.body||'{}');
    if(b.enabled&&!T.sam3Url){return json({status:'needs_setup',needs_setup:true,sam3_status:{enabled:false,active_mode:'off',can_run_local_fp16:false,gpu_name:'Quadro P1000',vram_gb:4.0,local_worker_8001_online:true}});}
    T.sam3Enabled=!!b.enabled;
    return json({status:'success',needs_setup:false,sam3_status:{enabled:T.sam3Enabled,active_mode:T.sam3Enabled?'remote':'off',remote_url:T.sam3Url||'',local_worker_8001_online:true}});
  }
  if(url==='http://127.0.0.1:5000/m31/critic/audit_frame'){
    T.lastCriticForm=Object.fromEntries(opt.body.entries());
    return json({
      status:'success',
      critic_audit:{
        schema_version:'m31.v2.label_critic.v1',image_id:'frame_000',n_cvat_boxes:2,qa_verdict:'PRIORITY_QA_REVIEW',
        label_quality_score:55.0,uncertainty_u:0.62,mobilesam_used:true,latency_ms:185.0,
        independence:{independent:false,self_referential_warning:true,warnings:['SELF-REFERENTIAL test warning']},
        tide_counts:{suspected_missed:1,suspected_spurious:1,class_conflict:1,localization_mismatch:1,verified_ok:0},
        candidates:{
          suspected_missed:[{box_id:'miss_0',label:'truck',xyxy:[210,180,330,290],confidence:0.89,support_count:2,committee_size:2}],
          suspected_spurious:[{box_id:'cvat_101',cvat_label:'car',xyxy:[10,10,90,90],best_critic_iou:0.0}],
          class_conflict:[{box_id:'cvat_501',cvat_label:'car',critic_label:'bus',xyxy:[655,335,835,465],iou:0.81,critic_confidence:0.86}],
          localization_mismatch:[{box_id:'cvat_501',cvat_label:'car',xyxy:[655,335,835,465],suggested_xyxy:[665,345,825,455],iou:0.46,source:'mobile_sam'}]
        }
      }
    });
  }
  if(url==='http://127.0.0.1:5000/m31/critic/audit_job'){
    T.lastTemporalPayload=JSON.parse(opt.body);
    return json({
      status:'success',job_id:'42',n_frames:4,total_boxes:3,zero_box_frames:[1,2],
      temporal_mining:{
        summary:{temporal_gap:1,temporal_flicker:1,bbox_jump:0,class_flip:1,total_anomalies:3},
        clip_review_queue:[{rank:1,frame:1,clip_window:[0,3],reasons:['temporal_gap'],top_reason:'Mất box car tại F.1'}]
      }
    });
  }
  if(url==='http://127.0.0.1:5000/m31/audit'){T.lastForm=Object.fromEntries(opt.body.entries());
    if(T.apiDelayMs)await new Promise(r=>setTimeout(r,T.apiDelayMs));
    if(T.api==='down')throw new TypeError('Failed to fetch');
    if(T.api==='500')return new Response('model not loaded',{status:500});
    if(T.lastForm.audit_mode==='cvat_existing'&&T.cvatApiBody)return json(T.cvatApiBody);
    return json(T.apiBody);
  }
  if(url==='http://127.0.0.1:5000/m31/job/audit_batch'){
    T.lastJobPayload=JSON.parse(opt.body);
    return json({
      status:'success',batch_id:'batch_job42',
      summary:{n_images:4,total_boxes:5,zero_box_images:1,qa_queue_size:1,total_expected_edit_burden:4.2,
        aggregate_conformal_sum_bounds:[1.8,7.1],quality_gate:'REVIEW_WARNING',warnings:['Zero-box frame 1'],
        route_counts:{'Full-assisted':2,'Hybrid-assisted':1,'Manual':1},
        per_category_metrics:[{category:'car',n_boxes:5,box_share_pct:100,keep:2,review:2,drop_candidate:1,category_quality_score:68.5,risk_level:'WARNING',is_safety_critical:false,in_supported_scope:true}]},
      qa_queue:[{rank:1,frame:3,file_name:'bdd_demo/frame_003.jpg',route:'Manual',quality_score:68.5234,expected_edit_burden:4.219,interval:[1.8,7.1],n_boxes:1,risk_score:0.8812,
        box_decisions:{keep:0,review:0,drop_candidate:1},
        box_details:[{box_id:'cvat_0',object_id:'99',label:'car',confidence:0.55,confidence_missing:true,p_tp:0.32,action:'drop_candidate',box_status:'problem',has_actual_error:true,recommendation:'ĐỀ XUẤT SỬA HOẶC XÓA',in_supported_scope:true,is_safety_critical:false,xyxy:[120,160,360,340],width_px:240,height_px:180,area_pct:4.69,is_small:false,issue_reasons:['p_tp thấp cần sửa hoặc xóa']}],
        risk_reasons:['missing_metadata','missing_confidence','unsupported_scope=2','uncertain_boxes=3']}]
    });
  }
  if(url==='http://127.0.0.1:5000/m31/cohere/settings'){
    return json({configured:true,source:'local'});
  }
  if(url==='http://127.0.0.1:5000/m31/dataset/batch_job42/explain_pass'){
    const b=JSON.parse(opt.body||'{}');
    if(b.pass_type==='overview'){
      return json({
        overview:'### Tổng quan Job #42\n- **Trạng thái**: Cần rà soát `Manual` trên Frame 3.\n\n| Hạng mục | Giá trị |\n| --- | --- |\n| Object #99 | **ĐỀ XUẤT SỬA** |\n| p_tp | `0.32` |',
        frame_explanations:{},model_used:'command-a-reasoning-08-2025',detail_mode:b.detail_mode||'detailed'
      });
    }
    return json({
      overview:null,
      frame_explanations:{'3':'### Frame 3\n- **Object #99 (car)**: `p_tp=0.32`, kích thước `240x180`, đề xuất **ĐỀ XUẤT SỬA HOẶC XÓA**.\n\n| Box | Trạng thái |\n| --- | --- |\n| #99 | Problem |'},
      model_used:'command-a-reasoning-08-2025',detail_mode:b.detail_mode||'detailed'
    });
  }
  if(url==='http://127.0.0.1:5000/m31/assets/mascots'){
    return json({mascots:['pikachu.gif','snorlax.gif','kirby.gif','nyan.gif']});
  }
  if(url.startsWith('http://127.0.0.1:5000/m31/assets/mascot/')){
    // Minimal valid 1x1 transparent GIF89a header + trailer (64+ bytes padded)
    const gifBytes=new Uint8Array(72);
    gifBytes.set([0x47,0x49,0x46,0x38,0x39,0x61,1,0,1,0,0x80,0,0,0,0,0,255,255,255,0x21,0xF9,4,1,0,0,0,0,0x2C,0,0,0,0,1,0,1,0,0,2,2,0x44,1,0,0x3B]);
    return new Response(new Blob([gifBytes],{type:'image/gif'}),{status:200,headers:{'Content-Type':'image/gif'}});
  }
  if(url==='http://127.0.0.1:5000/m31/dataset/batch_job42/explain_full'){
    return json({
      overview:'### Tổng quan Job #42\n- **Trạng thái**: Cần rà soát `Manual` trên Frame 3.\n- *Hành động*: Kiểm tra object #99.',
      frame_explanations:{'3':'### Frame 3\n- **Object #99 (car)**: `p_tp=0.32`, kích thước `240x180`, đề xuất **ĐỀ XUẤT SỬA HOẶC XÓA**.'},
      passes:2,total_flagged:1,model_used:'command-a-reasoning-08-2025'
    });
  }
  if(url==='http://127.0.0.1:5000/m31/dataset/batch_job42/explain'){
    return json({answer:'**Kết quả Frame 3**: Kiểm tra `Object #99` (car).'});
  }
  if(url==='http://127.0.0.1:5000/m31/dataset/upload_audit'){
    T.lastZipForm=Object.fromEntries(opt.body.entries());
    return json({
      status:'success',batch_id:'batch_zip1',detected_format:'coco_json',
      summary:{n_images:12,total_boxes:38,zero_box_images:2,qa_queue_size:3,total_expected_edit_burden:11.4,
        aggregate_conformal_sum_bounds:[6.0,18.2],quality_gate:'PASS_TO_CVAT',warnings:[],
        route_counts:{'Full-assisted':7,'Hybrid-assisted':3,'Manual':2}}
    });
  }
  if(url.startsWith('http://127.0.0.1:5000'))throw new TypeError('Failed to fetch');
  if(url==='/api/jobs/42/data/meta'){
    return json({frames:[
      {name:'bdd_demo/frame_000.jpg',width:1280,height:720},
      {name:'bdd_demo/frame_001.jpg',width:1280,height:720},
      {name:'bdd_demo/frame_002.jpg',width:1280,height:720},
      {name:'bdd_demo/frame_003.jpg',width:1280,height:720}
    ]});
  }
  if(url==='/api/jobs/42'){
    return json({id:42,task_id:7,start_frame:0,stop_frame:3});
  }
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

 // 0. Widget mở rộng, tab M31 dùng đúng Neo-Brutalist 3 sub-tab, KHÔNG còn Log Pilot / Fixture / Pilot modes
 await wait(()=>document.querySelector('[data-tab="m31"]'),'tab button');
 document.querySelector('[data-tab="m31"]').click();
 const m31Tab=document.getElementById('autocvat-tab-m31');
 assert(m31Tab.style.display==='block'&&document.getElementById('autocvat-tab-qa').style.display==='none','tab switch');
 assert(!document.getElementById('autocvat-m31-start')&&!document.getElementById('autocvat-m31-fixture'),'no pilot logger or fixture');
 assert(!document.querySelector('[data-m31-mode]')&&!m31Tab.textContent.includes('LOG PILOT'),'no pilot mode');
 assert($('subtab-frame')&&$('subtab-job')&&$('subtab-zip'),'3 backend subtabs exist');
 assert($('audit-cvat')&&$('compare-detector')?.checked,'cvat existing audit button + compare detector checkbox exist');
 await wait(()=>[...$('model-select').options].some(o=>o.value==='weights/bdd10_best.pt'),'health model sync');
 await wait(()=>$('cvat-count').textContent==='CVAT: 1 box','live cvat count on frame 0');
 steps.push('3 backend subtabs + cvat count + /health sync');

 // 0. Kiểm tra bỏ banner đen M31 + Bối cảnh ở ngay trên đầu + Popup Colab tự bật khi GPU < 8GB + Nút '?' SVG + Đẩy nút chính lên đầu + Xóa nút cập nhật trùng
 assert(!m31Tab.querySelector('.autocvat-motto-banner'),'dark M31 motto banner removed');
 await wait(()=>document.getElementById('autocvat-colab-modal')?.style.display==='flex','colab onboarding modal auto-opens on startup');
 const directInput=document.getElementById('autocvat-colab-direct-url');
 const directSave=document.getElementById('autocvat-colab-direct-save');
 assert(directInput&&directSave,'direct colab URL input & save button exist in modal');
 directInput.value='https://drive.google.com/file/d/demoDriveFile123/view';
 directSave.click();
 await wait(()=>document.getElementById('autocvat-colab-direct-status')?.textContent.includes('Đã lưu link Colab cố định'),'direct colab URL saved via POST /m31/sam3/colab_url');
 const prevOpenLen=window.__opened.length;
 document.getElementById('autocvat-colab-btn-yes').click();
 assert(window.__opened.length===prevOpenLen+1,'launchColabFlow reserves the tab synchronously');
 await wait(()=>window.__opened[prevOpenLen]==='https://colab.research.google.com/drive/demoDriveFile123','launchColabFlow navigates to the refreshed notebook URL');
 assert($('sam3-sync')&&$('sam3-sync').querySelector('svg'),'shared team GPU sync SVG button exists in quickbar');
 document.getElementById('autocvat-colab-btn-later').click();
 await wait(()=>document.getElementById('autocvat-colab-modal')?.style.display==='none','colab modal closes cleanly');
 const helpBtn=document.querySelector('[data-m31-help="critic_run"]');
 assert(helpBtn&&helpBtn.querySelector('svg'),'? SVG help button exists');
 helpBtn.click();
 await wait(()=>document.getElementById('autocvat-m31-help-popover')?.style.display==='block','? help popover opens');
 assert(document.getElementById('autocvat-m31-help-body').textContent.includes('Không bao giờ tự xóa'),'help popover has clear explanation');
 document.getElementById('autocvat-m31-help-close').click();
 assert(document.getElementById('autocvat-m31-help-popover').style.display==='none','help popover closes');
 const envEl=m31Tab.querySelector('.m31-env-top');
 const envRect=envEl.getBoundingClientRect();
 const critRect=$('critic-run').getBoundingClientRect();
 const advRect=document.getElementById('autocvat-m31-advanced').getBoundingClientRect();
 assert(envRect.width>0&&envRect.top<critRect.top&&critRect.top<advRect.top,'environment context sits ABOVE primary action buttons and collapsible advanced settings');
 assert(!document.getElementById('autocvat-btn-reload-local')&&document.getElementById('autocvat-btn-restart-local'),'deduplicated local update button in Settings');
 steps.push('no M31 banner + top env context + SVG ? popover + update dedup');

 // 1. Thiếu API / lỗi HTTP 500: báo lỗi rõ, không fallback, chưa có cache
 $('fetch').click();await wait(()=>!$('error').hidden,'api down error');
 assert($('error').textContent.includes('M31 Backend không phản hồi')&&patches().length===0,'api down clear message & no write');
 assert(!$('frame-results').hidden===false,'frame results hidden when no estimate');
 assert($('apply').disabled&&$('preview').disabled,'actions disabled without data');
 window.__shotTarget='autocvat-m31-fetch';window.__shot='01_api_missing_error';await new Promise(r=>window.__shotDone=r);
 T.api='500';$('fetch').click();await wait(()=>$('error').textContent.includes('HTTP 500'),'http 500');
 $('cache').click();assert($('error').textContent.includes('Chưa có cache'),'no cache error');
 steps.push('missing API -> clear error');

 // 2. Phản hồi thật /m31/audit (m31.core_output.v1) + cache
 T.api='ok';
 const metaSel=[...document.querySelectorAll('[data-m31-meta]')];['clear','highway','daytime'].forEach((v,i)=>{metaSel[i].value=v;});
 const audit=(over={},pred={})=>({status:'success',prediction:{image_id:'frame_000',model_requested:'weights/bdd10_best.pt',model_resolved:'bdd10_best.pt',weights_sha256:'a'.repeat(64),scope_id:'bdd10',latency_ms:270,
   boxes:[{box_id:'b0',xyxy:[120,300,420,520],confidence:.82,class_canonical:'car'},{box_id:'b1',xyxy:[640,320,820,450],confidence:.45,class_canonical:'car'},{box_id:'b2',xyxy:[10,10,60,60],confidence:.27,class_canonical:'truck'},{box_id:'b3',xyxy:[500,200,560,260],confidence:.78,class_canonical:'bicycle'}],...pred},
  m31_audit:{schema_version:'m31.core_output.v1',image_id:'frame_000',quality_score:51.3,score_kind:'heuristic',expected_edit_burden:1.46,estimated_n_gt_supported:3,interval:null,interval_status:'uncalibrated',route:'Hybrid-assisted',qc_flag:true,
   reasons:['uncalibrated_heuristic_mode','autoqc:b1:small_box','autoqc:b2:small_box'],box_decisions:[{box_id:'b2',action:'drop_candidate',p_tp_or_score:.27},{box_id:'b0',action:'keep',p_tp_or_score:.82},{box_id:'b1',action:'review',p_tp_or_score:.45},{box_id:'b3',action:'keep',p_tp_or_score:.78}],
   artifact_versions:{estimator_id:'heuristic_b1_t09_v1',policy_id:'rules_t09_v1_draft'},...over}});
 const call=async body=>{
   T.apiBody=body;T.apiDelayMs=160;
   $('fetch').click();
   await wait(()=>$('loading-bar')?.dataset.active==='true'&&$('fetch').classList.contains('m31-btn-loading')&&$('fetch').querySelector('svg'),'loading bar & spinning SVG button loader visible while running');
   assert(document.querySelector('#autocvat-m31-frame-beacon[data-scanning="true"] .m31-liquid-canvas'),'liquid pixel wave canvas visible while scanning');
   assert(document.querySelector('#autocvat-m31-frame-beacon[data-scanning="true"] .m31-cot-hud'),'real-time CoT HUD visible while scanning');
   T.apiDelayMs=0;
   await wait(()=>!m31Tab.dataset.busy,'audit call');
   assert(!document.querySelector('#autocvat-m31-frame-beacon[data-scanning="true"]'),'audit scan cleared');
   assert(!$('loading-bar').dataset.active&&!$('fetch').classList.contains('m31-btn-loading'),'loading bar & button state cleared after completion');
 };
 await call(audit());
 const real=window.__autocvatM31.state.estimate;
 assert(real&&real.route==='HYBRID_ASSISTED'&&Math.abs(real.quality_score-.513)<1e-9,'core output mapped');
 assert($('source-badge').dataset.source==='api'&&!$('frame-results').hidden,'api source + results visible');
 assert($('kpi-score').textContent==='51.3'&&$('kpi-route').textContent==='HYBRID','kpi values');
 assert(T.lastForm.model_name==='weights/bdd10_best.pt'&&T.lastForm.scope_id==='bdd10'&&T.lastForm.image_id==='frame_000'&&JSON.parse(T.lastForm.image_metadata).scene==='highway','form fields sent to backend');
 assert(real.qc_flags.includes('Box nhỏ, nên phóng to khi rà ×2')&&warnCodes().includes('heuristic')&&warnCodes().includes('uncalibrated')&&warnCodes().includes('unmapped_label'),'warnings populated');
 const rawBefore=JSON.stringify(real);
 assert(Object.isFrozen(real)&&Object.isFrozen(real.boxes[0])&&Object.isFrozen(real.boxes[0].bbox),'raw frozen');

 // 3. Preview overlay bắt buộc trước Apply -> Apply -> Undo an toàn
 const rows=[...document.querySelectorAll('#autocvat-m31-boxes li')];
 assert(rows.length===4,'4 boxes listed');
 const zone=z=>rows.find(li=>li.dataset.zone===z);
 assert(zone('grey').querySelector('input').checked&&!zone('delete').querySelector('input').checked,'grey included, red excluded');
 assert($('apply').disabled,'apply requires preview');
 assert(!document.getElementById('autocvat-m31-preview-clear'),'preview-clear merged into single preview toggle button');
 const stickyBtns = document.querySelectorAll('#autocvat-m31-frame-results .m31-action-sticky button');
 assert(stickyBtns.length === 3 && [...stickyBtns].every(b => b.querySelector('svg')),'action bar has exactly 3 buttons and every button has an SVG icon');
 $('preview').click();await wait(()=>document.getElementById('autocvat-m31-overlay'),'overlay drawn');
 await wait(()=>!$('apply').disabled && $('preview').dataset.overlayOpen === 'true','apply enabled and preview button toggled to hide state');
 $('preview').click();await wait(()=>!document.getElementById('autocvat-m31-overlay') && $('preview').dataset.overlayOpen === 'false','clicking preview again hides overlay');
 $('preview').click();await wait(()=>document.getElementById('autocvat-m31-overlay') && !$('apply').disabled,'clicking preview again restores overlay');
 assert(document.querySelectorAll('#autocvat-m31-overlay rect').length===4,'overlay shows all raw boxes');
 assert($('preview-note').textContent.includes('frame đang có 1 annotation'),'existing annotation count');
 window.__shotTarget='autocvat-m31-view-frame';window.__shot='02_m31_preview_overlay';await new Promise(r=>window.__shotDone=r);

 // Đổi chọn box -> phải preview lại
 document.querySelector('#autocvat-m31-boxes li[data-zone="delete"] input').click();assert($('apply').disabled,'selection change invalidates preview');
 document.querySelector('#autocvat-m31-boxes li[data-zone="delete"] input').click();
 $('preview').click();await wait(()=>!$('apply').disabled,'re-preview');

 // Unsaved changes chặn apply
 T.unsaved=true;$('apply').click();await wait(()=>$('error').textContent.includes('chưa lưu'),'unsaved block');
 assert(patches().length===0,'no write when unsaved');T.unsaved=false;

 // Apply tạo mới 2 box mapped & included (b0 car + b1 car; b2 drop; b3 bicycle unmapped)
 $('apply').click();await wait(()=>patches().length===1,'apply patch');
 assert(patches()[0].includes('action=create'),'create only');
 await wait(()=>$('actions').textContent.includes('tạo 2 box'),'action log');
 const after=T.store.shapes;
 assert(after.length===4&&JSON.stringify(after.slice(0,2))===T.original,'existing annotations untouched');
 assert(JSON.stringify(window.__autocvatM31.state.estimate)===rawBefore,'raw unchanged after apply');
 await wait(()=>$('plan').textContent.includes('đã áp dụng 2 box'),'duplicate apply notice');
 assert($('preview').disabled&&$('apply').disabled,'second apply blocked');

 // Sửa 1 box M31 rồi Undo -> giữ box đã sửa, xóa box chưa sửa
 const edited=after.find(s=>s.id===T.nextId-1);edited.points=edited.points.map(v=>v+15);
 $('undo').click();await wait(()=>patches().length===2,'undo patch');
 assert(patches()[1].includes('action=delete'),'undo uses delete');
 await wait(()=>$('status').textContent.includes('giữ 1 box'),'undo kept edited');
 assert(T.store.shapes.length===3&&T.store.shapes.some(s=>s.id===edited.id)&&JSON.stringify(T.store.shapes.slice(0,2))===T.original,'undo kept edited only');
 assert($('undo').disabled,'nothing more to undo');
 window.__shotTarget='autocvat-m31-boxes';window.__shot='03_apply_then_undo';await new Promise(r=>window.__shotDone=r);
 steps.push('audit+preview+apply+undo');

 // 4. Reject sai hợp đồng / model mismatch / image mismatch / zero-box + Cache fallback
 await call(audit({image_id:'other'}));
 assert($('error').textContent.includes('other')&&!window.__autocvatM31.state.estimate,'wrong image_id rejected');
 await call(audit({route:'Manual',quality_score:null,expected_edit_burden:null,estimated_n_gt_supported:null,reasons:['no_predictions'],box_decisions:[]},{boxes:[]}));
 assert(window.__autocvatM31.state.estimate?.effort.b_full===null&&warnCodes().includes('zero_box')&&$('preview').disabled,'zero-box / Manual blocks preview');
 window.__shotTarget='autocvat-m31-view-frame';window.__shot='04_zero_box_manual';await new Promise(r=>window.__shotDone=r);
 await call(audit({},{model_resolved:'yolov8n.pt'}));
 assert(warnCodes().includes('model_mismatch')&&$('preview').disabled,'model_mismatch blocks preview');
 T.nameOverride={0:'other_set/zzz_9999.jpg'};window.__autocvatM31.state.fileNames.clear();
 await call(audit());
 T.nameOverride={};window.__autocvatM31.state.fileNames.clear();
 T.api='down';$('cache').click();await wait(()=>$('source-badge').dataset.source==='cache','cache restores estimate');
 assert(warnCodes().includes('cache'),'cache warning shown');
 await setFrame(1);
 assert($('error').hidden&&$('frame-results').hidden,'frame change clears stale error/estimate');
 await wait(()=>$('cvat-count').textContent==='CVAT: 0 box','live cvat count empty frame 1');
 steps.push('guards+cache+frame-reset');

 // 4b. Chấm nhãn CVAT hiện có (audit_mode=cvat_existing): frame 1 trống (0 box -> Manual), frame 0 có 2 box + 1 AI box sót -> thêm mỗi box sót
 T.api='ok';
 T.cvatApiBody={status:'success',audit_mode:'cvat_existing',
   prediction:{image_id:'frame_001',model_requested:'cvat_existing_annotations',model_resolved:'cvat_existing_annotations',weights_sha256:'0'.repeat(64),scope_id:'bdd10',latency_ms:42,boxes:[]},
   m31_audit:{schema_version:'m31.core_output.v1',image_id:'frame_001',quality_score:null,score_kind:'r2_conformal',expected_edit_burden:null,estimated_n_gt_supported:null,interval:null,interval_status:'calibrated',route:'Manual',qc_flag:true,reasons:['no_predictions'],box_decisions:[],artifact_versions:{estimator_id:'track_a_light_linear',policy_id:'r2_v1'}}};
 $('audit-cvat').click();
 await wait(()=>!m31Tab.dataset.busy&&!$('frame-results').hidden,'cvat empty audit');
 assert(T.lastForm.audit_mode==='cvat_existing'&&JSON.parse(T.lastForm.existing_boxes_json).length===0,'sent empty cvat boxes');
 assert($('source-badge').textContent==='CVAT AUDIT'&&$('kpi-route').textContent==='MANUAL'&&warnCodes().includes('zero_box'),'empty cvat reports Manual + zero_box honestly');
 assert($('preview').disabled&&$('apply').disabled,'empty cvat disables apply');

 await setFrame(0);
 await wait(()=>$('cvat-count').textContent==='CVAT: 2 box','frame 0 has 2 cvat boxes');
 T.cvatApiBody={status:'success',audit_mode:'cvat_existing',
   prediction:{image_id:'frame_000',model_requested:'cvat_existing_annotations',model_resolved:'cvat_existing_annotations',weights_sha256:'0'.repeat(64),scope_id:'bdd10',latency_ms:110,
     boxes:[{box_id:'cvat_101',xyxy:[10,10,29,29],confidence:0.25,class_canonical:'car'},{box_id:'cvat_501',xyxy:[655,335,835,465],confidence:0.44,class_canonical:'car'}]},
   confidence_sources:{cvat_101:'fallback',cvat_501:'detector_overlap'},
   detector_overlap_labels:{cvat_501:'bus'},
   detector_comparison:{detector_model:'bdd10_best.pt',n_cvat_boxes:2,n_detector_boxes:3,matched_count:2,missing_candidates:[{box_id:'miss_0',xyxy:[200,200,320,310],confidence:0.9,class_canonical:'truck'}]},
   m31_audit:{schema_version:'m31.core_output.v1',image_id:'frame_000',quality_score:68.0,score_kind:'r2_conformal',expected_edit_burden:2.1,estimated_n_gt_supported:2,interval:[1.0,3.4],interval_status:'calibrated',route:'Hybrid-assisted',qc_flag:false,reasons:['detector_crosscheck_confidence','detector_missing_candidates:1','autoqc:cvat_101:small_box'],box_decisions:[{box_id:'cvat_101',action:'keep',p_tp_or_score:0.86},{box_id:'cvat_501',action:'review',p_tp_or_score:0.44}],artifact_versions:{estimator_id:'track_a_light_linear',policy_id:'r2_v1'}}};
 $('audit-cvat').click();
 await wait(()=>!m31Tab.dataset.busy&&$('source-badge').textContent==='CVAT AUDIT','cvat existing non-empty audit');
 assert(JSON.parse(T.lastForm.existing_boxes_json).length===2&&warnCodes().includes('missing_candidates'),'sent 2 existing cvat boxes + surfaced missing candidate');
 const cvatRows=[...document.querySelectorAll('#autocvat-m31-boxes li')];
 assert(cvatRows.length===3&&cvatRows[0].querySelector('input').disabled&&!cvatRows[2].querySelector('input').disabled,'existing cvat boxes locked, missing candidate checkable');
 assert(cvatRows[0].textContent.includes('Box nhỏ')&&cvatRows[0].textContent.includes('điểm thay thế')&&!cvatRows[0].textContent.includes('0.25'),'existing box explains geometry and fallback confidence');
 assert(cvatRows[1].textContent.includes('Detector gợi ý lớp bus')&&!cvatRows[1].textContent.includes('thiếu nhãn job'),'detector disagreement shown without a false label warning');
 assert($('apply').textContent.includes('Thêm 1 box gợi ý'),'apply label specifies adding only the detector candidate');
 const patchBeforeCvat=patches().length;
 $('preview').click();await wait(()=>!$('apply').disabled,'preview cvat existing + missing');
 $('apply').click();await wait(()=>patches().length===patchBeforeCvat+1,'apply missing box patch');
 await wait(()=>$('cvat-count').textContent==='CVAT: 3 box','cvat count updated to 3 after adding missing');
 $('undo').click();await wait(()=>patches().length===patchBeforeCvat+2,'undo added missing box');
 await wait(()=>$('cvat-count').textContent==='CVAT: 2 box','cvat count restored to 2 after undo');
 T.cvatApiBody=null;
 steps.push('cvat existing audit + missing crosscheck');

 // 4c. Phase A + SAM 3 FP16 Hybrid UI: Kiểm định 4 lỗi TIDE (Heterogeneous Critic + Self-Referential Alert + SAM 3 quick toggle + non-destructive missed apply)
 assert($('sam3-mode')&&$('sam3-toggle')&&$('sam3-hw').textContent.includes('Colab'),'sam3 hybrid mode, quick toggle & hardware status rendered');
 $('critic-run').click();
 await wait(()=>!$('critic-results').hidden,'critic tide results shown');
 assert(!$('critic-selfref').hidden&&$('critic-selfref').textContent.includes('SELF-REFERENTIAL'),'self-referential warning banner displayed');
 assert($('critic-kpis').textContent.includes('Sót (Missed)')&&$('critic-list').children.length===4,'4 TIDE candidate rows rendered');
 $('critic-preview').click();await wait(()=>document.getElementById('autocvat-m31-overlay'),'critic 4-color overlay drawn');
 const patchBeforeCrit=patches().length;
 $('critic-apply').click();await wait(()=>patches().length===patchBeforeCrit+1,'critic apply adds only missed box');
 await wait(()=>$('cvat-count').textContent==='CVAT: 3 box','cvat count incremented to 3');
 $('undo').click();await wait(()=>patches().length===patchBeforeCrit+2,'undo critic missed box');
 await wait(()=>$('cvat-count').textContent==='CVAT: 2 box','cvat count restored to 2');
 steps.push('heterogeneous critic 4-TIDE QA');

 // 5. Sub-tab Toàn Job CVAT (/m31/critic/audit_job Temporal Mining + /m31/job/audit_batch)
 await setFrame(0);
 $('subtab-job').click();
 assert($('view-job').style.display==='block'&&$('view-frame').style.display==='none','job subtab visible');
 $('temporal-audit').click();
 await wait(()=>!$('temporal-results').hidden,'temporal mining rendered');
 assert(T.lastTemporalPayload.frames.length===4&&$('temporal-kpis').textContent.includes('Gap (Mất box)')&&$('temporal-queue').textContent.includes('F.1'),'temporal video mining queue rendered');
 $('job-audit').click();
 await wait(()=>!$('job-results').hidden,'job audit rendered');
 await wait(()=>document.getElementById('autocvat-m31-nyancat')?.querySelector('img'),'pure mascot GIF rendered');
 assert(String(T.lastJobPayload.job_id)==='42'&&T.lastJobPayload.frames.length===4&&T.lastJobPayload.frames[0].boxes.length===2&&T.lastJobPayload.frames[3].boxes.length===1,'job audit payload: '+JSON.stringify(T.lastJobPayload));
 assert($('job-gate-badge').textContent==='GATE: REVIEW_WARNING'&&$('job-kpis').textContent.includes('4 / 5'),'job kpis rendered');
 $('job-chat').click();
 const jobChatPanel = document.getElementById('autocvat-m31-job-chat-panel');
 assert(jobChatPanel && jobChatPanel.dataset.nativeChat === 'true' && jobChatPanel.dataset.batch === 'batch_job42' && !document.getElementById('autocvat-m31-job-chat-host').hidden,'widget opens native multi-turn Cohere chat right inside panel');
 assert(!window.__opened.some(u => u.includes('#cohere')),'chat with Cohere stays inside widget and does not open an external tab');
 assert($('job-queue').textContent.includes('Thiếu metadata ảnh')&&$('job-queue').textContent.includes('2 box ngoài phạm vi model'),'job queue explains reasons for review');
 $('job-queue').querySelector('button').click();
 const framePopup = () => document.getElementById('autocvat-m31-frame-popup');
 await wait(() => framePopup()?.dataset.nativeWidget === 'true','QA frame opens native in-widget explanation popup');
 assert(!framePopup().querySelector('iframe'),'frame popup does not embed a localhost iframe');
 assert(framePopup().dataset.draggable === 'true','frame popup is draggable');
 assert(framePopup().dataset.batch === 'batch_job42' && framePopup().dataset.frame === '3' && framePopup().textContent.includes('Frame 3'),'popup displays selected job and frame natively');
 assert(framePopup().textContent.includes('Full-assisted') && framePopup().textContent.includes('Hybrid-assisted') && framePopup().textContent.includes('Manual'),'popup shows all 3 processing routes');
 assert(!framePopup().textContent.includes('**'),'markdown asterisks rendered cleanly without raw ** in popup');
 assert(framePopup().querySelector('table.m31-md-table tbody tr') && !framePopup().textContent.includes('| --- |'),'AI markdown table rendered cleanly as HTML table in popup');
 const nyanCat = document.getElementById('autocvat-m31-nyancat');
 assert(nyanCat && !nyanCat.querySelector('.m31-nyan-bubble') && !nyanCat.querySelector('.m31-nyan-doc'),'mascot renders pure GIF without text bubble or doc border badge');
 const nyanSprite = nyanCat.querySelector('.m31-nyan-sprite');
 const nyanStyle = getComputedStyle(nyanSprite);
 assert(nyanStyle.borderTopStyle === 'none' && (nyanStyle.backgroundColor === 'rgba(0, 0, 0, 0)' || nyanStyle.backgroundColor === 'transparent'),'mascot container has no border or solid background');
 const nyanRect = nyanCat.getBoundingClientRect();
 assert(nyanRect.left <= 40 && nyanRect.bottom >= window.innerHeight - 40,'report mascot fixed at bottom-left outside image frame');
 const beaconBtn = document.querySelector('#autocvat-m31-frame-beacon .m31-frame-issues');
 assert(beaconBtn && beaconBtn.textContent.includes('Problem') && beaconBtn.querySelector('svg') && beaconBtn.dataset.frame === '3','Problem SVG button is highlighted on frame 3');
 const ov = document.getElementById('autocvat-m31-overlay');
 assert(ov,'problem bboxes highlighted on frame');
 const cv = document.getElementById('cvat_canvas_background');
 const cvRect = cv.getBoundingClientRect();
 const testX = cvRect.left + (25 / (cv.width || 1280)) * cvRect.width;
 const testY = cvRect.top + (25 / (cv.height || 720)) * cvRect.height;
 window.dispatchEvent(new MouseEvent('mousemove', {clientX:testX,clientY:testY,bubbles:true}));
 const tt = document.getElementById('autocvat-m31-box-tooltip');
 assert(tt && tt.style.display === 'block' && tt.textContent.includes('Object #99'),'coordinate hover over problem bbox opens Box Inspector tooltip reliably');
 window.dispatchEvent(new MouseEvent('mousemove', {clientX:2,clientY:2,bubbles:true}));
 await wait(() => tt.style.display === 'none','tooltip hides cleanly when moving away from all boxes');
 assert($('job-queue').querySelector('[aria-current=true]').dataset.frame === '3','QA row marked active');
 framePopup().querySelector('button[aria-label="Đóng chi tiết frame"]').click();
 assert(!framePopup(),'frame detail popup can be closed');
 nyanCat.click();
 await wait(() => document.getElementById('autocvat-m31-report-modal'),'clicking Nyan Cat opens full report modal');
 assert(document.getElementById('autocvat-m31-nyancat'),'mascot stays fixed until user clicks x dismiss button');
 const repModal = document.getElementById('autocvat-m31-report-modal');
 assert(repModal.dataset.draggable === 'true' && !repModal.textContent.includes('**'),'full report modal is draggable and renders Markdown cleanly');
 repModal.querySelector('button[aria-label="Đóng chi tiết"], .autocvat-btn-primary')?.click();
 await wait(() => !document.getElementById('autocvat-m31-report-modal') && framePopup(),'Xem chi tiết Popup reopens frame popup cleanly');
 framePopup().querySelector('button[aria-label="Đóng chi tiết frame"]').click();
 $('job-open-report').click();
 await wait(() => document.getElementById('autocvat-m31-report-modal'),'persistent open report button in main widget works');
 document.getElementById('autocvat-m31-report-modal').querySelector('.autocvat-btn-secondary').click();
 const repBanner = document.getElementById('autocvat-m31-report-banner');
 assert(repBanner && !repBanner.hidden && repBanner.textContent.includes('Job #42'),'persistent top report banner visible across M31 tab');
 $('subtab-frame').click();
 assert(!repBanner.hidden,'top report banner stays visible even when switching to Frame subtab');
 document.getElementById('autocvat-m31-report-banner-open').click();
 await wait(() => document.getElementById('autocvat-m31-report-modal'),'top banner button reopens full report modal');
 document.getElementById('autocvat-m31-report-modal').querySelector('.autocvat-btn-secondary').click();
 document.getElementById('autocvat-m31-nyancat').querySelector('button[aria-label="Ẩn thông báo báo cáo"]').click();
 assert(!document.getElementById('autocvat-m31-nyancat'),'mascot closes only when user clicks x dismiss button');
 $('subtab-job').click();
 const detailSel = document.getElementById('autocvat-cohere-detail-mode');
 assert(detailSel && detailSel.querySelector('option[value="concise"]') && detailSel.querySelector('option[value="detailed"]'),'Cohere detail mode setting exists');
 const inlineCohere = document.getElementById('autocvat-cohere-inline');
 inlineCohere.open = true;
 await wait(() => inlineCohere.querySelector('[data-native-cohere="true"]'),'inline Cohere native settings rendered');
 assert(!inlineCohere.querySelector('iframe'),'widget settings does not embed a localhost iframe');
 inlineCohere.open = false;
 $('job-strategy').value='load_balanced_effort';$('job-strategy').dispatchEvent(new Event('change'));
 assert($('job-exports').innerHTML.includes('strategy=load_balanced_effort'),'export strategy updated');
 window.__shotTarget='autocvat-m31-view-job';window.__shot='05_job_audit_panel';await new Promise(r=>window.__shotDone=r);
 steps.push('job batch audit');

 // 6. Sub-tab Upload .ZIP & Open Hub (/m31/dataset/upload_audit + /hub)
 $('subtab-zip').click();
 assert($('view-zip').style.display==='block'&&$('view-job').style.display==='none','zip subtab visible');
 const dt=new DataTransfer();
 dt.items.add(new File([new Uint8Array([80,75,5,6])], 'demo_bdd.zip', {type:'application/zip'}));
 $('zip-file').files=dt.files;$('zip-file').dispatchEvent(new Event('change'));
 assert($('zip-filename').textContent.includes('demo_bdd.zip'),'zip filename displayed');
 $('zip-pick').click();
 await wait(()=>!$('zip-results').hidden,'zip upload rendered');
 assert(T.lastZipForm.model_name==='weights/bdd10_best.pt'&&$('zip-summary').textContent.includes('coco_json'),'zip upload request & summary');
 assert($('zip-kpis').textContent.includes('12 / 38'),'zip kpis rendered');
 $('open-hub').click();
 assert(window.__opened.includes('http://127.0.0.1:5000/hub'),'open hub opens /hub');
 window.__shotTarget='autocvat-m31-view-zip';window.__shot='06_zip_upload_panel';await new Promise(r=>window.__shotDone=r);
 steps.push('zip upload + hub link');

 document.getElementById('test-result').textContent='PASS: '+steps.join(' · ');
})().catch(e=>{document.getElementById('test-result').textContent='FAIL: '+(e.stack||e);});
"""


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    snippet = SNIPPET.read_text(encoding='utf-8')
    assert 'LOG PILOT' not in snippet and 'autocvat-m31-start' not in snippet, 'Log Pilot vẫn còn trong snippet'
    assert 'M31_FIXTURE' not in snippet, 'M31_FIXTURE vẫn còn trong snippet'
    with tempfile.TemporaryDirectory(prefix='autocvat-m31-', ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        (folder / 'snippet.js').write_text(snippet, encoding='utf-8')
        (folder / 'page.html').write_text(PAGE, encoding='utf-8')
        proc = subprocess.Popen([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars', '--window-size=1600,1000',
                                 '--remote-debugging-port=0', '--remote-allow-origins=*', '--user-data-dir=' + str(folder / 'profile'),
                                 (folder / 'page.html').as_uri()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            portfile = folder / 'profile' / 'DevToolsActivePort'
            for _ in range(200):
                try:
                    if portfile.exists() and portfile.read_text().strip():
                        break
                except PermissionError:
                    pass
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
            print('Screenshots: ' + ', '.join(shots))
        finally:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True) if sys.platform == 'win32' else proc.kill()
            proc.wait(timeout=30)


if __name__ == '__main__':
    main()
