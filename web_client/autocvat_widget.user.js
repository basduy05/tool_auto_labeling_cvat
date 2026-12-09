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
            <hr><h3>2. Đánh giá pre-label &amp; review (ACE)</h3>
            <p class="note">Backend chấm bằng pipeline PAL/ACE đã khóa (S1 + CLC + policy của profile). Thiếu hoặc lệch checkpoint/policy/class mapping thì báo lỗi, không tự đổi tham số. Mọi ảnh vẫn cần người review; không tự xóa.</p>
            <label>Bộ chấm (profile) <select id="autocvat-ace-profile"><option value="">Chờ kết nối server</option></select></label>
            <p id="autocvat-ace-profile-info" class="note"></p>
            <button id="autocvat-ace-eval-job" class="primary">Đánh giá dataset (cả Job)</button>
            <button id="autocvat-ace-eval-frame">Đánh giá ảnh hiện tại</button>
            <div class="autocvat-row"><label>Lần đánh giá đã lưu <select id="autocvat-ace-evals"><option value="">—</option></select></label>
                <button id="autocvat-ace-open">Mở</button></div>
            <button id="autocvat-ace-resume">Tiếp tục</button><button id="autocvat-ace-stop">Dừng</button><button id="autocvat-wide">Mở rộng khung</button>
            <label>Nhập scores.jsonl ACE đã có <input id="autocvat-ace-import" type="file" accept=".jsonl"></label>
            <p id="autocvat-ace-progress" role="status">Chưa chọn lần đánh giá.</p>
            <p id="autocvat-ace-provenance" class="note"></p>
            <div id="autocvat-ace-queue-box" hidden>
                <h3>Hàng đợi review</h3>
                <p id="autocvat-ace-totals" class="note"></p>
                <div class="autocvat-row"><label>Nhãn <select id="autocvat-ace-f-class"><option value="">Tất cả</option></select></label>
                    <label>Gợi ý <select id="autocvat-ace-f-hint"><option value="">Tất cả</option><option value="suspected_spurious">Nghi box thừa/sai</option><option value="suspected_duplicate">Nghi trùng box</option><option value="class_conflict">Nghi xung đột lớp</option><option value="localization_mismatch">Nghi vị trí/tỷ lệ</option><option value="suspected_missed">Nghi bỏ sót (toàn ảnh)</option></select></label></div>
                <div class="autocvat-row"><label>Mức review <select id="autocvat-ace-f-route"><option value="">Tất cả</option><option value="Manual">Kiểm tra đầy đủ/thủ công</option><option value="Hybrid-assisted">Kiểm tra tập trung</option><option value="Full-assisted">Kiểm tra nhanh</option></select></label>
                    <label>Trạng thái <select id="autocvat-ace-f-review"><option value="">Tất cả</option><option value="unreviewed">Chưa review</option><option value="in_review">Đang review</option><option value="reviewed">Đã review</option></select></label>
                    <label>Sắp xếp <select id="autocvat-ace-sort"><option value="risk">Mức review → tổng rủi ro</option><option value="effort">Tổng rủi ro</option><option value="quality">Chất lượng box TB (thấp trước)</option><option value="frame">Frame</option></select></label></div>
                <button id="autocvat-ace-next-image" class="primary">Ảnh cần kiểm tra tiếp theo</button><button id="autocvat-ace-next-box">Box cần kiểm tra tiếp theo</button>
                <div id="autocvat-ace-queue" class="autocvat-scroll"></div>
                <div class="autocvat-row"><button id="autocvat-ace-prev-page">‹ Trang trước</button><span id="autocvat-ace-page"></span><button id="autocvat-ace-next-page">Trang sau ›</button></div>
            </div>
            <div id="autocvat-ace-image-box" hidden>
                <h3 id="autocvat-ace-image-title"></h3>
                <p id="autocvat-ace-route"></p>
                <div class="autocvat-row autocvat-check"><label><input id="autocvat-ace-show-scores" type="checkbox"> Hiện điểm trên ảnh</label>
                    <label><input id="autocvat-ace-only-review" type="checkbox"> Chỉ box cần kiểm tra</label><button id="autocvat-ace-zoom-reset">Toàn ảnh</button></div>
                <div id="autocvat-ace-canvas"></div>
                <p id="autocvat-ace-legend" class="note"></p>
                <div id="autocvat-ace-boxes" class="autocvat-scroll"></div>
                <div id="autocvat-ace-box-detail" class="note"></div>
                <button id="autocvat-ace-start-review">Bắt đầu review ảnh</button><button id="autocvat-ace-confirm-review" class="primary">Xác nhận đã review ảnh</button>
                <button id="autocvat-ace-sync">Đồng bộ lại với CVAT</button>
                <p id="autocvat-ace-observed" class="note"></p>
            </div>
            <div id="autocvat-ace-delete-box" hidden>
                <h3>Box đã chọn để xóa</h3>
                <p id="autocvat-ace-selection" class="note"></p>
                <button id="autocvat-ace-delete">Xem lại &amp; xác nhận xóa</button><button id="autocvat-ace-clear-selection">Bỏ chọn tất cả</button>
            </div>
            <button id="autocvat-ace-undo-delete">Hoàn tác lần xóa box gần nhất</button>
            <h3>Báo cáo &amp; xuất</h3>
            <button id="autocvat-ace-report">Báo cáo theo nhãn</button><button id="autocvat-ace-work">Thao tác review đã ghi nhận</button>
            <div id="autocvat-ace-report-box" class="autocvat-scroll"></div>
            <div class="autocvat-row"><label>Xuất <select id="autocvat-ace-export"><option value="pre:jsonl">Kết quả trước sửa (JSONL)</option><option value="pre:csv">Kết quả trước sửa (CSV, mỗi box một dòng)</option><option value="events:jsonl">Thao tác review (JSONL)</option><option value="post:jsonl">Trạng thái sau sửa (JSONL)</option><option value="report:md">Báo cáo dễ đọc (Markdown)</option></select></label>
                <button id="autocvat-ace-download">Tải xuống</button></div>
            <hr><h3>3. Xem kết quả PAL cũ (S2)</h3>
            <p class="note">Nạp assessments.jsonl do pipeline PAL xuất. Bảng đọc nguyên kết quả; không tự tính score hoặc gán score của file này cho prediction vừa chạy.</p>
            <input id="autocvat-s2-file" type="file" accept=".jsonl,.json">
            <p id="autocvat-s2-summary">Chưa nạp S2. Bảng này chỉ đọc file S2 cũ; chấm điểm mới dùng mục 2.</p>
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
        #autocvat-widget-root .autocvat-scroll{overflow:auto;max-height:260px}#autocvat-widget-root[data-wide=true]{width:720px}
        #autocvat-widget-root .autocvat-check label{display:flex;align-items:center;gap:4px}#autocvat-widget-root .autocvat-check input{display:inline;width:auto;margin:0}
        #autocvat-ace-canvas svg{width:100%;display:block;background:#1d2433}#autocvat-ace-canvas rect{cursor:pointer}
        #autocvat-widget-root tr[data-active=true] td{background:#fff3c4}#autocvat-widget-root tr[data-clickable=true]{cursor:pointer}
        #autocvat-widget-root .ace-box{border:1px solid #dce2eb;border-radius:6px;padding:6px;margin:4px 0}#autocvat-widget-root .ace-box[data-active=true]{border-color:#165cbd;box-shadow:0 0 0 2px #165cbd55}
        #autocvat-widget-root .ace-tag{display:inline-block;border-radius:4px;padding:0 5px;margin-right:4px;font-size:11px;border:1px solid}
        #autocvat-widget-root .ace-lv-check_first{color:#9a3412;border-color:#ea580c;background:#fff1e6}#autocvat-widget-root .ace-lv-has_hint{color:#854d0e;border-color:#ca8a04;background:#fefce8}
        #autocvat-widget-root .ace-lv-less_flagged{color:#1e4d3a;border-color:#4d8f6f;background:#eef7f2}#autocvat-widget-root .ace-lv-unscored,#autocvat-widget-root .ace-lv-stale,#autocvat-widget-root .ace-lv-unknown{color:#475569;border-color:#94a3b8;background:#f1f5f9}
        #autocvat-widget-root .ace-thumb{width:72px;height:40px;object-fit:cover;display:block}
#autocvat-widget-root table{font:10px/1.4 monospace;border-collapse:collapse}#autocvat-widget-root td,#autocvat-widget-root th{border:1px solid #dce2eb;padding:5px;white-space:nowrap}`;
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
    // =========================================================================
    // ACE: đánh giá từ giao diện → hàng đợi → xem box → review/xóa có kiểm soát → hoàn tác → báo cáo
    // Mọi điểm, gợi ý và tuyến review đều do backend tính (/m31/ace/...). Widget không tự tạo điểm.
    // =========================================================================
    const ACE_SESSION_KEY = 'autocvat_ace_session_v1';
    const ACE_UNDO_KEY = 'autocvat_ace_delete_undo_v1';
    const ACE_IDLE_CAP_MS = 120000;
    const ace = {profiles: [], evalId: null, status: null, page: 1, pageSize: 20, queue: null, image: null,
        selectedBox: null, zoom: null, selection: new Map(), poll: null, review: null, imageUrl: null,
        frameMeta: null, storeUnsub: null, needBaseline: false};
    const HINT_VI = {suspected_spurious: 'Nghi box thừa/sai', suspected_duplicate: 'Nghi trùng box',
        class_conflict: 'Nghi xung đột lớp', localization_mismatch: 'Nghi vị trí/tỷ lệ box cần kiểm tra',
        suspected_missed: 'Nghi bỏ sót (cảnh báo toàn ảnh)'};
    const ROUTE_VI = {'Full-assisted': 'Kiểm tra nhanh', 'Hybrid-assisted': 'Kiểm tra tập trung',
        'Manual': 'Kiểm tra đầy đủ/thủ công'};
    const STATUS_VI = {ok: 'đã chấm', no_detection: 'không có detection', unavailable: 'không chấm được',
        failed: 'lỗi', missing: 'chưa có prediction'};
    const REVIEW_VI = {unreviewed: 'Chưa review', in_review: 'Đang review', reviewed: 'Đã review'};
    const STATE_VI = {queued: 'Đang chờ', running: 'Đang xử lý', done: 'Hoàn tất', failed: 'Thất bại',
        interrupted: 'Bị dừng (có thể tiếp tục)', imported: 'Nhập từ file'};
    const LEVEL_COLOR = {check_first: '#ea580c', has_hint: '#ca8a04', less_flagged: '#4d8f6f',
        unscored: '#94a3b8', stale: '#a855f7', unknown: '#94a3b8'};

    function aceStatus(message, error = false) {
        const el = element('ace-progress');
        el.textContent = message; el.dataset.error = String(error);
        if (error) status(message, true);
    }
    const fmt = (v, nd = 2) => v == null || !Number.isFinite(v) ? '—' : (Math.round(v * 10 ** nd) / 10 ** nd).toFixed(nd);
    function el(tag, text, attrs = {}) {
        const node = document.createElement(tag);
        if (text != null) node.textContent = String(text);
        for (const [k, v] of Object.entries(attrs)) {
            if (k === 'onclick') node.addEventListener('click', v);
            else if (k === 'className') node.className = v;
            else node.setAttribute(k, v);
        }
        return node;
    }
    function saveSession() {
        localStorage.setItem(ACE_SESSION_KEY, JSON.stringify({evalId: ace.evalId, imageId: ace.image?.image_id || null,
            page: ace.page, filters: currentFilters(), jobId: getJobIdFromUrl()}));
    }
    function currentFilters() {
        return {class: element('ace-f-class').value, hint: element('ace-f-hint').value,
            route: element('ace-f-route').value, review: element('ace-f-review').value, sort: element('ace-sort').value || 'risk'};
    }
    function profileName() {
        const name = element('ace-profile').value;
        if (!name) throw new Error('Chưa có profile ACE hợp lệ trên server (configs/ace_profiles.json).');
        const p = ace.profiles.find(x => x.name === name);
        if (!p?.ready) throw new Error(`Profile ${name} chưa dùng được: ${p?.error?.message || 'không rõ lý do'}`);
        return name;
    }

    async function aceLoadProfiles() {
        const data = await backendJson('/m31/ace/profiles');
        ace.profiles = Array.isArray(data.profiles) ? data.profiles : [];
        const select = element('ace-profile'); select.replaceChildren();
        for (const p of ace.profiles) {
            const option = document.createElement('option'); option.value = p.name;
            option.textContent = (p.ready ? '' : '⚠ ') + (p.label || p.name); select.appendChild(option);
        }
        if (!ace.profiles.length) {
            const option = document.createElement('option'); option.value = ''; option.textContent = 'Server chưa có profile ACE';
            select.appendChild(option);
        }
        const p = ace.profiles.find(x => x.ready) || ace.profiles[0];
        if (p) select.value = p.name;
        renderProfileInfo();
        await aceLoadEvalList();
    }
    function renderProfileInfo() {
        const p = ace.profiles.find(x => x.name === element('ace-profile').value);
        element('ace-profile-info').textContent = !p ? 'Không có profile: tạo configs/ace_profiles.json trên server.' :
            p.ready ? `Round ${p.round_id} · checkpoint ${String(p.checkpoint_sha256).slice(0, 12)} · policy ${p.policy_id} · ` +
                `S1 có ${p.n_images_s1} ảnh · effort ${p.effort_validated ? 'đã' : 'chưa'} kiểm chứng là dự đoán công sửa.` :
                `Không dùng được: [${p.error?.code}] ${p.error?.message}`;
    }
    async function aceLoadEvalList() {
        const data = await backendJson('/m31/ace/evaluations');
        const select = element('ace-evals'); select.replaceChildren();
        const empty = document.createElement('option'); empty.value = ''; empty.textContent = '—'; select.appendChild(empty);
        for (const e of data.evaluations || []) {
            const option = document.createElement('option'); option.value = e.eval_id;
            option.textContent = `${e.eval_id} · ${e.scope} · ${STATE_VI[e.state] || e.state} · ${e.processed}/${e.total}` +
                (e.cvat?.job_id ? ` · Job ${e.cvat.job_id}` : '');
            select.appendChild(option);
        }
    }

    // ---- CVAT job frames -> image names
    async function jobFrames() {
        if (!state.job || String(state.job.id) !== String(getJobIdFromUrl())) await loadJobContext();
        const job = state.job;
        const meta = await cvatJson(`/api/jobs/${job.id}/data/meta`);
        const frames = meta.frames || [];
        const deleted = new Set(meta.deleted_frames || []);
        const start = job.start_frame, stop = job.stop_frame;
        let list;
        if (frames.length === stop - start + 1) list = frames.map((f, i) => ({frame: start + i, name: f.name}));
        else if (frames.length > stop) list = frames.slice(start, stop + 1).map((f, i) => ({frame: start + i, name: f.name}));
        else throw new Error('Không ánh xạ được danh sách frame của Job sang tên ảnh; không đánh giá để tránh gán nhầm ảnh.');
        if (list.some(f => !f.name)) throw new Error('CVAT không trả tên ảnh cho mọi frame.');
        ace.frameMeta = {jobId: job.id, list};
        return list.filter(f => !deleted.has(f.frame));
    }

    async function aceEvaluate(scope) {
        const profile = profileName();
        const frames = await jobFrames();
        let chosen = frames;
        if (scope === 'image') {
            const current = getCurrentFrameNumber();
            if (current === null) throw new Error('Không đọc được frame đang mở.');
            chosen = frames.filter(f => f.frame === current);
            if (!chosen.length) throw new Error(`Frame ${current} không thuộc Job hoặc đã bị xóa.`);
        }
        const annotations = await cvatJson(`/api/jobs/${state.job.id}/annotations/`);
        resetEvalView();
        const created = await backendJson('/m31/ace/evaluations', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({profile, scope, frames: chosen,
                cvat: {job_id: state.job.id, task_id: state.job.task_id, annotation_version: annotations.version}})});
        ace.evalId = created.eval_id; ace.needBaseline = true; saveSession();
        aceStatus(`Đã tạo lần đánh giá ${created.eval_id} (${chosen.length} ảnh). Đang xử lý…`);
        await aceLoadEvalList();
        element('ace-evals').value = ace.evalId;
        startPolling();
    }

    function resetEvalView() {
        // Kết quả cũ không được hiển thị như thể thuộc lần đánh giá mới.
        stopPolling();
        ace.evalId = null; ace.status = null; ace.queue = null; ace.image = null; ace.selectedBox = null; ace.zoom = null;
        ace.selection.clear(); ace.page = 1; ace.needBaseline = false;
        element('ace-queue').replaceChildren(); element('ace-boxes').replaceChildren(); element('ace-canvas').replaceChildren();
        element('ace-report-box').replaceChildren(); element('ace-box-detail').replaceChildren();
        element('ace-queue-box').hidden = true; element('ace-image-box').hidden = true; element('ace-delete-box').hidden = true;
        element('ace-provenance').textContent = ''; element('ace-observed').textContent = '';
    }
    function stopPolling() { if (ace.poll) { clearTimeout(ace.poll); ace.poll = null; } }
    function startPolling() {
        stopPolling();
        const tick = async () => {
            const evalId = ace.evalId;
            try {
                const st = await backendJson(`/m31/ace/evaluations/${evalId}`);
                if (evalId !== ace.evalId) return;
                renderStatus(st);
                if (['queued', 'running'].includes(st.state)) { ace.poll = setTimeout(tick, 1000); await refreshQueue(); return; }
                ace.poll = null;
                await refreshQueue();
                if (ace.needBaseline && ['done', 'interrupted'].includes(st.state) && st.cvat?.job_id && String(st.cvat.job_id) === String(getJobIdFromUrl())) {
                    ace.needBaseline = false;
                    await syncCvat('baseline', null).catch(error => aceStatus('Đánh giá xong nhưng chưa đồng bộ CVAT: ' + error.message, true));
                }
            } catch (error) { aceStatus(error.message, true); }
        };
        tick();
    }
    function renderStatus(st) {
        ace.status = st;
        const c = st.counts || {};
        const parts = Object.entries(c).map(([k, v]) => `${STATUS_VI[k] || k} ${v}`).join(' · ');
        aceStatus(`[${STATE_VI[st.state] || st.state}] ${st.eval_id}: ${st.processed}/${st.total} ảnh` +
            (parts ? ` (${parts})` : '') + (st.error ? ` · ${st.error.code}: ${st.error.message}` : ''), st.state === 'failed');
        const p = st.provenance || {};
        const d = p.detector || {}, s = p.scorer || {}, pol = p.policy || {};
        element('ace-provenance').textContent = `Nguồn: ${p.source === 'imported_file' ? 'nhập từ file ' + (p.file_name || '') : 'server chấm'} · ` +
            `detector ${d.detector_id || '—'} / run ${d.run_id || '—'} / round ${d.round_id ?? '—'} / checkpoint ${String(d.checkpoint_sha256 || '—').slice(0, 12)} · ` +
            `bộ chấm ${s.estimator_id || '—'} (${s.calibration_status || 'chưa rõ hiệu chỉnh'}) · policy ${pol.policy_id || '—'}` +
            ` (effort ${pol.effort_validated ? 'đã' : 'chưa'} kiểm chứng) · lúc ${st.created_at} · annotation CVAT version ${p.cvat_annotation_version ?? '—'}`;
        const classes = element('ace-f-class');
        if (classes.children.length <= 1 && Array.isArray(d.class_names)) {
            for (const name of d.class_names) { const o = document.createElement('option'); o.value = name; o.textContent = name; classes.appendChild(o); }
        }
    }

    async function openEval(evalId) {
        if (!evalId) throw new Error('Chọn một lần đánh giá.');
        resetEvalView();
        ace.evalId = evalId; saveSession();
        startPolling();
    }

    // ---- queue
    async function refreshQueue() {
        if (!ace.evalId) return;
        const f = currentFilters();
        const params = new URLSearchParams({page: String(ace.page), page_size: String(ace.pageSize), sort: f.sort});
        for (const k of ['class', 'hint', 'route', 'review']) if (f[k]) params.set(k, f[k]);
        const evalId = ace.evalId;
        const q = await backendJson(`/m31/ace/evaluations/${evalId}/queue?${params}`);
        if (evalId !== ace.evalId) return;
        ace.queue = q; renderQueue(q);
    }
    function renderQueue(q) {
        element('ace-queue-box').hidden = false;
        const t = q.totals;
        element('ace-totals').textContent = `${t.images_processed}/${t.images_requested} ảnh đã xử lý · chờ ${t.images_pending} · ` +
            `đã chấm ${t.by_status.ok} · không có detection ${t.by_status.no_detection} · không chấm được ${t.by_status.unavailable} · ` +
            `lỗi ${t.by_status.failed} · chưa có prediction ${t.by_status.missing} · ${t.boxes} box (${t.boxes_scored} có điểm) · ` +
            `review: ${t.review.unreviewed} chưa / ${t.review.in_review} đang / ${t.review.reviewed} đã. ` +
            'Tổng rủi ro = expected_fp (tổng 1 − p_tp các box, tăng theo số box); chất lượng TB = trung bình điểm box. Hai số khác nhau.';
        const table = el('table');
        const head = el('tr');
        for (const h of ['Ảnh', 'Frame', 'Mức review', 'Tổng rủi ro', 'Chất lượng TB', 'Box (gợi ý)', 'Trạng thái', 'Review']) head.appendChild(el('th', h));
        table.appendChild(head);
        const jobId = state.job?.id || getJobIdFromUrl();
        for (const r of q.rows) {
            const tr = el('tr', null, {'data-clickable': 'true'});
            tr.dataset.active = String(ace.image?.image_id === r.image_id);
            const thumb = el('td');
            if (jobId && r.frame != null) {
                const img = el('img', null, {className: 'ace-thumb', alt: `frame ${r.frame}`, loading: 'lazy'});
                img.src = `/api/jobs/${jobId}/data?type=frame&number=${r.frame}&quality=compressed`;
                thumb.appendChild(img);
            }
            thumb.appendChild(el('div', r.image_id));
            tr.appendChild(thumb);
            tr.appendChild(el('td', r.frame ?? '—'));
            tr.appendChild(el('td', ROUTE_VI[r.route_proxy] || 'Kiểm tra đầy đủ/thủ công'));
            tr.appendChild(el('td', r.effort_score == null ? 'Chưa có điểm' : fmt(r.effort_score)));
            tr.appendChild(el('td', r.quality_score == null ? '—' : fmt(r.quality_score, 0) + '/100'));
            tr.appendChild(el('td', `${r.n_boxes} (${r.n_review_boxes})`));
            const st = STATUS_VI[r.status] || r.status;
            tr.appendChild(el('td', (r.status === 'no_detection' ? 'Không có detection – xem toàn ảnh' : st) +
                (r.error ? ` · ${r.error.code}` : '') + (r.stale ? ' · đã sửa, điểm cũ' : ''), {title: r.error?.message || ''}));
            tr.appendChild(el('td', REVIEW_VI[r.review_status] || r.review_status));
            tr.addEventListener('click', () => guarded(() => openImage(r.image_id)));
            table.appendChild(tr);
        }
        element('ace-queue').replaceChildren(table);
        const pages = Math.max(1, Math.ceil(q.n_filtered / q.page_size));
        element('ace-page').textContent = ` Trang ${q.page}/${pages} · ${q.n_filtered} ảnh khớp bộ lọc `;
    }

    // ---- CVAT navigation + selection (best effort, always verified)
    async function gotoFrame(frame) {
        if (frame == null) return false;
        if (getCurrentFrameNumber() === frame) return true;
        const ctx = getCvatInternalContext();
        try { if (ctx.changeFrameFn) await ctx.changeFrameFn(frame); } catch (error) { /* verified below */ }
        for (let i = 0; i < 10 && getCurrentFrameNumber() !== frame; i++) await new Promise(r => setTimeout(r, 150));
        return getCurrentFrameNumber() === frame;
    }
    function activateCvatShape(shapeId) {
        const store = getCvatInternalContext().reduxStore;
        const states = store?.getState()?.annotation?.annotations?.states || [];
        const obj = states.find(s => s.serverID === shapeId);
        if (!obj) return false;
        store.dispatch({type: 'ACTIVATE_OBJECT', payload: {activatedStateID: obj.clientID, activatedElementID: null, activatedAttributeID: null}});
        return true;
    }
    function watchCvatSelection() {
        const store = getCvatInternalContext().reduxStore;
        if (!store?.subscribe || ace.storeUnsub) return;
        let last = null;
        ace.storeUnsub = store.subscribe(() => {
            const a = store.getState()?.annotation?.annotations;
            const id = a?.activatedStateID ?? null;
            if (id === last || id === null || !ace.image) { last = id; return; }
            last = id;
            const obj = (a.states || []).find(s => s.clientID === id);
            const box = obj && ace.image.boxes.find(b => b.cvat?.shape_id === obj.serverID || b.cvat?.current_shape_id === obj.serverID);
            if (box) selectBox(box.box_id, {fromCvat: true});
        });
        disposers.push(() => { ace.storeUnsub?.(); ace.storeUnsub = null; });
    }

    async function openImage(imageId, {keepZoom = false} = {}) {
        if (!ace.evalId) throw new Error('Chưa mở lần đánh giá.');
        const evalId = ace.evalId;
        const detail = await backendJson(`/m31/ace/evaluations/${evalId}/images/${encodeURIComponent(imageId)}`);
        if (evalId !== ace.evalId) return;
        if (ace.image?.image_id !== imageId) finishReviewTimer(false);
        ace.image = detail; ace.selectedBox = null; if (!keepZoom) ace.zoom = null;
        element('ace-image-box').hidden = false;
        element('ace-image-title').textContent = `Ảnh ${detail.image_id} · frame ${detail.frame ?? '—'} · ${STATUS_VI[detail.status] || detail.status} · ` +
            REVIEW_VI[detail.review_status];
        const r = detail.route;
        element('ace-route').textContent = `${r.label}: ${r.why} ${r.validation_note} ${r.note}` +
            detail.region_hints.map(h => ` · ${h.label}: ${h.note}`).join('') +
            (detail.error ? ` · Lỗi ${detail.error.code}: ${detail.error.message}` : '');
        const p = detail.policy?.hint_params;
        element('ace-legend').textContent = 'Chú giải: ■ cam nét đứt = Ưu tiên kiểm tra · ■ vàng = Nên xem (có gợi ý) · ■ xanh = Ít bị cảnh báo (không phải chắc chắn đúng) · ' +
            '■ xám chấm = Chưa có điểm · ■ tím = Đã sửa thủ công/chưa chấm lại. ' +
            (p ? `Nguồn ngưỡng: policy ${detail.policy.policy_id}, t_fp = ${p.t_fp} (p_tp dưới ngưỡng → ưu tiên kiểm tra).` : 'Không có ngưỡng policy cho lần đánh giá này.');
        renderBoxes(); await renderCanvas();
        await backendJson(`/m31/ace/evaluations/${evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({cursor: {image_id: imageId, box_id: null}})}).catch(() => {});
        saveSession();
        if (detail.frame != null && String(ace.status?.cvat?.job_id) === String(getJobIdFromUrl())) {
            const moved = await gotoFrame(detail.frame);
            if (!moved) status(`Không tự chuyển được CVAT sang frame ${detail.frame}; hãy chuyển tay. Widget vẫn hiển thị đúng ảnh.`, true);
        }
        if (ace.queue) renderQueue(ace.queue);
    }

    function visibleBoxes() {
        const only = element('ace-only-review').checked;
        return ace.image.boxes.filter(b => !only || b.hints.length || b.hints_before_edit.length || b.priority.level === 'check_first');
    }
    function scoreText(b) {
        return b.score_100 == null ? `Chưa có điểm · ${b.unscored_reason || 'không rõ lý do'}` : `Điểm box: ${b.score_100}/100`;
    }
    function renderBoxes() {
        const host = element('ace-boxes'); host.replaceChildren();
        const tip = ace.image.tp_event + ' Bộ chấm: CLC chưa hiệu chỉnh thêm (calibration_status uncalibrated); ' +
            'kiểm chứng trên Test độc lập xem trong Báo cáo. Đây là điểm ước lượng, không phải accuracy đã đo.';
        const list = visibleBoxes();
        if (!list.length) host.appendChild(el('p', ace.image.boxes.length ? 'Không có box cần kiểm tra theo bộ lọc.' :
            'Ảnh không có detection: cần xem toàn ảnh, thuật toán không định vị vật bị bỏ sót.'));
        for (const b of list) {
            const card = el('div', null, {className: 'ace-box'});
            card.dataset.box = b.box_id; card.dataset.active = String(ace.selectedBox === b.box_id);
            card.appendChild(el('strong', `Box #${b.short_id} · ${b.class_name}`));
            const line = el('div');
            line.appendChild(el('span', scoreText(b), {title: tip}));
            line.appendChild(el('span', ' · '));
            line.appendChild(el('span', b.priority.label, {className: `ace-tag ace-lv-${b.priority.level}`, title: b.priority.source || ''}));
            card.appendChild(line);
            const hints = b.hints.length ? b.hints : b.hints_before_edit;
            if (hints.length) card.appendChild(el('div', (b.hints.length ? 'Gợi ý: ' : 'Gợi ý trước khi sửa: ') + hints.map(h => h.label).join(' · ')));
            if (b.cvat?.state && b.cvat.state !== 'mapped') card.appendChild(el('div', `CVAT: ${cvatStateText(b.cvat)}`, {className: 'note'}));
            const key = `${ace.image.image_id}|${b.box_id}`;
            const bar = el('div');
            bar.appendChild(el('button', 'Phóng to', {onclick: ev => { ev.stopPropagation?.(); zoomTo(b); }}));
            bar.appendChild(el('button', b.decision === 'keep' ? 'Đã giữ' : 'Giữ', {onclick: ev => { ev.stopPropagation?.(); guarded(() => keepBox(b)); }}));
            bar.appendChild(el('button', ace.selection.has(key) ? 'Bỏ chọn xóa' : 'Chọn xóa', {onclick: ev => { ev.stopPropagation?.(); toggleDelete(b); }}));
            bar.appendChild(el('button', 'Chi tiết', {onclick: ev => { ev.stopPropagation?.(); selectBox(b.box_id); showDetail(b); }}));
            card.appendChild(bar);
            card.addEventListener('click', () => selectBox(b.box_id));
            host.appendChild(card);
        }
    }
    function cvatStateText(m) {
        return {mapped: `shape #${m.shape_id}`, unmapped: 'chưa có shape CVAT tương ứng (chỉ là prediction)',
            ambiguous: 'nhiều shape khớp, không ghi', label_missing: m.message, deleted: 'đã xóa trên CVAT',
            relabeled: 'đã đổi lớp trên CVAT', geometry_changed: 'đã chỉnh tọa độ trên CVAT',
            not_synced: 'chưa đồng bộ CVAT'}[m.state] || m.state;
    }
    function showDetail(b) {
        const host = element('ace-box-detail'); host.replaceChildren();
        host.appendChild(el('strong', `Chi tiết box #${b.short_id} (${b.box_id})`));
        host.appendChild(el('div', `Confidence detector: ${fmt(b.conf, 3)} (điểm của detector, không phải điểm bộ đánh giá).`));
        host.appendChild(el('div', `Điểm box của bộ đánh giá: ${b.p_tp == null ? 'Chưa có điểm' : `p_tp = ${fmt(b.p_tp, 3)} → ${b.score_100}/100`}` +
            (b.p_tp_before_edit != null ? ` · trước khi sửa: ${fmt(b.p_tp_before_edit, 3)} (không dùng lại)` : '')));
        host.appendChild(el('div', ace.image.tp_event));
        if (b.score_reasons.length) host.appendChild(el('div', `Mã lý do bộ chấm: ${b.score_reasons.join(', ')}`));
        for (const h of (b.hints.length ? b.hints : b.hints_before_edit)) {
            host.appendChild(el('div', `• ${h.label}: ${h.evidence.text} Gợi ý kiểm tra: ${h.suggested_check} (${h.note})`));
        }
        host.appendChild(el('div', `CVAT: ${cvatStateText(b.cvat || {state: 'not_synced'})}`));
    }
    function selectBox(boxId, {fromCvat = false} = {}) {
        ace.selectedBox = boxId;
        const b = ace.image?.boxes.find(x => x.box_id === boxId);
        for (const card of element('ace-boxes').children) {
            if (card.dataset) card.dataset.active = String(card.dataset.box === boxId);
            if (card.dataset?.box === boxId) card.scrollIntoView?.({block: 'nearest'});
        }
        renderCanvasBoxes();
        if (b) {
            showDetail(b);
            backendJson(`/m31/ace/evaluations/${ace.evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({cursor: {image_id: ace.image.image_id, box_id: boxId}})}).catch(() => {});
            if (!fromCvat && b.cvat?.state === 'mapped') activateCvatShape(b.cvat.current_shape_id || b.cvat.shape_id);
        }
    }

    // ---- widget canvas: image + boxes, two-way linked with the list
    async function renderCanvas() {
        const host = element('ace-canvas'); host.replaceChildren();
        const d = ace.image;
        const jobId = ace.status?.cvat?.job_id;
        if (ace.imageUrl) { URL.revokeObjectURL(ace.imageUrl); ace.imageUrl = null; }
        const ns = 'http://www.w3.org/2000/svg';
        const svg = document.createElementNS(ns, 'svg');
        const w = d.image_width || 1280, h = d.image_height || 720;
        svg.setAttribute('viewBox', ace.zoom || `0 0 ${w} ${h}`);
        svg.setAttribute('id', 'autocvat-ace-svg');
        if (jobId && d.frame != null && String(jobId) === String(getJobIdFromUrl())) {
            try {
                ace.imageUrl = URL.createObjectURL(await frameBlob(jobId, d.frame));
                const img = document.createElementNS(ns, 'image');
                for (const [k, v] of Object.entries({href: ace.imageUrl, x: 0, y: 0, width: w, height: h})) img.setAttribute(k, v);
                svg.appendChild(img);
            } catch (error) { host.appendChild(el('p', 'Không tải được ảnh frame: ' + error.message, {className: 'note'})); }
        } else host.appendChild(el('p', 'Mở đúng Job CVAT của lần đánh giá để xem ảnh; vẫn hiện vị trí box.', {className: 'note'}));
        const layer = document.createElementNS(ns, 'g'); layer.setAttribute('id', 'autocvat-ace-layer');
        svg.appendChild(layer); host.appendChild(svg);
        ace.svgLayer = layer;
        renderCanvasBoxes();
    }
    function renderCanvasBoxes() {
        const layer = ace.svgLayer; if (!layer || !ace.image) return;
        layer.replaceChildren();
        const ns = 'http://www.w3.org/2000/svg';
        const showScores = element('ace-show-scores').checked;
        const stroke = Math.max(2, (ace.image.image_width || 1280) / 450);
        for (const b of visibleBoxes()) {
            const [x1, y1, x2, y2] = b.xyxy;
            const active = ace.selectedBox === b.box_id;
            const rect = document.createElementNS(ns, 'rect');
            const level = b.priority.level;
            for (const [k, v] of Object.entries({x: x1, y: y1, width: x2 - x1, height: y2 - y1, fill: active ? '#ffffff22' : 'none',
                stroke: LEVEL_COLOR[level] || '#94a3b8', 'stroke-width': active ? stroke * 2 : stroke,
                'stroke-dasharray': level === 'check_first' ? `${stroke * 4} ${stroke * 2}` : level === 'unscored' ? `${stroke} ${stroke * 2}` : ''})) rect.setAttribute(k, v);
            const title = document.createElementNS(ns, 'title');
            title.textContent = `#${b.short_id} · ${b.class_name} · ${scoreText(b)} · ${b.priority.label}`;
            rect.appendChild(title);
            rect.addEventListener('click', () => selectBox(b.box_id));
            layer.appendChild(rect);
            if (active || showScores) {
                const label = document.createElementNS(ns, 'text');
                for (const [k, v] of Object.entries({x: x1 + 2, y: Math.max(12, y1 - 4), fill: '#fff', stroke: '#000', 'stroke-width': 0.6,
                    'font-size': active ? stroke * 7 : stroke * 5, 'pointer-events': 'none'})) label.setAttribute(k, v);
                label.textContent = active ? `#${b.short_id} ${b.class_name} · ${b.score_100 == null ? 'chưa có điểm' : b.score_100 + '/100'}` : `#${b.short_id}`;
                layer.appendChild(label);
            }
        }
    }
    function zoomTo(b) {
        selectBox(b.box_id);
        const [x1, y1, x2, y2] = b.xyxy;
        const pw = Math.max(40, (x2 - x1) * 0.6), ph = Math.max(40, (y2 - y1) * 0.6);
        ace.zoom = `${x1 - pw} ${y1 - ph} ${x2 - x1 + 2 * pw} ${y2 - y1 + 2 * ph}`;
        root.querySelector('#autocvat-ace-svg')?.setAttribute('viewBox', ace.zoom);
    }

    // ---- review state, recorded time (not a predicted correction time)
    function onActivity() {
        const r = ace.review; if (!r) return;
        const now = Date.now(); r.active += Math.min(now - r.last, ACE_IDLE_CAP_MS); r.last = now;
    }
    for (const type of ['pointerdown', 'keydown', 'wheel']) {
        document.addEventListener?.(type, onActivity, true);
        disposers.push(() => document.removeEventListener?.(type, onActivity, true));
    }
    async function startReview() {
        if (!ace.image) throw new Error('Mở một ảnh trước.');
        await backendJson(`/m31/ace/evaluations/${ace.evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({image_id: ace.image.image_id, status: 'in_review'})});
        ace.review = {imageId: ace.image.image_id, evalId: ace.evalId, active: 0, last: Date.now()};
        await openImage(ace.image.image_id, {keepZoom: true}); await refreshQueue();
        status('Đang review ảnh. Sửa nhãn/tọa độ bằng công cụ CVAT và lưu (Ctrl+S); widget không tự đánh dấu đã review.');
    }
    function finishReviewTimer(send) {
        const r = ace.review; if (!r) return 0;
        onActivity(); ace.review = null;
        const seconds = Math.round(r.active / 100) / 10;
        if (send) backendJson(`/m31/ace/evaluations/${r.evalId}/events`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({type: 'review_time', image_id: r.imageId, active_seconds: seconds})}).catch(() => {});
        return seconds;
    }
    async function confirmReview() {
        if (!ace.image) throw new Error('Mở một ảnh trước.');
        if (!confirm(`Xác nhận bạn đã review xong ảnh ${ace.image.image_id} (frame ${ace.image.frame ?? '—'})?\n` +
            'Widget sẽ đọc lại annotation CVAT để ghi nhận thao tác thực tế. Hãy lưu CVAT trước.')) return;
        if (ace.status?.cvat?.job_id) {
            await assertSavedContext(ace.status.cvat.job_id);
            await syncCvat('after_review', [ace.image.frame]);
        }
        const seconds = ace.review?.imageId === ace.image.image_id ? finishReviewTimer(true) : null;
        await backendJson(`/m31/ace/evaluations/${ace.evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({image_id: ace.image.image_id, status: 'reviewed', confirmed_by_user: true})});
        await openImage(ace.image.image_id, {keepZoom: true}); await refreshQueue();
        status(`Đã ghi nhận review ảnh ${ace.image.image_id}` + (seconds != null ? ` · thời gian thao tác ghi nhận ${seconds}s.` : '.'));
    }
    async function keepBox(b) {
        const decision = b.decision === 'keep' ? 'none' : 'keep';
        await backendJson(`/m31/ace/evaluations/${ace.evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({image_id: ace.image.image_id, box_decisions: {[b.box_id]: decision}})});
        await openImage(ace.image.image_id, {keepZoom: true});
        selectBox(b.box_id);
    }
    async function nextImage() {
        await refreshQueue();
        const n = ace.queue?.next_image;
        if (!n) { status('Không còn ảnh chưa review theo bộ lọc hiện tại.'); return; }
        await openImage(n.image_id);
    }
    async function nextBox() {
        if (!ace.image) return nextImage();
        const list = visibleBoxes().filter(b => (b.hints.length || b.priority.level === 'check_first') && b.decision === 'none' &&
            !ace.selection.has(`${ace.image.image_id}|${b.box_id}`));
        const idx = list.findIndex(b => b.box_id === ace.selectedBox);
        const next = list[idx + 1] || (idx === -1 ? list[0] : null);
        if (next) { zoomTo(next); return; }
        status('Ảnh này không còn box gợi ý chưa xử lý; chuyển sang ảnh tiếp theo.');
        await nextImage();
    }

    // ---- CVAT sync: box <-> shape mapping, observed edits, stale scores
    async function syncCvat(phase, frames) {
        const jobId = ace.status?.cvat?.job_id;
        if (!jobId) throw new Error('Lần đánh giá không gắn với Job CVAT.');
        if (String(jobId) !== String(getJobIdFromUrl())) throw new Error(`Mở Job ${jobId} để đồng bộ.`);
        if (!state.job || String(state.job.id) !== String(jobId)) await loadJobContext();
        const ann = await cvatJson(`/api/jobs/${jobId}/annotations/`);
        const evalFrames = frames || (await allEvalFrames());
        const res = await backendJson(`/m31/ace/evaluations/${ace.evalId}/cvat-sync`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({job_id: Number(jobId), version: ann.version, phase, frames: evalFrames,
                labels: state.labels.map(l => ({id: l.id, name: l.name})),
                shapes: (ann.shapes || []).filter(s => evalFrames.includes(s.frame))})});
        const ops = Object.values(res.images).flatMap(i => i.ops || []);
        if (phase !== 'baseline' && ace.image) {
            const mine = res.images[ace.image.image_id];
            element('ace-observed').textContent = mine ? `Thao tác quan sát được trên frame ${mine.frame} (so với lúc đánh giá): ` +
                (mine.ops.length ? mine.ops.map(o => o.op).join(', ') : 'không có thay đổi') + `. Version CVAT ${mine.version}.` : '';
        }
        if (ace.image) await openImage(ace.image.image_id, {keepZoom: true});
        return ops;
    }
    async function allEvalFrames() {
        const frames = [];
        let page = 1;
        for (;;) {
            const q = await backendJson(`/m31/ace/evaluations/${ace.evalId}/queue?page=${page}&page_size=200&sort=frame`);
            frames.push(...q.rows.map(r => r.frame).filter(f => f != null));
            if (page * q.page_size >= q.n_filtered) break;
            page++;
        }
        return frames;
    }

    // ---- controlled delete (selected boxes only, verified mapping, version check, full undo)
    function toggleDelete(b) {
        const key = `${ace.image.image_id}|${b.box_id}`;
        if (ace.selection.has(key)) ace.selection.delete(key);
        else ace.selection.set(key, {imageId: ace.image.image_id, frame: ace.image.frame, boxId: b.box_id, shortId: b.short_id,
            className: b.class_name, xyxy: b.xyxy, cvat: b.cvat, hints: b.hints.map(h => h.type)});
        renderSelection(); renderBoxes();
    }
    function renderSelection() {
        const items = [...ace.selection.values()];
        element('ace-delete-box').hidden = !items.length;
        const onCvat = items.filter(i => i.cvat?.state === 'mapped');
        const local = items.filter(i => i.cvat?.state !== 'mapped');
        const frames = [...new Set(items.map(i => i.frame))].sort((a, b) => a - b);
        const conflict = items.filter(i => i.hints.some(t => ['class_conflict', 'localization_mismatch'].includes(t)));
        element('ace-selection').textContent = `${items.length} box đã chọn trên ${frames.length} frame (${frames.join(', ')}). ` +
            `${onCvat.length} box sẽ xóa annotation đã lưu trên CVAT (Job ${ace.status?.cvat?.job_id ?? '—'}); ` +
            `${local.length} box chỉ là prediction cục bộ (không có shape CVAT tương ứng) → chỉ đánh dấu loại, không ghi CVAT.` +
            (conflict.length ? ` Lưu ý: ${conflict.length} box có gợi ý cần đổi lớp/chỉnh tọa độ, xóa có thể không phải cách sửa đúng.` : '');
    }
    async function deleteSelected() {
        const items = [...ace.selection.values()];
        if (!items.length) throw new Error('Chưa chọn box nào.');
        const jobId = ace.status?.cvat?.job_id;
        const onCvat = items.filter(i => i.cvat?.state === 'mapped');
        const local = items.filter(i => i.cvat?.state !== 'mapped');
        const frames = [...new Set(onCvat.map(i => i.frame))];
        const text = `Xóa ${onCvat.length} annotation đã lưu trên CVAT (Job ${jobId}, frame ${frames.join(', ') || '—'}):\n` +
            onCvat.map(i => `  • frame ${i.frame} · #${i.shortId} ${i.className} (shape ${i.cvat.shape_id})`).join('\n') +
            `\nvà đánh dấu loại ${local.length} prediction cục bộ.\nChỉ xóa các box này; giữ annotation, tracks, tags khác. Có thể hoàn tác. Tiếp tục?`;
        if (!confirm(text)) return;
        if (onCvat.length) {
            if (String(jobId) !== String(getJobIdFromUrl())) throw new Error(`Mở Job ${jobId} trước khi xóa.`);
            await assertSavedContext(jobId);
            const path = `/api/jobs/${jobId}/annotations/`;
            const current = await cvatJson(path);
            const synced = syncedVersions();
            if (!synced.length || synced.some(v => v !== current.version)) throw new Error(`Annotation CVAT đã đổi (đồng bộ ở version ${synced.join('/') || '—'}, hiện tại ${current.version}). ` +
                'Bấm “Đồng bộ lại với CVAT”, kiểm tra rồi chọn lại; không ghi.');
            const targets = onCvat.map(i => {
                const id = i.cvat.current_shape_id || i.cvat.shape_id;
                const shape = (current.shapes || []).find(s => s.id === id);
                const label = state.labels.find(l => l.id === shape?.label_id);
                if (!shape || shape.frame !== i.frame || shape.type !== 'rectangle' || label?.name !== i.className ||
                    shape.points.some((v, k) => Math.abs(v - i.xyxy[k]) > 1)) {
                    throw new Error(`Không xác minh được box #${i.shortId} ↔ shape ${id} (frame/nhãn/tọa độ đã khác). Không ghi.`);
                }
                return shape;
            });
            sessionStorage.setItem(ACE_UNDO_KEY + '_probe', '1'); sessionStorage.removeItem(ACE_UNDO_KEY + '_probe');
            await cvatJson(path + '?action=delete', {method: 'PATCH', body: JSON.stringify({version: current.version,
                shapes: targets.map(s => ({id: s.id}))})});
            const after = await cvatJson(path);
            const removed = new Set(targets.map(s => s.id));
            if ((after.shapes || []).some(s => removed.has(s.id)) ||
                JSON.stringify(after.tracks || []) !== JSON.stringify(current.tracks || []) ||
                JSON.stringify(after.tags || []) !== JSON.stringify(current.tags || []) ||
                (current.shapes || []).filter(s => !removed.has(s.id)).some(old =>
                    JSON.stringify((after.shapes || []).find(s => s.id === old.id)) !== JSON.stringify(old))) {
                throw new Error('Đã gửi lệnh xóa nhưng đọc lại thấy thay đổi ngoài dự kiến. Kiểm tra Job; không tự gửi lại.');
            }
            const stack = JSON.parse(sessionStorage.getItem(ACE_UNDO_KEY) || '[]');
            stack.push({evalId: ace.evalId, jobId, versionAfter: after.version, shapes: targets});
            sessionStorage.setItem(ACE_UNDO_KEY, JSON.stringify(stack));
            await backendJson(`/m31/ace/evaluations/${ace.evalId}/events`, {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({type: 'widget_delete', job_id: jobId, version_before: current.version, version_after: after.version,
                    boxes: onCvat.map(i => ({image_id: i.imageId, box_id: i.boxId})), shapes: targets})});
            await syncCvat('after_delete', frames);
        }
        for (const i of local) {
            await backendJson(`/m31/ace/evaluations/${ace.evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({image_id: i.imageId, box_decisions: {[i.boxId]: 'marked_delete'}})});
        }
        ace.selection.clear(); renderSelection(); saveSession();
        if (onCvat.length) {
            status(`Đã xóa ${onCvat.length} box trên CVAT; đang tải lại CVAT để đồng bộ giao diện.`);
            window.location.reload();
        } else if (ace.image) await openImage(ace.image.image_id, {keepZoom: true});
    }
    function syncedVersions() {
        // version CVAT của lần đồng bộ đã tạo ánh xạ box ↔ shape (lưu trên từng box lúc chọn)
        const v = [...ace.selection.values()].filter(i => i.cvat?.state === 'mapped').map(i => i.cvat.version);
        return v.every(x => Number.isInteger(x)) ? [...new Set(v)] : [];
    }
    async function undoDelete() {
        const stack = JSON.parse(sessionStorage.getItem(ACE_UNDO_KEY) || '[]');
        const last = stack[stack.length - 1];
        if (!last) throw new Error('Chưa có lần xóa box nào để hoàn tác trong phiên này.');
        if (!confirm(`Khôi phục ${last.shapes.length} shape đã xóa ở Job ${last.jobId} (đầy đủ nhãn, tọa độ, thuộc tính, z_order, group)? Trang sẽ tải lại.`)) return;
        await assertSavedContext(last.jobId);
        const path = `/api/jobs/${last.jobId}/annotations/`;
        const current = await cvatJson(path);
        if (current.version !== last.versionAfter) throw new Error(`Job đã thay đổi sau lần xóa (version ${last.versionAfter} → ${current.version}); không hoàn tác tự động.`);
        const shapes = last.shapes.map(s => {
            const copy = {...s}; delete copy.id;
            if (Array.isArray(copy.elements)) copy.elements = copy.elements.map(e => { const c = {...e}; delete c.id; return c; });
            return copy;
        });
        const response = await cvatJson(path + '?action=create', {method: 'PATCH', body: JSON.stringify({version: current.version, shapes})});
        const created = response.shapes || [];
        if (created.length !== shapes.length || created.some((s, k) => s.frame !== shapes[k].frame || s.label_id !== shapes[k].label_id ||
            JSON.stringify(s.points) !== JSON.stringify(shapes[k].points))) {
            throw new Error('CVAT trả kết quả khôi phục không khớp; kiểm tra Job, không tự gửi lại.');
        }
        const after = await cvatJson(path);
        if ((current.shapes || []).some(old => JSON.stringify((after.shapes || []).find(s => s.id === old.id)) !== JSON.stringify(old)) ||
            JSON.stringify(after.tracks || []) !== JSON.stringify(current.tracks || []) || JSON.stringify(after.tags || []) !== JSON.stringify(current.tags || [])) {
            throw new Error('Đã khôi phục nhưng đọc lại thấy thay đổi ngoài dự kiến. Kiểm tra Job.');
        }
        await backendJson(`/m31/ace/evaluations/${last.evalId}/events`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({type: 'widget_undo_delete', job_id: last.jobId, shapes: last.shapes, restored: created.map(s => s.id)})});
        stack.pop(); sessionStorage.setItem(ACE_UNDO_KEY, JSON.stringify(stack));
        if (ace.evalId === last.evalId) await syncCvat('after_undo', [...new Set(last.shapes.map(s => s.frame))]);
        status('Đã khôi phục shape; đang tải lại CVAT.');
        window.location.reload();
    }

    // ---- reports, recorded work, export, import
    async function showReport() {
        if (!ace.evalId) throw new Error('Mở một lần đánh giá trước.');
        const rep = await backendJson(`/m31/ace/evaluations/${ace.evalId}/report`);
        const host = element('ace-report-box'); host.replaceChildren();
        host.appendChild(el('strong', rep.title));
        host.appendChild(el('p', `Phạm vi: ${rep.scope.images} ảnh của lần đánh giá · policy ${rep.scope.policy_id} · checkpoint ${String(rep.scope.checkpoint_sha256).slice(0, 12)}. ` +
            'Bấm số để mở danh sách ảnh liên quan.', {className: 'note'}));
        const table = el('table');
        const head = el('tr');
        for (const h of ['Nhãn', 'Ảnh', 'Box', 'Đã chấm', 'Có gợi ý', 'Thừa/sai', 'Trùng', 'Nhầm lớp', 'Hình học', 'Bằng chứng']) head.appendChild(el('th', h));
        table.appendChild(head);
        const pct = (k, n) => n ? `${k} (${Math.round(100 * k / n)}%)` : `${k}`;
        for (const c of rep.classes) {
            const tr = el('tr');
            const link = (text, hint) => { const td = el('td', text, {'data-clickable': 'true'});
                td.addEventListener('click', () => guarded(async () => { element('ace-f-class').value = c.class_name; element('ace-f-hint').value = hint || '';
                    ace.page = 1; await refreshQueue(); })); return td; };
            tr.appendChild(link(c.class_name, ''));
            tr.appendChild(el('td', c.n_images)); tr.appendChild(el('td', c.n_boxes)); tr.appendChild(el('td', c.n_scored));
            tr.appendChild(el('td', pct(c.n_flagged, c.n_scored)));
            for (const t of ['suspected_spurious', 'suspected_duplicate', 'class_conflict', 'localization_mismatch']) tr.appendChild(link(pct(c.hints[t], c.n_scored), t));
            tr.appendChild(el('td', c.low_evidence ? `ít (n=${c.n_scored}<30)` : 'đủ'));
            table.appendChild(tr);
        }
        host.appendChild(table);
        const missed = el('p', `Bỏ sót: ${rep.missed.images_no_detection} ảnh không có detection (bấm để lọc). ${rep.missed.note}`, {'data-clickable': 'true'});
        missed.addEventListener('click', () => guarded(async () => { element('ace-f-class').value = ''; element('ace-f-hint').value = 'suspected_missed'; ace.page = 1; await refreshQueue(); }));
        host.appendChild(missed);
        for (const n of rep.notes) host.appendChild(el('p', n, {className: 'note'}));
        host.appendChild(el('strong', 'Kết quả đối chiếu GT đã tính sẵn (không phải của dataset đang review)'));
        for (const g of rep.gt_reports) {
            let text = `${g.scope} — ${g.purpose}. File ${g.path}${g.available ? '' : ' (không tìm thấy)'} · round ${g.round_id ?? '—'} · ${g.n_images ?? '—'} ảnh`;
            if (g.spearman_effort_bfull) text += ` · ρ(tổng rủi ro, công sửa B_full) = ${fmt(g.spearman_effort_bfull.rho, 3)} [${g.spearman_effort_bfull.ci95_group?.map(x => fmt(x, 3)).join('–')}]`;
            if (g.q11) text += ` · Q11 ${g.q11.q11_passed ? 'đạt' : 'chưa đạt'}`;
            if (g.p_tp_brier?.brier_p_tp != null) text += ` · Brier p_tp ${fmt(g.p_tp_brier.brier_p_tp, 3)} vs confidence ${fmt(g.p_tp_brier.brier_raw_conf, 3)}`;
            if (g.hint_precision) text += ` · precision gợi ý: ${Object.entries(g.hint_precision).map(([k, v]) => `${HINT_VI[k] || k} ${fmt(v, 2)}`).join(', ')}`;
            if (g.routing_table) text += ` · B_full TB theo tuyến: ${Object.entries(g.routing_table).map(([k, v]) => `${ROUTE_VI[k] || k} ${fmt(v.B_full_mean, 1)}`).join(', ')}`;
            if (g.classes) text += ` · lớp “yếu đã xác nhận”: ${Object.entries(g.classes).flatMap(([c, kinds]) =>
                Object.entries(kinds).filter(([, v]) => v.status === 'confirmed_weak').map(([k]) => `${c}/${k}`)).join(', ') || 'không có'}`;
            host.appendChild(el('p', text, {className: 'note'}));
        }
    }
    async function showWork() {
        if (!ace.evalId) throw new Error('Mở một lần đánh giá trước.');
        const w = await backendJson(`/m31/ace/evaluations/${ace.evalId}/work`);
        const host = element('ace-report-box'); host.replaceChildren();
        host.appendChild(el('strong', 'Thao tác review đã ghi nhận (thực tế, không phải dự đoán)'));
        host.appendChild(el('p', `Ảnh đã review: ${w.n_images_reviewed} · ảnh đã đồng bộ CVAT: ${w.n_images_synced} · ` +
            `xóa ${w.observed_ops.delete} · thêm ${w.observed_ops.add} · đổi lớp ${w.observed_ops.relabel} · chỉnh box ${w.observed_ops.geometry} · ` +
            `đổi thuộc tính ${w.observed_ops.attributes} · widget xóa ${w.widget_actions.widget_delete} lần, hoàn tác ${w.widget_actions.widget_undo_delete} lần · ` +
            `thời gian thao tác ghi nhận ${w.recorded_active_seconds}s.`));
        for (const n of w.notes) host.appendChild(el('p', n, {className: 'note'}));
    }
    async function download() {
        if (!ace.evalId) throw new Error('Mở một lần đánh giá trước.');
        const [part, format] = element('ace-export').value.split(':');
        const response = await smartFetch(`${CONFIG.serverUrl}/m31/ace/evaluations/${ace.evalId}/export?part=${part}&format=${format}`);
        const text = await response.text();
        if (!response.ok) throw new Error(`Xuất thất bại: ${text.slice(0, 200)}`);
        const blob = new Blob([text], {type: 'text/plain;charset=utf-8'});
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a'); a.href = url; a.download = `ace_${ace.evalId}_${part}.${format}`; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    async function importScores(file) {
        const text = await file.text();
        let frames;
        try { frames = getJobIdFromUrl() ? await jobFrames() : undefined; } catch (error) { frames = undefined; }
        resetEvalView();
        const created = await backendJson('/m31/ace/evaluations/import', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({scores_jsonl: text, file_name: file.name, profile: element('ace-profile').value || null, frames,
                cvat: frames && state.job ? {job_id: state.job.id, task_id: state.job.task_id} : null})});
        ace.evalId = created.eval_id; saveSession(); await aceLoadEvalList(); element('ace-evals').value = ace.evalId;
        startPolling();
    }

    // ---- detector preview: show only scores really computable from that prediction
    async function scoreDetectorPreview(preview) {
        const profile = element('ace-profile').value;
        if (!profile) return 'Điểm ACE: chưa có profile.';
        const boxes = preview.shapes.map((s, i) => ({box_id: `preview:${i}`, class_name: s.label_name || String(s.label_id),
            conf: s.confidence == null ? null : Math.min(1, s.confidence > 1 ? s.confidence / 100 : s.confidence),
            xyxy: s.points, pre_nms_count: s.pre_nms_count ?? null}));
        const res = await backendJson('/m31/ace/score-detector', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({profile, model_name: preview.model, boxes, image_width: preview.width, image_height: preview.height})});
        if (res.status !== 'ok') return 'Điểm ACE: Chưa có điểm — ' + res.reasons.map(r => r.message).join(' ');
        return `Điểm ACE đã tính từ chính prediction này (policy ${res.score.ace.policy_id}).`;
    }

    // ---- wiring
    async function guarded(fn) {
        try { await fn(); } catch (error) { aceStatus(error.message || String(error), true); }
    }
    function aceAction(id, fn) { element(id).addEventListener('click', () => guarded(fn)); }
    aceAction('ace-eval-job', () => aceEvaluate('dataset'));
    aceAction('ace-eval-frame', () => aceEvaluate('image'));
    aceAction('ace-open', () => openEval(element('ace-evals').value));
    aceAction('ace-resume', async () => { if (!ace.evalId) throw new Error('Mở một lần đánh giá trước.');
        await backendJson(`/m31/ace/evaluations/${ace.evalId}/resume`, {method: 'POST'}); startPolling(); });
    aceAction('ace-stop', async () => { if (!ace.evalId) throw new Error('Mở một lần đánh giá trước.');
        renderStatus(await backendJson(`/m31/ace/evaluations/${ace.evalId}/stop`, {method: 'POST'})); });
    aceAction('wide', () => { root.dataset.wide = String(root.dataset.wide !== 'true'); });
    aceAction('ace-prev-page', async () => { if (ace.page > 1) { ace.page--; await refreshQueue(); saveSession(); } });
    aceAction('ace-next-page', async () => { if (ace.queue && ace.page * ace.queue.page_size < ace.queue.n_filtered) { ace.page++; await refreshQueue(); saveSession(); } });
    aceAction('ace-next-image', nextImage);
    aceAction('ace-next-box', nextBox);
    aceAction('ace-zoom-reset', () => { ace.zoom = null; root.querySelector('#autocvat-ace-svg')?.setAttribute('viewBox',
        `0 0 ${ace.image?.image_width || 1280} ${ace.image?.image_height || 720}`); });
    aceAction('ace-start-review', startReview);
    aceAction('ace-confirm-review', confirmReview);
    aceAction('ace-sync', async () => { await syncCvat('refresh', null); await refreshQueue(); status('Đã đồng bộ lại toàn bộ frame của lần đánh giá với CVAT.'); });
    aceAction('ace-delete', deleteSelected);
    aceAction('ace-clear-selection', () => { ace.selection.clear(); renderSelection(); if (ace.image) renderBoxes(); });
    aceAction('ace-undo-delete', undoDelete);
    aceAction('ace-report', showReport);
    aceAction('ace-work', showWork);
    aceAction('ace-download', download);
    for (const id of ['ace-f-class', 'ace-f-hint', 'ace-f-route', 'ace-f-review', 'ace-sort']) {
        element(id).addEventListener('change', () => guarded(async () => { ace.page = 1; await refreshQueue(); saveSession(); }));
    }
    element('ace-profile').addEventListener('change', renderProfileInfo);
    element('ace-show-scores').addEventListener('change', renderCanvasBoxes);
    element('ace-only-review').addEventListener('change', () => { if (ace.image) { renderBoxes(); renderCanvasBoxes(); } });
    element('ace-import').addEventListener('change', event => {
        const file = event.target.files[0]; if (file) guarded(() => importScores(file));
    });

    async function aceInit() {
        await aceLoadProfiles();
        watchCvatSelection();
        const saved = JSON.parse(localStorage.getItem(ACE_SESSION_KEY) || 'null');
        if (saved?.evalId && (!saved.jobId || String(saved.jobId) === String(getJobIdFromUrl()))) {
            for (const [k, v] of Object.entries(saved.filters || {})) {
                const id = k === 'sort' ? 'ace-sort' : `ace-f-${k}`;
                if (v) element(id).value = v;
            }
            ace.evalId = saved.evalId; ace.page = saved.page || 1;
            element('ace-evals').value = saved.evalId;
            startPolling();
            const st = await backendJson(`/m31/ace/evaluations/${saved.evalId}`).catch(() => null);
            if (st && saved.imageId) await openImage(saved.imageId).catch(() => {});
        }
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
        const info = element('preview-info');
        const base = info.textContent;
        scoreDetectorPreview(preview).then(text => { if (state.preview === preview) info.textContent = `${base} ${text}`; })
            .catch(error => { if (state.preview === preview) info.textContent = `${base} Điểm ACE: Chưa có điểm — ${error.message}`; });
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
    connect().catch(error => status(error.message + ' · Chạy python server.py trên máy cục bộ.', true))
        .then(() => aceInit()).catch(error => aceStatus('ACE: ' + error.message, true));
    if (getJobIdFromUrl()) loadJob().catch(error => status(error.message, true));
})();
