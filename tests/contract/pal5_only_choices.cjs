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
assert.deepEqual(choices(web,'scoring-method'),[['annotation','PAL5'],['vlm','Qwen3-VL']]);
assert.match(web, /id="scoring-method"><option value="annotation" selected>/);
assert.deepEqual(choices(web,'vlm-profile').map(o=>o[0]),['local_4b','local_4b_deep','local_4b_tiles','web_8b']);
assert.match(web,/Quét theo lớp \(1 lượt\)/);
assert.doesNotMatch(web,/Quét kỹ bằng Qwen \(2 lượt\)/);
const code=fs.readFileSync('web_client/ace_app/app.js','utf8');
assert.match(code,/let scoringChoice=\['detector','annotation',defaultPipeline\]/);
assert.match(code,/if\(selectedMethod\(\)==='vlm'\)\{\s*const status=await statusFor/);
assert.deepEqual(choices(layout,'autocvat-ops-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.deepEqual(choices(web,'prelabel-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.match(layout,/<details[^>]*\bhidden[^>]*><summary>PAL\/CLC · tác vụ cũ<\/summary>/);
assert.match(layout,/<details[^>]*id="autocvat-review-legacy-results"[^>]*\bhidden/);
console.log('PASS: Studio defaults to PAL5 with explicit Qwen3-VL opt-in');
