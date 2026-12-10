// Offline interactions only: selected overlays, cursor-anchored zoom, pan and draft persistence.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {setup,decision}=require('./ops_route_widget.cjs');

class SVG {
    constructor(){this.handlers=new Map();this.attrs={};this.style={};this.captured=new Set();this.labels=[];}
    setAttribute(k,v){this.attrs[k]=String(v);}
    addEventListener(k,f,o){const a=this.handlers.get(k)||[];a.push({f,o});this.handlers.set(k,a);}
    removeEventListener(k,f){this.handlers.set(k,(this.handlers.get(k)||[]).filter(e=>e.f!==f));}
    getBoundingClientRect(){return {left:10,top:20,width:500,height:250};}
    setPointerCapture(id){this.captured.add(id);}
    hasPointerCapture(id){return this.captured.has(id);}
    releasePointerCapture(id){this.captured.delete(id);}
    focus(){}
    querySelectorAll(){return this.labels;}
    fire(k,values={}){
        const e={button:0,pointerId:1,clientX:260,clientY:145,deltaMode:0,
            preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;},
            stopImmediatePropagation(){this.immediate=true;},...values};
        for(const {f} of this.handlers.get(k)||[]){f(e);if(e.immediate)break;}return e;
    }
}
const plain=v=>JSON.parse(JSON.stringify(v));
const rects=svg=>svg.children.filter(c=>c.tag==='rect');
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);

(async()=>{
    const context=vm.createContext({});
    vm.runInContext(fs.readFileSync('web_client/src/shared/preview-viewport.js.part','utf8')+
        '\nglobalThis.viewport=previewViewport;',context);
    const svg=new SVG();let lastPercent;
    const label={attrs:{'data-preview-x':100,'data-preview-y':100},
        getAttribute(k){return this.attrs[k];},setAttribute(k,v){this.attrs[k]=Number(v);}};
    svg.labels.push(label);
    const p=context.viewport(svg,{width:1000,height:500,onChange:(_,n)=>{lastPercent=n;}});
    assert.deepEqual(plain(p.getView()),[0,0,1000,500]);
    // Wheel anchor: image coordinate beneath cursor stays fixed, and page/CVAT do not zoom.
    const e=svg.fire('wheel',{deltaY:-200,clientX:135,clientY:207.5});
    const v=p.getView();near(v[0]+.25*v[2],250);near(v[1]+.75*v[3],375);
    assert.ok(e.prevented&&e.stopped);assert.ok(lastPercent>100);
    assert.equal(svg.handlers.get('wheel')[0].o.passive,false);
    // Ordinary click does not capture the pointer away from the box being selected.
    svg.fire('pointerdown');assert.equal(svg.captured.size,0);
    svg.fire('pointerup');assert.ok(!svg.fire('click').immediate);
    // Drag changes view and suppresses the generated click (which could select another box).
    p.setView([250,125,500,250]);svg.fire('pointerdown');
    svg.fire('pointermove',{clientX:310,clientY:170});
    assert.deepEqual(plain(p.getView()),[200,100,500,250]);assert.equal(svg.captured.size,1);
    svg.fire('pointerup');assert.equal(svg.captured.size,0);assert.ok(svg.fire('click').immediate);
    assert.ok(!svg.fire('click').immediate);
    // Clamp at image edges and scale limits, keep aspect ratio on fit/reset/keys.
    p.zoom(1e9);near(p.getView()[2],1000/64);
    near(label.attrs['font-size']/p.getView()[2]*500,12,'caption stays 12 screen pixels');
    p.zoom(1e-9);near(p.getView()[2],4000);
    p.setView([-900,999,500,250]);assert.deepEqual(plain(p.getView()),[0,250,500,250]);
    p.fit([900,430,980,490]);const fit=p.getView();near(fit[2]/fit[3],2);assert.ok(fit[0]+fit[2]<=1000);
    svg.fire('keydown',{key:'0'});assert.deepEqual(plain(p.getView()),[0,0,1000,500]);
    svg.fire('keydown',{key:'+'});assert.ok(p.getView()[2]<1000);
    p.destroy();assert.ok([...svg.handlers.values()].every(a=>a.length===0));

    // OPS: hover must not hide other boxes; explicit list/canvas click shows only that overlay.
    const ui=setup();await ui.show(decision());
    const canvas=()=>ui.element('ops-canvas').children[0];
    assert.equal(canvas().children[0].tag,'image','image and overlays share the SVG transform');
    assert.equal(rects(canvas()).length,4);
    ui.element('ops-boxes').children[0].handlers.mouseenter();assert.equal(rects(canvas()).length,4);
    ui.element('ops-boxes').children[1].handlers.click();
    assert.deepEqual(rects(canvas()).map(n=>n['data-box-id']),['k2']);
    const focusView=plain(ui.api.ops.cur.previewView);
    ui.element('ops-preview-in').handlers.click();assert.ok(ui.api.ops.cur.previewView[2]<focusView[2]);
    const zoomed=plain(ui.api.ops.cur.previewView);
    // Keep/remove and raw/draft toggles preserve the selected overlay and viewport.
    let choices=ui.element('ops-boxes').children[1].children.find(n=>n.className==='review-choices');
    choices.children[1].handlers.click({});
    assert.deepEqual(rects(canvas()).map(n=>n['data-box-id']),['k2']);
    assert.deepEqual(plain(ui.api.ops.cur.previewView),zoomed);
    ui.element('ops-show-raw').checked=true;ui.element('ops-show-raw').handlers.change();
    assert.equal(rects(canvas()).length,1);assert.deepEqual(plain(ui.api.ops.cur.previewView),zoomed);
    ui.element('ops-preview-fit').handlers.click();assert.deepEqual(plain(ui.api.ops.cur.previewView),focusView);
    ui.element('ops-preview-reset').handlers.click();assert.equal(rects(canvas()).length,4);
    assert.deepEqual(plain(ui.api.ops.cur.previewView),[0,0,100,100]);
    rects(canvas())[2].handlers.click();assert.deepEqual(rects(canvas()).map(n=>n['data-box-id']),['r1']);
    await ui.show(decision(),1);assert.equal(rects(canvas()).length,4);
    assert.deepEqual(plain(ui.api.ops.cur.previewView),[0,0,100,100]);
    await ui.show(decision(),0,{xml_session_id:'xml',missing_candidates:[
        {candidate_id:'proposal',class_name:'car',xyxy:[10,10,30,30]}]});
    assert.equal(rects(canvas()).length,5);
    ui.api.opsFocusBox('k1');assert.deepEqual(rects(canvas()).map(n=>n['data-box-id']),['k1']);
    ui.api.ops.cur.route='Manual';ui.api.opsRender();assert.equal(rects(canvas()).length,0,'Manual draft still sends/displays no boxes');
    ui.element('ops-show-raw').checked=true;ui.element('ops-show-raw').handlers.change();
    assert.deepEqual(rects(canvas()).map(n=>n['data-box-id']),['k1'],'original selected box remains available for inspection');
    assert.equal(ui.patches.length,0);assert.equal(ui.logs.length,0);

    // ACE uses the same viewport; suppress unrelated proposals/added shapes while inspecting.
    const ace={image:{image_id:'a',frame:0,image_width:1000,image_height:500,boxes:[
        {box_id:'a1',short_id:1,class_name:'car',xyxy:[100,100,150,150],priority:{level:'review'},score_100:80},
        {box_id:'a2',short_id:2,class_name:'truck',xyxy:[500,250,550,300],priority:{level:'review'},score_100:60}]},
        status:{cvat:{job_id:7}},selectedBox:null,zoom:null};
    Object.assign(ui.sandbox,{ace,LEVEL_COLOR:{review:'#f00'},compareMode:()=>false,
        aceOpsManualHidden:()=>false,visibleBoxes:()=>ace.image.boxes,boxState:()=>({code:'present'}),
        scoreText:()=>'',showDetail:()=>{},activateCvatShape:()=>{},isRemoved:()=>false,
        renderProposalLayer:layer=>layer.appendChild(ui.sandbox.document.createElementNS('','rect')),
        renderAddedShapeLayer:layer=>layer.appendChild(ui.sandbox.document.createElementNS('','rect'))});
    const source=fs.readFileSync('web_client/src/ui/ace-review.js.part','utf8');
    vm.runInContext(source.slice(source.indexOf('    function selectBox('),source.indexOf('    // ---- review state'))+
        '\nglobalThis.acePreviewApi={renderCanvas,renderCanvasBoxes,selectBox,acePreviewReset};',ui.context);
    const a=ui.sandbox.acePreviewApi;await a.renderCanvas();assert.equal(rects(ace.svgLayer).length,4);
    a.selectBox('a2');assert.deepEqual(rects(ace.svgLayer).map(n=>n['data-box']),['a2']);
    ace.viewport.zoom(2);const aceZoom=plain(ace.zoom);
    a.selectBox('a2');assert.deepEqual(plain(ace.zoom),aceZoom,'repeat selection preserves zoom');
    await a.renderCanvas();assert.deepEqual(plain(ace.zoom),aceZoom,'rerender preserves zoom');
    assert.equal(rects(ace.svgLayer).length,1);
    a.selectBox('unknown');assert.equal(ace.selectedBox,'a2');
    a.acePreviewReset();assert.equal(ace.selectedBox,null);assert.equal(rects(ace.svgLayer).length,4);
    assert.deepEqual(plain(ace.zoom),[0,0,1000,500]);
    // A slower obsolete image request cannot append a second SVG or overwrite the latest image.
    const pending=[];ui.sandbox.frameBlob=()=>new Promise(resolve=>pending.push(resolve));
    const old=a.renderCanvas(),latest=a.renderCanvas();
    pending[1]({});await latest;const currentSvg=ui.element('ace-canvas').children[0];
    pending[0]({});await old;assert.equal(ui.element('ace-canvas').children.length,1);
    assert.equal(ui.element('ace-canvas').children[0],currentSvg);
    assert.equal(ui.patches.length,0);
    console.log('PASS: isolated box preview, shared image/box zoom, cursor anchor, drag/click, bounds, draft persistence, reset and no CVAT writes');
})().catch(e=>{console.error(e);process.exitCode=1;});
