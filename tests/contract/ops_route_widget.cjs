// Operational routing widget (web_client/src/ui/ops-route.js.part) against an in-memory CVAT.
// Synthetic decisions only; never contacts a server or a real CVAT.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Node {
    constructor(tag = 'div') { this.tag = tag; this.children = []; this.dataset = {}; this.style = {}; this.handlers = {}; this.value = ''; this.checked = false; this.disabled = false; this.hidden = false; this._text = ''; this.options = []; }
    set textContent(v) { this._text = String(v); this.children = []; }
    get textContent() { return this._text + this.children.map(c => c.textContent).join(' '); }
    appendChild(n) { this.children.push(n); return n; }
    replaceChildren() { this.children = []; this._text = ''; }
    setAttribute(k, v) { this[k] = String(v); }
    addEventListener(k, fn) { this.handlers[k] = fn; }
    focus() { this.focused = true; }
}

function decision({route = 'Hybrid', blocked = false, frame = 0} = {}) {
    const b = (id, decisionKind, p, cls = 'car', x = 0) => ({box_id: id, class_name: cls, xyxy: [x, 10, x + 20, 40], conf: .9, p_tp: p,
        decision: decisionKind, reason_codes: [], reason_vi: '', hints: []});
    const boxes = [b('k1', 'keep', .95, 'car', 0), b('k2', 'keep', .9, 'truck', 30), b('r1', 'review', .6, 'car', 60), b('x1', 'exclude', .2, 'car', 90)];
    return {route: blocked ? null : route, auto_blocked: blocked, policy: {policy_id: 'p', label: 'Policy thử nghiệm / chưa kiểm chứng'},
        route_proxy: {value: 'Hybrid-assisted', note: 'khác tuyến vận hành'}, reasons: [{code: 'HYBRID_OK', text: 'ok'}],
        image: {quality_score: 80, keep_fraction: .5, keep_fraction_label: 'Tỷ lệ box đạt ngưỡng giữ', n_boxes: 4, n_keep: 2, n_review: 1, n_exclude: 1},
        estimates: {label: 'Công sửa ước lượng trên pre-label gốc', status: 'available', values: {total_edit_units: 5, add_boxes: 2},
            component_status: {total_edit_units: 'available', add_boxes: 'available'}, after_filter_note: 'không bịa'},
        allowed_routes: blocked ? {Full: false, Hybrid: false, Manual: true} : {Full: true, Hybrid: true, Manual: true},
        draft: {Full: ['k1', 'k2', 'r1', 'x1'], Hybrid: ['k1', 'k2'], Manual: []}, boxes, frame};
}

function setup({timeoutAfterWrite = false, reject = null, confirmAnswer = true} = {}) {
    const nodes = new Map(), storage = new Map(), patches = [], logs = [], gotos = [];
    const element = id => {
        if (!nodes.has(id)) {
            const n = new Node();
            if (id === 'ops-route') n.options = ['Full', 'Hybrid', 'Manual'].map(v => Object.assign(new Node('option'), {value: v}));
            nodes.set(id, n);
        }
        return nodes.get(id);
    };
    const ann = {version: 0, shapes: [{id: 5, type: 'rectangle', frame: 0, label_id: 4, points: [200, 200, 220, 220], attributes: []}], tracks: [], tags: []};
    let busy = false, nextId = 100;
    const sandbox = {
        console, JSON, Math, Date, Number, Set, Map, Promise, Object, Array, String, setTimeout,
        URL: {createObjectURL: () => 'blob:x', revokeObjectURL: () => {}},
        document: {createElement: tag => new Node(tag), createElementNS: (_, tag) => new Node(tag)},
        state: {labels: [{id: 4, name: 'car', attributes: []}, {id: 6, name: 'truck', attributes: []}], job: {id: 7}},
        element, tabHooks:{}, EXCLUSIVE_IDS: [], fmt: (x, n = 2) => x == null ? '—' : Number(x).toFixed(n),
        el: (tag, text, attrs = {}) => { const n = new Node(tag); if (text != null) n.textContent = text; for (const [k, v] of Object.entries(attrs)) { if (k === 'onclick') n.addEventListener('click', v); else n.setAttribute(k, v); } return n; },
        guarded: fn => fn(),
        exclusive: async fn => { if (busy) return 'skipped'; busy = true; try { return await fn(); } finally { busy = false; } },
        newOpId: () => 'op-' + Math.random(), profileName: () => 'bdd10_round5',
        getJobIdFromUrl: () => '7', getCurrentFrameNumber: () => 0, assertSavedContext: async () => {},
        assertNoOpenJournal: () => {}, confirm: () => confirmAnswer, ACE_WRITE_TIMEOUT_MS: 20,
        sessionStorage: {getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v)},
        status: () => {}, window: {location: {reload: () => {}}}, loadJob: async () => {},
        jobFrames: async () => [{frame: 0, name: 'a.jpg'}, {frame: 1, name: 'b.jpg'}],
        gotoFrame: async f => { gotos.push(f); return true; }, frameBlob: async () => ({}), originalFrameBase64: async () => 'AAAA',
        backendJson: async (path, options = {}) => {
            if (path === '/m31/ace/ops/log') { logs.push(JSON.parse(options.body)); return {ok: true}; }
            throw new Error('unexpected backend ' + path);
        },
        cvatJson: async (path, options = {}) => {
            if (!options.method) return JSON.parse(JSON.stringify(ann));
            const body = JSON.parse(options.body); patches.push({path, body});
            if (reject) { const e = new Error('mock rejection'); e.status = reject; throw e; }
            if (path.includes('action=create')) for (const s of body.shapes) ann.shapes.push({...s, id: nextId++});
            else { const ids = new Set(body.shapes.map(s => s.id)); ann.shapes = ann.shapes.filter(s => !ids.has(s.id)); }
            if (timeoutAfterWrite) { const e = new Error('gateway timeout after write'); e.status = 504; throw e; }
            return {};
        },
    };
    const context = vm.createContext(sandbox);
    const content = fs.readFileSync('web_client/src/cvat/context.js.part', 'utf8');
    vm.runInContext(content.slice(content.indexOf('    function cvatWriteWasRejected'), content.indexOf('    async function loadJobContext')), context);
    vm.runInContext(fs.readFileSync('web_client/src/cvat/annotations.js.part', 'utf8'), context);
    const corr = fs.readFileSync('web_client/src/ui/correction.js.part', 'utf8');
    vm.runInContext(corr.slice(corr.indexOf('    function matchesRequestedShape'), corr.indexOf('    async function addProposal')), context);
    vm.runInContext(fs.readFileSync('web_client/src/shared/ace-status.js.part', 'utf8'), context);
    vm.runInContext(fs.readFileSync('web_client/src/shared/annotation-classes.js.part', 'utf8'), context);
    vm.runInContext(fs.readFileSync('web_client/src/shared/box-choice.js.part', 'utf8'), context);
    vm.runInContext(fs.readFileSync('web_client/src/shared/preview-viewport.js.part', 'utf8'), context);
    vm.runInContext(fs.readFileSync('web_client/src/ui/ops-route.js.part', 'utf8') + `
        globalThis.api = {opsRouteFrame,opsPrelabelXML,opsShow, opsApply, opsVerify, opsUndo, opsJournal, opsRender, opsFocusBox, opsPreviewReset, opsPolicyInfo, opsRefreshProfile, ops};`, context);
    const scored = {input: {status: 'ok', message: 'ok'}, prelabel: {status: 'ok', message: '4 detection'},
        scoring: {status: 'ok', message: 'đã chấm'}, routing: {status: 'ok', message: 'ok'}};
    const show = async (d, frame = 0, extra = {}) => sandbox.api.opsShow({frame, image_name: 'a.jpg', snapshot_id: 'abcdabcdabcdabcd', image_width: 100, image_height: 100,
        decision: d, stages: scored, outcome: 'SCORED', ...extra}, {jobId: 7, blob: {}, annotations: JSON.parse(JSON.stringify(ann))});
    return {api: sandbox.api, ann, nodes, patches, logs, gotos, show, sandbox, element, context};
}

const created = (ui) => ui.ann.shapes.filter(s => s.id >= 100);

module.exports = {setup, decision};
if (require.main === module) (async () => {
    // Hybrid default: only the kept boxes; the pre-existing annotation stays; intent is logged BEFORE the PATCH
    let ui = setup();
    await ui.show(decision());
    assert.equal(ui.element('ops-apply').textContent, 'Áp dụng Hybrid');
    assert.ok(ui.element('ops-counts').textContent.includes('gửi 2 box'));
    await ui.api.opsApply();
    assert.equal(ui.patches.length, 1);
    assert.deepEqual(created(ui).map(s => s.label_id), [4, 6]);
    assert.ok(ui.ann.shapes.some(s => s.id === 5), 'existing annotation kept');
    assert.deepEqual(ui.logs.map(l => l.event), ['intent', 'verified']);
    assert.deepEqual(ui.logs[0].sent_box_ids, ['k1', 'k2']);
    assert.deepEqual(ui.logs[1].created_shape_ids, created(ui).map(s => s.id));
    assert.equal(ui.api.opsJournal().phase, 'done');
    // undo removes only the shapes this apply created
    await ui.api.opsUndo();
    assert.equal(created(ui).length, 0); assert.ok(ui.ann.shapes.some(s => s.id === 5));
    assert.deepEqual(ui.logs.slice(-2).map(l => l.event), ['undo_intent', 'undone']);

    // Manual: zero predictions sent, frame opened for drawing, logged
    ui = setup();
    await ui.show(decision({route: 'Manual'}));
    assert.equal(ui.element('ops-apply').textContent, 'Vẽ thủ công');
    await ui.api.opsApply();
    assert.equal(ui.patches.length, 0); assert.deepEqual(ui.gotos, [0]);
    assert.equal(ui.logs[0].event, 'manual'); assert.deepEqual(ui.logs[0].sent_box_ids, []);

    // Override: route change without a reason is refused; with a reason the user's selection is sent and logged
    ui = setup();
    await ui.show(decision());
    ui.api.ops.cur.selected.add('r1'); ui.api.opsRender();
    assert.ok(ui.element('ops-counts').textContent.includes('gửi 3 box'), 'counts follow the selection');
    assert.ok(ui.element('ops-apply').textContent.includes('đã chọn lại'));
    await assert.rejects(() => ui.api.opsApply(), /lý do/);
    assert.equal(ui.element('ops-reason-wrap').hidden,false);
    assert.ok(ui.element('ops-op').textContent.includes('Nhập lý do'));
    assert.equal(ui.element('ops-op').dataset.error,'true');
    assert.equal(ui.patches.length, 0);
    ui.element('ops-override-reason').value = 'r1 đúng, đã xem';
    await ui.api.opsApply();
    assert.deepEqual(ui.logs[0].selected_box_ids.sort(), ['k1', 'k2', 'r1']);
    assert.equal(ui.logs[0].override_reason, 'r1 đúng, đã xem');
    assert.equal(created(ui).length, 3);

    // The actual button shows validation beside itself, not only in a hidden ACE tab.
    ui=setup();await ui.show(decision());
    ui.element('ops-op').textContent='[apply · done] kết quả lần trước';
    ui.api.ops.cur.selected.add('r1');ui.api.opsRender();
    assert.ok(ui.element('ops-op').textContent.includes('Bản nháp đã thay đổi'));
    await assert.rejects(()=>ui.element('ops-apply').handlers.click(),/lý do/);
    assert.equal(ui.element('ops-override-reason').focused,true);
    assert.equal(ui.element('ops-override-reason')['aria-invalid'],'true');
    assert.ok(ui.element('ops-op').textContent.includes('Nhập lý do'));
    assert.equal(ui.patches.length,0);
    ui.element('ops-override-reason').value='Đã xem box bổ sung';
    ui.element('ops-override-reason').handlers.input();
    assert.equal(ui.element('ops-op').dataset.error,'false');
    await ui.element('ops-apply').handlers.click();assert.equal(created(ui).length,3);

    // Apply Hybrid, then keep another box: append only that box, not the earlier ones.
    ui=setup();await ui.show(decision());
    await ui.api.opsApply();const firstIds=created(ui).map(s=>s.id);
    ui.api.ops.cur.selected.add('r1');ui.element('ops-override-reason').value='Giữ thêm box đã kiểm tra';ui.api.opsRender();
    await ui.element('ops-apply').handlers.click();
    assert.equal(ui.patches.length,2);assert.equal(ui.patches[1].body.shapes.length,1);
    assert.deepEqual(created(ui).slice(0,2).map(s=>s.id),firstIds);
    assert.equal(created(ui).length,3);assert.ok(ui.element('ops-op').textContent.includes('Giữ nguyên 2 box'));
    assert.deepEqual(ui.logs.filter(l=>l.event==='intent').at(-1).sent_box_ids,['k1','k2','r1']);
    await ui.api.opsApply();assert.equal(ui.patches.length,2);
    assert.ok(ui.element('ops-op').textContent.includes('không thêm trùng'));
    await ui.api.opsUndo();assert.deepEqual(created(ui).map(s=>s.id),firstIds,'undo only the addition');
    await ui.api.opsApply();assert.equal(created(ui).length,3,'can reapply after undo without stale phantom history');

    // Old bundles left the pre-write digest and no explicit requested_box_ids mapping.
    ui=setup();await ui.show(decision());const legacyBase=ui.api.ops.cur.baseDigest;await ui.api.opsApply();
    const legacy=JSON.parse(ui.sandbox.sessionStorage.getItem('autocvat_ops_undo_v1'));
    legacy.forEach(j=>delete j.requested_box_ids);ui.sandbox.sessionStorage.setItem('autocvat_ops_undo_v1',JSON.stringify(legacy));
    ui.api.ops.cur.baseDigest=legacyBase;ui.api.ops.cur.selected.add('r1');ui.element('ops-override-reason').value='giữ thêm';
    await ui.api.opsApply();assert.equal(ui.patches[1].body.shapes.length,1);

    // A verified write is not permission to ignore unrelated edits or modified owned shapes.
    ui=setup();await ui.show(decision());await ui.api.opsApply();
    ui.ann.shapes.push({id:77,type:'rectangle',frame:0,label_id:4,points:[130,130,140,140],attributes:[]});
    ui.api.ops.cur.selected.add('r1');ui.element('ops-override-reason').value='giữ thêm';
    await assert.rejects(()=>ui.element('ops-apply').handlers.click(),/hết hiệu lực/);
    assert.equal(ui.patches.length,1);assert.ok(ui.element('ops-op').textContent.includes('hết hiệu lực'));
    ui=setup();await ui.show(decision());await ui.api.opsApply();created(ui)[0].points[0]=5;
    await ui.show(decision());ui.api.ops.cur.selected.add('r1');ui.element('ops-override-reason').value='giữ thêm';
    await assert.rejects(()=>ui.api.opsApply(),/bị sửa/);assert.equal(ui.patches.length,1);

    // A lost response remains blocked; new selection never resends the uncertain write.
    ui=setup({timeoutAfterWrite:true});await ui.show(decision());await ui.api.opsApply();
    ui.api.ops.cur.selected.add('r1');ui.element('ops-override-reason').value='giữ thêm';
    await assert.rejects(()=>ui.element('ops-apply').handlers.click(),/chưa xác minh/);assert.equal(ui.patches.length,1);

    // Full sends every sendable box of the draft
    ui = setup();
    const full = decision({route: 'Full'});
    await ui.show(full);
    await ui.api.opsApply();
    assert.equal(created(ui).length, 4);

    // Stale snapshot: annotation changed after scoring -> refused, nothing written
    ui = setup();
    await ui.show(decision());
    ui.ann.shapes.push({id: 6, type: 'rectangle', frame: 0, label_id: 4, points: [1, 1, 5, 5], attributes: []});
    await assert.rejects(() => ui.api.opsApply(), /hết hiệu lực/);
    assert.equal(ui.patches.length, 0); assert.equal(ui.logs.length, 0);

    // Duplicate with an existing box (IoU >= 0.9) -> refused
    ui = setup();
    ui.ann.shapes.push({id: 7, type: 'rectangle', frame: 0, label_id: 4, points: [0, 10, 20, 40], attributes: []});
    await ui.show(decision());
    await assert.rejects(() => ui.api.opsApply(), /trùng/);
    assert.equal(ui.patches.length, 0);

    // Cancel at the confirmation dialog -> nothing written, nothing logged
    ui = setup({confirmAnswer: false});
    await ui.show(decision());
    await ui.api.opsApply();
    assert.equal(ui.patches.length, 0); assert.equal(ui.logs.length, 0);

    // Double click: the second call is skipped while the first runs -> one PATCH
    ui = setup();
    await ui.show(decision());
    await Promise.all([ui.sandbox.exclusive(ui.api.opsApply), ui.sandbox.exclusive(ui.api.opsApply)]);
    assert.equal(ui.patches.length, 1); assert.equal(created(ui).length, 2);

    // Lost response after the write: phase unknown, no second PATCH; recheck reconciles by reading back
    ui = setup({timeoutAfterWrite: true});
    await ui.show(decision());
    await ui.api.opsApply();
    assert.equal(ui.api.opsJournal().phase, 'unknown');
    await assert.rejects(() => ui.api.opsApply(), /chưa xác minh/);
    await ui.api.opsVerify(ui.api.opsJournal());
    assert.equal(ui.api.opsJournal().phase, 'done');
    assert.equal(ui.patches.length, 1, 'reconcile never resends the PATCH');

    // Rejected by CVAT: failed, nothing created
    ui = setup({reject: 400});
    await ui.show(decision());
    await ui.api.opsApply();
    assert.equal(ui.api.opsJournal().phase, 'failed'); assert.equal(created(ui).length, 0);

    // Unscored prediction: only Manual is selectable
    ui = setup();
    await ui.show(decision({route: 'Manual', blocked: true}));
    const opts = Object.fromEntries(ui.element('ops-route').options.map(o => [o.value, o.disabled]));
    assert.deepEqual(opts, {Full: true, Hybrid: true, Manual: false});

    // Prediction exists but scorer blocked: boxes kept and shown as CHƯA CHẤM, 0 sent, never "Đã chấm", no 0/0 metrics
    ui = setup();
    const blockedStages = {input: {status: 'ok', message: 'ok'}, prelabel: {status: 'ok', message: 'Detector đã chạy: 4 detection.'},
        scoring: {status: 'blocked', message: 'Có prediction nhưng chưa chấm được: thiếu báo cáo đối chiếu'},
        routing: {status: 'blocked', message: 'Chỉ cho phép Manual'}};
    await ui.show(decision({route: 'Manual', blocked: true}), 0, {stages: blockedStages, outcome: 'PREDICTION_UNSCORED'});
    const stagesText = ui.element('ops-stages').textContent;
    assert.ok(stagesText.includes('CHƯA CHẤM ĐƯỢC') && !stagesText.includes('Đã chấm'));
    assert.ok(ui.element('ops-badge').textContent.includes('chưa chấm được'));
    assert.ok(ui.element('ops-metrics').textContent.startsWith('Chưa đánh giá'), 'no 0/0 or effort shown as a result');
    assert.ok(!ui.element('ops-metrics').textContent.includes('0/0'));
    assert.ok(ui.element('ops-boxes').textContent.includes('Chưa có điểm'), 'unscored predictions are still listed');
    assert.equal(ui.element('ops-boxes').children.length, 4);
    assert.ok(ui.element('ops-counts').textContent.includes('gửi 0 box'));
    ui.api.ops.cur.route = 'Hybrid';   // even forced through state, writing is refused
    await assert.rejects(() => ui.api.opsApply(), /chưa chấm được/);
    assert.equal(ui.patches.length, 0);

    // Detector did not run (guard): distinct message, never "0 detection"
    ui = setup();
    const notRun = {input: {status: 'ok', message: 'ok'}, prelabel: {status: 'not_run', message: 'Chưa tạo pre-label: thiếu weights', fix: 'Chép checkpoint'},
        scoring: {status: 'not_run', message: 'Chưa chấm vì chưa có pre-label.'}, routing: {status: 'blocked', message: 'Chỉ Manual'}};
    const empty = decision({route: 'Manual', blocked: true}); empty.boxes = []; empty.draft = {Full: [], Hybrid: [], Manual: []};
    await ui.show(empty, 0, {stages: notRun, outcome: 'PRELABEL_NOT_RUN'});
    const t = ui.element('ops-stages').textContent;
    assert.ok(t.includes('Chưa tạo pre-label') && t.includes('KHÔNG phải ảnh có 0 detection') && t.includes('Cách khắc phục'));

    // Frames do not mix: the shapes written carry the frame of the shown snapshot
    ui = setup();
    await ui.show(decision(), 0);
    await ui.show(decision(), 1);
    await ui.api.opsApply();
    assert.ok(created(ui).every(s => s.frame === 1));
    assert.ok(ui.logs.every(l => l.frame === 1));

    // A label missing from the Job cannot be sent silently
    ui = setup();
    ui.sandbox.state.labels = [{id: 4, name: 'car', attributes: []}];
    await ui.show(decision({route: 'Full'}));
    await assert.rejects(() => ui.api.opsApply(), /không có nhãn/);
    assert.equal(ui.patches.length, 0);

    // All three modes display the same total-unit policy and ignore the contradictory legacy CLC proxy.
    ui = setup();
    const totalLabel = (level, total) => ({schema_version:'m31.effort.total_units_label.v1',status:'available',
        metric:'total_edit_units',level,total_edit_units:total,thresholds:{t50:5,t85:10},validated:false});
    for (const method of ['clc', 'annotation', 'reference']) {
        const d = decision({route:'Manual'});
        d.route_proxy.effort_proxy = 'high';
        for (const [level,text,total] of [['low','Thấp',4],['medium','Vừa',8],['high','Cao',12]]) {
            d.effort_label = totalLabel(level,total);
            d.estimates.values.total_edit_units = total;
            await ui.show(d,0,{scoring_method:method});
            const cards = ui.element('ops-scorecards').textContent;
            assert.ok(cards.includes(`Công sửa (proxy): ${text}`));
            assert.ok(cards.includes(`Theo tổng ≈ ${total.toFixed(1)} thao tác`));
            assert.ok(cards.includes('Ngưỡng chung: Thấp < 5.000; Cao ≥ 10.000'));
            assert.ok(cards.includes('Mọi mức vẫn cần review'));
            assert.ok(!cards.includes('expected_fp') && !cards.includes('box đối chứng ='));
        }
        d.effort_label.status = 'unavailable';
        d.effort_label.reason = 'Chưa đủ bốn thành phần';
        await ui.show(d, 0, {scoring_method:method});
        assert.ok(ui.element('ops-scorecards').textContent.includes('Công sửa (proxy): Chưa có'));
        assert.ok(ui.element('ops-scorecards').textContent.includes('Chưa đủ bốn thành phần'));
        delete d.effort_label;
        await ui.show(d,0,{scoring_method:method});
        assert.ok(ui.element('ops-scorecards').textContent.includes('Công sửa (proxy): Chưa có'), 'never use legacy CLC proxy as fallback');
    }
    for (const options of [{}, {level:'low'}, {effortLabel:totalLabel('low',4), empty:true},
        {effortLabel:totalLabel('low',4), available:false}, {effortLabel:totalLabel('high',12), stale:true}]) {
        ui.sandbox.effortOptions = options;
        ui.element('effort-test').replaceChildren();
        vm.runInContext("appendEffortLabel(element('effort-test'), effortOptions)", ui.context);
        assert.ok(ui.element('effort-test').textContent.includes('Công sửa (proxy): Chưa có'));
    }
    // PAL5-only generation is explicitly reviewable, but never presented as a scored recommendation.
    ui=setup();
    const generated=decision({blocked:true});
    generated.unscored_send_allowed=true;
    generated.allowed_routes={Full:true,Hybrid:true,Manual:true};
    await ui.show(generated,0,{prelabel_pipeline:'pal5_prelabel',scoring_method:'annotation',
        outcome:'PAL5_PRELABEL_READY',stages:{scoring:{status:'not_applicable',message:'Chỉ tạo nhãn'}}});
    assert.equal(ui.api.ops.cur.route,'Full');
    assert.equal(ui.element('ops-scorecards').hidden,true);
    assert.ok(ui.element('ops-scoring-method').textContent.includes('PAL5 tạo pre-label'));
    assert.ok(!ui.element('ops-route').options.find(o=>o.value==='Full').disabled);
    assert.equal(ui.patches.length,0,'showing a draft never writes');
    await ui.api.opsApply();
    assert.equal(ui.patches.length,1,'only the existing confirmation/log/apply path writes mocked CVAT');
    console.log('PASS: backend effort labels, PAL5 prelabel-only confirmed apply, missing/empty/stale label guards and undo (mock CVAT only)');
})().catch(e => { console.error(e); process.exitCode = 1; });
