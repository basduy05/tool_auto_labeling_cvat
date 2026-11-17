// Run with: node test_extension.cjs (or node --test test_extension.cjs).
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const read = file => fs.readFileSync(path.join(__dirname, file), 'utf8');
const quiet = { log() {}, warn() {}, error() {} };

function extractFunction(file, name, nextName) {
    const source = read(file);
    const start = source.indexOf(`    ${name}`);
    const end = source.indexOf(`\n    ${nextName}`, start);
    assert.ok(start >= 0 && end > start);
    return source.slice(start, end);
}

test('proxy preserves backend details and network errors', async () => {
    let listener;
    let fail = false;
    const context = vm.createContext({
        console: quiet, AbortController, Uint8Array, atob,
        setTimeout: () => 1, clearTimeout() {},
        fetch: async () => {
            if (fail) throw new Error('Cannot connect to AI server');
            return { ok: false, status: 503, statusText: 'Service Unavailable',
                headers: { get: () => 'application/json' },
                text: async () => JSON.stringify({ detail: 'Missing yolo11n-pose.pt' }) };
        },
        chrome: { runtime: { onMessage: { addListener(fn) { listener = fn; } } } }
    });
    vm.runInContext(read('extension/background.js'), context);
    const request = () => new Promise(resolve => listener({ action: 'PROXY_FETCH', url: 'http://127.0.0.1:5000/predict' }, {}, resolve));
    const response = await request();
    assert.equal(response.status, 503);
    assert.equal(response.data.detail, 'Missing yolo11n-pose.pt');
    fail = true;
    assert.equal((await request()).error, 'Cannot connect to AI server');
});

for (const file of ['web_client/devtools_snippet.js', 'extension/bundle.js', 'web_client/autocvat_widget.user.js']) {
    test(`${file}: quality controls update actual inference settings`, () => {
        const elements = new Map();
        const stored = new Map();
        const document = {getElementById(id) {
            if (!elements.has(id)) elements.set(id, {addEventListener(event, fn) { this[event] = fn; }});
            return elements.get(id);
        }};
        const context = vm.createContext({document, CONFIG:{conf:0.2, imgsz:1280, highRecall:true}, localStorage:{setItem:(key,value)=>stored.set(key,value)}});
        vm.runInContext(extractFunction(file, 'function bindInferenceSettings(', 'function evaluateOptimalModel(') + '\nbindInferenceSettings();', context);
        elements.get('autocvat-conf-slider').input({target:{value:'0.45'}});
        elements.get('autocvat-imgsz-select').change({target:{value:'1536'}});
        elements.get('autocvat-high-recall-toggle').change({target:{checked:false}});
        elements.get('autocvat-calibration-toggle').change({target:{checked:false}});
        assert.equal(context.CONFIG.conf, 0.45);
        assert.equal(context.CONFIG.imgsz, 1536);
        assert.equal(context.CONFIG.highRecall, false);
        assert.equal(context.CONFIG.calibrateLandmarks, false);
        assert.equal(elements.get('autocvat-conf-val').textContent, '0.45');
        assert.equal(stored.get('autocvat_high_recall'), 'false');
    });
    test(`${file}: HTTPS errors show a reason and timeout cleans up`, async () => {
        let handler;
        let timeout;
        let response = { ok: false, status: 0, error: 'Cannot connect to AI server' };
        const window = {
            location: { protocol: 'https:' },
            addEventListener(type, fn) { handler = fn; },
            removeEventListener() { handler = null; },
            postMessage(message) {
                if (response) handler({ source: window, data: { type: 'AUTOCVAT_PROXY_RESPONSE', reqId: message.reqId, response } });
            }
        };
        const context = vm.createContext({
            window, FormData, Blob,
            setTimeout(fn) { timeout = fn; return 1; }, clearTimeout() {},
            fetch: () => { throw new Error('Must use extension bridge on HTTPS'); }
        });
        vm.runInContext(extractFunction(file, 'async function smartFetch(', 'async function getFrameBlob(') + '\nthis.request = smartFetch;', context);
        await assert.rejects(context.request('http://127.0.0.1:5000/predict'), /Cannot connect/);
        assert.equal(handler, null);
        response = { ok: false, status: 503, data: { detail: 'Missing pose weights' } };
        assert.match(await (await context.request('http://127.0.0.1:5000/predict')).text(), /Missing pose weights/);
        response = null;
        const pending = context.request('http://127.0.0.1:5000/predict');
        timeout();
        await assert.rejects(pending, /Reload extension/);
        assert.equal(handler, null);
    });

    test(`${file}: skeleton payload uses child points and validates topology`, () => {
        const context = vm.createContext({});
        vm.runInContext(extractFunction(file, 'function adaptFaceShapeToLabel(', 'async function pushShapesToCvat(') + '\nthis.format = formatCvatShape;', context);
        const label = { id: 10, name: 'longmaytrai', type: 'skeleton', sublabels: [
            { id: 11, name: 'a', type: 'points', attributes: [] },
            { id: 12, name: 'b', type: 'points', attributes: [] }
        ] };
        const raw = { type: 'polyline', frame: 30, label_id: 10, points: [1, 2, 3, 4] };
        const result = context.format(raw, label);
        assert.equal(result.type, 'skeleton');
        assert.equal(result.points.length, 0);
        assert.equal(result.elements.length, 2);
        assert.equal(result.elements[0].label_id, 11);
        assert.equal(result.elements[0].points.length, 2);
        assert.equal(result.elements[1].points[0], 3);
        const named = context.format({ ...raw, type: 'skeleton', elements: [
            { name: 'b', points: [3, 4], outside: true }, { name: 'a', points: [1, 2] }
        ] }, label);
        assert.equal(named.elements[0].points[0], 1);
        assert.equal(named.elements[1].outside, true);
        assert.throws(() => context.format({ ...raw, type: 'skeleton', elements: [
            { name: 'a', points: [1, 2] }, { name: 'unknown', points: [3, 4] }
        ] }, label), /Không tìm thấy điểm/);
        const closed = context.format({ ...raw, type: 'polygon', points: [1, 2, 3, 4, 1, 2] }, label);
        assert.equal(closed.elements.length, 2);
        assert.throws(() => context.format({ ...raw, type: 'rectangle' }, label), /Skeleton/);
        assert.throws(() => context.format({ ...raw, points: [1, 2] }, label), /2.*1/);
        assert.throws(() => context.format({ ...raw, points: [1, 2, NaN, 4] }, label), /tọa độ/);
        assert.throws(() => context.format(raw, { ...label, sublabels: [] }), /điểm con/);
    });

    test(`${file}: face contours match 4-point nose, 6-point eyes and 12/8-point lips`, () => {
        const context = vm.createContext({});
        vm.runInContext(extractFunction(file, 'function adaptFaceShapeToLabel(', 'async function pushShapesToCvat(') + '\nthis.adapt = adaptFaceShapeToLabel; this.format = formatCvatShape;', context);
        const specifications = [
            ['longmaytrai', 5, 5], ['longmayphai', 5, 5], ['songmui', 6, 4],
            ['mattrai', 16, 6], ['matphai', 16, 6], ['moingoai', 21, 12], ['moitrong', 21, 8],
            ['mattrai', 16, 8], ['matphai', 16, 8], ['moingoai', 21, 16], ['moitrong', 21, 12]
        ];
        for (const [name, sourceCount, targetCount] of specifications) {
            const shape = { type: ['songmui', 'longmaytrai', 'longmayphai'].includes(name) ? 'polyline' : 'polygon',
                label_name: name, label_id: 1, frame: 30,
                points: Array.from({ length: sourceCount }, (_, index) => [index, index + 0.5]).flat() };
            const label = { id: 1, type: 'skeleton', name, sublabels: Array.from({ length: targetCount }, (_, index) => ({ id: 100 + index, name: String(index), type: 'points' })) };
            const adapted = context.adapt(shape, label);
            const payload = context.format(shape, label);
            assert.equal(adapted.points.length, targetCount * 2, name);
            assert.equal(payload.elements.length, targetCount, name);
            assert.equal(payload.points.length, 0);
            assert.deepEqual(JSON.parse(JSON.stringify(payload.elements.flatMap(element => element.points))), JSON.parse(JSON.stringify(adapted.points)));
            assert.equal(shape.points.length, sourceCount * 2, 'Original inference result is not mutated');
            if (name === 'songmui') {
                assert.deepEqual(JSON.parse(JSON.stringify(adapted.points)), [0, 0.5, 1, 1.5, 2, 2.5, 5, 5.5]);
            }
            if (name.startsWith('mat') && targetCount === 8) {
                assert.deepEqual(JSON.parse(JSON.stringify(adapted.points.filter((_, index) => index % 2 === 0))), [0, 14, 12, 10, 8, 6, 4, 2]);
            }
            // Reformatting the preview must preserve exactly the displayed anchors.
            assert.deepEqual(JSON.parse(JSON.stringify(context.format(adapted, label))), JSON.parse(JSON.stringify(payload)));
        }
    });

    test(`${file}: unsupported schemas are reported together before preview`, () => {
        const labels = [{ id: 1, name: 'custom_one' }, { id: 2, name: 'custom_two' }].map(label => ({
            ...label, type: 'skeleton', sublabels: Array.from({ length: 4 }, (_, index) => ({ id: label.id * 10 + index, type: 'points' }))
        }));
        const context = vm.createContext({ CONFIG: { cvatLabels: labels } });
        vm.runInContext(extractFunction(file, 'function adaptFaceShapeToLabel(', 'async function pushShapesToCvat(') + '\nthis.prepare = prepareShapesForCvat;', context);
        assert.throws(() => context.prepare(labels.map(label => ({ type: 'polyline', label_id: label.id, label_name: label.name, points: [1, 2, 3, 4] }))), error =>
            /custom_one/.test(error.message) && /custom_two/.test(error.message));
    });
}

test('loader waits for CVAT, retries injection and respects a closed widget', () => {
    let tick;
    let root = false;
    let cvat = false;
    let callback;
    let requests = 0;
    const context = vm.createContext({
        window: { location: { pathname: '/', href: 'https://internal.example/' } },
        document: {
            readyState: 'complete', title: '',
            getElementById: id => id === 'autocvat-widget-root' && root,
            querySelector: () => cvat
        },
        chrome: { runtime: { sendMessage(message, cb) {
            assert.equal(message.action, 'INJECT_WIDGET');
            requests++;
            callback = cb;
        } } },
        setInterval: fn => { tick = fn; }, console: quiet
    });
    vm.runInContext(read('extension/content_loader.js'), context);
    assert.equal(requests, 0);
    cvat = true; // CVAT renders after the initial page load, with no URL change.
    tick();
    tick();
    assert.equal(requests, 1); // Do not duplicate an in-flight injection.
    callback({ ok: false, error: 'Temporary failure' });
    tick();
    assert.equal(requests, 2);
    root = true;
    callback({ ok: true });
    tick();
    root = false; // User closes the widget.
    tick();
    assert.equal(requests, 2);
    context.window.location.href += 'tasks/1/jobs/2';
    tick();
    assert.equal(requests, 3);

    const manifest = JSON.parse(read('extension/manifest.json'));
    assert.ok(manifest.permissions.includes('scripting'));
    assert.equal(manifest.content_scripts.find(s => s.js.includes('content_loader.js')).world, 'ISOLATED');
});

test('background injects into the requesting frame and reports failures', async () => {
    let listener;
    const calls = [];
    let fail = false;
    let mounted = true;
    const context = vm.createContext({ console: quiet, chrome: {
        runtime: { id: 'extension-id', onMessage: { addListener(fn) { listener = fn; } } },
        scripting: { async executeScript(options) {
            calls.push(options);
            if (fail) throw new Error('Permission denied');
            return [{ result: options.func ? mounted : undefined }];
        } }
    } });
    vm.runInContext(read('extension/background.js'), context);
    const sender = { id: 'extension-id', tab: { id: 42 }, frameId: 3 };
    const inject = (from = sender) => new Promise(resolve => listener({ action: 'INJECT_WIDGET' }, from, resolve));
    assert.equal((await inject()).ok, true);
    assert.equal(calls[0].target.tabId, 42);
    assert.equal(calls[0].target.frameIds[0], 3);
    assert.equal(calls[0].world, 'MAIN');
    assert.equal(calls[0].files[0], 'bundle.js');
    mounted = false;
    assert.equal((await inject()).ok, false);
    fail = true;
    assert.equal((await inject()).error, 'Permission denied');
    const count = calls.length;
    assert.equal((await inject({ id: 'other-extension', tab: { id: 42 } })).ok, false);
    assert.equal((await inject({ id: 'extension-id' })).ok, false);
    assert.equal(calls.length, count);
});

function annotationContext(file, { shapes = [], review = true, imageError = false, previewError = false } = {}) {
    let preview;
    let saves = 0;
    const noop = () => {};
    const context = vm.createContext({
        CONFIG: { isProcessing: false, cvatLabels: [{ id: 1, name: 'person', enabled: true }] },
        getJobIdFromUrl: () => 2, getCurrentFrameNumber: () => 0,
        btnAnnotateCurrent: { disabled: false },
        startLiveProgress: noop, updateLiveProgress: noop, finishLiveProgress: noop,
        async getFrameBlob() { if (imageError) throw new Error('Image failed'); return {}; },
        FormData: class { append() {} },
        modelSelect: { value: 'yolo11n.pt' }, reviewToggle: { checked: review },
        document: { getElementById: () => ({ value: '150' }) },
        smartFetch: async () => ({ ok: true, json: async () => ({ shapes }) }),
        prepareShapesForCvat: shapes => shapes,
        statusMsg: { textContent: '' }, alert: noop, console: quiet,
        openPreviewModal(...args) { if (previewError) throw new Error('Preview failed'); preview = args; },
        pushShapesToCvat: async (jobId, approved) => { saves += approved.length; }, triggerCvatCanvasRefresh: async () => {}
    });
    Object.assign(context.CONFIG, { conf: 0.2, iou: 0.7, imgsz: 640, minimizePoints: true });
    const source = read(file);
    const start = source.indexOf('    async function annotateCurrentFrame(');
    const end = source.indexOf('\n    // =========================================================================', start);
    assert.ok(start >= 0 && end > start);
    vm.runInContext(source.slice(start, end) + '\nthis.annotate = annotateCurrentFrame;', context);
    return { context, preview: () => preview, saves: () => saves };
}

for (const file of ['web_client/devtools_snippet.js', 'extension/bundle.js', 'web_client/autocvat_widget.user.js']) {
    test(`${file}: empty results and errors unlock the annotation button`, async () => {
        for (const options of [{}, { imageError: true }, { shapes: [{}], previewError: true }]) {
            const { context } = annotationContext(file, options);
            await context.annotate();
            assert.equal(context.CONFIG.isProcessing, false);
            assert.equal(context.btnAnnotateCurrent.disabled, false);
        }
    });
    test(`${file}: preview waits for confirmation; direct and batch save work`, async () => {
        for (const confirm of [true, false]) {
            const state = annotationContext(file, { shapes: [{}] });
            await state.context.annotate();
            assert.equal(state.saves(), 0);
            assert.equal(state.context.CONFIG.isProcessing, true);
            if (confirm) await state.preview()[4]([{}]);
            else state.preview()[5]();
            assert.equal(state.saves(), confirm ? 1 : 0);
            assert.equal(state.context.CONFIG.isProcessing, false);
            assert.equal(state.context.btnAnnotateCurrent.disabled, false);
        }
        const direct = annotationContext(file, { shapes: [{}], review: false });
        await direct.context.annotate();
        assert.equal(direct.saves(), 1);
        assert.equal(direct.context.CONFIG.isProcessing, false);
        const batch = annotationContext(file, { shapes: [{}] });
        batch.context.CONFIG.isProcessing = true;
        await batch.context.annotate(0, true);
        assert.equal(batch.saves(), 1);
        assert.equal(batch.preview(), undefined);
        assert.equal(batch.context.CONFIG.isProcessing, true);
        const uncertain = annotationContext(file, {shapes:[{requires_confirmation:true}], review:false});
        await uncertain.context.annotate();
        assert.equal(uncertain.saves(), 0);
        assert.equal(uncertain.context.CONFIG.isProcessing, false);
    });
}
