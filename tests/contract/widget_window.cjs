// Widget drag/resize geometry only, with an in-memory viewport and localStorage.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
class Surface {
    constructor(){this.handlers=new Map();this.dataset={};this.style={};this.capture=new Set();}
    addEventListener(k,f){const a=this.handlers.get(k)||[];a.push(f);this.handlers.set(k,a);}
    removeEventListener(k,f){this.handlers.set(k,(this.handlers.get(k)||[]).filter(v=>v!==f));}
    setPointerCapture(id){this.capture.add(id);}
    hasPointerCapture(id){return this.capture.has(id);}
    releasePointerCapture(id){this.capture.delete(id);}
    focus(){}
    closest(){return null;}
    getBoundingClientRect(){return {left:200,top:120,width:800,height:600};}
    fire(type,args={}){
        const e={target:this,pointerId:1,button:0,clientX:1000,clientY:720,
            preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;},...args};
        for(const f of this.handlers.get(type)||[])f(e);return e;
    }
}
function setup(saved={left:200,top:120,width:800,height:600},dimensions={width:1800,height:1000}){
    const root=new Surface(),dragHandle=new Surface(),viewport=new Surface(),store=new Map();
    root.dataset.wide='true';viewport.innerWidth=dimensions.width;viewport.innerHeight=dimensions.height;
    const handles=['n','s','e','w','nw','ne','sw','se'].map(edge=>{const h=new Surface();h.dataset.edge=edge;return h;});
    const key='autocvat_widget_geometry_v1';if(saved)store.set(key,JSON.stringify(saved));
    let refreshes=0;
    const context=vm.createContext({});
    vm.runInContext(fs.readFileSync('web_client/src/ui/widget-window.js.part','utf8')+'\nglobalThis.install=installWidgetWindow;',context);
    const controller=context.install({root,dragHandle,handles,viewport,storage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},onResize:()=>{refreshes++;}});
    return {root,dragHandle,viewport,handles,controller,store,key,refreshes:()=>refreshes,
        handle:edge=>handles.find(h=>h.dataset.edge===edge)};
}
const rect=ui=>JSON.parse(JSON.stringify(ui.controller.getRect()));
function resize(ui,edge,dx,dy,finish='pointerup'){
    const h=ui.handle(edge);h.fire('pointerdown');h.fire('pointermove',{clientX:1000+dx,clientY:720+dy});h.fire(finish);
}
let ui=setup();
resize(ui,'e',160,0);assert.deepEqual(rect(ui),{left:200,top:120,width:960,height:600});
assert.equal(ui.root.dataset.wide,'true');assert.equal(ui.root.style.height,'600px');
resize(ui,'w',-100,0);assert.deepEqual(rect(ui),{left:100,top:120,width:1060,height:600});
resize(ui,'n',0,-50);assert.deepEqual(rect(ui),{left:100,top:70,width:1060,height:650});
resize(ui,'s',0,100);assert.equal(rect(ui).height,750);
const old=rect(ui);resize(ui,'se',100,100,'pointercancel');assert.deepEqual(rect(ui),old);
const grip=ui.handle('se');grip.fire('pointerdown');grip.fire('pointermove',{clientX:1100,clientY:800});
ui.viewport.fire('keydown',{key:'Escape'});assert.deepEqual(rect(ui),old);assert.equal(grip.capture.size,0);
resize(ui,'nw',10000,10000);assert.equal(rect(ui).width,360);assert.equal(rect(ui).height,300);
const anchor=rect(ui);resize(ui,'nw',-10000,-10000);const grown=rect(ui);
assert.equal(grown.left,8);assert.equal(grown.top,8);
assert.equal(grown.left+grown.width,anchor.left+anchor.width);assert.equal(grown.top+grown.height,anchor.top+anchor.height);
const prior=rect(ui);ui.handle('e').fire('keydown',{key:'ArrowLeft'});assert.equal(rect(ui).width,prior.width-20);
ui.root.dataset.collapsed='true';const collapsed=rect(ui);resize(ui,'se',40,40);assert.deepEqual(rect(ui),collapsed);
ui.root.dataset.collapsed='false';
// Header buttons cannot start a drag. Ordinary header drag is bounded and persisted.
ui.dragHandle.fire('pointerdown',{target:{closest:()=>({})}});
ui.dragHandle.fire('pointermove',{clientX:0,clientY:0});assert.deepEqual(rect(ui),collapsed);
ui.dragHandle.fire('pointerdown');ui.dragHandle.fire('pointermove',{clientX:20000,clientY:20000});ui.dragHandle.fire('pointerup');
assert.ok(rect(ui).left+rect(ui).width<=1792);assert.ok(rect(ui).top+rect(ui).height<=992);
assert.deepEqual(JSON.parse(ui.store.get(ui.key)),rect(ui));assert.ok(ui.refreshes()>1);
const restored=setup(JSON.parse(ui.store.get(ui.key)));assert.deepEqual(rect(restored),rect(ui));
ui.controller.toggleWide();assert.equal(rect(ui).width,510);assert.equal(ui.root.dataset.wide,'false');
ui.controller.toggleWide();assert.equal(rect(ui).width,1280);assert.equal(ui.root.dataset.wide,'true');
// Changing browser size, including a screen smaller than minimum size, keeps controls reachable.
ui.viewport.innerWidth=320;ui.viewport.innerHeight=240;ui.viewport.fire('resize');
assert.deepEqual(rect(ui),{left:8,top:8,width:304,height:224});assert.equal(ui.root.dataset.wide,'false');
const invalid=setup({left:'bad',top:0,width:null,height:-1});assert.ok(rect(invalid).width>=360);
ui.controller.destroy();assert.ok([...ui.viewport.handlers.values()].every(a=>a.length===0));
assert.ok(ui.handles.every(h=>[...h.handlers.values()].every(a=>a.length===0)));
console.log('PASS: 8-edge resize, width/height, drag guards, cancel/Escape, bounds, keyboard, persistence, small viewport, presets and cleanup');
