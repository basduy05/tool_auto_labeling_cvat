// Standalone app logic (web_client/ace_app/app.js) + shared status texts. No DOM, no server.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const ctx = vm.createContext({console, JSON, Math, Number, Set, Map, Object, Array, String});
vm.runInContext(fs.readFileSync('web_client/src/shared/ace-status.js.part', 'utf8') +
    '\n;globalThis.S = {ACE_OUTCOME_VI, aceIsScored, aceOutcomeText, aceStageLines, acePreflightLines, aceCapabilityText, aceBoxTag, aceBoxPercent};', ctx);
vm.runInContext(fs.readFileSync('web_client/ace_app/app.js', 'utf8'), ctx);
const L = ctx.aceAppLogic, S = ctx.S;
const same = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));   // values cross the vm realm

const box = (id, decision, p, xyxy, codes = []) => ({box_id: id, class_name: 'car', xyxy, p_tp: p, conf: .9, decision, reason_codes: codes});
const dec = (over = {}) => ({route: 'Hybrid', auto_blocked: false, allowed_routes: {Full: true, Hybrid: true, Manual: true},
    boxes: [box('k', 'keep', .95, [0, 0, 10, 10]), box('r', 'review', .6, [20, 0, 30, 10]), box('x', 'exclude', .2, [40, 0, 50, 10]),
        box('g', 'exclude', .9, [60, 10, 55, 5], ['invalid_geometry'])],
    draft: {Full: ['k', 'r', 'x'], Hybrid: ['k'], Manual: []},
    image: {quality_score: 80, keep_fraction: .25, keep_fraction_label: 'Tỷ lệ box đạt ngưỡng giữ', n_keep: 1, n_boxes: 4},
    estimates: {label: 'Công sửa ước lượng trên pre-label gốc', status: 'available', values: {total_edit_units: 3, add_boxes: 1}}, ...over});
const scoredStages = {scoring: {status: 'ok', message: 'ok'}};

// selection: Hybrid limited to sendable; blocked/Manual send nothing
let d = dec();
let draft = {route: 'Hybrid', selected: new Set(['k', 'r', 'g', 'zzz']), edits: {}, reason: ''};
same([...L.sentIds(d, draft)].sort(), ['k', 'r'], 'invalid-geometry box and unknown ids are never sent');
assert.equal(L.sentIds(d, {...draft, route: 'Manual'}).size, 0);
same([...L.sentIds(d, {...draft, route: 'Full'})].sort(), ['k', 'r', 'x']);
assert.equal(L.sentIds(dec({auto_blocked: true}), {...draft, route: 'Hybrid'}).size, 0);
assert.equal(L.isOverride(d, draft), true);
assert.equal(L.isOverride(d, {route: 'Hybrid', selected: new Set(['k'])}), false);

// draft body: Hybrid selection list; edits only kept for boxes actually sent
draft = {route: 'Hybrid', selected: new Set(['k']), edits: {k: {class_name: 'truck'}, r: {class_name: 'bus'}}, reason: 'lý do'};
const body = L.draftBody({decision: d, result_id: 'R1'}, draft, 'detector');
same(body.selected_box_ids, ['k']); same(Object.keys(body.edits), ['k']); assert.equal(body.result_id, 'R1');

// overlay, draft view: words not only colours; edited coords used; invalid shown as error
draft = {route: 'Hybrid', selected: new Set(['k']), edits: {k: {xyxy: [1, 1, 9, 9]}}};
const ov = L.overlayItems({}, 'detector', 'draft', {decision: d}, draft);
const byId = Object.fromEntries(ov.map(o => [o.box_id, o]));
assert.equal(byId.k.tag, 'GỬI (đã sửa)'); same(byId.k.xyxy, [1, 1, 9, 9]); assert.equal(byId.k.kind, 'send');
assert.ok(byId.k.title.includes('không còn hợp lệ'));
assert.equal(byId.r.tag, 'XEM LẠI'); assert.equal(byId.x.tag, 'KHÔNG GỬI'); assert.equal(byId.g.kind, 'bad');
// blocked decision: predictions still drawn, as CHƯA CHẤM
const ovb = L.overlayItems({}, 'detector', 'draft', {decision: dec({auto_blocked: true})}, {route: 'Manual', selected: new Set(), edits: {}});
assert.equal(ovb.filter(o => o.tag === 'CHƯA CHẤM').length, 3);
// original view of an uploaded annotation keeps the user's boxes, flags issues
const item = {annotation_original: {boxes: [{box_id: 'a0', xyxy: [1, 2, 3, 4], label_raw: 'car', confidence: null, issues: []},
    {box_id: 'a1', xyxy: [5, 5, 2, 9], label_raw: 'unicorn', issues: ['unsupported_class', 'invalid_geometry']}]}};
const ovo = L.overlayItems(item, 'annotation', 'original', null, null);
same(ovo.map(o => o.tag), ['GỐC', 'LỖI: unsupported_class, invalid_geometry']);
same(ovo[0].xyxy, [1, 2, 3, 4]);

// overlay coordinates are percentages of the original image size (zoom/resize safe)
same(S.aceBoxPercent([128, 72, 256, 144], 1280, 720), {left: 10, top: 10, width: 10, height: 10});

// metrics: unscored never shows 0/0 or effort numbers
assert.ok(L.metricsText({stages: {scoring: {status: 'blocked'}}, decision: dec()}).startsWith('Chưa đánh giá'));
assert.ok(!L.metricsText({stages: {scoring: {status: 'unsupported'}}, decision: dec()}).includes('0/0'));
assert.ok(L.metricsText({stages: scoredStages, decision: dec()}).includes('(1/4)'));
assert.ok(L.countsText({decision: dec({auto_blocked: true})}, {route: 'Manual', selected: new Set(), edits: {}}).includes('gửi 0 box'));
assert.ok(L.countsText({decision: d}, {route: 'Hybrid', selected: new Set(['k']), edits: {}}).includes('không trừ đi box bị loại'));

// status texts: HTTP 200 is not "scored"; each outcome has its own distinct text
assert.equal(S.aceIsScored({stages: {scoring: {status: 'blocked'}}}), false);
assert.equal(S.aceIsScored({stages: {scoring: {status: 'no_detection'}}}), true);
const texts = Object.values(S.ACE_OUTCOME_VI);
assert.equal(new Set(texts).size, texts.length);
for (const k of ['PREDICTION_UNSCORED', 'PRELABEL_NOT_RUN', 'ANNOTATION_UNSCORED', 'EMPTY_UNSCORED', 'TECHNICAL_ERROR'])
    assert.ok(!S.aceOutcomeText({outcome: k}).startsWith('Đã chấm'), k);
assert.ok(S.aceOutcomeText({outcome: 'PRELABEL_NOT_RUN'}).includes('KHÔNG phải ảnh có 0 detection'));
const pf = {components: {detector: {status: 'ok', message: 'ok'}, extractor: {status: 'missing', message: 'Chưa có báo cáo', fix: 'chạy prenms_validate'},
    ops_policy: {status: 'missing', message: 'Thiếu file', fix: 'chạy ace_ops_policy'}}, capabilities: {prelabel: true, score: false, route_full_hybrid: false}};
const lines = S.acePreflightLines(pf);
assert.ok(lines[1].startsWith('✗') && lines[1].includes('chạy prenms_validate'));
assert.equal(S.aceCapabilityText(pf), 'Chỉ tạo được pre-label để xem; chưa chấm được nên chỉ cho Manual.');
console.log('PASS: standalone app logic (selection, override, draft body, overlay tags/coords, unscored metrics, distinct outcomes, preflight)');
