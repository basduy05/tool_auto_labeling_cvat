// Studio has two scorers, with PAL5 selected on a fresh run.
const fs=require('node:fs'),assert=require('node:assert/strict');
const layout=fs.readFileSync('web_client/src/ui/layout.js.part','utf8');
const web=fs.readFileSync('web_client/ace_app/index.html','utf8');
function choices(html,id){
    const match=html.match(new RegExp(`<select[^>]*id="${id}"[^>]*>([\\s\\S]*?)</select>`));
    assert.ok(match,`Missing ${id}`);
    return [...match[1].matchAll(/<option\s+value="([^"]+)"[^>]*>([^<]*)<\/option>/g)].map(m=>[m[1],m[2]]);
}
assert.deepEqual(choices(layout,'autocvat-review-method'),[['annotation','PAL5']]);
assert.deepEqual(choices(web,'scoring-method'),[['annotation','PAL5'],['openrouter_38_flash_alibaba','Qwen3.8-Flash (Alibaba)']]);
assert.match(web, /id="scoring-method"><option value="annotation" selected>/);
assert.doesNotMatch(web,/vlm-profile|Qwen3-VL Local|QwenCloud/);
const code=fs.readFileSync('web_client/ace_app/app.js','utf8');
assert.match(code,/let scoringChoice=\['detector','annotation',defaultPipeline\]/);
// Reopening the menu used to append one option per historical profile at runtime.
const alibaba='openrouter_38_flash_alibaba';
const sessions=['local_4b','local_4b_deep','qwencloud_38_flash','openrouter_38_flash',alibaba]
    .map(profile=>({profile,model:profile,run:profile+'-run'}));
const fields={
    source:{},'prelabel-pipeline':{},
    'scoring-method':{options:choices(web,'scoring-method').map(([value])=>({value})),
        querySelectorAll:()=>[],append(option){this.options.push(option);}},
    'vlm-run':{replaceChildren(){this.options=[];},append(option){this.options.push(option);}}
};
const context={S:{summary:{vlm_sessions:sessions}},$:id=>fields[id],syncPipeline(){},
    el:(_,text,attrs)=>({...attrs,text})};
require('node:vm').runInNewContext(
    code.match(/const QWEN_PROFILE=[^;]+;/)[0]+
    code.slice(code.indexOf('const defaultPipeline='),code.indexOf('async function showVlmStatus'))+
    code.slice(code.indexOf('function resetScoringForm'),code.indexOf('async function saveScoringConfig'))+
    'this.reopen=choice=>{scoringChoice=choice;resetScoringForm();};',context);
for(const profile of [null,alibaba,'local_4b','local_4b_deep',null]){
    context.reopen(profile?['annotation','vlm','yolo11s_vlm',profile,profile+'-run']:
        ['annotation','annotation','yolo11s_pal5']);
    assert.deepEqual(fields['scoring-method'].options.map(o=>o.value),['annotation',alibaba]);
    assert.equal(fields['scoring-method'].value,profile===alibaba?alibaba:'annotation');
    assert.deepEqual(fields['vlm-run'].options.map(o=>o.value),profile===alibaba?['',alibaba+'-run']:[]);
}
// An older evaluator may be open to read its results. It is refused before any status or scoring request.
assert.match(code,/const QWEN_PROFILE='openrouter_38_flash_alibaba'/);
assert.match(code,/if\(selectedMethod\(\)==='vlm'\)\{\s*if\(scoringChoice\[3\]!==QWEN_PROFILE\)throw Error[^\n]*\s*const status=await statusFor/);
// The API evaluator maps to a server profile, states the region and cost, and asks before every run.
assert.match(code,/if\(status\.requires_external_consent\)\{\s*const accepted=await window\.acvConfirm/);
assert.match(code,/if\(!accepted\)return;\s*consent\.external_consent=true;/);
assert.match(code,/Ước tính tối đa/);
assert.equal(/\bsk-[a-z]|DASHSCOPE|OPENROUTER_API_KEY/.test(web+code),false,'The browser code must not name or hold an API key');
const profiles=JSON.parse(fs.readFileSync('configs/vlm_review_v1.json','utf8')).profiles;
assert.deepEqual(Object.entries(profiles).filter(([,p])=>p.provider!=='ollama').map(([name])=>name),['openrouter_38_flash','openrouter_38_flash_alibaba','qwencloud_38_flash']);
assert.equal(profiles.openrouter_38_flash.require_zdr,true);
assert.equal(profiles.openrouter_38_flash.max_retries,0);
assert.equal(profiles.openrouter_38_flash_alibaba.require_zdr,false);
assert.equal(profiles.openrouter_38_flash_alibaba.max_retries,0);
assert.match(code,/zdr_required\?\['Zero Data Retention','Bắt buộc'\]:\['Lưu dữ liệu','Nhà cung cấp có lưu/);
assert.deepEqual(choices(layout,'autocvat-ops-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.deepEqual(choices(web,'prelabel-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.match(layout,/<details[^>]*\bhidden[^>]*><summary>PAL\/CLC · tác vụ cũ<\/summary>/);
assert.match(layout,/<details[^>]*id="autocvat-review-legacy-results"[^>]*\bhidden/);
console.log('PASS: Studio defaults to PAL5 with one explicit Qwen API opt-in');
