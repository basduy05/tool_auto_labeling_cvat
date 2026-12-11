// ACE Review tab: Full / Hybrid / Manual draft (web_client/src/ui/ace-ops.js.part + shared/ace-status.js.part).
// Synthetic decision only; the backend is an in-memory stub. Never contacts a server or CVAT.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Node {
    constructor(tag = 'div') { this.tag = tag; this.children = []; this.dataset = {}; this.handlers = {}; this.value = ''; this.hidden = false; this.disabled = false; this._text = ''; this.options = []; }
    set textContent(v) { this._text = String(v); this.children = []; }
    get textContent() { return this._text + this.children.map(c => c.textContent).join(' '); }
    appendChild(n) { this.children.push(n); return n; }
    replaceChildren() { this.children = []; this._text = ''; }
    setAttribute(k, v) { this[k] = String(v); }
    addEventListener(k, fn) { this.handlers[k] = fn; }
}

const b = (id, decision, p, cls = 'car') => ({box_id: id, class_name: cls, xyxy: [0, 0, 10, 10], p_tp: p, conf: .9, decision,
    reason_codes: [{keep: 'high_p_tp', review: 'mid_p_tp', exclude: 'low_p_tp'}[decision]]});
function decision({route = 'Hybrid', blocked = false} = {}) {
    return {route: blocked ? null : route, auto_blocked: blocked, decision_id: 'D1', schema_version: 'm31.ace.ops_route.v1',
        recommendation: blocked ? {status: 'none', why: 'Chưa có đề xuất tự động: chưa chấm được ảnh này.'} : {status: 'suggested'},
        policy: {policy_id: 'p1', label: 'Policy thử nghiệm / chưa kiểm chứng', validated: false},
        scorer: {calibration_status: 'uncalibrated'}, route_proxy: {value: 'Hybrid-assisted', note: 'khác tuyến vận hành'},
        score_source: {kind: 'prediction', text: 'khớp', status: 'match'},
        reasons: blocked ? [{code: 'SCORER_UNAVAILABLE', text: 'chưa chấm'}] : [{code: 'HYBRID_OK', text: 'ok'}, {code: 'ADD_HIGH', text: 'x', value: 6, limit: 5}],
        estimates: {status: 'available', values: {delete_boxes: 1.2, edited_boxes: 2.04, add_boxes: null, total_edit_units: 4.5,
            relabel_operations: .5, resize_operations: 1.5, both_boxes: .04}, component_status: {add_boxes: 'unavailable'}},
        allowed_routes: blocked ? {Full: false, Hybrid: false, Manual: true} : {Full: true, Hybrid: true, Manual: true},
        draft: {Full: ['k1', 'k2', 'r1', 'x1'], Hybrid: ['k1', 'k2'], Manual: []},
        boxes: blocked ? [b('k1', 'review', null), b('k2', 'review', null)] : [b('k1', 'keep', .95), b('k2', 'keep', .9, 'truck'), b('r1', 'review', .6), b('x1', 'exclude', .2)]};
}

function setup() {
    const nodes = new Map(), posts = [], statuses = [];
    const element = id => {
        if (!nodes.has(id)) {
            const n = new Node(); nodes.set(id, n);
            if (id === 'ace-ops-route') n.options = ['', 'Full', 'Hybrid', 'Manual'].map(v => Object.assign(new Node('option'), {value: v}));
        }
        return nodes.get(id);
    };
    const ace = {evalId: 'e1', selection: new Map(), image: null, ops: null};
    const sandbox = {
        console, JSON, Math, Number, Set, Map, Promise, Object, Array, String, encodeURIComponent,
        document: {createElement: tag => new Node(tag)},
        ace, element, CONFIG: {serverUrl: 'http://127.0.0.1:5000/'}, window: {open: (...a) => posts.push({open: a})},
        el: (tag, text, attrs = {}) => { const n = new Node(tag); if (text != null) n.textContent = text; for (const [k, v] of Object.entries(attrs)) { if (k === 'onclick') n.addEventListener('click', v); else n.setAttribute(k, v); } return n; },
        fmt: (x, n = 2) => x == null ? '—' : Number(x).toFixed(n), status: m => statuses.push(m),
        renderBoxes: () => {}, renderCanvasBoxes: () => {}, guarded: fn => fn(), reviewSourceChanged:()=>true,
        aceAction: (id, fn) => element(id).addEventListener('click', fn), aceExclusive: (id, fn) => element(id).addEventListener('click', fn),
        boxKey: x => `${ace.image.image_id}|${x.box_id}`, boxState: x => ({code: ace.selection.has(`${ace.image.image_id}|${x.box_id}`) ? 'selected' : 'present'}),
        toggleDelete: x => ace.selection.set(`${ace.image.image_id}|${x.box_id}`, {boxId: x.box_id}),
        openImage: async id => { sandbox.__opened = id; },
        backendJson: async (path, opts = {}) => { posts.push({path, method: opts.method, body: opts.body && JSON.parse(opts.body)}); return {}; },
    };
    const ctx = vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('web_client/src/shared/ace-status.js.part', 'utf8') + '\n' +
        fs.readFileSync('web_client/src/ui/ace-ops.js.part', 'utf8') + `
        globalThis.api = {aceOpsLoad, aceOpsSent, aceOpsToggle, aceOpsSetRoute, aceOpsSave, aceOpsReset, aceOpsPrepareDelete,
            aceOpsMark, aceOpsManualHidden, aceOpsIsOverride, aceOpsBoxLine, aceEffortLines, aceRouteWhy};`, ctx);
    const load = (dec, draft = {}, imageId = 'img1') => {
        ace.image = {image_id: imageId, boxes: dec.boxes.map(x => ({...x}))};
        sandbox.api.aceOpsLoad({image_id: imageId, ops: dec, ops_draft: {route: dec.route, saved: false, ...draft}});
    };
    return {api: sandbox.api, ace, nodes, posts, statuses, load, element, sandbox};
}

(async () => {
    // Hybrid: default kept set is the policy one; Giữ / Chọn loại changes the draft only, counts update at once
    let ui = setup();
    ui.load(decision());
    const sent = () => [...ui.api.aceOpsSent()].sort().join(',');
    assert.equal(sent(), 'k1,k2');
    assert.ok(ui.element('ace-ops-badge').textContent.includes('Hybrid — dùng một phần'));
    assert.ok(ui.element('ace-ops-counts').textContent.includes('sẽ dùng 2 box · không dùng 2 box'));
    assert.equal(ui.api.aceOpsMark('r1').tag, 'CẦN KIỂM TRA (chưa dùng)', 'review box not sent unless approved');
    assert.equal(ui.api.aceOpsMark('x1').tag, 'KHÔNG DÙNG');
    ui.api.aceOpsToggle('r1');
    assert.equal(sent(), 'k1,k2,r1');
    assert.ok(ui.element('ace-ops-counts').textContent.includes('sẽ dùng 3 box') && ui.api.aceOpsIsOverride());
    // plain language on the main screen; technical names only in the details block
    const main = ['ace-ops-badge', 'ace-ops-why', 'ace-ops-effort', 'ace-ops-counts'].map(id => ui.element(id).textContent).join(' ');
    for (const word of ['t50', 't85', 't_fp', 'route_proxy', 'p1', 'effort_validated', 'schema', 'S1 còn lại', 'expected_fp'])
        assert.ok(!main.includes(word), `main screen shows ${word}`);
    assert.ok(ui.element('ace-ops-tech').textContent.includes('route_proxy') && ui.element('ace-ops-tech').textContent.includes('p1'));
    assert.ok(ui.element('ace-ops-why').textContent.includes('bỏ sót'));
    const effort = ui.element('ace-ops-effort').textContent;
    assert.ok(effort.includes('Dự kiến xóa khoảng 1.2 box') && effort.includes('Dự kiến sửa khoảng 2 box'));
    assert.ok(effort.includes('Dự kiến thêm: chưa ước lượng được') && !effort.includes('thêm khoảng 0'), 'unsupported part is never 0');
    assert.ok(effort.includes('Tổng khoảng 4.5 đơn vị sửa') && effort.includes('không phải số phút'));
    assert.equal(ui.api.aceOpsBoxLine('k1'), 'car · Điểm đánh giá: 95/100 · Nên giữ (điểm cao)');
    // save: override needs a reason; then the exact selection is posted
    await assert.rejects(ui.api.aceOpsSave(), /lý do/);
    ui.element('ace-ops-reason').value = 'r1 đã xem, đúng';
    await ui.api.aceOpsSave();
    const post = ui.posts.at(-1);
    assert.ok(post.path.endsWith('/images/img1/ops-draft') && post.method === 'POST');
    assert.deepEqual([...post.body.selected_box_ids].sort(), ['k1', 'k2', 'r1']);
    assert.equal(post.body.decision_id, 'D1');
    // emptying Hybrid suggests Manual and cannot be saved
    for (const id of ['k1', 'k2', 'r1']) ui.api.aceOpsToggle(id);
    assert.ok(ui.element('ace-ops-notice').textContent.includes('nên chuyển bản nháp sang Manual'));
    await assert.rejects(ui.api.aceOpsSave(), /Manual/);

    // Full: excluding one box turns the draft into Hybrid (never "Full" with a part)
    ui = setup();
    ui.load(decision({route: 'Full'}));
    assert.equal(ui.api.aceOpsSent().size, 4);
    ui.api.aceOpsToggle('k2');
    assert.equal(ui.element('ace-ops-route').value, 'Hybrid');
    assert.equal([...ui.api.aceOpsSent()].sort().join(','), 'k1,r1,x1');
    assert.ok(ui.element('ace-ops-notice').textContent.includes('chuyển sang Hybrid'));

    // Manual: 0 boxes, no per-box actions, preview empty, original only on demand; switching back restores
    ui = setup();
    ui.load(decision());
    ui.api.aceOpsSetRoute('Manual');
    assert.equal(ui.api.aceOpsSent().size, 0);
    assert.equal(ui.api.aceOpsManualHidden(), true);
    assert.equal(ui.element('ace-ops-manual').hidden, false);
    assert.ok(ui.element('ace-ops-counts').textContent.includes('dùng 0 box'));
    ui.element('ace-ops-show-original').handlers.click();
    assert.equal(ui.api.aceOpsManualHidden(), false);
    assert.equal(ui.api.aceOpsMark('k1').tag, 'GỐC (không dùng)');
    ui.api.aceOpsSetRoute('Hybrid');
    assert.equal([...ui.api.aceOpsSent()].sort().join(','), 'k1,k2', 'restoring Hybrid uses the policy kept set again');

    // Manual never deletes: only the saved draft's origin-known candidates go into the separate delete selection
    ui = setup();
    ui.load(decision(), {route: 'Manual', saved: true, cvat_delete_candidates: ['k1', 'k2'], cvat_unknown_origin: ['r1'],
        cvat_effect: 'Bản nháp không ghi gì lên CVAT.'});
    assert.equal(ui.ace.selection.size, 0, 'choosing Manual selects nothing for deletion');
    ui.api.aceOpsPrepareDelete();
    assert.deepEqual([...ui.ace.selection.keys()].sort(), ['img1|k1', 'img1|k2']);
    assert.ok(ui.statuses.at(-1).includes('chưa ghi') && ui.statuses.at(-1).includes('1 box không rõ nguồn gốc'));
    assert.ok(!ui.posts.some(p => p.method === 'DELETE'), 'no request at all');
    ui.api.aceOpsSetRoute('Hybrid');
    assert.throws(() => ui.api.aceOpsPrepareDelete(), /Lưu bản nháp/);

    // No recommendation (unscored): not a Manual verdict, nothing chosen, scores shown as "Chưa có điểm"
    ui = setup();
    ui.load(decision({blocked: true}), {route: null});
    assert.equal(ui.element('ace-ops-badge').textContent, 'Chưa có đề xuất tự động');
    assert.equal(ui.element('ace-ops-route').value, '');
    assert.ok(ui.element('ace-ops-counts').textContent.startsWith('Chưa chọn tuyến'));
    assert.ok(ui.element('ace-ops-effort').textContent.includes('chưa ước lượng được'));
    assert.ok(!ui.element('ace-ops-effort').textContent.match(/khoảng \d/));
    assert.equal(ui.api.aceOpsBoxLine('k1'), 'car · Chưa có điểm');
    assert.equal(ui.element('ace-ops-warning').textContent, '');
    const opts = Object.fromEntries(ui.element('ace-ops-route').options.map(o => [o.value, o.disabled]));
    assert.deepEqual(opts, {'': false, Full: true, Hybrid: true, Manual: false});
    assert.throws(() => ui.api.aceOpsToggle('k1'));
    ui.api.aceOpsSetRoute('Manual');
    assert.equal(ui.api.aceOpsIsOverride(), false, 'choosing without a recommendation is not an override');

    // image switching does not mix choices
    ui = setup();
    ui.load(decision());
    ui.api.aceOpsToggle('r1');
    ui.load(decision(), {}, 'img2');
    assert.equal([...ui.api.aceOpsSent()].sort().join(','), 'k1,k2');
    // reset goes back to the recommendation via DELETE of the draft only
    await ui.api.aceOpsReset();
    assert.ok(ui.posts.at(-1).path.endsWith('/images/img2/ops-draft') && ui.posts.at(-1).method === 'DELETE');
    // XML upload stays in the extension; it never opens a separate web page.
    await ui.element('ace-open-upload').handlers.click();
    assert.equal(ui.element('xml-panel').hidden, false);
    assert.ok(!ui.posts.some(p => p.open));
    console.log('PASS: ACE Review Full/Hybrid/Manual (policy kept set, Giữ/Chọn loại draft-only, Full→Hybrid on exclusion, Manual 0 box + hidden list + original on demand, no auto delete, no recommendation ≠ Manual, plain-language main screen, effort never 0, image isolation)');
})().catch(e => { console.error(e); process.exit(1); });
