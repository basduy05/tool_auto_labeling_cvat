// Class warnings, exports and the third mode; no server/model/CVAT requests.
const assert=require('node:assert/strict');
const {setup}=require('./ops_route_widget.cjs');
const {csv}=require('../../web_client/src/shared/annotation-classes.js.part');
const r={status:'partial',scoring_method:'annotation',validated:false,n_processed:1,n_images:20,n_scored_images:1,
    min_samples_for_ranking:5,note:'Model disagreement, not accuracy',detector_names:['PAL5'],classes:[
    {class_name:'truck',status:'insufficient_sample',n_original:1,n_assessed:1,n_unknown:0,n_flagged:1,
     n_relabel:1,n_resize:0,n_suspected_extra:0,n_suspected_duplicate:0,n_missing_candidates:0,
     n_covered_images:1,flagged_fraction:1,mean_agreement:0,suggested_labels:{car:1},examples:[
        {frame:7,image_id:'a',image_name:'<img onerror=bad>',box_id:'original',signal:'relabel'}]},
    {class_name:'traffic sign',status:'not_covered',n_original:2,n_assessed:0,n_unknown:2,n_flagged:0,
     n_covered_images:0,flagged_fraction:null,mean_agreement:null,examples:[]}]};
(async()=>{
    const ui=setup(),host=ui.element('report'),seen=[];
    ui.sandbox.backendJson=async()=>({preflight:{components:{},prelabel_roles:{default_pipeline:'yolo11s_pal5',
        generator:{name:'YOLO11s BDD100K',status:'ok'},evaluator:{name:'PAL5',status:'ok'}}},policy:null});
    await ui.api.opsRefreshProfile();
    assert.ok(ui.element('ops-model-status').textContent.includes('YOLO11s BDD100K'));
    assert.ok(ui.element('ops-evaluator-status').textContent.includes('PAL5'));
    assert.equal(ui.element('ops-pipeline').value,'yolo11s_pal5');
    ui.element('ops-pipeline').value='pal5_clc';await ui.api.opsRefreshProfile();
    assert.ok(ui.element('ops-evaluator-status').textContent.includes('Luồng cũ'));
    ui.element('ops-pipeline').value='yolo11s_pal5';
    ui.sandbox.backendJson=async(path,options)=>{
        assert.equal(JSON.parse(options.body).prelabel_pipeline,'yolo11s_pal5');
        return {prelabel_pipeline:'yolo11s_pal5'};
    };
    await ui.api.opsRouteFrame(0,{quiet:true});
    ui.sandbox.backendJson=async()=>({});
    await assert.rejects(()=>ui.api.opsRouteFrame(0,{quiet:true}),/Backend chưa xác nhận/);
    ui.sandbox.backendJson=async()=>{ui.element('ops-pipeline').value='pal5_clc';return {prelabel_pipeline:'yolo11s_pal5'};};
    await assert.rejects(()=>ui.api.opsRouteFrame(0,{quiet:true}),/Luồng hoặc profile đã đổi/);
    ui.sandbox.backendJson=async()=>({preflight:{components:{}},policy:null});
    ui.element('ops-pipeline').value='pal5_clc';await ui.api.opsRefreshProfile();
    assert.equal(ui.patches.length,0);
    const original=JSON.stringify(r);
    ui.sandbox.AutoCVATClassReport.render(host,r,{onExample:async ex=>seen.push(ex)});
    assert.ok(host.textContent.includes('Lớp pre-label cần kiểm tra'));
    assert.ok(host.textContent.includes('Model chưa hỗ trợ'));
    assert.ok(host.textContent.includes('100%'));
    assert.ok(host.textContent.includes('Ít mẫu'));
    const all=node=>[node,...node.children.flatMap(all)];
    const example=all(host).find(n=>n.tag==='button' && n.textContent.includes('<img'));
    assert.ok(example && !example.innerHTML,'Untrusted class/image names are text, never HTML');
    await example.handlers.click();assert.equal(seen[0].box_id,'original');
    const exportData=csv(r);assert.ok(exportData.startsWith('\uFEFF'));
    assert.ok(exportData.includes('"annotation","false","Model disagreement, not accuracy"'));
    assert.ok(!exportData.includes('NaN') && !exportData.includes('undefined'));
    const injection=csv({...r,classes:[{class_name:'=1+2'}]});assert.ok(injection.includes('"\'=1+2"'));
    assert.equal(JSON.stringify(r),original,'Rendering/export does not change underlying assessment');
    ui.sandbox.AutoCVATClassReport.render(host,null);assert.equal(host.children.length,0,'Old method report is cleared');
    const xml=ui.api.opsPrelabelXML({imageName:'a&".jpg',width:100,height:100,decision:{boxes:[
        {class_name:'car',xyxy:[10,10,40,50]}]}});
    assert.ok(xml.includes('a&amp;&quot;.jpg') && xml.includes('label="car"') && !xml.includes('confidence'));
    assert.throws(()=>ui.api.opsPrelabelXML({xmlSessionId:'old'}),/Tạo pre-label/);
    console.log('PASS: class coverage, low-sample warnings, evidence links, CSV/JSON boundary, XSS/CSV escaping and original XML export (mock only)');
})().catch(e=>{console.error(e);process.exit(1);});
