// ==UserScript==
// @name         AutoCVAT Assistant - Team A-005 Crack The Egg
// @namespace    http://tampermonkey.net/
// @version      2.22.0
// @description  AutoCVAT PAL/BBox: preview predictions, confirmed CVAT writes and S2 assessment review.
// @author       AutoCVAT Team A-005
// @match        https://cvat.edufun.ai/*
// @match        https://*.edufun.ai/*
// @match        https://*.cvat.ai/*
// @match        https://cvat.ai/*
// @match        http://localhost:*/*
// @match        http://127.0.0.1:*/*
// @match        *://*/*
// @include      *://*cvat*/*
// @include      *://*/tasks/*/jobs/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

/** AutoCVAT v2.22.0 — BBox and PAL assessment review. */
(function () {
    'use strict';
    window.__AUTOCVAT_CLEANUP__?.();
    document.getElementById('autocvat-widget-root')?.remove();
    document.getElementById('autocvat-styles')?.remove();
    const APP_VERSION = '2.22.0';
    const CONFIG = {serverUrl: localStorage.getItem('autocvat_server_url') || 'http://127.0.0.1:5000'};
    const state = {labels: [], job: null, preview: null, imageUrl: null, busy: false};
    const UNDO_KEY = 'autocvat_bbox_undo_v1';
    const disposers = [];
    window.__AUTOCVAT_LOADED__ = true;
    const root = document.createElement('section');
    root.id = 'autocvat-widget-root';
    root.innerHTML = `
        <header id="autocvat-drag-handle"><strong>AutoCVAT · PAL / BBox</strong>
            <span id="autocvat-header-version">v${APP_VERSION}</span><button id="autocvat-collapse" title="Thu gọn / mở">−</button></header>
        <div id="autocvat-body">
            <p id="autocvat-status" role="status">Đang kết nối…</p>
            <label>AI Server <input id="autocvat-server" type="url" aria-label="AI Server"></label>
            <button id="autocvat-connect">Kết nối lại</button>
            <hr><h3>1. Pre-label BBox</h3>
            <p id="autocvat-job-info">Mở một Job CVAT, sau đó bấm Nạp Job.</p>
            <button id="autocvat-load-job">Nạp Job / nhãn</button>
            <label>Model đã cài <select id="autocvat-model"><option value="">Chờ kết nối server</option></select></label>
            <div class="autocvat-row"><label>Frame <input id="autocvat-frame" type="number" min="0" step="1"></label>
                <button id="autocvat-current-frame">Lấy frame hiện tại</button></div>
            <div class="autocvat-row"><label>Confidence <input id="autocvat-conf" type="number" value="0.20" min="0.01" max="1" step="0.01"></label>
                <label>IoU NMS <input id="autocvat-iou" type="number" value="0.65" min="0.01" max="1" step="0.01"></label></div>
            <button id="autocvat-predict" class="primary">Chạy detector → xem preview</button>
            <p class="note">Confidence không phải độ chính xác. Chỉ chạy model được chọn; thiếu weights sẽ báo lỗi.</p>
            <div id="autocvat-preview" hidden>
                <div id="autocvat-preview-image"></div><p id="autocvat-preview-info"></p>
                <button id="autocvat-apply" class="primary">Xác nhận thêm BBox vào CVAT</button>
                <button id="autocvat-download">Tải prediction JSON</button>
            </div>
            <button id="autocvat-undo">Hoàn tác lần thêm BBox gần nhất</button>
            <p class="note">Chỉ thêm shape mới; giữ annotation, tracks, tags hiện có. CVAT sẽ tải lại sau khi ghi. Không ghi khi chưa xác minh trạng thái lưu.</p>
            <hr><h3>2. Xem kết quả PAL (S2)</h3>
            <p class="note">Nạp assessments.jsonl do pipeline PAL xuất. Bảng đọc nguyên kết quả; không tự tính score hoặc gán score của file này cho prediction vừa chạy.</p>
            <input id="autocvat-s2-file" type="file" accept=".jsonl,.json">
            <p id="autocvat-s2-summary">Chưa nạp S2. Thuật toán PAL mới chưa tích hợp vào backend.</p>
            <div id="autocvat-s2-table" class="autocvat-scroll"></div>
            <p class="note">Quality score chỉ xét các box đang có. pal_score dùng chọn ảnh; effort_proxy chưa phải công sửa thực tế. “—” là thiếu kết quả, không phải 0.</p>
        </div>`;
    const styles = document.createElement('style');
    styles.id = 'autocvat-styles';
    styles.textContent = `
        #autocvat-widget-root{position:fixed;right:16px;top:60px;width:380px;max-width:calc(100vw - 24px);z-index:2147483000;background:#fff;color:#172033;border:1px solid #bdc7d8;border-radius:10px;box-shadow:0 10px 40px #15263a33;font:13px/1.45 system-ui,sans-serif;text-align:left}
        #autocvat-widget-root *{box-sizing:border-box}#autocvat-widget-root [hidden]{display:none!important}
        #autocvat-drag-handle{display:flex;align-items:center;gap:8px;padding:12px;background:#15263a;color:#fff;border-radius:9px 9px 0 0;cursor:move;touch-action:none}
        #autocvat-header-version{margin-left:auto;font-size:11px}#autocvat-body{padding:12px;max-height:calc(100vh - 150px);overflow:auto}
        #autocvat-widget-root h3{font-size:14px;margin:12px 0 8px}#autocvat-widget-root p{margin:8px 0}
        #autocvat-widget-root label{display:block;margin:8px 0}#autocvat-widget-root input,#autocvat-widget-root select{display:block;width:100%;padding:6px;margin-top:3px;border:1px solid #b8c2d4;border-radius:4px;background:#fff;color:#172033;font:inherit}
        #autocvat-widget-root button{font:inherit;border:1px solid #a8b5c9;border-radius:5px;background:#f3f6fb;color:#172033;padding:6px 9px;margin:3px 3px 3px 0;cursor:pointer}
        #autocvat-widget-root button.primary{background:#165cbd;color:#fff;border-color:#165cbd}#autocvat-widget-root button:disabled{opacity:.5;cursor:wait}
        #autocvat-widget-root .note{color:#59677c;font-size:11px}#autocvat-widget-root .autocvat-row{display:flex;align-items:end;gap:8px}#autocvat-widget-root .autocvat-row>*{flex:1;min-width:0}
        #autocvat-widget-root hr{border:0;border-top:1px solid #dce2eb;margin:14px 0}#autocvat-status[data-error=true]{color:#b42318}
        #autocvat-preview-image{position:relative}#autocvat-preview-image img{width:100%;display:block}#autocvat-preview-image svg{position:absolute;inset:0;width:100%;height:100%}
        #autocvat-widget-root .autocvat-scroll{overflow:auto;max-height:260px}#autocvat-widget-root table{font:10px/1.4 monospace;border-collapse:collapse}#autocvat-widget-root td,#autocvat-widget-root th{border:1px solid #dce2eb;padding:5px;white-space:nowrap}`;
    document.head.appendChild(styles);
    document.body.appendChild(root);
    const element = id => root.querySelector('#autocvat-' + id);
    const statusMsg = element('status');
    function status(message, error = false) {
        statusMsg.textContent = message;
        statusMsg.dataset.error = String(error);
    }
    element('server').value = CONFIG.serverUrl;
    function getJobIdFromUrl() {
        return (window.location.pathname.match(/\/jobs\/(\d+)/) || [])[1] || null;
    }

    function getCurrentFrameNumber() {
        const context = getCvatInternalContext();
        const reduxFrame = context.reduxStore?.getState()?.annotation?.player?.frame?.number;
        if (Number.isInteger(reduxFrame)) return reduxFrame;
        const input = document.querySelector('.cvat-player-frame-selector input') ||
            document.querySelector('input[aria-label="Frame"]');
        const value = Number(input?.value);
        return input && Number.isInteger(value) ? value : null;
    }

    function getCsrfToken() {
        return (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';
    }

    async function cvatJson(path, options = {}) {
        const headers = {...(options.headers || {})};
        if (options.method && options.method !== 'GET') {
            headers['Content-Type'] = 'application/json';
            const token = getCsrfToken();
            if (token) headers['X-CSRFToken'] = token;
        }
        const response = await fetch(path, {...options, credentials: 'include', headers});
        if (!response.ok) throw new Error(`CVAT HTTP ${response.status}: ${(await response.text()).slice(0, 250)}`);
        return response.json();
    }

    async function loadJobContext() {
        const id = getJobIdFromUrl();
        if (!id) throw new Error('Mở trang Job CVAT để lấy ảnh và nhãn.');
        const job = await cvatJson(`/api/jobs/${id}`);
        const taskId = job.task_id;
        let labels = [];
        let next = `/api/labels?task_id=${taskId}&page_size=100`;
        while (next) {
            const page = await cvatJson(next);
            labels.push(...(Array.isArray(page) ? page : page.results || []));
            next = Array.isArray(page) ? null : page.next;
            if (next && new URL(next, window.location.href).origin !== window.location.origin) {
                throw new Error('Trang nhãn CVAT trả URL khác máy chủ.');
            }
        }
        state.job = {...job, id: Number(id)};
        state.labels = labels.filter(label => !label.type || ['rectangle', 'any'].includes(label.type));
        if (!state.labels.length) throw new Error('Job chưa có nhãn BBox.');
        return state.job;
    }

    async function frameBlob(jobId, frame) {
        for (const quality of ['original', 'compressed']) {
            const response = await fetch(`/api/jobs/${jobId}/data?type=frame&number=${frame}&quality=${quality}`,
                {credentials: 'include'});
            if (response.ok) return response.blob();
        }
        throw new Error(`Không lấy được ảnh gốc của frame ${frame}; không dùng ảnh canvas thay thế.`);
    }

    async function assertSavedContext(jobId) {
        if (String(getJobIdFromUrl()) !== String(jobId)) throw new Error('Bạn đã chuyển sang Job khác.');
        const annotations = getCvatInternalContext().jobInstance?.annotations;
        if (typeof annotations?.hasUnsavedChanges !== 'function') {
            throw new Error('Chưa xác minh được trạng thái lưu của CVAT; chỉ cho phép preview.');
        }
        if (await annotations.hasUnsavedChanges()) throw new Error('Hãy lưu chỉnh sửa đang mở trong CVAT trước.');
    }

    function getCvatInternalContext() {
        let jobInstance = null;
        let reduxStore = null;
        let changeFrameFn = null;

        if (window.cvat && window.cvat.job) {
            jobInstance = window.cvat.job;
        }

        const candidateElements = [
            document.querySelector('.cvat-annotation-header'),
            document.querySelector('.cvat-player-buttons'),
            document.querySelector('.cvat-canvas-container'),
            document.querySelector('.cvat-objects-sidebar'),
            document.getElementById('cvat-app'),
            document.querySelector('.cvat-app'),
            document.querySelector('.cvat-player'),
            document.getElementById('root')
        ];

        for (const el of candidateElements) {
            if (!el) continue;
            for (const key in el) {
                if (key.startsWith('__reactFiber$') || key.startsWith('__reactInternalInstance$')) {
                    let fiber = el[key];
                    let depth = 0;
                    while (fiber && depth < 100) {
                        if (!jobInstance && fiber.memoizedProps && fiber.memoizedProps.job) {
                            jobInstance = fiber.memoizedProps.job;
                        }
                        if (!reduxStore && fiber.stateNode && fiber.stateNode.store) {
                            reduxStore = fiber.stateNode.store;
                        }
                        if (!reduxStore && typeof fiber.memoizedProps?.store?.getState === 'function' &&
                            typeof fiber.memoizedProps.store.subscribe === 'function') {
                            reduxStore = fiber.memoizedProps.store;
                        }
                        if (!changeFrameFn && fiber.stateNode && typeof fiber.stateNode.changeFrame === 'function') {
                            changeFrameFn = fiber.stateNode.changeFrame.bind(fiber.stateNode);
                        }
                        if (!changeFrameFn && fiber.memoizedProps && typeof fiber.memoizedProps.onChangeFrame === 'function') {
                            changeFrameFn = fiber.memoizedProps.onChangeFrame;
                        }
                        fiber = fiber.return;
                        depth++;
                    }
                }
            }
        }

        return { jobInstance, reduxStore, changeFrameFn };
    }
    // =========================================================================
    // SMART FETCH PROXY (CHỐNG LỖI MIXED CONTENT TRÊN CVAT ONLINE HTTPS)
    // =========================================================================
    async function smartFetch(url, options = {}) {
        const isHttpsPage = window.location.protocol === 'https:';
        const isHttpTarget = url.startsWith('http://');

        // Nếu trang là HTTPS và gọi tới AI server HTTP -> Dùng extension proxy bridge
        if (isHttpsPage && isHttpTarget) {
            return new Promise(async (resolve, reject) => {
                const reqId = 'req_' + Date.now() + '_' + Math.random().toString(36).substr(2, 8);
                const timeoutId = setTimeout(() => {
                    window.removeEventListener('message', handler);
                    fetch(url, options).then(resolve).catch(reject);
                }, 35000);

                function handler(e) {
                    if (e.data && e.data.type === 'AUTOCVAT_PROXY_RESPONSE' && e.data.reqId === reqId) {
                        clearTimeout(timeoutId);
                        window.removeEventListener('message', handler);
                        const r = e.data.response;
                        if (!r) {
                            reject(new Error('Extension proxy không phản hồi.'));
                            return;
                        }
                        if (r.error === 'EXTENSION_CONTEXT_INVALIDATED') {
                            console.warn('[AutoCVAT] Cầu nối Extension vừa được nạp lại/reload. Đang chuyển sang fetch trực tiếp...');
                            fetch(url, options).then(resolve).catch(reject);
                            return;
                        }
                        const mockResp = {
                            ok: r.ok,
                            status: r.status,
                            statusText: r.statusText,
                            json: async () => typeof r.data === 'object' ? r.data : JSON.parse(r.data),
                            text: async () => typeof r.data === 'string' ? r.data : JSON.stringify(r.data)
                        };
                        resolve(mockResp);
                    }
                }

                window.addEventListener('message', handler);

                let bodyPayload = options.body;
                let bodyHeaders = { ...(options.headers || {}) };

                if (options.body instanceof FormData) {
                    const jsonBody = {};
                    for (const [key, val] of options.body.entries()) {
                        if (val instanceof Blob) {
                            const b64 = await new Promise((res) => {
                                const rd = new FileReader();
                                rd.onloadend = () => res(rd.result);
                                rd.readAsDataURL(val);
                            });
                            jsonBody['image_base64'] = b64;
                        } else {
                            try {
                                jsonBody[key] = JSON.parse(val);
                            } catch (e) {
                                jsonBody[key] = val;
                            }
                        }
                    }
                    bodyPayload = JSON.stringify(jsonBody);
                    bodyHeaders['Content-Type'] = 'application/json';
                }

                window.postMessage({
                    type: 'AUTOCVAT_PROXY_REQUEST',
                    reqId: reqId,
                    url: url,
                    options: {
                        method: options.method || 'GET',
                        headers: bodyHeaders,
                        body: bodyPayload
                    }
                }, '*');
            });
        }

        return fetch(url, options);
    }
    function annotationFingerprint(data) {
        return JSON.stringify([data.version, data.shapes || [], data.tracks || [], data.tags || []]);
    }

    function bboxCreatePayload(predictions, labels, frame, version) {
        if (!Number.isInteger(version)) throw new Error('CVAT thiếu version để kiểm tra thay đổi đồng thời.');
        const byId = new Map(labels.map(label => [Number(label.id), label]));
        return {version, shapes: predictions.map(shape => {
            const label = byId.get(Number(shape.label_id));
            if (shape.type !== 'rectangle' || !label || !Array.isArray(shape.points) ||
                shape.points.length !== 4 || !shape.points.every(Number.isFinite) ||
                shape.points[0] >= shape.points[2] || shape.points[1] >= shape.points[3]) {
                throw new Error('Prediction không phải BBox hợp lệ hoặc không khớp nhãn Job.');
            }
            const attributes = (label.attributes || []).map(spec => {
                let value = spec.default_value ?? spec.values?.[0] ?? '';
                const key = spec.name.toLowerCase();
                if (['truncated', 'occluded_level', 'can_review'].includes(key) && shape[key] !== undefined) {
                    const proposed = String(shape[key]);
                    if (!spec.values?.length || spec.values.includes(proposed)) value = proposed;
                }
                return {spec_id: Number(spec.id), value: String(value)};
            });
            return {type: 'rectangle', frame, label_id: Number(label.id), points: [...shape.points],
                occluded: !!shape.occluded, outside: false, z_order: 0, rotation: 0,
                attributes, source: 'auto', group: 0};
        })};
    }

    function validateCreatedShapes(before, response, requested) {
        const existing = new Set((before.shapes || []).map(shape => shape.id));
        const created = response.shapes || [];
        if (created.length !== requested.length || new Set(created.map(s => s.id)).size !== created.length ||
            created.some(s => !Number.isInteger(s.id) || existing.has(s.id))) {
            throw new Error('CVAT đã nhận request nhưng danh sách ID mới chưa xác minh được. Không gửi lại; hãy kiểm tra Job.');
        }
        created.forEach((shape, index) => {
            const wanted = requested[index];
            if (shape.type !== 'rectangle' || shape.label_id !== wanted.label_id || shape.frame !== wanted.frame ||
                JSON.stringify(shape.points) !== JSON.stringify(wanted.points)) {
                throw new Error('Kết quả CVAT không khớp preview. Không tự gửi lại request.');
            }
        });
        return created;
    }

    async function applyBBoxPreview(preview) {
        await assertSavedContext(preview.jobId);
        const path = `/api/jobs/${preview.jobId}/annotations/`;
        const current = await cvatJson(path);
        if (annotationFingerprint(current) !== annotationFingerprint(preview.snapshot)) {
            throw new Error('Annotation đã thay đổi kể từ preview. Chạy lại detector để đồng bộ.');
        }
        const payload = bboxCreatePayload(preview.shapes, state.labels, preview.frame, current.version);
        if (!payload.shapes.length) throw new Error('Không có BBox để ghi.');
        // Check session storage before writing so undo can survive page reload.
        sessionStorage.setItem(UNDO_KEY + '_probe', '1');
        sessionStorage.removeItem(UNDO_KEY + '_probe');
        const response = await cvatJson(path + '?action=create', {method: 'PATCH', body: JSON.stringify(payload)});
        const created = validateCreatedShapes(current, response, payload.shapes);
        const after = await cvatJson(path);
        if (JSON.stringify(after.tracks || []) !== JSON.stringify(current.tracks || []) ||
            JSON.stringify(after.tags || []) !== JSON.stringify(current.tags || []) ||
            (current.shapes || []).some(old => JSON.stringify((after.shapes || []).find(s => s.id === old.id)) !== JSON.stringify(old))) {
            throw new Error('Đã gửi request nhưng dữ liệu đọc lại có thay đổi ngoài dự kiến. Kiểm tra Job trước khi tiếp tục.');
        }
        if (created.some(s => !(after.shapes || []).some(item => item.id === s.id))) {
            throw new Error('Đã gửi request nhưng chưa đọc lại đủ shape mới. Kiểm tra Job; không tự gửi lại.');
        }
        sessionStorage.setItem(UNDO_KEY, JSON.stringify({jobId: preview.jobId, version: after.version,
            created: created.map(s => ({id: s.id, shape: after.shapes.find(item => item.id === s.id)}))}));
        return created.length;
    }

    async function undoLastBBoxApply() {
        const undo = JSON.parse(sessionStorage.getItem(UNDO_KEY) || 'null');
        if (!undo) throw new Error('Chưa có lần thêm BBox để hoàn tác trong phiên này.');
        await assertSavedContext(undo.jobId);
        const path = `/api/jobs/${undo.jobId}/annotations/`;
        const current = await cvatJson(path);
        if (current.version !== undo.version || undo.created.some(item =>
            JSON.stringify((current.shapes || []).find(s => s.id === item.id)) !== JSON.stringify(item.shape))) {
            throw new Error('Job đã thay đổi sau lần thêm BBox; không hoàn tác tự động.');
        }
        await cvatJson(path + '?action=delete', {method: 'PATCH', body: JSON.stringify({version: current.version,
            shapes: undo.created.map(item => ({id: item.id}))})});
        sessionStorage.removeItem(UNDO_KEY);
    }
    function parsePalAssessments(text) {
        const trimmed = text.trim();
        const rows = trimmed.startsWith('[') ? JSON.parse(trimmed) : trimmed.split(/\r?\n/).filter(Boolean).map(JSON.parse);
        const ids = new Set();
        for (const row of rows) {
            if (row.schema_version !== 'm31.pal.assessment.v1' || typeof row.image_id !== 'string' || ids.has(row.image_id)) {
                throw new Error('Không đúng định dạng S2 hoặc trùng image_id. Hãy chạy validator S1–S4.');
            }
            ids.add(row.image_id);
            for (const key of ['difficulty', 'novelty', 'relevance', 'pal_score', 'quality_score', 'expected_fp']) {
                if (row[key] !== null && (typeof row[key] !== 'number' || !Number.isFinite(row[key]))) {
                    throw new Error(`S2 có ${key} không hợp lệ; không thay giá trị thiếu bằng 0.`);
                }
            }
        }
        return rows;
    }

    function renderPalAssessments(rows, host) {
        host.replaceChildren();
        const fields = ['image_id', 'assessment_status', 'difficulty', 'novelty', 'relevance', 'pal_score',
            'priority_level', 'quality_score', 'expected_fp', 'effort_proxy', 'effort_level'];
        const table = document.createElement('table');
        const header = document.createElement('tr');
        for (const field of fields) {
            const cell = document.createElement('th'); cell.textContent = field; header.appendChild(cell);
        }
        table.appendChild(header);
        for (const row of rows) {
            const tr = document.createElement('tr');
            for (const field of fields) {
                const cell = document.createElement('td');
                const value = row[field];
                cell.textContent = value == null ? '—' : typeof value === 'number' ? String(Math.round(value * 1000) / 1000) : String(value);
                tr.appendChild(cell);
            }
            table.appendChild(tr);
        }
        host.appendChild(table);
    }
    async function backendJson(path, options = {}) {
        const response = await smartFetch(CONFIG.serverUrl + path, options);
        const text = await response.text();
        let data;
        try { data = JSON.parse(text); } catch { data = {detail: text}; }
        if (!response.ok) throw new Error(`AI Server HTTP ${response.status}: ${typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || data)}`);
        return data;
    }

    async function connect() {
        const url = new URL(element('server').value.trim());
        if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
            throw new Error('Địa chỉ AI Server phải là HTTP/HTTPS, không chứa thông tin đăng nhập.');
        }
        CONFIG.serverUrl = url.href.replace(/\/$/, '');
        localStorage.setItem('autocvat_server_url', CONFIG.serverUrl);
        const health = await backendJson('/health');
        const models = health.installed_models || [];
        const select = element('model');
        const current = select.value;
        select.replaceChildren();
        for (const name of models) {
            const option = document.createElement('option'); option.value = name; option.textContent = name;
            select.appendChild(option);
        }
        if (models.includes(current)) select.value = current;
        else if (models.includes('bdd10_best.pt')) select.value = 'bdd10_best.pt';
        if (!models.length) {
            const option = document.createElement('option'); option.value = ''; option.textContent = 'Chưa cài model BBox';
            select.appendChild(option);
        }
        status(`Đã kết nối · ${health.device_name || health.device || 'CPU'} · ${models.length} model BBox đã cài.`);
    }

    async function loadJob() {
        const job = await loadJobContext();
        element('job-info').textContent = `Job ${job.id} · ${state.labels.length} nhãn BBox · frame ${job.start_frame}–${job.stop_frame}`;
        const current = getCurrentFrameNumber();
        element('frame').value = current ?? job.start_frame;
        element('frame').min = job.start_frame;
        element('frame').max = job.stop_frame;
        state.preview = null;
        element('preview').hidden = true;
    }

    function renderPreview(preview, blob) {
        if (state.imageUrl) URL.revokeObjectURL(state.imageUrl);
        state.imageUrl = URL.createObjectURL(blob);
        const host = element('preview-image'); host.replaceChildren();
        const image = document.createElement('img'); image.src = state.imageUrl; image.alt = `Frame ${preview.frame}`;
        host.appendChild(image);
        const ns = 'http://www.w3.org/2000/svg';
        const svg = document.createElementNS(ns, 'svg');
        svg.setAttribute('viewBox', `0 0 ${preview.width} ${preview.height}`);
        for (const shape of preview.shapes) {
            const [x1, y1, x2, y2] = shape.points;
            const rect = document.createElementNS(ns, 'rect');
            for (const [key, value] of Object.entries({x: x1, y: y1, width: x2-x1, height: y2-y1,
                fill: 'none', stroke: '#ffcf33', 'stroke-width': Math.max(2, preview.width/500)})) rect.setAttribute(key, value);
            const title = document.createElementNS(ns, 'title');
            title.textContent = `${shape.label_name || shape.label_id} · confidence ${shape.confidence ?? '—'}`;
            rect.appendChild(title); svg.appendChild(rect);
        }
        host.appendChild(svg);
        element('preview').hidden = false;
        element('preview-info').textContent = `Frame ${preview.frame} · ${preview.shapes.length} BBox · ${preview.model}. Chỉ ghi sau khi xác nhận.`;
        element('apply').disabled = preview.shapes.length === 0;
    }

    async function predict() {
        if (!state.job || String(state.job.id) !== String(getJobIdFromUrl())) await loadJob();
        const frame = Number(element('frame').value);
        const conf = Number(element('conf').value), iou = Number(element('iou').value);
        const model = element('model').value;
        if (!model) throw new Error('Cài weights và chọn model BBox trước.');
        if (!Number.isInteger(frame) || frame < state.job.start_frame || frame > state.job.stop_frame) throw new Error('Frame ngoài phạm vi Job.');
        if (!(conf > 0 && conf <= 1 && iou > 0 && iou <= 1)) throw new Error('Confidence/IoU phải trong (0, 1].');
        state.preview = null;
        element('preview').hidden = true;
        const jobId = state.job.id;
        const snapshot = await cvatJson(`/api/jobs/${jobId}/annotations/`);
        const blob = await frameBlob(jobId, frame);
        const form = new FormData(); form.append('file', blob, `frame_${frame}.jpg`);
        form.append('task', 'detect'); form.append('model_name', model);
        form.append('conf', String(conf)); form.append('iou', String(iou));
        form.append('frame_number', String(frame));
        form.append('label_mapping', JSON.stringify(state.labels.map(label => ({cvat_id: label.id, name: label.name}))));
        const result = await backendJson('/predict', {method: 'POST', body: form});
        if (String(getJobIdFromUrl()) !== String(jobId)) throw new Error('Job đã thay đổi trong lúc chạy; bỏ kết quả.');
        if (!Number.isFinite(result.image_width) || !Number.isFinite(result.image_height) ||
            !Array.isArray(result.shapes) || result.shapes.some(s => s.type !== 'rectangle')) throw new Error('Backend không trả kết quả BBox hợp lệ.');
        const preview = {jobId, frame, snapshot, model: result.model_used || model,
            width: result.image_width, height: result.image_height, shapes: result.shapes, result};
        bboxCreatePayload(preview.shapes, state.labels, frame, snapshot.version);
        state.preview = preview;
        renderPreview(preview, blob);
        status(`Đã chạy detector: ${preview.shapes.length} BBox. Kiểm tra preview trước khi thêm vào CVAT.`);
    }

    function action(id, handler) {
        element(id).addEventListener('click', async () => {
            if (state.busy) return;
            state.busy = true;
            const buttons = [...root.querySelectorAll('button')];
            const previous = buttons.map(button => button.disabled);
            buttons.forEach(button => { button.disabled = true; });
            try { await handler(); } catch (error) { status(error.message || String(error), true); }
            finally {
                state.busy = false;
                buttons.forEach((button, index) => { button.disabled = previous[index]; });
                element('apply').disabled = !state.preview?.shapes.length;
            }
        });
    }
    action('connect', connect);
    action('load-job', loadJob);
    action('current-frame', () => {
        const frame = getCurrentFrameNumber();
        if (frame === null) throw new Error('Không đọc được frame đang mở; nhập số frame cần xử lý.');
        element('frame').value = frame;
    });
    action('predict', predict);
    action('apply', async () => {
        const preview = state.preview;
        if (!preview) throw new Error('Chạy detector để tạo preview trước.');
        if (!confirm(`Thêm ${preview.shapes.length} BBox vào Job ${preview.jobId}, frame ${preview.frame}?\nCác annotation hiện có được giữ. Trang sẽ tải lại sau khi lưu.`)) return;
        const count = await applyBBoxPreview(preview);
        state.preview = null;
        status(`Đã thêm ${count} BBox; đang tải lại CVAT. Có thể hoàn tác trong widget sau khi tải lại.`);
        window.location.reload();
    });
    action('undo', async () => {
        if (!confirm('Hoàn tác lần thêm BBox gần nhất? Chỉ xóa các shape do lần thêm đó tạo ra. Trang sẽ tải lại.')) return;
        await undoLastBBoxApply();
        window.location.reload();
    });
    action('download', () => {
        if (!state.preview) throw new Error('Chưa có prediction.');
        const blob = new Blob([JSON.stringify(state.preview.result, null, 2)], {type: 'application/json'});
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a'); anchor.href = url; anchor.download = `prediction_frame_${state.preview.frame}.json`;
        anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    element('s2-file').addEventListener('change', async event => {
        const file = event.target.files[0]; if (!file) return;
        try {
            const rows = parsePalAssessments(await file.text());
            renderPalAssessments(rows, element('s2-table'));
            const fixtures = rows.filter(row => row.is_fixture).length;
            element('s2-summary').textContent = `${file.name} · ${rows.length} ảnh · ${fixtures} fixture giả lập. Chỉ kiểm cấu trúc cơ bản trong trình duyệt; dùng validator để nghiệm thu S1–S4.`;
        } catch (error) { element('s2-table').replaceChildren(); element('s2-summary').textContent = error.message; }
    });
    element('collapse').addEventListener('click', () => { element('body').hidden = !element('body').hidden; });
    const popupMessage = event => {
        if (event.source === window && event.data?.type === 'AUTOCVAT_SHOW_OR_TOGGLE') {
            root.style.display = '';
            element('body').hidden = !element('body').hidden;
        }
    };
    window.addEventListener('message', popupMessage);
    disposers.push(() => window.removeEventListener('message', popupMessage));

    const dragHandle = element('drag-handle');
    const move = event => {
        if (!dragHandle.hasPointerCapture(event.pointerId)) return;
        root.style.left = Math.max(0, Math.min(window.innerWidth - root.offsetWidth, event.clientX - state.dragX)) + 'px';
        root.style.top = Math.max(0, Math.min(window.innerHeight - 40, event.clientY - state.dragY)) + 'px';
        root.style.right = 'auto';
    };
    dragHandle.addEventListener('pointerdown', event => {
        if (event.target.closest('button')) return;
        const bounds = root.getBoundingClientRect(); state.dragX = event.clientX - bounds.left; state.dragY = event.clientY - bounds.top;
        dragHandle.setPointerCapture(event.pointerId);
    });
    dragHandle.addEventListener('pointermove', move);
    window.__AUTOCVAT_CLEANUP__ = () => {
        disposers.forEach(dispose => dispose());
        if (state.imageUrl) URL.revokeObjectURL(state.imageUrl);
        root.remove(); styles.remove();
    };
    connect().catch(error => status(error.message + ' · Chạy python server.py trên máy cục bộ.', true));
    if (getJobIdFromUrl()) loadJob().catch(error => status(error.message, true));
})();
