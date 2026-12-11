// Visible scoring choices must stay PAL5-only; legacy implementation remains available internally.
const fs=require('node:fs'),assert=require('node:assert/strict');
const layout=fs.readFileSync('web_client/src/ui/layout.js.part','utf8');
const web=fs.readFileSync('web_client/ace_app/index.html','utf8');
function choices(html,id){
    const match=html.match(new RegExp(`<select[^>]*id="${id}"[^>]*>([\\s\\S]*?)</select>`));
    assert.ok(match,`Missing ${id}`);
    return [...match[1].matchAll(/<option\s+value="([^"]+)"[^>]*>([^<]*)<\/option>/g)].map(m=>[m[1],m[2]]);
}
assert.deepEqual(choices(layout,'autocvat-review-method'),[['annotation','PAL5']]);
assert.deepEqual(choices(web,'scoring-method'),[['annotation','PAL5']]);
assert.deepEqual(choices(layout,'autocvat-ops-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.deepEqual(choices(web,'prelabel-pipeline').map(o=>o[0]),['yolo11s_pal5','pal5_prelabel']);
assert.match(layout,/<details[^>]*\bhidden[^>]*><summary>PAL\/CLC · tác vụ cũ<\/summary>/);
assert.match(layout,/<details[^>]*id="autocvat-review-legacy-results"[^>]*\bhidden/);
console.log('PASS: widget and web show only PAL5, legacy pipelines and sections are temporarily hidden');
