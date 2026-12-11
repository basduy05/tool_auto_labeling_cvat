// Extension XML flow against fake backend/CVAT. No real server or browser writes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {setup, decision} = require('./ops_route_widget.cjs');

function xmlSetup(opts = {}) {
    const ui = setup(opts), requests = [], stored = new Map(), drafts = new Map(), storage = new Map();
    const s = {session_id: 'xml_' + 'a'.repeat(32), job_id: '7', profile: 'bdd10_round5', filename: 'mine.xml',scoring_method:opts.method || 'reference',
        note: 'Điểm đối chiếu không phải xác suất đúng.', frames: [
            {frame: 0, name: 'a.jpg', width: 100, height: 100, n_boxes: 4, processed: false},
            {frame: 1, name: 'b.jpg', width: 100, height: 100, n_boxes: 4, processed: false}]};
    const d = opts.reviewDecision || decision({route: 'Full'}); d.scorer = {score_kind: 'reference_agreement'};
    const baseline = frame => opts.efforts ? {metrics:{total_edit_units:{value:opts.efforts[frame],status:'available'}}} : undefined;
    d.boxes = d.boxes.map(b => ({...b, p_tp: null, box_score: b.box_score ?? b.p_tp, score_kind: 'reference_agreement'}));
    const oldBackend = ui.sandbox.backendJson;
    Object.assign(ui.sandbox, {
        localStorage: {getItem: k => storage.get(k) ?? null, setItem: (k,v) => storage.set(k,v)},
        Blob, Uint8Array, atob, structuredClone,
        backendJson: async (path, options = {}) => {
            if (path.includes('/ops/log')) return oldBackend(path, options);
            const body = options.body ? JSON.parse(options.body) : null;
            requests.push({path, method: options.method, body});
            if (path === '/m31/ace/xml') {s.annotation_source='xml';s.scoring_method=body.scoring_method;return structuredClone(s);}
            if (path === '/m31/ace/review/cvat') {s.annotation_source='cvat';s.scoring_method=body.scoring_method;return structuredClone(s);}
            if (path.endsWith('/frame')) {
                const currentDecision=structuredClone(d);
                currentDecision.scorer={score_kind:s.scoring_method==='clc'?'p_tp_clc':'reference_agreement'};
                for(const b of currentDecision.boxes){const score=b.box_score ?? b.p_tp;
                    if(s.scoring_method==='clc'){b.p_tp=score;b.score_kind='p_tp_clc';delete b.box_score;}
                    else {b.p_tp=null;b.box_score=score;b.score_kind='reference_agreement';}}
                const r = {frame: body.frame, image_name: body.name, image_width: 100, image_height: 100,
                    snapshot_id: 'abcdabcdabcdabc' + body.frame, xml_session_id: s.session_id, profile: s.profile,
                    annotation_source:s.annotation_source || 'xml',
                    scoring_method:s.scoring_method,
                    outcome: 'ANNOTATION_REVIEWED', stages: {scoring: {status:'ok', message:'Đối chiếu XML'}},
                    decision: currentDecision, before_tool:baseline(body.frame), missing_candidates:opts.candidates || [], draft: drafts.get(body.frame) || {route:d.route, saved:false}};
                stored.set(r.snapshot_id, body.frame); return r;
            }
            if (path.endsWith('/draft')) {
                if (body.route !== d.route && !body.override_reason) throw new Error('cần lý do');
                if (body.route==='Hybrid' && JSON.stringify(body.selected_box_ids)!==JSON.stringify(d.draft.Hybrid) && !body.override_reason) throw new Error('cần lý do');
                const selected = body.route === 'Manual' ? [] : body.route === 'Full' ? d.draft.Full : body.selected_box_ids;
                const dr = {...body, saved:true, draft_digest:'digest', sent_boxes:selected.map(id => ({...d.boxes.find(b => b.box_id === id), ...(body.edits?.[id] || {})})),
                    pending_edit_box_ids:ui.sandbox.xmlPending().map(b=>b.box_id), n_added:body.added_candidate_ids.length};
                dr.sent_boxes.push(...(opts.candidates || []).filter(c=>body.added_candidate_ids.includes(c.candidate_id)).map(c=>({...c, box_id:c.candidate_id})));
                drafts.set(stored.get(body.snapshot_id), dr); return dr;
            }
            return {...structuredClone(s), frames:s.frames.map(f => ({...f, before_tool:baseline(f.frame), draft:drafts.get(f.frame), processed:[...stored.values()].includes(f.frame)}))};
        },
    });
    vm.runInContext(fs.readFileSync('web_client/src/ui/xml-review.js.part', 'utf8') + `
        globalThis.xmlApi = {xmlUpload, xmlProcessAll, xmlOpenFrame, xmlResume, xmlSaveCurrentDraft, xmlReview, reviewStart, reviewSourceChanged, xmlOrderedFrames, xmlRenderList};`, ui.context);
    ui.element('xml-file').files = [{name:'mine.xml', size:100, text:async () => '<annotations>original XML</annotations>'}];
    const defaultMethod=ui.element('review-method').value;
    ui.element('review-method').value=opts.method || 'reference'; // legacy comparison cases opt in explicitly
    return {...ui, xml:ui.sandbox.xmlApi, requests, drafts, storage,defaultMethod};
}

(async () => {
    // Exact totals drive rank: equal effort levels still sort 8 before 4; partial/unknown values never become zero.
    const ranked=xmlSetup();
    const rows=[4,8,0,null,99,8,100].map((value,frame)=>({frame,name:`${frame}.jpg`,n_boxes:4,processed:frame!==6,
        before_tool:{metrics:{total_edit_units:{value,status:frame===4?'partial':value===null?'unavailable':'available'}}}}));
    ranked.xml.xmlReview.session={frames:rows};
    const originalOrder=JSON.stringify(rows);
    ranked.xml.xmlRenderList();
    assert.deepEqual(Array.from(ranked.xml.xmlOrderedFrames(),f=>f.frame),[1,5,0,2,3,4,6]);
    const buttons=ranked.element('xml-list').children.filter(n=>n.tag==='button');
    assert.deepEqual(buttons.map(n=>Number(n['data-frame'])),[1,5,0,2,3,4,6]);
    assert.ok(buttons[0].textContent.startsWith('#1') && buttons[0].textContent.includes('≈ 8.0'));
    assert.ok(buttons[5].textContent.includes('chưa đủ dữ liệu'));
    ranked.element('review-sort').value='frame';ranked.element('review-sort').handlers.change();
    assert.deepEqual(Array.from(ranked.xml.xmlOrderedFrames(),f=>f.frame),[0,1,2,3,4,5,6]);
    assert.equal(JSON.stringify(rows),originalOrder,'sorting keeps original frame identities/order and annotations');
    assert.equal(ranked.requests.length,0);assert.equal(ranked.patches.length,0);

    // Previous/next and position use the sorted list, including after changing the sort while viewing an image.
    const nav=xmlSetup({efforts:[4,8]});
    await nav.xml.xmlUpload();await nav.xml.xmlProcessAll();
    await nav.xml.xmlOpenFrame(nav.xml.xmlReview.session.frames[1]);
    assert.equal(nav.element('review-position').textContent,'Ảnh 1/2');
    assert.equal(nav.element('review-prev').disabled,true);assert.equal(nav.element('review-next').disabled,false);
    await nav.element('review-next').handlers.click();
    assert.equal(nav.api.ops.cur.frame,0);assert.equal(nav.element('review-position').textContent,'Ảnh 2/2');
    await nav.element('review-prev').handlers.click();
    assert.equal(nav.api.ops.cur.frame,1);
    nav.element('review-sort').value='frame';nav.element('review-sort').handlers.change();
    assert.equal(nav.element('review-position').textContent,'Ảnh 2/2');
    assert.equal(nav.patches.length,0,'sorting/navigation never writes CVAT');

    const audit=xmlSetup({method:'annotation'});await audit.xml.reviewStart('image');
    assert.equal(audit.defaultMethod,'annotation','Image-conditioned audit is the current default on both clients');
    assert.equal(audit.requests.find(r=>r.path==='/m31/ace/review/cvat').body.scoring_method,'annotation');
    assert.ok(audit.element('ops-scoring-method').textContent.includes('PAL5 — đánh giá bằng ảnh và nhãn'));
    assert.equal(audit.patches.length,0,'New mode only reads and scores, never auto-writes CVAT');
    const chosen=xmlSetup({method:'clc'});assert.equal(chosen.defaultMethod,'annotation');
    await chosen.xml.reviewStart('image');
    assert.ok(chosen.requests.find(r=>r.path==='/m31/ace/review/cvat').body.scoring_method==='clc');
    assert.ok(chosen.element('ops-scoring-method').textContent.includes('CLC theo kế hoạch'));
    assert.ok(!chosen.element('ops-validation').textContent.includes('Điểm đối chiếu'));
    const callsBefore=chosen.requests.length;
    chosen.element('review-method').value='reference';chosen.element('review-method').handlers.change();
    assert.equal(chosen.api.ops.cur,null);assert.equal(chosen.xml.xmlReview.session,null);
    assert.equal(chosen.requests.length,callsBefore,'changing a method only clears display, never auto-runs the alternative');
    await chosen.xml.reviewStart('image');assert.equal(chosen.api.ops.cur.scoringMethod,'reference');
    assert.ok(chosen.element('ops-scoring-method').textContent.includes('thử nghiệm'));
    chosen.element('review-method').value='clc';
    await assert.rejects(()=>chosen.xml.xmlSaveCurrentDraft(),/Cách chấm/);
    assert.equal(chosen.patches.length,0);
    // The two main inputs share the same frame scorer and review UI, and read original Job pixels.
    let cv=xmlSetup();await cv.xml.reviewStart('image');
    const sourceRequest=cv.requests.find(r=>r.path==='/m31/ace/review/cvat');
    assert.deepEqual(sourceRequest.body.annotations,cv.ann,'score the actual current annotations, never replace with S1');
    assert.deepEqual(sourceRequest.body.labels,cv.sandbox.state.labels);
    assert.ok(cv.requests.some(r=>r.path.endsWith('/frame')&&r.body.annotation_digest));
    assert.equal(cv.api.ops.cur.annotationSource,'cvat');
    assert.equal(cv.element('ops-apply').textContent,'Lưu lựa chọn review');
    assert.ok(cv.element('review-results-help').textContent==='' || !cv.element('review-results-help').textContent.includes('ghi nhãn'));
    cv.api.ops.cur.route='Manual';cv.element('ops-override-reason').value='review all';await cv.api.opsApply();
    assert.equal(cv.patches.length,0);assert.equal(cv.logs.length,0);
    assert.ok(cv.element('ops-op').textContent.includes('chưa xóa, thêm hoặc sửa'));
    cv.ann.shapes[0].points[0]++;await assert.rejects(()=>cv.api.opsApply(),/đã đổi/);
    let uploaded=xmlSetup();uploaded.element('review-source').value='xml';uploaded.xml.reviewSourceChanged();
    assert.equal(uploaded.element('review-upload').hidden,false);
    await uploaded.xml.reviewStart('image');
    assert.ok(uploaded.requests.some(r=>r.path==='/m31/ace/xml'&&r.body.xml_text));
    assert.ok(!uploaded.requests.some(r=>r.path==='/m31/ace/review/cvat'));
    assert.equal(uploaded.api.ops.cur.annotationSource,'xml');
    assert.deepEqual(JSON.parse(JSON.stringify(cv.api.ops.cur.decision)),JSON.parse(JSON.stringify(uploaded.api.ops.cur.decision)));
    assert.equal(uploaded.patches.length,0);
    // Missing regions: inspection is available even for Manual; nothing is selected/sent by preview.
    const missing={candidate_id:'reference:only',class_name:'car',xyxy:[65,60,85,90]};
    let inspect=xmlSetup({reviewDecision:decision({route:'Manual'}),candidates:[missing]});
    await inspect.xml.xmlUpload();await inspect.xml.xmlOpenFrame(inspect.xml.xmlReview.session.frames[0]);
    const candidateRow=()=>inspect.element('ops-missing').children.find(n=>n['data-candidate-id']===missing.candidate_id);
    const candidateActions=()=>candidateRow().children.find(n=>n.className==='review-choices');
    const preview=candidateRow().children.find(n=>n.className==='review-box-tools').children[0];
    assert.equal(preview.disabled,false);preview.handlers.click();
    const canvas=()=>inspect.element('ops-canvas').children[0];
    const drawn=()=>canvas().children.filter(n=>n.tag==='rect');
    assert.deepEqual(drawn().map(n=>n['data-box-id']),[missing.candidate_id]);
    assert.equal(inspect.api.ops.cur.route,'Manual');assert.equal(inspect.api.ops.cur.addedIds.size,0);
    const initialBurden=JSON.stringify(inspect.api.ops.cur.decision.estimates);
    inspect.element('ops-preview-in').handlers.click();const zoom=JSON.stringify(inspect.api.ops.cur.previewView);
    inspect.element('ops-show-raw').checked=true;inspect.element('ops-show-raw').handlers.change();
    assert.deepEqual(drawn().map(n=>n['data-box-id']),[missing.candidate_id]);
    assert.ok(inspect.element('ops-preview-focus').textContent.includes('Vùng nghi thiếu'));
    assert.equal(candidateActions().children[0].disabled,false);candidateActions().children[0].handlers.click();
    assert.equal(inspect.api.ops.cur.route,'Hybrid');assert.equal(inspect.api.ops.cur.selected.size,0,'do not silently re-add original boxes from Manual');
    assert.ok(inspect.api.ops.cur.addedIds.has(missing.candidate_id));
    assert.equal(JSON.stringify(inspect.api.ops.cur.previewView),zoom);
    candidateActions().children[1].handlers.click();assert.equal(inspect.api.ops.cur.addedIds.size,0);
    assert.ok(candidateRow().textContent.includes('Đã bỏ qua'));
    candidateActions().children[0].handlers.click();
    assert.equal(JSON.stringify(inspect.api.ops.cur.decision.estimates),initialBurden);
    assert.equal(inspect.patches.length,0);assert.equal(inspect.logs.length,0);
    inspect.element('ops-override-reason').value='Đã xem và chỉ thêm vùng nghi thiếu';
    await inspect.api.opsApply();assert.equal(inspect.patches.length,1);
    assert.deepEqual([...inspect.patches[0].body.shapes[0].points],missing.xyxy);
    assert.equal(inspect.patches[0].body.shapes.length,1);
    await inspect.api.opsUndo();assert.equal(inspect.ann.shapes.length,1);
    const all=xmlSetup({reviewDecision:decision({route:'Full'}),candidates:[missing]});
    await all.xml.xmlUpload();await all.xml.xmlOpenFrame(all.xml.xmlReview.session.frames[0]);
    const fullCard=all.element('ops-missing').children.find(n=>n['data-candidate-id']===missing.candidate_id);
    fullCard.children.find(n=>n.className==='review-choices').children[0].handlers.click();
    assert.equal(all.api.ops.cur.route,'Hybrid');
    assert.deepEqual([...all.api.ops.cur.selected].sort(),['k1','k2','r1','x1'],'adding a candidate must not drop original Full boxes');
    inspect=xmlSetup({candidates:[{...missing,xyxy:null}]});await inspect.xml.xmlUpload();await inspect.xml.xmlOpenFrame(inspect.xml.xmlReview.session.frames[0]);
    assert.equal(candidateRow().children.find(n=>n.className==='review-box-tools').children[0].disabled,true);
    assert.equal(candidateActions().children[0].disabled,true);
    assert.equal(inspect.patches.length,0);
    let ui = xmlSetup();
    await ui.xml.xmlUpload();
    assert.equal(ui.patches.length, 0);
    assert.equal(ui.requests[0].body.xml_text, '<annotations>original XML</annotations>');
    assert.equal(ui.requests[0].body.job_id, '7');
    assert.ok(ui.element('xml-list').textContent.includes('a.jpg'));
    await ui.xml.xmlProcessAll();
    assert.equal(ui.requests.filter(r => r.path.endsWith('/frame')).length, 2);
    assert.equal(ui.patches.length, 0, 'upload and score never import XML');
    assert.ok(ui.requests.filter(r => r.path.endsWith('/frame')).every(r => r.body.image_base64 === 'AAAA'));
    await ui.xml.xmlOpenFrame(ui.xml.xmlReview.session.frames[0]);
    assert.ok(ui.element('ops-boxes').textContent.includes('Khớp model: 95/100'));
    assert.ok(ui.element('ops-boxes').textContent.includes('car'));
    assert.ok(!ui.element('ops-boxes').textContent.includes('p_tp'));
    assert.ok(ui.element('ops-validation').textContent.includes('không phải độ chính xác'));
    assert.equal(ui.element('xml-save').hidden, false);
    assert.equal(ui.patches.length, 0);
    // Hybrid saves only chosen ids. Reopening restores it; scoring does not push anything.
    ui.api.ops.cur.route = 'Hybrid'; ui.api.ops.cur.selected = new Set(['k1']);
    await assert.rejects(() => ui.xml.xmlSaveCurrentDraft(), /lý do/);
    ui.element('ops-override-reason').value = 'chỉ dùng k1';
    await ui.xml.xmlSaveCurrentDraft();
    await ui.xml.xmlOpenFrame(ui.xml.xmlReview.session.frames[0]);
    assert.equal(ui.api.ops.cur.route, 'Hybrid');
    assert.deepEqual([...ui.api.ops.cur.selected], ['k1']);
    assert.equal(ui.element('ops-override-reason').value, 'chỉ dùng k1');
    await ui.api.opsApply();
    assert.equal(ui.patches.length, 1);
    assert.deepEqual(ui.patches[0].body.shapes[0].points, [0,10,20,40], 'uploaded geometry, not reference coordinates');
    assert.equal(ui.logs.at(-1).event, 'verified');
    await ui.api.opsUndo(); assert.equal(ui.ann.shapes.length, 1, 'undo preserves old annotation');
    // Manual hides individual actions and sends nothing. Original can still be displayed.
    ui = xmlSetup(); await ui.xml.xmlUpload(); await ui.xml.xmlOpenFrame(ui.xml.xmlReview.session.frames[1]);
    ui.api.ops.cur.route = 'Manual'; ui.element('ops-override-reason').value = 'vẽ tay'; ui.api.opsRender();
    assert.equal(ui.element('ops-boxes').children.length, 0);
    assert.ok(ui.element('ops-counts').textContent.includes('gửi 0 box'));
    ui.element('ops-show-raw').checked = true; ui.element('ops-show-raw').handlers.change();
    assert.equal(ui.element('ops-boxes').children.length, 4);
    await ui.api.opsApply(); assert.equal(ui.patches.length, 0);
    assert.equal(ui.logs.at(-1).event, 'manual'); assert.equal(ui.gotos.at(-1), 1);
    // A changed Job cannot receive either Full or Manual from this snapshot.
    ui.sandbox.getJobIdFromUrl = () => '8';
    await assert.rejects(() => ui.api.opsApply(), /đúng Job/);
    assert.equal(ui.patches.length, 0);
    // Cancel confirmation and changed profile never write.
    ui = xmlSetup({confirmAnswer:false}); await ui.xml.xmlUpload(); await ui.xml.xmlOpenFrame(ui.xml.xmlReview.session.frames[0]);
    await ui.api.opsApply(); assert.equal(ui.patches.length, 0);
    ui.sandbox.profileName = () => 'other';
    await assert.rejects(() => ui.xml.xmlSaveCurrentDraft(), /đổi/);
    // Reload restores the session id and saved per-frame choice via the server.
    ui.sandbox.profileName = () => 'bdd10_round5'; await ui.xml.xmlResume();
    assert.equal(ui.xml.xmlReview.session.session_id, 'xml_'+'a'.repeat(32));
    // Correct locations with different labels are not described as a geometry/redraw finding.
    const wrongClass = decision({route:'Manual'});
    wrongClass.scorer = {score_kind:'reference_agreement'};
    wrongClass.estimates.values = {relabel_operations:30, resize_operations:0, delete_boxes:0, add_boxes:0};
    const why = ui.sandbox.aceRouteWhy(wrongClass);
    assert.ok(why.includes('tên lớp khác') && why.includes('không chứng minh cần vẽ lại tọa độ'));
    // Explicit repair approvals change only the intended fields; pending work blocks CVAT writes.
    const repair=decision({route:'Hybrid'});
    Object.assign(repair.boxes[0],{class_name:'truck',box_score:0,suggested_action:'relabel',requires_edit_review:true,
        suggested_edit:{class_name:'car',xyxy:[0,10,20,40]}});
    Object.assign(repair.boxes[1],{suggested_action:'resize',requires_edit_review:true,
        suggested_edit:{class_name:'truck',xyxy:[32,10,52,40]}});
    const proposal={candidate_id:'reference:2',class_name:'car',xyxy:[65,60,85,90]};
    ui=xmlSetup({reviewDecision:repair,candidates:[proposal]});
    await ui.xml.xmlUpload(); await ui.xml.xmlOpenFrame(ui.xml.xmlReview.session.frames[0]);
    assert.equal(ui.element('ops-apply').disabled,true);
    await assert.rejects(()=>ui.api.opsApply(),/cần duyệt/);assert.equal(ui.patches.length,0);
    ui.sandbox.xmlAcceptBox(ui.api.ops.cur.decision.boxes[0]);
    assert.deepEqual([...ui.api.ops.cur.edits.k1.xyxy],[0,10,20,40]);
    ui.element('xml-accept-repairs').handlers.click();
    assert.equal(ui.element('ops-apply').disabled,false);
    ui.api.ops.cur.addedIds.add('reference:2');
    await ui.api.opsApply();
    assert.equal(ui.patches[0].body.shapes.length,3);
    assert.equal(ui.patches[0].body.shapes[0].label_id,4);
    assert.deepEqual([...ui.patches[0].body.shapes[0].points],[0,10,20,40]);
    assert.deepEqual([...ui.patches[0].body.shapes[1].points],[32,10,52,40]);
    assert.deepEqual([...ui.patches[0].body.shapes[2].points],[65,60,85,90]);
    assert.equal(ui.api.ops.cur.decision.boxes[0].class_name,'truck','original annotation retained');
    await ui.api.opsUndo();assert.equal(ui.ann.shapes.length,1);
    console.log('PASS: XML stays in extension, original boxes scored/displayed, zero CVAT writes before confirm, saved Hybrid/Manual, context isolation, cancel, verified apply and undo (mock only)');
})().catch(error => { console.error(error); process.exitCode = 1; });
