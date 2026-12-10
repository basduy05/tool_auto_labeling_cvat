// Fixed synthetic counts/proposals and in-memory CVAT only. Never contacts a server.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Node {
    constructor(tag = 'div') { this.tag = tag; this.children = []; this.dataset = {}; this.handlers = {}; this.value = ''; this.checked = false; this._text = ''; }
    set textContent(v) { this._text = String(v); this.children = []; }
    get textContent() { return this._text + this.children.map(c => c.textContent).join(' '); }
    appendChild(n) { this.children.push(n); return n; }
    replaceChildren() { this.children = []; this._text = ''; }
    setAttribute(k, v) { this[k] = String(v); }
    addEventListener(k, fn) { this.handlers[k] = fn; }
}

function setup({reject = null, timeoutAfterWrite = false} = {}) {
    const nodes = new Map(), storage = new Map(), calls = [], decisions = [];
    const element = id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
    const ann = {version: 0, shapes: [], tracks: [], tags: [], intervals: []};
    const c = {candidate_id: 'miss:0', state: 'pending', xyxy: [40, 10, 60, 50], class_name: 'truck',
        source: {name: 'synthetic', version: '1'}, reason: 'test only', source_score: .6};
    const ace = {evalId: 'e', status: {cvat: {job_id: 7}}, image: {image_id: 'one', frame: 0, image_width: 100,
        image_height: 100, proposals: {candidates: [c]}}};
    let context;
    const sandbox = {
        console, JSON, Math, Date, Number, Set, Map, Promise, AbortController, setTimeout, clearTimeout,
        document: {createElement: tag => new Node(tag), createElementNS: (_, tag) => new Node(tag)},
        root: {querySelector: () => null}, ace, state: {labels: [{id: 4, name: 'truck', attributes: []}]},
        element, fmt: (x, n = 2) => x == null ? '—' : Number(x).toFixed(n),
        el: (tag, text, attrs = {}) => { const n = new Node(tag); if (text != null) n.textContent = text; for (const [k, v] of Object.entries(attrs)) { if (k === 'onclick') n.addEventListener('click', v); else n.setAttribute(k, v); } return n; },
        guarded: fn => fn(), exclusive: fn => fn(), compareMode: () => false, newOpId: () => 'op-' + Math.random(),
        getJobIdFromUrl: () => '7', assertSavedContext: async () => {}, confirm: () => true,
        jobPath: id => `/api/jobs/${id}/annotations/`, ACE_WRITE_TIMEOUT_MS: 20,
        sessionStorage: {getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v)},
        status: () => {}, window: {location: {reload: () => { calls.push('reload'); }}},
        renderBoxes: () => {}, renderCanvasBoxes: () => {}, openImage: async () => {}, refreshQueue: async () => {},
        syncCvat: async () => {}, testAnnotation: ann,
        readSync: () => ({evalId: 'e', jobId: '7', digest: vm.runInContext('annotationDigest(testAnnotation)', context)}),
        assertNoOpenJournal: () => sandbox.api.assertNoOpenProposalOperation(),
        backendJson: async (path, options) => {
            if (path.endsWith('/work')) return {per_image: {}};
            decisions.push(JSON.parse(options.body)); return {};
        },
        cvatJson: async (path, options = {}) => {
            if (!options.method) return JSON.parse(JSON.stringify(ann));
            const body = JSON.parse(options.body); calls.push({path, body});
            if (reject) { const e = new Error('mock rejection'); e.status = reject; throw e; }
            if (path.includes('action=create')) ann.shapes.push({...body.shapes[0], id: 99, score: 1});
            else {
                assert.ok(body.shapes[0].type && body.shapes[0].frame === 0 && body.shapes[0].label_id === 4);
                ann.shapes = ann.shapes.filter(s => s.id !== body.shapes[0].id);
            }
            if (timeoutAfterWrite) { const e = new Error('gateway timeout after write'); e.status = 504; throw e; }
            return {};
        },
    };
    context = vm.createContext(sandbox);
    // Only the pure content helpers are required from context; not its fetch implementation.
    const content = fs.readFileSync('web_client/src/cvat/context.js.part', 'utf8');
    const helpers = content.slice(content.indexOf('    function cvatWriteWasRejected'), content.indexOf('    async function loadJobContext'));
    vm.runInContext(helpers, context);
    vm.runInContext(fs.readFileSync('web_client/src/cvat/annotations.js.part', 'utf8'), context);
    vm.runInContext(fs.readFileSync('web_client/src/shared/ace-status.js.part', 'utf8'), context);
    vm.runInContext(fs.readFileSync('web_client/src/ui/correction.js.part', 'utf8') + `
        globalThis.api = {addProposal, undoProposal, readProposalOperation, finishProposalOperation,
            assertNoOpenProposalOperation, renderCorrection, renderProposals, correctionFilteredBoxes,
            previewMissingProposal, renderProposalLayer, getPreview:()=>proposalPreview,
            setFilter: key => { correctionFilter = key; }};
    `, context);
    return {api: sandbox.api, ace, c, ann, nodes, calls, decisions, context};
}

(async () => {
    const ui = setup();
    ui.ace.image.correction = {current: {reason: 'no model', estimates: {}}, stale: false};
    ui.api.renderCorrection(ui.ace.image);
    await Promise.resolve();
    const text = ui.nodes.get('correction-counts').textContent;
    assert.ok(text.includes('Chưa có ước lượng'));
    assert.ok(!text.includes('≈ 0'));
    ui.api.setFilter('delete_boxes');
    const sorted = ui.api.correctionFilteredBoxes([{box_id: 'low', correction_probabilities: {delete: .1}},
        {box_id: 'missing'}, {box_id: 'high', correction_probabilities: {delete: .8}}]);
    assert.equal(sorted[0].box_id, 'high'); assert.equal(sorted.length, 2);
    let fitted;ui.ace.viewport={fit:xy=>{fitted=[...xy];}};
    ui.ace.selectedBox='existing';ui.api.previewMissingProposal(ui.c);
    assert.equal(ui.ace.selectedBox,null);assert.deepEqual(fitted,ui.c.xyxy);
    assert.equal(ui.api.getPreview().candidate_id,ui.c.candidate_id);
    ui.ace.image.proposals.candidates.push({...ui.c,candidate_id:'other',xyxy:[5,5,15,15]});
    const layer=new Node('g');ui.api.renderProposalLayer(layer,'svg',2);
    assert.equal(layer.children.filter(n=>n.tag==='rect').length,1);
    assert.equal(layer.children[0]['data-candidate-id'],ui.c.candidate_id);
    assert.equal(ui.calls.length,0,'preview alone must never write CVAT');

    await ui.api.addProposal(ui.c, {xyxy: [40, 10, 60, 50], labelId: 4});
    assert.equal(ui.ann.shapes.length, 1);
    assert.equal(ui.decisions[0].state, 'accepted');
    assert.equal(ui.decisions[0].shape.id, 99);
    assert.ok(!('p_tp' in ui.decisions[0].shape));
    assert.equal(ui.api.readProposalOperation().phase, 'done');
    await assert.rejects(() => ui.api.addProposal(ui.c, {xyxy: [40, 10, 60, 50], labelId: 4}), /trùng/);
    await ui.api.undoProposal();
    assert.equal(ui.ann.shapes.length, 0);
    assert.equal(ui.decisions[1].state, 'undone');

    const lost = setup({timeoutAfterWrite: true});
    await lost.api.addProposal(lost.c, {xyxy: [40, 10, 60, 50], labelId: 4});
    assert.equal(lost.ann.shapes.length, 1);
    assert.equal(lost.api.readProposalOperation().phase, 'unknown');
    await assert.rejects(() => lost.api.undoProposal(), /chưa xác minh/);
    await lost.api.finishProposalOperation(lost.api.readProposalOperation());
    assert.equal(lost.api.readProposalOperation().phase, 'done');
    assert.equal(lost.calls.filter(x => x.path).length, 1, 'reconcile never resends the PATCH');

    const rejected = setup({reject: 400});
    await rejected.api.addProposal(rejected.c, {xyxy: [40, 10, 60, 50], labelId: 4});
    assert.equal(rejected.ann.shapes.length, 0);
    assert.equal(rejected.api.readProposalOperation().phase, 'failed');
    console.log('PASS: unavailable counts, probability ordering, proposal add/undo, duplicate guard, HTTP 400 and post-write 504 reconciliation (mock only)');
})().catch(e => { console.error(e); process.exitCode = 1; });
