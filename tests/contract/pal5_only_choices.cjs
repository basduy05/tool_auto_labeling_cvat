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
assert.deepEqual(choices(web,'scoring-method'),[['annotation','PAL5'],['vlm','Qwen3-VL Local'],['openrouter','Qwen3.8-Flash API (OpenRouter)'],['openrouter_alibaba','Qwen3.8-Flash API (OpenRouter · Alibaba)'],['qwencloud','Qwen3.8-Flash API (QwenCloud)']]);
assert.match(web, /id="scoring-method"><option value="annotation" selected>/);
assert.deepEqual(choices(web,'vlm-profile').map(o=>o[0]),['local_4b','local_4b_deep','local_4b_tiles']);
assert.match(web,/Quét theo lớp \(1 lượt\)/);
assert.doesNotMatch(web,/Quét kỹ bằng Qwen \(2 lượt\)/);
const code=fs.readFileSync('web_client/ace_app/app.js','utf8');
assert.match(code,/let scoringChoice=\['detector','annotation',defaultPipeline\]/);
assert.match(code,/if\(selectedMethod\(\)==='vlm'\)\{\s*const status=await statusFor/);
// The API evaluator maps to a server profile, states the region and cost, and asks before every run.
assert.match(code,/openrouter:\{profile:'openrouter_38_flash'/);
assert.match(code,/qwencloud:\{profile:'qwencloud_38_flash'/);
assert.match(code,/if\(status\.requires_external_consent\)\{\s*const accepted=await window\.acvConfirm/);
assert.match(code,/if\(!accepted\)return;\s*consent\.external_consent=true;/);
assert.match(code,/Ước tính tối đa/);
assert.equal(/\bsk-[a-z]|DASHSCOPE|OPENROUTER_API_KEY/.test(web+code),false,'The browser code must not name or hold an API key');
const profiles=JSON.parse(fs.readFileSync('configs/vlm_review_v1.json','utf8')).profiles;
assert.deepEqual(Object.entries(profiles).filter(([,p])=>p.provider!=='ollama').map(([name])=>name),['openrouter_38_flash','openrouter_38_flash_alibaba','qwencloud_38_flash']);
assert.equal(profiles.openrouter_38_flash.require_zdr,true);
assert.equal(profiles.openrouter_38_flash.max_retries,0);
assert.match(code,/openrouter_alibaba:\{profile:'openrouter_38_flash_alibaba'/);
assert.equal(profiles.openrouter_38_flash_alibaba.require_zdr,false);
assert.equal(profiles.openrouter_38_flash_alibaba.max_retries,0);
assert.deepEqual(profiles.openrouter_38_flash_alibaba.regions,[3,2]);
assert.match(code,/grouped\.regions/);
assert.match(code,/zdr_required\?\['Zero Data Retention','Bắt buộc'\]:\['Lưu dữ liệu','Nhà cung cấp có lưu/);
assert.deepEqual(choices(layout,'autocvat-ops-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.deepEqual(choices(web,'prelabel-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.match(layout,/<details[^>]*\bhidden[^>]*><summary>PAL\/CLC · tác vụ cũ<\/summary>/);
assert.match(layout,/<details[^>]*id="autocvat-review-legacy-results"[^>]*\bhidden/);
console.log('PASS: Studio defaults to PAL5 with explicit Qwen local and API opt-in');
