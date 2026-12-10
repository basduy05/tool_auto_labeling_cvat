// Keep/exclude controls and queued deletion, with synthetic state only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {setup, decision} = require('./ops_route_widget.cjs');

function actionContext() {
    const stored = {a:{box_id:'a',short_id:1,class_name:'car',xyxy:[1,2,20,30],hints:[],decision:'none',cvat:{state:'mapped',shape_id:10}}};
    const ace = {evalId:'e1',image:{image_id:'image1',frame:0,boxes:[structuredClone(stored.a)]},selection:new Map(),
        deleting:new Set(),failedDelete:new Map(),busy:false};
    const writes = [], context = vm.createContext({ace, structuredClone,
        renderBoxes:()=>{}, renderCanvasBoxes:()=>{},renderSelection:()=>{},selectBox:()=>{},
        backendJson:async(path,opts)=>{ const body=JSON.parse(opts.body);writes.push(body);stored.a.decision=body.box_decisions.a; },
        openImage:async()=>{ace.image.boxes=[structuredClone(stored.a)];},
        cvatJson:()=>{throw Error('Choice must not write CVAT');}});
    const source=fs.readFileSync('web_client/src/ui/ace-review.js.part','utf8');
    vm.runInContext(source.slice(source.indexOf('    function boxKey'),source.indexOf('    const isRemoved'))+'\n'+
        source.slice(source.indexOf('    async function keepBox'),source.indexOf('    async function nextImage'))+'\n'+
        source.slice(source.indexOf('    function toggleDelete'),source.indexOf('    function splitSelection'))+
        '\nglobalThis.choose=chooseBoxAction;',context);
    return {ace,writes,choose:context.choose};
}

(async()=>{
    // Idempotent labelled choices; Full -> Hybrid on exclusion, no backend/CVAT request.
    const ui=setup(); await ui.show(decision({route:'Full'}));
    const group=ui.element('ops-boxes').children[0].children.find(n=>n.className==='review-choices');
    assert.equal(group.children[0]['aria-pressed'],'true');assert.equal(group.children[1]['aria-pressed'],'false');
    await group.children[0].handlers.click({});
    assert.equal(ui.api.ops.cur.route,'Full');
    await group.children[1].handlers.click({});
    assert.equal(ui.api.ops.cur.route,'Hybrid');
    assert.deepEqual([...ui.api.ops.cur.selected].sort(),['k2','r1','x1']);
    let fresh=ui.element('ops-boxes').children[0].children.find(n=>n.className==='review-choices');
    assert.equal(fresh.children[1]['aria-pressed'],'true');
    await fresh.children[1].handlers.click({}); // selected option cannot toggle itself back
    assert.ok(!ui.api.ops.cur.selected.has('k1'));
    await fresh.children[0].handlers.click({});assert.ok(ui.api.ops.cur.selected.has('k1'));
    assert.equal(ui.patches.length,0);assert.equal(ui.logs.length,0);
    // Keyboard semantics use native buttons and expose the selection without relying on colour.
    assert.equal(fresh.children[0].type,'button');assert.equal(fresh.role,'group');
    assert.ok(fresh.children[1].title.includes('không xóa'));

    const ctx=actionContext();const box=()=>ctx.ace.image.boxes[0];
    await ctx.choose(box(),'keep');assert.equal(box().decision,'keep');assert.equal(ctx.ace.selection.size,0);
    await ctx.choose(box(),'remove');assert.equal(box().decision,'none');assert.equal(ctx.ace.selection.size,1);
    await ctx.choose(box(),'keep');assert.equal(box().decision,'keep');assert.equal(ctx.ace.selection.size,0);
    await ctx.choose(box(),null);assert.equal(box().decision,'none');assert.equal(ctx.ace.selection.size,0);
    await ctx.choose(box(),'remove');await ctx.choose(box(),null);assert.equal(ctx.ace.selection.size,0);
    assert.ok(ctx.writes.every(b=>b.image_id==='image1'));
    await Promise.all([ctx.choose(box(),'keep'),ctx.choose(box(),'remove')]);
    assert.equal(box().decision,'keep');assert.equal(ctx.ace.choiceBusy,null);
    console.log('PASS: clear idempotent keep/exclude choices, Full→Hybrid, keep cancels pending deletion, reset, double click, no CVAT write');
})().catch(error=>{console.error(error);process.exitCode=1;});
