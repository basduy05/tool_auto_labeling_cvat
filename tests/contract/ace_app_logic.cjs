// Standalone ACE Review logic (web_client/ace_app/app.js) + shared status texts. No DOM, no server.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const ctx = vm.createContext({console, JSON, Math, Number, Set, Map, Object, Array, String});
vm.runInContext(fs.readFileSync('web_client/src/shared/ace-status.js.part', 'utf8') +
    '\n;globalThis.S = {ACE_OUTCOME_VI, aceIsScored, aceOutcomeText, aceStageLines, acePreflightLines, aceCapabilityText, aceBoxTag, aceBoxPercent, aceEffortLines, aceRouteWhy, aceRouteBadge};', ctx);
vm.runInContext(fs.readFileSync('web_client/ace_app/app.js', 'utf8'), ctx);
const L = ctx.aceAppLogic, S = ctx.S;
const pendingMissing = {classes:['car'], n_missing_candidates:1, missing_classes:['rider'], before_tool:{metrics:{add_boxes:{value:0}}}};
assert.equal(L.matchesSuggestion(pendingMissing,'__missing','rider'),true);
assert.equal(L.matchesSuggestion(pendingMissing,'__missing','car'),false);
assert.equal(L.matchesSuggestion(pendingMissing,'','rider'),true);
assert.equal(L.matchesSuggestion(undefined,'__missing',''),false);
// Priority must use complete original effort, with unknowns last and stable ties.
const priorityRow=(id,total,status='available')=>({image_id:id,file_name:id+'.jpg',sources:{annotation:{scored:true,
    before_tool:{metrics:{total_edit_units:{value:total,status}},quality_score:total}}}});
const priority=[priorityRow('unknown',null),priorityRow('z',8),priorityRow('a',8),priorityRow('partial',99,'partial'),priorityRow('zero',0)];
assert.equal(L.ordered(priority,'annotation').map(i=>i.image_id).join(','),'a,z,zero,partial,unknown');
assert.equal(priority[0].image_id,'unknown','Sorting must not mutate the source collection');
assert.equal(L.effort(priorityRow('partial',99,'partial').sources.annotation),null,'Partial estimates cannot rank as complete effort');
const same = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));   // values cross the vm realm

const codes = {keep: ['high_p_tp'], review: ['mid_p_tp'], exclude: ['low_p_tp']};
const box = (id, decision, p, xyxy, extra = []) => ({box_id: id, class_name: 'car', xyxy, p_tp: p, conf: .9, decision,
    reason_codes: extra.includes('invalid_geometry') ? extra : (p == null ? ['no_score'] : [...(codes[decision] || []), ...extra])});
const dec = (over = {}) => ({route: 'Hybrid', auto_blocked: false, allowed_routes: {Full: true, Hybrid: true, Manual: true},
    boxes: [box('k', 'keep', .95, [0, 0, 10, 10]), box('r', 'review', .6, [20, 0, 30, 10]), box('x', 'exclude', .2, [40, 0, 50, 10]),
        box('g', 'exclude', null, [60, 10, 55, 5], ['invalid_geometry'])],
    draft: {Full: ['k', 'r', 'x'], Hybrid: ['k'], Manual: []},
    image: {quality_score: 80, keep_fraction: .25, n_keep: 1, n_boxes: 4},
    estimates: {status: 'available', values: {total_edit_units: 3, add_boxes: 1, delete_boxes: 1, edited_boxes: 1}, component_status: {}}, ...over});
const blocked = over => dec({route: null, auto_blocked: true, allowed_routes: {Full: false, Hybrid: false, Manual: true},
    boxes: [box('k', 'review', null, [0, 0, 10, 10]), box('r', 'review', null, [20, 0, 30, 10])], draft: {Full: ['k', 'r'], Hybrid: [], Manual: []}, ...over});
const draftOf = (route, sel = [], extra = {}) => ({route, selected: new Set(sel), edits: {}, reason: '', ...extra});

// selection: Hybrid limited to sendable; Manual / no route / disallowed route send nothing
let d = dec();
same([...L.sentIds(d, draftOf('Hybrid', ['k', 'r', 'g', 'zzz']))].sort(), ['k', 'r']);
assert.equal(L.sentIds(d, draftOf('Manual', ['k'])).size, 0);
assert.equal(L.sentIds(d, draftOf(null, ['k'])).size, 0);
same([...L.sentIds(d, draftOf('Full'))].sort(), ['k', 'r', 'x']);
assert.equal(L.sentIds(blocked(), draftOf('Hybrid', ['k'])).size, 0, 'unscored detector prediction is never sent');
// the user's own unscored annotation may be sent by hand (allowed by the server) but needs a reason
const own = blocked({allowed_routes: {Full: true, Hybrid: true, Manual: true}, unscored_send_allowed: true});
assert.equal(L.sentIds(own, draftOf('Hybrid', ['k'])).size, 1);
assert.equal(L.isOverride(own, draftOf('Hybrid', ['k'])), false);
assert.equal(L.needsReason(own, draftOf('Hybrid', ['k'])), true);
assert.equal(L.needsReason(own, draftOf('Manual')), false);
assert.equal(L.isOverride(d, draftOf('Hybrid', ['k', 'r'])), true);
assert.equal(L.isOverride(d, draftOf('Hybrid', ['k'])), false);

// Full: leaving one box out turns the draft into Hybrid; Hybrid emptied suggests Manual
let dr = draftOf('Full');
L.toggle(d, dr, 'r');
assert.equal(dr.route, 'Hybrid'); same([...L.sentIds(d, dr)].sort(), ['k', 'x']);
assert.ok(dr.notice.includes('chuyển sang Hybrid') && dr.dirty);
dr = draftOf('Hybrid', ['k']); L.toggle(d, dr, 'k');
assert.ok(dr.notice.includes('Manual') && L.sentIds(d, dr).size === 0);
assert.throws(() => L.toggle(d, draftOf('Manual'), 'k'));
assert.throws(() => L.toggle(d, draftOf('Hybrid', []), 'g'), 'invalid box cannot be kept');
// back to Hybrid from Manual: the policy kept set again
dr = draftOf('Manual'); L.setRoute(d, dr, 'Hybrid'); same([...L.sentIds(d, dr)], ['k']);

// draft body: Hybrid selection list; edits only kept for boxes actually sent
dr = {route: 'Hybrid', selected: new Set(['k']), edits: {k: {class_name: 'truck'}, r: {class_name: 'bus'}}, reason: 'lý do'};
const body = L.draftBody({decision: d, result_id: 'R1'}, dr, 'detector');
same(body.selected_box_ids, ['k']); same(Object.keys(body.edits), ['k']); assert.equal(body.result_id, 'R1');

// overlay, draft view: words + score/100, edited coords used, invalid shown as error
dr = {route: 'Hybrid', selected: new Set(['k']), edits: {k: {xyxy: [1, 1, 9, 9]}}};
const ov = L.overlayItems({}, 'detector', 'draft', {decision: d}, dr);
const byId = Object.fromEntries(ov.map(o => [o.box_id, o]));
assert.equal(byId.k.tag, 'GIỮ (đã sửa) · car · 95/100'); same(byId.k.xyxy, [1, 1, 9, 9]); assert.equal(byId.k.kind, 'send');
assert.ok(byId.k.title.includes('không còn hợp lệ'));
assert.equal(byId.r.tag, 'CẦN KIỂM TRA (chưa dùng) · car · 60/100'); assert.equal(byId.x.tag, 'KHÔNG DÙNG · car · 20/100');
assert.equal(byId.g.kind, 'bad'); assert.ok(byId.g.tag.includes('chưa có điểm') && !byId.g.tag.includes('0/100'));
// Manual: preview has no box unless "Xem nhãn gốc"
assert.equal(L.overlayItems({}, 'detector', 'draft', {decision: d}, draftOf('Manual')).length, 0);
const shown = L.overlayItems({}, 'detector', 'draft', {decision: d}, draftOf('Manual', [], {showOriginal: true}));
assert.equal(shown.length, 4); assert.ok(shown.every(o => o.tag.startsWith('GỐC (không dùng)')));
// no recommendation: boxes drawn as CHƯA CÓ ĐIỂM, never a score
const ovb = L.overlayItems({}, 'detector', 'draft', {decision: blocked()}, draftOf(null));
assert.ok(ovb.length === 2 && ovb.every(o => o.tag.startsWith('CHƯA CÓ ĐIỂM') && o.tag.endsWith('chưa có điểm')));
// original view of an uploaded annotation keeps the user's boxes, flags issues
const item = {annotation_original: {boxes: [{box_id: 'a0', xyxy: [1, 2, 3, 4], label_raw: 'car', confidence: null, issues: []},
    {box_id: 'a1', xyxy: [5, 5, 2, 9], label_raw: 'unicorn', issues: ['unsupported_class', 'invalid_geometry']}]}};
const ovo = L.overlayItems(item, 'annotation', 'original', null, null);
const labelsOnlyOverlay = L.overlayItems({}, 'detector', 'original', {scoring_method:'annotation',
    prediction:[{class_name:'car',xyxy:[1,2,3,4]}]}, null);
assert.equal(labelsOnlyOverlay[0].title,'car · nhãn gốc');
same(ovo.map(o => o.tag), ['GỐC · car', 'LỖI: unsupported_class, invalid_geometry · unicorn']);
same(ovo[0].xyxy, [1, 2, 3, 4]);

// overlay coordinates are percentages of the original image size (zoom/resize safe)
same(S.aceBoxPercent([128, 72, 256, 144], 1280, 720), {left: 10, top: 10, width: 10, height: 10});

// box line: score/100 + verdict + plain reason; unscored -> "Chưa có điểm", no score-based reason
assert.equal(L.boxLine(d, d.boxes[0]), 'car · Điểm đánh giá: 95/100 · Nên giữ (điểm cao)');
assert.equal(L.boxLine(d, d.boxes[1]), 'car · Điểm đánh giá: 60/100 · Cần kiểm tra (điểm ở mức chưa chắc)');
assert.equal(L.boxLine(blocked(), blocked().boxes[0]), 'car · Chưa có điểm');

// counts / metrics: unscored never shows 0/0
assert.ok(L.metricsText({stages: {scoring: {status: 'blocked'}}, decision: dec()}).startsWith('Chưa đánh giá'));
assert.ok(!L.metricsText({stages: {scoring: {status: 'unsupported'}}, decision: dec()}).includes('0/0'));
assert.ok(L.metricsText({stages: {scoring: {status: 'ok'}}, decision: dec()}).includes('1/4 box nên giữ'));
assert.ok(L.countsText({decision: blocked()}, draftOf(null)).startsWith('Chưa chọn tuyến'));
assert.ok(L.countsText({decision: d}, draftOf('Manual')).includes('dùng 0 box'));
assert.ok(L.countsText({decision: d}, draftOf('Hybrid', ['k'])).includes('sẽ dùng 1 box · không dùng 3 box'));
// server draft: no recommendation -> no route chosen
assert.equal(L.draftFromServer({decision: blocked(), draft: {route: null, saved: false}}).route, null);
assert.equal(L.draftFromServer({decision: d, draft: {route: 'Manual', saved: true}}).route, 'Manual');

// shared texts: no recommendation is not a Manual verdict; effort never 0 for a missing part
assert.equal(S.aceRouteBadge(blocked()), 'Chưa có đề xuất tự động');
const eff = S.aceEffortLines({values: {delete_boxes: 1, edited_boxes: null, add_boxes: 2, total_edit_units: 3}, component_status: {edited_boxes: 'unavailable'}});
assert.equal(eff.lines[1], 'Dự kiến sửa: chưa ước lượng được');
assert.equal(eff.lines[3], 'Tổng khoảng 3 đơn vị sửa');
assert.ok(S.aceRouteWhy(dec({reasons: [{code: 'HYBRID_OK'}, {code: 'ADD_HIGH'}]})).includes('bỏ sót'));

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
// Reference IoU is displayed as such, never as a CLC probability or confidence.
const refBox = {...box('a0', 'keep', null, [1, 2, 3, 4]), box_score: .92,
    score_kind: 'reference_agreement', reason_codes: ['high_reference_score', 'reference_match']};
const refDec = dec({scorer: {score_kind: 'reference_agreement'}, boxes: [refBox],
    draft: {Full: ['a0'], Hybrid: ['a0'], Manual: []}});
assert.ok(L.boxLine(refDec, refBox).includes('Khớp model: 92/100'));
assert.ok(!L.boxLine(refDec, refBox).includes('Chưa có điểm'));
const refOverlay = L.overlayItems(item, 'annotation', 'original', {decision: refDec}, null);
assert.ok(refOverlay[0].tag.includes('92/100'));
same(refOverlay[0].xyxy, item.annotation_original.boxes[0].xyxy);
const proxyEffort = S.aceEffortLines({...dec().estimates, estimation_kind: 'reference_edit_proxy'});
assert.ok(proxyEffort.lines[0].startsWith('Đối chiếu gợi ý'));
assert.ok(proxyEffort.basis.includes('không phải công sửa đã đo'));
assert.ok(S.aceOutcomeText({outcome: 'ANNOTATION_REVIEWED'}).includes('không đồng nghĩa nhãn đúng'));
console.log('PASS: standalone ACE Review logic including reference-agreement scores, original geometry, proxy effort and existing CLC compatibility');
// Web review: candidate-only Hybrid and unresolved repairs cannot be silently accepted.
const webDecision=dec({boxes:[{...refBox,box_id:'repair',requires_edit_review:true,suggested_action:'relabel',
    class_name:'truck',suggested_edit:{class_name:'car',xyxy:[1,2,3,4]}}],draft:{Full:['repair'],Hybrid:['repair'],Manual:[]}});
const webResult={result_id:'r',decision:webDecision,missing_candidates:[{candidate_id:'missing-1'}]};
const webDraft=L.draftFromServer(webResult);
same(L.pendingRepairs(webResult,webDraft),['repair']);
webDraft.edits.repair={class_name:'car'};same(L.pendingRepairs(webResult,webDraft),[]);
webDraft.edits={};webDraft.reviewedOriginal.add('repair');same(L.pendingRepairs(webResult,webDraft),[]);
webDraft.selected.clear();webDraft.addedIds.add('missing-1');webDraft.addedIds.add('not-current');
same(L.candidateIds(webResult,webDraft),['missing-1']);
const webBody=L.draftBody(webResult,webDraft,'annotation');
same(webBody.added_candidate_ids,['missing-1']);same(webBody.reviewed_original_ids,[]);
L.setRoute(webDecision,webDraft,'Manual');same(L.candidateIds(webResult,webDraft),[]);
assert.equal(webDraft.addedIds.size,0);
// Adding a missing region must preserve the CURRENT draft, never resurrect hidden defaults.
const manualResult={...webResult,decision:{...webDecision,route:'Manual'},draft:{route:'Manual',saved:true}};
const manualDraft=L.draftFromServer(manualResult);
same([...manualDraft.selected],[]);
L.toggleCandidate(manualResult,manualDraft,'missing-1');
assert.equal(manualDraft.route,'Hybrid');same([...L.sentIds(manualResult.decision,manualDraft)],[]);
same(L.pendingRepairs(manualResult,manualDraft),[]);
assert.equal(L.saveIssue(manualResult,manualDraft).kind,'reason');
manualDraft.reason='Đã xem và chọn thêm vùng nghi thiếu.';assert.equal(L.saveIssue(manualResult,manualDraft),null);
L.toggleCandidate(manualResult,manualDraft,'missing-1');assert.equal(L.saveIssue(manualResult,manualDraft).kind,'empty');
assert.throws(()=>L.toggleCandidate(manualResult,manualDraft,'stale-candidate'));
const fullDraft=L.draftFromServer({decision:d,draft:{route:'Full',saved:true}});
L.toggleCandidate({decision:d,missing_candidates:[{candidate_id:'new'}]},fullDraft,'new');
same([...L.sentIds(d,fullDraft)].sort(),['k','r','x']);
const hybridDraft=L.draftFromServer(webResult);L.toggleCandidate(webResult,hybridDraft,'missing-1');
same([...hybridDraft.selected],['repair']);assert.equal(L.saveIssue(webResult,hybridDraft).kind,'repairs');
hybridDraft.edits.repair={class_name:'car'};assert.equal(L.saveIssue(webResult,hybridDraft),null);
console.log('PASS: missing-region selection preserves Manual/Full/Hybrid drafts and save validation remains explicit');

const flagBoxes = [
    {box_id:'ok', decision:'keep', suggested_action:'keep'},
    {box_id:'mismatch', decision:'keep', suggested_action:'review_delete'},
    {box_id:'repair', decision:'review', suggested_action:'relabel', requires_edit_review:true, class_name:'truck'},
    {box_id:'unsupported', decision:'keep', assessment_supported:false},
];
const flagDecision = {boxes:flagBoxes, route:'Hybrid', allowed_routes:{Full:true,Hybrid:true},
    draft:{Full:['ok','mismatch','repair'], Hybrid:['ok','repair']}};
const flagResult = {decision:flagDecision};
const flagDraft = L.draftFromServer(flagResult);
const flagged = (filter='__flagged') => L.reviewBoxItems(flagResult,flagDraft,filter)
    .filter(item=>item.matches).map(item=>item.box.box_id);
same(flagged(),['mismatch','repair','unsupported']);
same(flagged('__kept'),['ok','repair']);
same(flagged('__excluded'),['mismatch','unsupported']);
flagDraft.boxChoices.set('mismatch','remove');
flagDraft.boxChoices.set('repair','keep');
same(flagged(),['repair','unsupported']);
flagDraft.edits.repair={class_name:'car'};
same(flagged(),['unsupported']);
flagDraft.saved=true;
same(flagged(),[]);
console.log('PASS: box filters separate unresolved model warnings from explicit review and draft membership');

// A small bus or truck can merit a second look without overriding a Qwen KEEP or the user's draft.
const vehicle = (name,side) => ({box_id:name+side,class_name:name,xyxy:[12,5,49,5+side],
    verdict:'KEEP',decision:'keep',suggested_action:'keep'});
const vehicles=[vehicle('truck',48),vehicle('bus',64),vehicle('truck',65),vehicle('car',48)];
const ids=vehicles.map(b=>b.box_id);
const scene={scoring_method:'vlm',vlm_profile:'openrouter_38_flash_alibaba',
    decision:{...flagDecision,boxes:vehicles,draft:{Full:ids,Hybrid:ids}}};
const inspection=L.draftFromServer(scene);
const reminders=(r=scene)=>L.reviewBoxItems(r,inspection,'__flagged').filter(i=>i.matches).map(i=>i.box.box_id);
const tones=()=>L.overlayItems({},'annotation','draft',scene,inspection).map(item=>item.kind);
const before=JSON.stringify(L.draftBody(scene,inspection,'annotation'));
same(reminders(),['truck48','bus64']);
same(tones(),['review','review','send','send']);
same(reminders({...scene,scoring_method:'annotation'}),[]);
same(reminders({...scene,vlm_profile:'local_4b'}),[]);
assert.equal(JSON.stringify(L.draftBody(scene,inspection,'annotation')),before);
assert.equal(L.saveIssue(scene,inspection),null);
inspection.edits.truck48={xyxy:[12,6,49,53]};
same(reminders(),['truck48','bus64']);
inspection.edits.truck48.class_name='bus';
inspection.boxChoices.set('bus64','keep');
same(reminders(),[]);
same(tones(),['send','send','send','send']);
assert.equal(vehicles[0].class_name,'truck');
assert.equal(vehicles[0].verdict,'KEEP');
console.log('PASS: small Qwen bus/truck reminders leave model decisions and draft membership intact');

const gradedTruck={...vehicle('truck',48),score_kind:'vlm_box_quality_v1',box_score:0.29,
    verdict:'RELABEL',decision:'review',requires_edit_review:true,suggested_action:'relabel',
    suggested_edit:{class_name:'bus',xyxy:[12,5,49,53]},evidence:'Có cửa sổ khoang khách'};
const gradedScene={...scene,decision:{...scene.decision,boxes:[gradedTruck]}};
const gradeDraft=L.draftFromServer(gradedScene);
const gradeOverlay=()=>L.overlayItems({},'annotation','draft',gradedScene,gradeDraft)[0];
assert.equal(L.boxScoreLabel(gradedTruck),'29/100');
assert.equal(L.boxScoreLabel({...gradedTruck,box_score:0}),'0/100');
assert.equal(L.boxScoreLabel({...gradedTruck,box_score:null}),'Chưa có điểm');
assert.equal(L.boxScoreLabel(vehicles[0]),'KEEP');
assert.equal(gradeOverlay().kind,'review');
assert.match(gradeOverlay().tag,/truck · 29\/100/);
assert.match(gradeOverlay().title,/RELABEL.*cửa sổ/);
assert.equal(L.saveIssue(gradedScene,gradeDraft).kind,'repairs');
gradeDraft.edits.truck48={class_name:'bus'};
assert.match(gradeOverlay().tag,/bus · chưa chấm lại/);
assert.equal(L.saveIssue(gradedScene,gradeDraft),null);
assert.equal(gradedTruck.class_name,'truck');
console.log('PASS: Qwen original grades, missing scores and reviewed draft edits stay separate');
