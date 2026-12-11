// Browser/extension/CVAT contract simulation with synthetic annotations only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const nodes = new Map();
class Element {
    constructor(tag) { this.tagName = tag; this.children = []; this.listeners = {}; this.style = {}; this.dataset = {}; this.disabled = false; this.hidden = false; this._value = ''; }
    set innerHTML(html) {
        for (const match of html.matchAll(/<([\w-]+)\b[^>]*\bid="([^"]+)"[^>]*>/g)) {
            const element = new Element(match[1]); element.id = match[2];
            element.className=match[0].match(/\bclass="([^"]*)"/)?.[1] || '';
            const edge=match[0].match(/\bdata-edge="([^"]*)"/);if(edge)element.dataset.edge=edge[1];
            const value = match[0].match(/\bvalue="([^"]*)"/); if (value) element.value = value[1];
            element.hidden = /\bhidden\b/.test(match[0]); nodes.set(element.id, element); this.children.push(element);
        }
    }
    set value(value) { this._value = String(value); }
    get value() { return this._value || (this.tagName === 'select' ? this.children[0]?.value || '' : ''); }
    get options() { return this.children; }
    appendChild(child) { this.children.push(child); if (child.id) nodes.set(child.id, child); return child; }
    replaceChildren(...children) { this.children = children; this._value = ''; }
    querySelector(selector) { return nodes.get(selector.slice(1)) || null; }
    querySelectorAll(selector) { return [...nodes.values()].filter(node => selector.startsWith('.') ? node.className?.split(/\s+/).includes(selector.slice(1)) : node.tagName === selector); }
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
    async fire(type, event = {}) { for (const fn of this.listeners[type] || []) await fn({target: this, ...event}); }
    setAttribute(key, value) { this[key] = String(value); }
    getBoundingClientRect(){return {left:parseFloat(this.style.left)||18,top:parseFloat(this.style.top)||64,
        width:parseFloat(this.style.width)||510,height:parseFloat(this.style.height)||600};}
    setPointerCapture(id){this.pointer=id;}
    hasPointerCapture(id){return this.pointer===id;}
    releasePointerCapture(){this.pointer=null;}
    focus(){}
    remove() { if (nodes.get(this.id) === this) nodes.delete(this.id); }
    click() { return this.fire('click'); }
}
const document = {head: new Element('head'), body: new Element('body'), cookie: 'csrftoken=test-csrf',
    getElementById: id => nodes.get(id), createElement: tag => new Element(tag), createElementNS: (ns, tag) => new Element(tag),
    querySelector: selector => selector === '.cvat-player-frame-selector input' ? {value: '5'} : null};
const storage = () => { const values = new Map(); return {getItem: key => values.get(key) || null,
    setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key)}; };
const clone = value => JSON.parse(JSON.stringify(value));
// CVAT 2.74.1 reports version 0 on every read (Job 46): staleness must be detected from content.
const original = {version: 0, shapes: [{id: 20, type: 'rectangle', frame: 0, label_id: 3, points: [1, 1, 20, 20],
    attributes: [{spec_id: 9, value: 'human-reviewed'}]}], tracks: [{id: 40, shapes: [{frame: 0}]}], tags: [{id: 50, label_id: 4}]};
let annotations = clone(original);
let confirmResult = true, reloads = 0, patchCalls = [], proxyCalls = 0;
const aceCalls = [];
let mockProfiles=[];
const windowListeners = [];
const window = {location: {pathname: '/tasks/1/jobs/2', protocol: 'https:', href: 'https://cvat.example/tasks/1/jobs/2',
    origin: 'https://cvat.example', reload: () => { reloads++; }},
    innerWidth:1800,innerHeight:1000,
    cvat: {job: {id: 2, annotations: {hasUnsavedChanges: () => false}}},
    addEventListener: (type, fn) => { if (type === 'message') windowListeners.push(fn); },
    removeEventListener: (type, fn) => { const index = windowListeners.indexOf(fn); if (index >= 0) windowListeners.splice(index, 1); }};
const prediction = {status: 'success', frame_number: 5, image_width: 100, image_height: 80, detected_count: 1,
    model_used: 'fake_bbox.pt', shapes: [{type: 'rectangle', label_id: 1, frame: 5, points: [10, 10, 40, 50], confidence: 90}]};
const health = {device: 'CPU', installed_models: ['fake_bbox.pt'], profile: 'pal'};
const json = value => new Response(JSON.stringify(value), {status: 200, headers: {'Content-Type': 'application/json'}});
async function fetchMock(url, options = {}) {
    if (url === '/api/jobs/2') return json({id: 2, task_id: 1, start_frame: 0, stop_frame: 10});
    if (url.startsWith('/api/labels?')) return json({results: [{id: 1, name: 'car', type: 'rectangle',
        attributes: [{id: 10, name: 'review', default_value: 'pending', values: ['pending', 'done']}]}], next: null});
    if (url.includes('/data?type=frame')) return new Response(new Blob(['synthetic-frame'], {type: 'image/png'}));
    if (url.startsWith('/api/jobs/2/annotations/')) {
        if (!options.method) return json(annotations);
        assert.equal(options.method, 'PATCH', 'No PUT or full-job replacement');
        assert.equal(options.headers['X-CSRFToken'], 'test-csrf');
        const payload = JSON.parse(options.body); patchCalls.push({url, payload});
        assert.equal(payload.version, annotations.version);
        assert.ok(!('tracks' in payload) && !('tags' in payload));
        if (url.endsWith('?action=create')) {
            const created = payload.shapes.map((shape, index) => ({...shape, id: 100 + index}));
            annotations.shapes.push(...created);
            return json({version: 0, shapes: created});
        }
        if (url.endsWith('?action=delete')) {
            // The shape serializer requires type/frame/label_id/points: {id} alone is HTTP 400 on real CVAT.
            for (const shape of payload.shapes) {
                const missing = ['id', 'type', 'frame', 'label_id', 'points'].filter(key => !(key in shape));
                if (missing.length) return new Response(JSON.stringify({shapes: [Object.fromEntries(missing.map(key =>
                    [key, ['This field is required.']]))]}), {status: 400, headers: {'Content-Type': 'application/json'}});
            }
            assert.deepEqual(payload.shapes, [annotations.shapes.find(shape => shape.id === 100)]);
            annotations.shapes = annotations.shapes.filter(shape => !payload.shapes.some(item => item.id === shape.id));
            return json({version: 0, shapes: payload.shapes});
        }
    }
    throw new Error('Unexpected fetch: ' + url);
}
window.postMessage = message => {
    if (message.type !== 'AUTOCVAT_PROXY_REQUEST') return;
    proxyCalls++;
    const ace = message.url.includes('/m31/ace/');
    if (ace) aceCalls.push(message.url);
    const data = message.url.endsWith('/health') ? health : message.url.endsWith('/m31/ace/profiles') ? {profiles: mockProfiles} :
        message.url.endsWith('/m31/ace/evaluations') ? {evaluations: []} : message.url.includes('/m31/ace/ops/status?') ?
        {preflight:{components:{detector:{status:'ok',round_id:5}},prelabel_roles:{
            generator:{name:'YOLO11s BDD100K',status:'ok'},evaluator:{name:'PAL5',status:'ok'}},
            capabilities:{prelabel:true,score:true,route_full_hybrid:true}}} : prediction;
    if (ace) assert.ok(/\/m31\/ace\/(profiles|evaluations)$/.test(message.url) || message.url.includes('/m31/ace/ops/status?'), 'Passive startup/tab checks only read configuration');
    else if (message.url.endsWith('/predict')) {
        const body = JSON.parse(message.options.body);
        assert.equal(body.task, 'detect'); assert.equal(body.model_name, 'fake_bbox.pt');
        assert.ok(body.image_base64.startsWith('data:image/png;base64,'));
    } else assert.ok(message.url.endsWith('/health'));
    queueMicrotask(() => windowListeners.slice().forEach(fn => fn({source: window, data: {
        type: 'AUTOCVAT_PROXY_RESPONSE', reqId: message.reqId, response: {ok: true, status: 200, data: clone(data)}}})));
};
class FileReaderMock {
    async readAsDataURL(blob) { this.result = 'data:' + blob.type + ';base64,' + Buffer.from(await blob.arrayBuffer()).toString('base64'); this.onloadend(); }
}
const context = {window, document, localStorage: storage(), sessionStorage: storage(), URL, Blob, FormData, Response,
    FileReader: FileReaderMock, fetch: fetchMock, confirm: () => confirmResult, setTimeout, clearTimeout,
    console, Event: class {}};
vm.createContext(context);
const code = fs.readFileSync(path.join(__dirname, '../../web_client/devtools_snippet.js'), 'utf8');
const settle = async () => { for (let i = 0; i < 12; i++) await new Promise(resolve => setImmediate(resolve)); };
(async () => {
    vm.runInContext(code, context); await settle();
    assert.ok(nodes.get('autocvat-status').textContent.includes('Đã kết nối'));
    assert.equal(nodes.get('autocvat-model').value, 'fake_bbox.pt');
    await nodes.get('autocvat-predict').click();
    assert.equal(nodes.get('autocvat-preview').hidden, false);
    assert.equal(patchCalls.length, 0, 'Preview never writes annotations');
    confirmResult = false; await nodes.get('autocvat-apply').click();
    assert.equal(patchCalls.length, 0, 'Cancel never writes annotations');
    confirmResult = true;
    window.cvat.job.annotations.hasUnsavedChanges = () => true;
    await nodes.get('autocvat-apply').click();
    assert.equal(patchCalls.length, 0, 'Unsaved CVAT state must prevent writes');
    window.cvat.job.annotations.hasUnsavedChanges = () => false;
    annotations.tags.push({id: 51, label_id: 4}); await nodes.get('autocvat-apply').click();
    assert.equal(patchCalls.length, 0, 'Stale preview (content changed, version still 0) never writes annotations');
    assert.equal(nodes.get('autocvat-status').dataset.error, 'true');
    annotations.tags.pop();
    // v2.23 routed flow: an UNSCORED /predict output is never written directly (Manual only via the ops flow).
    await nodes.get('autocvat-apply').click();
    assert.equal(patchCalls.length, 0, 'Unscored prediction is never written by the legacy apply');
    assert.equal(nodes.get('autocvat-status').dataset.error, 'true');
    assert.ok(nodes.get('autocvat-status').textContent.includes('chưa được chấm'));
    assert.deepEqual(annotations.shapes, original.shapes);
    assert.ok(proxyCalls >= 3, 'HTTPS pages use the extension transport');
    assert.ok(aceCalls.some(url => url.endsWith('/m31/ace/profiles')), 'ACE section asks the backend for prepared profiles');
    assert.equal(nodes.get('autocvat-ace-profile').children[0].textContent, 'Server chưa có profile ACE');
    const assessments = fs.readFileSync(path.join(__dirname, '../fixtures/pal_v223/assessments.jsonl'), 'utf8');
    await nodes.get('autocvat-s2-file').fire('change', {target: {files: [{name: 'assessments.jsonl', text: async () => assessments}]}});
    const table = nodes.get('autocvat-s2-table').children[0];
    assert.equal(table.children.length, 21);
    assert.equal(table.children[1].children[7].textContent, '—', 'Missing quality is not zero');
    assert.equal(table.children[1].children[1].textContent, 'not_run');
    // Restoring the Pre-label tab must wait for profiles, then check readiness without inference.
    mockProfiles=[{name:'bdd10_round5',label:'BDD10 round 5',ready:true}];
    context.localStorage.setItem('autocvat_active_tab_v1','prelabel');
    vm.runInContext(code,context);await settle();
    assert.equal(nodes.get('autocvat-widget-root').dataset.wide,'true');
    assert.equal(nodes.get('autocvat-widget-root').dataset.tab,'prelabel');
    assert.equal(nodes.get('autocvat-ops-model-status').textContent,'Model tạo nhãn: YOLO11s BDD100K — Sẵn sàng');
    const before=aceCalls.filter(u=>u.includes('/ops/status?')).length;
    await nodes.get('autocvat-tab-btn-prelabel').click();await settle();
    assert.equal(aceCalls.filter(u=>u.includes('/ops/status?')).length,before+1);
    assert.equal(patchCalls.length,0);
    // The built extension wires the edge controls and the existing width preset to the same geometry.
    const grip=nodes.get('autocvat-resize-sw'),widget=nodes.get('autocvat-widget-root');
    const startWidth=parseFloat(widget.style.width),startHeight=parseFloat(widget.style.height);
    const gesture={pointerId:8,button:0,clientX:1000,clientY:700,preventDefault(){},stopPropagation(){}};
    await grip.fire('pointerdown',gesture);await grip.fire('pointermove',{...gesture,clientX:900,clientY:740});await grip.fire('pointerup',gesture);
    assert.equal(parseFloat(widget.style.width),startWidth+100);assert.equal(parseFloat(widget.style.height),startHeight+40);
    await nodes.get('autocvat-wide').click();assert.equal(widget.style.width,'510px');
    await nodes.get('autocvat-wide').click();assert.equal(widget.style.width,'1280px');
    assert.equal(patchCalls.length,0);
    console.log('PASS: widget startup, HTTPS proxy, BBox preview, cancel, unsaved/stale guards, unscored prediction never written directly');
})().catch(error => { console.error(error); process.exitCode = 1; });
