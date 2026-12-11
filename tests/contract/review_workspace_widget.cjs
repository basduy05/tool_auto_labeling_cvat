// Passive model checks and truthful metric tiles. No inference or CVAT server access.
const assert=require('node:assert/strict');
const {setup,decision}=require('./ops_route_widget.cjs');
const preflight=(round=5,detector='ok')=>({policy:null,preflight:{
    components:{detector:{status:detector,round_id:round,message:'test only'}},
    prelabel_roles:{generator:{name:`YOLO11s test round ${round}`,status:detector},evaluator:{name:`PAL vòng ${round}`,status:detector}},
    capabilities:{prelabel:detector==='ok',score:detector==='ok',route_full_hybrid:detector==='ok'}}});
const cards=ui=>ui.element('ops-scorecards').children.filter(n=>n['data-metric']);

(async()=>{
    const ui=setup(),calls=[];
    ui.sandbox.backendJson=async(path,opts)=>{calls.push({path,opts});return preflight();};
    await ui.sandbox.tabHooks.prelabel();
    assert.equal(ui.element('ops-model-status').textContent,'Model tạo nhãn: YOLO11s test round 5 — Sẵn sàng');
    assert.equal(ui.element('ops-model-status').dataset.state,'ready');
    assert.ok(ui.element('ops-capability').textContent.includes('YOLO11s tạo nhãn; PAL5 kiểm tra'));
    await ui.element('ops-check').handlers.click();
    await ui.element('ace-profile').handlers.change();
    assert.equal(calls.length,3);assert.ok(calls.every(c=>c.path.startsWith('/m31/ace/ops/status?')&&!c.opts));
    assert.equal(ui.patches.length,0);
    // Different detector/profile and errors must not leave a stale green PAL5 badge.
    ui.sandbox.backendJson=async()=>preflight(4,'missing');await ui.api.opsRefreshProfile();
    assert.equal(ui.element('ops-model-status').textContent,'Model tạo nhãn: YOLO11s test round 4 — Chưa sẵn sàng');
    ui.sandbox.backendJson=async()=>{throw Error('server offline');};await ui.api.opsRefreshProfile();
    assert.equal(ui.element('ops-model-status').dataset.state,'error');
    assert.ok(ui.element('ops-capability').textContent.includes('server offline'));
    ui.sandbox.profileName=()=>{throw Error('no profile');};await ui.api.opsRefreshProfile();
    assert.ok(ui.element('ops-capability').textContent.includes('no profile'));
    ui.sandbox.profileName=()=> 'bdd10_round5';
    // A slow old response cannot overwrite a newer profile check.
    const pending=[];ui.sandbox.backendJson=()=>new Promise(resolve=>pending.push(resolve));
    const old=ui.api.opsRefreshProfile(),latest=ui.api.opsRefreshProfile();
    pending[1](preflight(6));await latest;pending[0](preflight(5));await old;
    assert.ok(ui.element('ops-model-status').textContent.includes('YOLO11s test round 6'));
    // Number tiles distinguish unavailable from zero, and retain the pre-filter edit estimate.
    const d=decision();Object.assign(d.estimates.values,{total_edit_units:7.5,delete_boxes:0,relabel_operations:1,resize_operations:2,add_boxes:null});
    await ui.show(d);assert.equal(cards(ui).length,6);
    const tile=k=>cards(ui).find(n=>n['data-metric']===k);
    assert.ok(tile('total').textContent.includes('7.5'));assert.ok(tile('delete_boxes').textContent.includes('0.0'));
    assert.ok(tile('add_boxes').textContent.includes('Chưa có ước lượng'));
    ui.api.ops.cur.selected.clear();ui.api.opsRender();assert.ok(tile('total').textContent.includes('7.5'));
    await ui.show(decision({blocked:true}));assert.ok(cards(ui).every(n=>n.textContent.includes('Chưa có ước lượng')));
    const x=decision();x.scorer={score_kind:'reference_agreement'};x.estimates.component_status={total_edit_units:'unavailable'};
    await ui.show(x,0,{xml_session_id:'xml'});
    assert.ok(tile('total').textContent.includes('Chưa có ước lượng'));
    assert.ok(tile('quality').textContent.includes('Điểm khớp model TB'));
    assert.equal(ui.patches.length,0);
    console.log('PASS: passive tab/profile/retry checks, stale/offline states, truthful edit/quality tiles, no inference or CVAT writes');
})().catch(e=>{console.error(e);process.exitCode=1;});
