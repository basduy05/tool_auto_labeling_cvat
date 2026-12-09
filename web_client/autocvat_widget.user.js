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
                <div id="autocvat-correction-counts" class="ace-box" aria-live="polite"></div>
                <div id="autocvat-correction-reference" class="note"></div>
                <div id="autocvat-correction-observed" class="note"></div>
                <button id="autocvat-correction-generate">Tìm vùng nghi thiếu trên ảnh này (chạy thêm 1 lượt)</button>
                <label>Ứng viên thêm từ cache critic/inference <input id="autocvat-correction-import" type="file" accept=".json"></label>
                <div id="autocvat-correction-proposals" class="autocvat-scroll"></div>
                <p id="autocvat-correction-add-status" class="ace-op" role="status" aria-live="polite"></p>
                <button id="autocvat-correction-add-recheck">Kiểm tra thao tác thêm/hoàn tác dang dở</button>
                <button id="autocvat-correction-add-undo">Hoàn tác lần thêm ứng viên gần nhất</button>
                <div class="autocvat-row autocvat-check"><label><input id="autocvat-ace-show-scores" type="checkbox"> Hiện điểm trên ảnh</label>
                    <label><input id="autocvat-ace-only-review" type="checkbox"> Chỉ box cần kiểm tra</label><label title="Hiện mọi prediction ban đầu, kể cả box đã xóa; chỉ để đối chiếu"><input id="autocvat-ace-compare" type="checkbox"> Trước sửa</label><button id="autocvat-ace-zoom-reset">Toàn ảnh</button></div>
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
            <p id="autocvat-ace-op-status" class="ace-op" role="status" aria-live="polite"></p>
            <button id="autocvat-ace-op-recheck" hidden>Kiểm tra lại thao tác dang dở</button>
            <h3>Báo cáo &amp; xuất</h3>
            <button id="autocvat-ace-report">Báo cáo theo nhãn</button><button id="autocvat-ace-work">Thao tác review đã ghi nhận</button>
            <button id="autocvat-correction-summary">Công sửa dự kiến cả Job</button>
            <div id="autocvat-correction-summary-box" class="note" role="status"></div>
            <div id="autocvat-ace-report-box" class="autocvat-scroll"></div>
            <div class="autocvat-row"><label>Xuất <select id="autocvat-ace-export"><option value="pre:jsonl">Kết quả trước sửa (JSONL)</option><option value="pre:csv">Kết quả trước sửa (CSV, mỗi box một dòng)</option><option value="correction:json">Công sửa dự kiến và coverage (JSON)</option><option value="events:jsonl">Thao tác review (JSONL)</option><option value="post:jsonl">Trạng thái sau sửa (JSONL)</option><option value="report:md">Báo cáo dễ đọc (Markdown)</option></select></label>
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
        #autocvat-widget-root .ace-box{border:1px solid #dce2eb;border-radius:6px;padding:6px;margin:4px 0}#autocvat-widget-root .ace-box[data-active=true]{border-color:#165cbd;box-shadow:0 0 0 2px #165cbd55}#autocvat-widget-root .ace-box[data-state=selected],#autocvat-widget-root .ace-box[data-state=deleting]{border-color:#dc2626;background:#fef2f2}#autocvat-widget-root .ace-box[data-state=delete_failed]{border-color:#b91c1c;border-style:dashed}#autocvat-widget-root .ace-state{font-weight:600}#autocvat-widget-root .ace-op{white-space:pre-wrap;margin:4px 0}#autocvat-widget-root .ace-op[data-error=true]{color:#b91c1c}
        #autocvat-widget-root .ace-tag{display:inline-block;border-radius:4px;padding:0 5px;margin-right:4px;font-size:11px;border:1px solid}
        #autocvat-widget-root .ace-lv-check_first{color:#9a3412;border-color:#ea580c;background:#fff1e6}#autocvat-widget-root .ace-lv-has_hint{color:#854d0e;border-color:#ca8a04;background:#fefce8}
        #autocvat-widget-root .ace-lv-less_flagged{color:#1e4d3a;border-color:#4d8f6f;background:#eef7f2}#autocvat-widget-root .ace-lv-unscored,#autocvat-widget-root .ace-lv-stale,#autocvat-widget-root .ace-lv-unknown{color:#475569;border-color:#94a3b8;background:#f1f5f9}
        #autocvat-widget-root .ace-thumb{width:72px;height:40px;object-fit:cover;display:block}
#autocvat-widget-root table{font:10px/1.4 monospace;border-collapse:collapse}#autocvat-widget-root td,#autocvat-widget-root th{border:1px solid #dce2eb;padding:5px;white-space:nowrap}
        #autocvat-correction-counts table{width:100%}#autocvat-correction-counts td{white-space:normal}
        #autocvat-widget-root .correction-coordinates{display:grid;grid-template-columns:1fr 1fr;gap:4px}
        #autocvat-widget-root .correction-coordinates label{min-width:0;margin:2px 0}`;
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

    function cvatFieldErrors(body, prefix = '') {
        // {"shapes": [{"label_id": ["This field is required."]}]} -> "shapes[0].label_id: This field is required."
        if (body == null) return '';
        if (typeof body === 'string') return prefix ? `${prefix}: ${body}` : body;
        if (Array.isArray(body)) {
            if (body.every(x => typeof x === 'string')) return (prefix ? `${prefix}: ` : '') + body.join(' ');
            return body.map((x, i) => cvatFieldErrors(x, `${prefix}[${i}]`)).filter(Boolean).join('; ');
        }
        if (typeof body === 'object') {
            return Object.entries(body).map(([k, v]) => cvatFieldErrors(v, prefix ? `${prefix}.${k}` : k)).filter(Boolean).join('; ');
        }
        return String(body);
    }

    async function cvatJson(path, options = {}) {
        const {timeoutMs, ...fetchOptions} = options;
        const method = fetchOptions.method || 'GET';
        const headers = {...(fetchOptions.headers || {})};
        if (method !== 'GET') {
            headers['Content-Type'] = 'application/json';
            const token = getCsrfToken();
            if (token) headers['X-CSRFToken'] = token;
        }
        const controller = timeoutMs && typeof AbortController === 'function' ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
        let response;
        try {
            response = await fetch(path, {...fetchOptions, ...(controller ? {signal: controller.signal} : {}),
                credentials: 'include', headers});
        } catch (error) {
            // No HTTP status: a write may or may not have reached CVAT. Callers must not resend blindly.
            const err = new Error(`Không nhận được phản hồi CVAT cho ${method} ${path} (` +
                (controller?.signal.aborted ? `hết ${Math.round(timeoutMs / 1000)}s chờ` : error.message) + ')');
            err.outcomeUnknown = method !== 'GET';
            throw err;
        } finally {
            if (timer) clearTimeout(timer);
        }
        if (!response.ok) {
            const text = await response.text();
            let body; try { body = JSON.parse(text); } catch { body = text; }
            const err = new Error(`CVAT HTTP ${response.status} cho ${method} ${path}: ` +
                (cvatFieldErrors(body) || String(text).slice(0, 250) || response.statusText));
            err.status = response.status; err.body = body;
            throw err;
        }
        const text = await response.text();
        try { return text ? JSON.parse(text) : null; } catch { return null; }
    }

    // ---- content digest: conflict detection that does not rely on `version` (CVAT may always return 0)
    function cvatWriteWasRejected(error) {
        // 5xx/408 may arrive after a committed write: reconcile instead of retrying.
        return [400, 401, 403, 404, 405, 409, 410, 415, 422].includes(error.status);
    }
    function canonicalJson(value) {
        if (Array.isArray(value)) {
            const items = value.map(canonicalJson);
            const key = ['id', 'spec_id'].find(k => items.length && items.every(x => x && typeof x === 'object' && !Array.isArray(x) && k in x));
            if (key) items.sort((a, b) => (a[key] < b[key] ? -1 : a[key] > b[key] ? 1 : 0));
            return items;
        }
        if (value && typeof value === 'object') {
            const out = {};
            for (const k of Object.keys(value).sort()) out[k] = canonicalJson(value[k]);
            return out;
        }
        return value;
    }
    function hashText(text) {
        let a = 0x811c9dc5, b = 0x01000193 ^ text.length;
        for (let i = 0; i < text.length; i++) {
            const c = text.charCodeAt(i);
            a = Math.imul(a ^ c, 0x01000193) >>> 0;
            b = Math.imul(b ^ c, 0x5bd1e995) >>> 0; b ^= b >>> 15;
        }
        return a.toString(16).padStart(8, '0') + (b >>> 0).toString(16).padStart(8, '0') + ':' + text.length;
    }
    function annotationDigest(data, excludeShapeIds = null) {
        // every field the job returns (shapes, tracks, tags, other keys) except `version`
        const {version, ...rest} = data || {};
        if (excludeShapeIds) rest.shapes = (rest.shapes || []).filter(s => !excludeShapeIds.has(s.id));
        return hashText(JSON.stringify(canonicalJson(rest)));
    }
    function shapeContentKey(shape) {
        const {id, ...rest} = shape || {};
        if (Array.isArray(rest.elements)) rest.elements = rest.elements.map(({id: _id, ...e}) => e);
        return JSON.stringify(canonicalJson(rest));
    }
    function shapeMatchKey(shape) {
        // identity of a restored shape: everything except id and `source` (CVAT may set source itself on create)
        const {source, ...rest} = shape || {};
        return shapeContentKey(rest);
    }
    function shapeRestorePayload(shape) {
        const {id, ...rest} = shape;
        if (Array.isArray(rest.elements)) rest.elements = rest.elements.map(({id: _id, ...e}) => e);
        return JSON.parse(JSON.stringify(rest));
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
        // Match by content, not by response order.
        const sig = s => JSON.stringify([s.type, s.frame, s.label_id, s.points]);
        const left = [...created];
        const ordered = requested.map(wanted => {
            const k = left.findIndex(shape => sig(shape) === sig(wanted));
            if (k < 0) throw new Error('Kết quả CVAT không khớp preview. Không tự gửi lại request.');
            return left.splice(k, 1)[0];
        });
        return ordered;
    }

    async function applyBBoxPreview(preview) {
        assertNoOpenJournal();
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
        assertNoOpenJournal();
        const undo = JSON.parse(sessionStorage.getItem(UNDO_KEY) || 'null');
        if (!undo) throw new Error('Chưa có lần thêm BBox để hoàn tác trong phiên này.');
        await assertSavedContext(undo.jobId);
        const path = `/api/jobs/${undo.jobId}/annotations/`;
        const current = await cvatJson(path);
        // So nội dung từng shape đã tạo (không dựa vào version: CVAT có thể luôn trả 0).
        const targets = undo.created.map(item => (current.shapes || []).find(s => s.id === item.id));
        if (targets.some((shape, i) => !shape || shapeContentKey(shape) !== shapeContentKey(undo.created[i].shape))) {
            throw new Error('Shape do lần thêm BBox tạo ra đã bị sửa hoặc xóa; không hoàn tác tự động.');
        }
        // Serializer CVAT kiểm tra cả type/frame/label_id/points: gửi nguyên shape đã xác minh, không chỉ {id}.
        await cvatJson(path + '?action=delete', {method: 'PATCH', timeoutMs: 30000,
            body: JSON.stringify({version: current.version, shapes: targets})});
        const after = await cvatJson(path);
        const ids = new Set(targets.map(s => s.id));
        if ((after.shapes || []).some(s => ids.has(s.id))) throw new Error('CVAT trả thành công nhưng shape vẫn còn; kiểm tra Job.');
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
    const ACE_OP_KEY = 'autocvat_ace_op_journal_v1';     // last delete/undo operation, written before each mutation
    const ACE_SYNC_KEY = 'autocvat_ace_sync_digest_v1';  // content digest of the job at the last ACE sync
    const ACE_WRITE_TIMEOUT_MS = Number(window.__AUTOCVAT_WRITE_TIMEOUT_MS__) || 30000;
    const ace = {profiles: [], evalId: null, status: null, page: 1, pageSize: 20, queue: null, image: null,
        selectedBox: null, zoom: null, selection: new Map(), poll: null, review: null, imageUrl: null,
        frameMeta: null, storeUnsub: null, needBaseline: false, busy: false, deleting: new Set(), failedDelete: new Map()};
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
        ace.selection.clear(); ace.page = 1; ace.needBaseline = false; ace.deleting.clear(); ace.failedDelete.clear();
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
            tr.appendChild(el('td', `${r.n_boxes - (r.n_boxes_removed || 0)} (${r.n_review_boxes})` +
                (r.n_boxes_removed ? ` · ${r.n_boxes_removed} đã xóa/loại` : '')));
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
        const r = detail.route;
        element('ace-route').textContent = `${r.label}: ${r.why} ${r.validation_note} ${r.note}` +
            detail.region_hints.map(h => ` · ${h.label}: ${h.note}`).join('') +
            (detail.error ? ` · Lỗi ${detail.error.code}: ${detail.error.message}` : '');
        const p = detail.policy?.hint_params;
        element('ace-legend').textContent = 'Chú giải: ■ cam nét đứt = Ưu tiên kiểm tra · ■ vàng = Nên xem (có gợi ý) · ■ xanh = Ít bị cảnh báo (không phải chắc chắn đúng) · ' +
            '■ xám chấm = Chưa có điểm · ■ tím = Đã sửa thủ công/chưa chấm lại. ' +
            (p ? `Nguồn ngưỡng: policy ${detail.policy.policy_id}, t_fp = ${p.t_fp} (p_tp dưới ngưỡng → ưu tiên kiểm tra).` : 'Không có ngưỡng policy cho lần đánh giá này.');
        renderCorrection(detail);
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

    function boxKey(b) { return `${ace.image.image_id}|${b.box_id}`; }
    function boxState(b) {
        // One state per box: never "Giữ" and "Đã xóa" at the same time.
        const key = boxKey(b);
        if (b.cvat?.state === 'deleted') return {code: 'deleted', label: 'Đã xóa trên CVAT'};
        if (b.decision === 'marked_delete') return {code: 'local_marked', label: 'Đã đánh dấu loại (prediction cục bộ, không có trên CVAT)'};
        if (ace.deleting.has(key)) return {code: 'deleting', label: 'Đang xóa…'};
        if (ace.failedDelete.has(key)) return {code: 'delete_failed', label: 'Xóa thất bại: ' + ace.failedDelete.get(key)};
        if (ace.selection.has(key)) return {code: 'selected', label: 'Đã chọn xóa (chưa ghi)'};
        if (['relabeled', 'geometry_changed'].includes(b.cvat?.state)) return {code: 'edited', label: cvatStateText(b.cvat)};
        if (b.decision === 'keep') return {code: 'kept', label: 'Đã giữ'};
        return {code: 'present', label: ''};
    }
    const isRemoved = b => ['deleted', 'local_marked'].includes(boxState(b).code);
    const compareMode = () => !!element('ace-compare').checked;
    function visibleBoxes() {
        if (compareMode()) return ace.image.boxes;          // "trước sửa": every original prediction
        const only = element('ace-only-review').checked;
        const list = ace.image.boxes.filter(b => !isRemoved(b) &&
            (!only || b.hints.length || b.hints_before_edit.length || b.priority.level === 'check_first'));
        return correctionFilteredBoxes(list);
    }
    function scoreText(b) {
        if (compareMode()) {
            const p = b.p_tp ?? b.p_tp_before_edit;
            return p == null ? 'Trước sửa: chưa có điểm' : `Trước sửa: điểm box ${Math.round(p * 100)}/100`;
        }
        return b.score_100 == null ? `Chưa có điểm · ${b.unscored_reason || 'không rõ lý do'}` : `Điểm box: ${b.score_100}/100`;
    }
    function imageCounts() {
        const all = ace.image.boxes;
        return {total: all.length, added: (ace.image.added_shapes_unscored || []).filter(s => s.type === 'rectangle').length,
            deleted: all.filter(b => boxState(b).code === 'deleted').length,
            local: all.filter(b => boxState(b).code === 'local_marked').length,
            current: all.filter(b => !isRemoved(b)).length};
    }
    function renderImageTitle() {
        const d = ace.image, c = imageCounts();
        element('ace-image-title').textContent = `Ảnh ${d.image_id} · frame ${d.frame ?? '—'} · ${STATUS_VI[d.status] || d.status} · ` +
            `${REVIEW_VI[d.review_status]} · ${c.current} box S1 còn lại · ${c.added} box mới` + (c.deleted ? ` · ${c.deleted} đã xóa trên CVAT` : '') +
            (c.local ? ` · ${c.local} đã loại cục bộ` : '') + (compareMode() ? ' · ĐANG ĐỐI CHIẾU TRƯỚC SỬA' : '');
    }
    function renderBoxes() {
        renderImageTitle();
        const host = element('ace-boxes'); host.replaceChildren();
        const tip = ace.image.tp_event + ' Bộ chấm: CLC chưa hiệu chỉnh thêm (calibration_status uncalibrated); ' +
            'kiểm chứng trên Test độc lập xem trong Báo cáo. Đây là điểm ước lượng, không phải accuracy đã đo.';
        const list = visibleBoxes();
        if (compareMode()) host.appendChild(el('p', 'Chế độ đối chiếu: hiện mọi prediction ban đầu và điểm trước sửa; không phải trạng thái hiện tại trên CVAT.', {className: 'note'}));
        if (!list.length) host.appendChild(el('p', ace.image.boxes.length ? 'Không có box hiện có cần kiểm tra theo bộ lọc.' :
            'Ảnh không có detection: cần xem toàn ảnh, thuật toán không định vị vật bị bỏ sót.'));
        for (const b of list) host.appendChild(boxCard(b, tip));
        const removed = compareMode() ? [] : ace.image.boxes.filter(isRemoved);
        if (removed.length) {
            host.appendChild(el('strong', `Đã xóa / đã loại (${removed.length}) — không còn là annotation hiện tại`));
            for (const b of removed) {
                const st = boxState(b);
                const before = b.p_tp_before_edit ?? b.p_tp;
                host.appendChild(el('div', `#${b.short_id} · ${b.class_name} · ${st.label}` +
                    (before != null ? ` · điểm trước sửa ${Math.round(before * 100)}/100 (chỉ để đối chiếu)` : ''), {className: 'note'}));
            }
        }
    }
    function boxCard(b, tip) {
        const st = boxState(b);
        const card = el('div', null, {className: 'ace-box'});
        card.dataset.box = b.box_id; card.dataset.active = String(ace.selectedBox === b.box_id); card.dataset.state = st.code;
        card.appendChild(el('strong', `Box #${b.short_id} · ${compareMode() ? (b.class_name_before_edit || b.class_name) : b.class_name}`));
        const line = el('div');
        line.appendChild(el('span', scoreText(b), {title: tip}));
        if (!compareMode()) {
            line.appendChild(el('span', ' · '));
            line.appendChild(el('span', b.priority.label, {className: `ace-tag ace-lv-${b.priority.level}`, title: b.priority.source || ''}));
        }
        card.appendChild(line);
        appendCorrectionProbability(card, b);
        const hints = b.hints.length ? b.hints : b.hints_before_edit;
        if (hints.length) card.appendChild(el('div', (b.hints.length ? 'Gợi ý: ' : 'Gợi ý trước khi sửa: ') + hints.map(h => h.label).join(' · ')));
        if (st.label) card.appendChild(el('div', `Trạng thái: ${st.label}`, {className: 'ace-state'}));
        else if (b.cvat?.state && b.cvat.state !== 'mapped') card.appendChild(el('div', `CVAT: ${cvatStateText(b.cvat)}`, {className: 'note'}));
        const bar = el('div');
        bar.appendChild(el('button', 'Phóng to', {onclick: ev => { ev.stopPropagation?.(); zoomTo(b); }}));
        const editable = !compareMode() && ['present', 'kept', 'selected', 'delete_failed'].includes(st.code);
        if (editable) {
            bar.appendChild(el('button', st.code === 'kept' ? 'Bỏ giữ' : 'Giữ', {onclick: ev => { ev.stopPropagation?.(); guarded(() => keepBox(b)); }}));
            if (st.code !== 'kept') bar.appendChild(el('button', st.code === 'selected' ? 'Bỏ chọn xóa' : 'Chọn xóa',
                {onclick: ev => { ev.stopPropagation?.(); guarded(() => toggleDelete(b)); }}));
        }
        bar.appendChild(el('button', 'Chi tiết', {onclick: ev => { ev.stopPropagation?.(); selectBox(b.box_id); showDetail(b); }}));
        card.appendChild(bar);
        card.addEventListener('click', () => selectBox(b.box_id));
        return card;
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
            if (!fromCvat && b.cvat?.state === 'mapped' && !isRemoved(b)) activateCvatShape(b.cvat.current_shape_id || b.cvat.shape_id);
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
        const compare = compareMode();
        const stroke = Math.max(2, (ace.image.image_width || 1280) / 450);
        for (const b of visibleBoxes()) {
            const [x1, y1, x2, y2] = compare ? (b.xyxy_before_edit || b.xyxy) : b.xyxy;
            const active = ace.selectedBox === b.box_id;
            const st = boxState(b);
            const rect = document.createElementNS(ns, 'rect');
            const level = b.priority.level;
            const pending = ['selected', 'deleting', 'delete_failed'].includes(st.code);
            const color = compare ? '#cbd5e1' : pending ? '#dc2626' : (LEVEL_COLOR[level] || '#94a3b8');
            const dash = compare ? `${stroke * 2} ${stroke * 2}` : pending ? `${stroke} ${stroke}` :
                level === 'check_first' ? `${stroke * 4} ${stroke * 2}` : level === 'unscored' ? `${stroke} ${stroke * 2}` : '';
            for (const [k, v] of Object.entries({x: x1, y: y1, width: x2 - x1, height: y2 - y1, fill: active ? '#ffffff22' : 'none',
                stroke: color, 'stroke-width': active ? stroke * 2 : stroke, 'stroke-dasharray': dash})) rect.setAttribute(k, v);
            rect.setAttribute('data-box', b.box_id); rect.setAttribute('data-state', compare ? 'before_edit' : st.code);
            if (!compare && b.rotation) rect.setAttribute('transform', `rotate(${b.rotation} ${(x1+x2)/2} ${(y1+y2)/2})`);
            const title = document.createElementNS(ns, 'title');
            title.textContent = `#${b.short_id} · ${compare ? (b.class_name_before_edit || b.class_name) : b.class_name} · ${scoreText(b)}` + (compare ? '' : ` · ${b.priority.label}`) +
                (st.label ? ` · ${st.label}` : '');
            rect.appendChild(title);
            rect.addEventListener('click', () => selectBox(b.box_id));
            layer.appendChild(rect);
            if (active || showScores || compare) {
                const label = document.createElementNS(ns, 'text');
                for (const [k, v] of Object.entries({x: x1 + 2, y: Math.max(12, y1 - 4), fill: '#fff', stroke: '#000', 'stroke-width': 0.6,
                    'font-size': active ? stroke * 7 : stroke * 5, 'pointer-events': 'none'})) label.setAttribute(k, v);
                label.textContent = compare ? `#${b.short_id} trước sửa` : active ?
                    `#${b.short_id} ${b.class_name} · ${b.score_100 == null ? 'chưa có điểm' : b.score_100 + '/100'}` : `#${b.short_id}`;
                layer.appendChild(label);
            }
        }
        renderProposalLayer(layer, ns, stroke);
        renderAddedShapeLayer(layer, ns, stroke);
    }
    function zoomTo(b) {
        selectBox(b.box_id);
        const [x1, y1, x2, y2] = compareMode() ? (b.xyxy_before_edit || b.xyxy) : b.xyxy;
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
        if (decision === 'keep' && ace.selection.delete(boxKey(b))) renderSelection();   // "Giữ" cancels "Chọn xóa"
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
    function readSync() { return JSON.parse(sessionStorage.getItem(ACE_SYNC_KEY) || 'null'); }
    async function syncCvat(phase, frames, {reopen = true} = {}) {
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
        // The box<->shape mapping the server returned was computed from exactly this read.
        sessionStorage.setItem(ACE_SYNC_KEY, JSON.stringify({evalId: ace.evalId, jobId: String(jobId),
            digest: annotationDigest(ann), at: new Date().toISOString()}));
        const ops = Object.values(res.images).flatMap(i => i.ops || []);
        if (phase !== 'baseline' && ace.image) {
            const mine = res.images[ace.image.image_id];
            element('ace-observed').textContent = mine ? `Thao tác quan sát được trên frame ${mine.frame} (so với lúc đánh giá): ` +
                (mine.ops.length ? mine.ops.map(o => o.op).join(', ') : 'không có thay đổi') + '.' : '';
        }
        if (reopen && ace.image) await openImage(ace.image.image_id, {keepZoom: true});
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

    // ---- controlled delete and undo
    // Each mutation: verify against the content digest of the last sync (not `version`, which CVAT may always
    // return as 0), write a recovery journal, send one PATCH with the full verified shapes, then confirm by GET.
    // A missing response is "unverified" and is never resent automatically. The digest check runs on the
    // client only: CVAT offers no atomic compare-and-set here, so an edit landing between our GET and our PATCH
    // is detected only afterwards, by the verifying GET.
    function toggleDelete(b) {
        const key = boxKey(b);
        const st = boxState(b).code;
        if (ace.busy) throw new Error('Đang xử lý thao tác khác.');
        if (ace.selection.has(key)) ace.selection.delete(key);
        else {
            if (!['present', 'delete_failed'].includes(st)) throw new Error(`Box #${b.short_id} không chọn xóa được (${boxState(b).label || st}).`);
            ace.failedDelete.delete(key);
            ace.selection.set(key, {imageId: ace.image.image_id, frame: ace.image.frame, boxId: b.box_id, shortId: b.short_id,
                className: b.class_name, xyxy: b.xyxy, cvat: b.cvat, hints: b.hints.map(h => h.type)});
        }
        renderSelection(); renderBoxes(); renderCanvasBoxes();
    }
    function splitSelection(items) {
        const onCvat = items.filter(i => i.cvat?.state === 'mapped');
        const local = items.filter(i => ['unmapped', 'label_missing'].includes(i.cvat?.state));
        const blocked = items.filter(i => !onCvat.includes(i) && !local.includes(i));
        return {onCvat, local, blocked};
    }
    function renderSelection() {
        const items = [...ace.selection.values()];
        element('ace-delete-box').hidden = !items.length;
        const {onCvat, local, blocked} = splitSelection(items);
        const frames = [...new Set(items.map(i => i.frame))].sort((a, b) => a - b);
        const conflict = items.filter(i => i.hints.some(t => ['class_conflict', 'localization_mismatch'].includes(t)));
        element('ace-selection').textContent = `${items.length} box đã chọn trên ${frames.length} frame (${frames.join(', ')}). ` +
            `${onCvat.length} box sẽ xóa annotation đã lưu trên CVAT (Job ${ace.status?.cvat?.job_id ?? '—'}); ` +
            `${local.length} box chỉ là prediction cục bộ (không có shape CVAT) → chỉ đánh dấu loại, không ghi CVAT.` +
            (blocked.length ? ` ${blocked.length} box không xóa được (${blocked.map(i => `#${i.shortId}: ${cvatStateText(i.cvat || {state: 'not_synced'})}`).join(', ')}): bỏ chọn hoặc đồng bộ lại.` : '') +
            (conflict.length ? ` Lưu ý: ${conflict.length} box có gợi ý cần đổi lớp/chỉnh tọa độ, xóa có thể không phải cách sửa đúng.` : '');
    }

    const JOURNAL_OPEN = ['pending', 'unknown', 'written', 'unverified', 'verify_failed', 'verified', 'log_failed', 'logged', 'sync_failed'];
    function readJournal() { return JSON.parse(sessionStorage.getItem(ACE_OP_KEY) || 'null'); }
    function writeJournal(j) {
        j.updatedAt = new Date().toISOString();
        sessionStorage.setItem(ACE_OP_KEY, JSON.stringify(j));
        renderOp();
    }
    function renderOp(extra) {
        const j = readJournal();
        const host = element('ace-op-status');
        if (extra) { host.textContent = extra.text; host.dataset.error = String(!!extra.error); }
        else if (j) {
            host.textContent = `[${j.kind === 'delete' ? 'Xóa' : 'Hoàn tác'} · ${j.phase}] ${j.message}`;
            host.dataset.error = String(!['done', 'pending', 'written', 'verified', 'logged'].includes(j.phase));
        } else { host.textContent = ''; host.dataset.error = 'false'; }
        element('ace-op-recheck').hidden = !(j && JOURNAL_OPEN.includes(j.phase));
    }
    function readUndo() { return JSON.parse(sessionStorage.getItem(ACE_UNDO_KEY) || '[]'); }
    function writeUndo(stack) { sessionStorage.setItem(ACE_UNDO_KEY, JSON.stringify(stack)); }
    function assertNoOpenJournal() {
        assertNoOpenProposalOperation();
        const j = readJournal();
        if (j && JOURNAL_OPEN.includes(j.phase)) {
            throw new Error(`Thao tác trước (${j.kind}, ${j.phase}) chưa xác minh xong; bấm “Kiểm tra lại thao tác dang dở” trước. Không gửi lệnh mới.`);
        }
    }
    const newOpId = () => 'op-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
    const jobPath = jobId => `/api/jobs/${jobId}/annotations/`;
    async function postEvent(evalId, body) {
        return backendJson(`/m31/ace/evaluations/${evalId}/events`, {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(body)});
    }

    async function deleteSelected() {
        const items = [...ace.selection.values()];
        if (!items.length) throw new Error('Chưa chọn box nào.');
        assertNoOpenJournal();
        const jobId = ace.status?.cvat?.job_id;
        const {onCvat, local, blocked} = splitSelection(items);
        if (blocked.length) throw new Error(`Không xóa: ${blocked.map(i => `#${i.shortId} (${cvatStateText(i.cvat || {state: 'not_synced'})})`).join(', ')}. ` +
            'Bỏ chọn hoặc bấm “Đồng bộ lại với CVAT”.');
        const frames = [...new Set(onCvat.map(i => i.frame))].sort((a, b) => a - b);
        const text = `Xóa ${onCvat.length} annotation đã lưu trên CVAT (Job ${jobId}, frame ${frames.join(', ') || '—'}):\n` +
            onCvat.map(i => `  • frame ${i.frame} · #${i.shortId} ${i.className} (shape ${i.cvat.current_shape_id || i.cvat.shape_id})`).join('\n') +
            `\nvà đánh dấu loại ${local.length} prediction cục bộ (không ghi CVAT).\n` +
            'Chỉ xóa các shape này; giữ annotation, tracks, tags khác. Có thể hoàn tác. Tiếp tục?';
        if (!confirm(text)) { renderOp({text: 'Đã hủy; không ghi gì lên CVAT.'}); return; }
        let journal = null;
        if (onCvat.length) {
            if (String(jobId) !== String(getJobIdFromUrl())) throw new Error(`Mở Job ${jobId} trước khi xóa.`);
            renderOp({text: 'Đang kiểm tra trạng thái lưu và nội dung annotation CVAT…'});
            await assertSavedContext(jobId);
            if (!state.job || String(state.job.id) !== String(jobId) || !state.labels?.length) await loadJobContext();
            const current = await cvatJson(jobPath(jobId));
            const synced = readSync();
            if (!synced || synced.evalId !== ace.evalId || synced.jobId !== String(jobId)) {
                throw new Error('Chưa có ảnh chụp đồng bộ CVAT của lần đánh giá này trong phiên; bấm “Đồng bộ lại với CVAT”. Không ghi.');
            }
            if (annotationDigest(current) !== synced.digest) {
                throw new Error('Annotation CVAT đã thay đổi kể từ lần đồng bộ (so nội dung shape/tracks/tags, không dựa vào version). ' +
                    'Bấm “Đồng bộ lại với CVAT”, kiểm tra rồi chọn lại. Không ghi.');
            }
            const seen = new Set();
            const targets = onCvat.map(i => {
                const id = i.cvat.current_shape_id || i.cvat.shape_id;
                const shape = (current.shapes || []).find(s => s.id === id);
                const label = state.labels.find(l => l.id === shape?.label_id);
                if (!shape || seen.has(id) || shape.frame !== i.frame || shape.type !== 'rectangle' || label?.name !== i.className ||
                    !Array.isArray(shape.points) || shape.points.length !== 4 || shape.points.some((v, k) => Math.abs(v - i.xyxy[k]) > 1)) {
                    throw new Error(`Không xác minh được box #${i.shortId} ↔ shape ${id} (frame/nhãn/tọa độ đã khác hoặc trùng). Không ghi.`);
                }
                seen.add(id);
                return JSON.parse(JSON.stringify(shape));
            });
            const ids = new Set(targets.map(t => t.id));
            journal = {opId: newOpId(), kind: 'delete', evalId: ace.evalId, jobId: String(jobId), phase: 'pending',
                startedAt: new Date().toISOString(), frames, targets,
                boxes: onCvat.map(i => ({image_id: i.imageId, box_id: i.boxId, frame: i.frame, short_id: i.shortId})),
                beforeIds: (current.shapes || []).map(s => s.id), otherDigest: annotationDigest(current, ids),
                message: `Đang xóa ${targets.length} shape (${[...ids].join(', ')}); đã lưu bản phục hồi trước khi ghi.`};
            writeJournal(journal);                                     // recovery snapshot before the mutation
            for (const i of onCvat) ace.deleting.add(`${i.imageId}|${i.boxId}`);
            if (ace.image) { renderBoxes(); renderCanvasBoxes(); }
            try {
                // CVAT's serializer validates type/frame/label_id/points: send the verified shapes, not {id}.
                await cvatJson(jobPath(jobId) + '?action=delete', {method: 'PATCH', timeoutMs: ACE_WRITE_TIMEOUT_MS,
                    body: JSON.stringify({version: current.version, shapes: targets})});
            } catch (error) {
                ace.deleting.clear();
                if (cvatWriteWasRejected(error)) {
                    journal.phase = 'failed';
                    journal.message = `Xóa thất bại, CVAT từ chối (HTTP ${error.status}); không có shape nào bị xóa. ${error.message}`;
                    for (const i of onCvat) ace.failedDelete.set(`${i.imageId}|${i.boxId}`, `HTTP ${error.status}`);
                } else {
                    journal.phase = 'unknown';
                    journal.message = `${error.message}. Chưa biết CVAT đã xóa hay chưa; không tự gửi lại. Bấm “Kiểm tra lại thao tác dang dở”.`;
                }
                writeJournal(journal);
                if (ace.image) { renderBoxes(); renderCanvasBoxes(); }
                return;
            }
            journal.phase = 'written';
            journal.message = 'CVAT đã nhận lệnh xóa (HTTP 2xx); đang đọc lại để xác minh…';
            writeJournal(journal);
            const ok = await finishDelete(journal);
            ace.deleting.clear();
            if (!ok) { if (ace.image) { renderBoxes(); renderCanvasBoxes(); } return; }
        }
        for (const i of local) {
            await backendJson(`/m31/ace/evaluations/${ace.evalId}/review`, {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({image_id: i.imageId, box_decisions: {[i.boxId]: 'marked_delete'}})});
        }
        ace.selection.clear(); renderSelection(); saveSession();
        if (journal) {
            status('Đã xóa và xác minh trên CVAT; đang tải lại CVAT để giao diện CVAT khớp dữ liệu.');
            window.location.reload();
        } else {
            renderOp({text: `Đã đánh dấu loại ${local.length} prediction cục bộ; không ghi CVAT.`});
            if (ace.image) await openImage(ace.image.image_id, {keepZoom: true});
            await refreshQueue();
        }
    }

    async function finishDelete(j) {
        if (['pending', 'unknown', 'written', 'unverified', 'verify_failed'].includes(j.phase)) {
            let after;
            try { after = await cvatJson(jobPath(j.jobId)); } catch (error) {
                j.phase = 'unverified';
                j.message = `Đã gửi lệnh xóa nhưng không đọc lại được CVAT (${error.message}); chưa xác minh, không tự gửi lại.`;
                writeJournal(j); return false;
            }
            const ids = new Set(j.targets.map(s => s.id));
            const still = (after.shapes || []).filter(s => ids.has(s.id));
            if (still.length === j.targets.length && ['pending', 'unknown'].includes(j.phase)) {
                j.phase = 'failed';
                j.message = 'Đọc lại CVAT: chưa shape nào bị xóa (lệnh không tới CVAT). Có thể chọn xóa lại.';
                writeJournal(j); return false;
            }
            if (still.length) {
                j.phase = 'verify_failed';
                j.message = `CVAT vẫn còn ${still.length}/${j.targets.length} shape (${still.map(s => s.id).join(', ')}). Không kết luận đã xóa; kiểm tra Job.`;
                writeJournal(j); return false;
            }
            const othersSame = annotationDigest(after, ids) === j.otherDigest;
            const stack = readUndo();
            if (!stack.some(e => e.opId === j.opId)) {
                stack.push({opId: j.opId, evalId: j.evalId, jobId: j.jobId, frames: j.frames, shapes: j.targets, boxes: j.boxes,
                    afterDigest: annotationDigest(after)});
                writeUndo(stack);
            }
            j.phase = 'verified'; j.verifiedAt = new Date().toISOString(); j.othersUnchanged = othersSame;
            j.message = `Đã xác minh bằng GET: shape ${[...ids].join(', ')} không còn trên CVAT.` +
                (othersSame ? ' Annotation khác, tracks, tags không đổi.' : ' CẢNH BÁO: annotation khác cũng thay đổi (có thể người khác sửa cùng lúc); kiểm tra Job.');
            writeJournal(j);
        }
        if (['verified', 'log_failed'].includes(j.phase)) {
            try {
                await postEvent(j.evalId, {type: 'widget_delete', op_id: j.opId, verified: true, job_id: Number(j.jobId),
                    boxes: j.boxes, shapes: j.targets, others_unchanged: j.othersUnchanged});
            } catch (error) {
                j.phase = 'log_failed';
                j.message = `Đã xóa và xác minh trên CVAT, nhưng ghi nhật ký ACE thất bại (${error.message}). Bấm “Kiểm tra lại…” để ghi lại; không xóa lại.`;
                writeJournal(j); return false;
            }
            j.phase = 'logged'; writeJournal(j);
        }
        if (['logged', 'sync_failed'].includes(j.phase)) {
            try {
                if (ace.evalId === j.evalId) await syncCvat('after_delete', j.frames, {reopen: false});
            } catch (error) {
                j.phase = 'sync_failed';
                j.message = `Đã xóa, xác minh và ghi nhật ký; đồng bộ ACE thất bại (${error.message}). Bấm “Kiểm tra lại…”.`;
                writeJournal(j); return false;
            }
            j.phase = 'done';
            j.message = `Đã xóa ${j.targets.length} shape (${j.targets.map(s => s.id).join(', ')}) ở frame ${j.frames.join(', ')}, ` +
                'xác minh bằng GET, ghi nhật ký và đồng bộ ACE.' + (j.othersUnchanged ? '' : ' Có thay đổi khác trên Job, hãy kiểm tra.');
            writeJournal(j);
        }
        return j.phase === 'done';
    }

    async function undoDelete() {
        assertNoOpenJournal();
        const stack = readUndo();
        const last = stack[stack.length - 1];
        if (!last) throw new Error('Chưa có lần xóa box nào để hoàn tác trong phiên này.');
        if (!confirm(`Khôi phục ${last.shapes.length} shape đã xóa ở Job ${last.jobId}, frame ${last.frames.join(', ')} ` +
            '(đủ nhãn, tọa độ, thuộc tính, occluded, z_order, group, source)? Trang sẽ tải lại.')) {
            renderOp({text: 'Đã hủy hoàn tác; không ghi gì.'}); return;
        }
        if (String(last.jobId) !== String(getJobIdFromUrl())) throw new Error(`Mở Job ${last.jobId} để hoàn tác.`);
        await assertSavedContext(last.jobId);
        const current = await cvatJson(jobPath(last.jobId));
        const keys = last.shapes.map(shapeMatchKey);
        if ((current.shapes || []).some(s => keys.includes(shapeMatchKey(s)))) {
            throw new Error('Job đã có shape trùng nội dung với shape cần khôi phục (có thể đã khôi phục trước đó). Không tạo thêm để tránh box trùng.');
        }
        if (annotationDigest(current) !== last.afterDigest) {
            throw new Error('Job đã thay đổi sau lần xóa (so nội dung, không dựa vào version); không hoàn tác tự động. Kiểm tra Job.');
        }
        const j = {opId: newOpId(), kind: 'undo', undoOf: last.opId, evalId: last.evalId, jobId: String(last.jobId), phase: 'pending',
            startedAt: new Date().toISOString(), frames: last.frames, shapes: last.shapes, boxes: last.boxes,
            beforeIds: (current.shapes || []).map(s => s.id), otherDigest: annotationDigest(current),
            message: `Đang khôi phục ${last.shapes.length} shape; đã lưu bản phục hồi trước khi ghi.`};
        writeJournal(j);
        try {
            await cvatJson(jobPath(last.jobId) + '?action=create', {method: 'PATCH', timeoutMs: ACE_WRITE_TIMEOUT_MS,
                body: JSON.stringify({version: current.version, shapes: last.shapes.map(shapeRestorePayload)})});
        } catch (error) {
            if (cvatWriteWasRejected(error)) {
                j.phase = 'failed'; j.message = `Hoàn tác thất bại, CVAT từ chối (HTTP ${error.status}); không tạo shape nào. ${error.message}`;
            } else {
                j.phase = 'unknown';
                j.message = `${error.message}. Chưa biết CVAT đã khôi phục hay chưa; không tự gửi lại (tránh box trùng). Bấm “Kiểm tra lại thao tác dang dở”.`;
            }
            writeJournal(j); return;
        }
        j.phase = 'written'; j.message = 'CVAT đã nhận lệnh khôi phục; đang đọc lại để xác minh…'; writeJournal(j);
        if (await finishUndo(j)) { status('Đã khôi phục và xác minh; đang tải lại CVAT.'); window.location.reload(); }
    }

    async function finishUndo(j) {
        if (['pending', 'unknown', 'written', 'unverified', 'verify_failed'].includes(j.phase)) {
            let after;
            try { after = await cvatJson(jobPath(j.jobId)); } catch (error) {
                j.phase = 'unverified';
                j.message = `Đã gửi lệnh khôi phục nhưng không đọc lại được CVAT (${error.message}); chưa xác minh, không tự gửi lại.`;
                writeJournal(j); return false;
            }
            // Map old -> new ids by verified content (never by response order).
            const before = new Set(j.beforeIds);
            const fresh = (after.shapes || []).filter(s => !before.has(s.id));
            const hits = j.shapes.map(orig => fresh.filter(s => shapeMatchKey(s) === shapeMatchKey(orig)));
            if (hits.every(h => !h.length) && ['pending', 'unknown'].includes(j.phase)) {
                j.phase = 'failed'; j.message = 'Đọc lại CVAT: chưa shape nào được khôi phục (lệnh không tới CVAT). Có thể hoàn tác lại.';
                writeJournal(j); return false;
            }
            if (hits.some(h => h.length !== 1)) {
                j.phase = 'verify_failed';
                j.message = `Khôi phục chưa khớp: ${hits.map((h, i) => `shape ${j.shapes[i].id} → ${h.length} bản`).join(', ')}. Kiểm tra Job; không tự gửi lại.`;
                writeJournal(j); return false;
            }
            j.restored = hits.map(h => h[0].id);
            j.sourceChanged = hits.filter((h, i) => (h[0].source ?? null) !== (j.shapes[i].source ?? null)).map(h => h[0].id);
            const othersSame = annotationDigest(after, new Set(j.restored)) === j.otherDigest;
            j.othersUnchanged = othersSame;
            writeUndo(readUndo().filter(e => e.opId !== j.undoOf));
            j.phase = 'verified';
            j.message = `Đã xác minh: ${j.shapes.map((s, i) => `${s.id}→${j.restored[i]}`).join(', ')} khôi phục đủ nội dung.` +
                (othersSame ? '' : ' CẢNH BÁO: annotation khác cũng thay đổi; kiểm tra Job.') +
                (j.sourceChanged.length ? ` Lưu ý: CVAT đặt lại trường source của shape ${j.sourceChanged.join(', ')}.` : '');
            writeJournal(j);
        }
        if (['verified', 'log_failed'].includes(j.phase)) {
            try {
                await postEvent(j.evalId, {type: 'widget_undo_delete', source_changed: j.sourceChanged, op_id: j.opId, undo_of: j.undoOf, verified: true,
                    job_id: Number(j.jobId), shapes: j.shapes, restored: j.restored, boxes: j.boxes});
            } catch (error) {
                j.phase = 'log_failed';
                j.message = `Đã khôi phục và xác minh, nhưng ghi nhật ký ACE thất bại (${error.message}). Bấm “Kiểm tra lại…”; không khôi phục lại.`;
                writeJournal(j); return false;
            }
            j.phase = 'logged'; writeJournal(j);
        }
        if (['logged', 'sync_failed'].includes(j.phase)) {
            try { if (ace.evalId === j.evalId) await syncCvat('after_undo', j.frames, {reopen: false}); } catch (error) {
                j.phase = 'sync_failed'; j.message = `Đã khôi phục, xác minh, ghi nhật ký; đồng bộ ACE thất bại (${error.message}). Bấm “Kiểm tra lại…”.`;
                writeJournal(j); return false;
            }
            j.phase = 'done';
            j.message = `Đã hoàn tác: ${j.shapes.map((s, i) => `${s.id}→${j.restored[i]}`).join(', ')}, xác minh bằng GET, ghi nhật ký, đồng bộ ACE.`;
            writeJournal(j);
        }
        return j.phase === 'done';
    }

    async function recheckOp() {
        const j = readJournal();
        if (!j || !JOURNAL_OPEN.includes(j.phase)) { renderOp(); return; }
        if (String(j.jobId) !== String(getJobIdFromUrl())) throw new Error(`Mở Job ${j.jobId} để kiểm tra lại thao tác.`);
        const ok = j.kind === 'delete' ? await finishDelete(j) : await finishUndo(j);
        if (ok) { status('Đã xác minh xong thao tác dang dở; đang tải lại CVAT.'); window.location.reload(); }
        else if (ace.image) await openImage(ace.image.image_id, {keepZoom: true});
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
    const EXCLUSIVE_IDS = ['ace-delete', 'ace-undo-delete', 'ace-op-recheck', 'ace-sync', 'ace-eval-job', 'ace-eval-frame',
        'ace-confirm-review', 'ace-clear-selection', 'ace-start-review',
        'correction-add-recheck', 'correction-add-undo', 'correction-generate'];
    async function exclusive(fn) {
        if (ace.busy) { renderOp({text: 'Đang xử lý thao tác trước; bỏ qua lần bấm thêm.'}); return; }
        ace.busy = true;
        const buttons = EXCLUSIVE_IDS.map(id => element(id));
        const previous = buttons.map(b => b.disabled);
        buttons.forEach(b => { b.disabled = true; });
        try { await fn(); } catch (error) {
            aceStatus(error.message || String(error), true);
            renderOp({text: error.message || String(error), error: true});
        } finally {
            ace.busy = false;
            buttons.forEach((b, i) => { b.disabled = previous[i]; });
        }
    }
    function aceAction(id, fn) { element(id).addEventListener('click', () => guarded(fn)); }
    function aceExclusive(id, fn) { element(id).addEventListener('click', () => exclusive(fn)); }
    aceExclusive('ace-eval-job', () => aceEvaluate('dataset'));
    aceExclusive('ace-eval-frame', () => aceEvaluate('image'));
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
    aceExclusive('ace-start-review', startReview);
    aceExclusive('ace-confirm-review', confirmReview);
    aceExclusive('ace-sync', async () => { await syncCvat('refresh', null); await refreshQueue(); status('Đã đồng bộ lại toàn bộ frame của lần đánh giá với CVAT.'); });
    aceExclusive('ace-delete', deleteSelected);
    aceExclusive('ace-op-recheck', recheckOp);
    aceExclusive('ace-clear-selection', () => { ace.selection.clear(); ace.failedDelete.clear(); renderSelection(); if (ace.image) { renderBoxes(); renderCanvasBoxes(); } });
    aceExclusive('ace-undo-delete', undoDelete);
    aceAction('ace-report', showReport);
    aceAction('ace-work', showWork);
    aceAction('ace-download', download);
    for (const id of ['ace-f-class', 'ace-f-hint', 'ace-f-route', 'ace-f-review', 'ace-sort']) {
        element(id).addEventListener('change', () => guarded(async () => { ace.page = 1; await refreshQueue(); saveSession(); }));
    }
    element('ace-profile').addEventListener('change', renderProfileInfo);
    element('ace-show-scores').addEventListener('change', renderCanvasBoxes);
    element('ace-only-review').addEventListener('change', () => { if (ace.image) { renderBoxes(); renderCanvasBoxes(); } });
    element('ace-compare').addEventListener('change', () => { if (ace.image) { renderBoxes(); renderCanvasBoxes(); } });
    element('ace-import').addEventListener('change', event => {
        const file = event.target.files[0]; if (file) guarded(() => importScores(file));
    });

    async function aceInit() {
        renderOp();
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
    // Correction counts and missed-object proposals. Extra inference requires a separate explicit click.
    const CORRECTION_ADD_KEY = 'autocvat_correction_add_journal_v1';
    const CORRECTION_UNDO_KEY = 'autocvat_correction_add_undo_v1';
    const CORRECTION_LABELS = {delete_boxes: 'Xóa', edited_boxes: 'Sửa box khác nhau',
        relabel_operations: 'Đổi lớp', resize_operations: 'Chỉnh vị trí', both_boxes: 'Cần cả hai',
        add_boxes: 'Thêm', visible_edit_units: 'Đơn vị sửa trên box đã có', total_edit_units: 'Tổng đơn vị sửa'};
    let correctionFilter = null;
    let proposalPreview = null;
    let correctionImage = null;

    function renderCorrection(detail) {
        if (correctionImage !== detail.image_id || detail.correction?.stale) correctionFilter = null;
        correctionImage = detail.image_id; proposalPreview = null;
        const panel = element('correction-counts'); panel.replaceChildren();
        panel.appendChild(el('strong', 'A. Công sửa dự kiến — không dùng GT'));
        const current = detail.correction?.current;
        panel.appendChild(el('p', current?.reason || 'Phiên cũ chưa có correction estimator; tạo lần đánh giá mới.', {className: 'note'}));
        const table = el('table');
        for (const key of Object.keys(CORRECTION_LABELS)) {
            const tr = el('tr'); tr.appendChild(el('td', CORRECTION_LABELS[key]));
            const value = current?.estimates?.[key];
            const cell = el('td');
            const partial = current?.component_status?.[key] === 'partial';
            const button = el('button', value == null ? 'Chưa có ước lượng' : `≈ ${fmt(value, 1)}${partial ? ' (phần hỗ trợ)' : ''}`);
            button.disabled = value == null || ['visible_edit_units', 'total_edit_units'].includes(key);
            button.addEventListener('click', () => {
                correctionFilter = correctionFilter === key ? null : key;
                element('ace-only-review').checked = false;
                renderBoxes(); renderCanvasBoxes();
                status(key === 'add_boxes' ? 'Ứng viên thêm lấy từ cache riêng; số ứng viên không bằng số add dự đoán.' :
                    'Box được xếp theo xác suất loại sửa, không phải danh sách lỗi đã xác nhận. Bấm lại để bỏ lọc.');
            });
            cell.appendChild(button); tr.appendChild(cell); table.appendChild(tr);
        }
        panel.appendChild(table);
        panel.appendChild(el('p', 'Một box cần đổi lớp và chỉnh vị trí là 1 box sửa, 2 đơn vị sửa. Các số là kỳ vọng, không phải số phút hay số lần bấm.', {className: 'note'}));
        panel.appendChild(el('p', current?.source ? `Nguồn ${current.source.artifact_id} · đang phát triển trên Calib; chưa kiểm chứng độc lập. Khoảng dự đoán: chưa hỗ trợ.` :
            'Thiếu artifact được fit/đối chiếu đúng checkpoint. Không lấy expected_fp hoặc số cảnh báo để điền bảng.', {className: 'note'}));
        if (detail.correction?.stale) {
            const before = el('details'); before.appendChild(el('summary', 'Ước lượng trước sửa (đã hết hiệu lực)'));
            for (const [k, v] of Object.entries(detail.correction.before_edit?.estimates || {}))
                before.appendChild(el('p', `${CORRECTION_LABELS[k] || k}: ${v == null ? 'chưa có' : '≈ ' + fmt(v, 1)}`));
            panel.appendChild(before);
        }
        element('correction-reference').textContent = 'B. Công sửa tham chiếu GT: không đọc tại runtime. Phiên này không có kết quả đối chiếu theo ảnh; xem báo cáo evaluator riêng theo đúng tập/checkpoint.';
        element('correction-observed').textContent = 'C. Thao tác đã thực hiện: đang đọc nhật ký…';
        const evalId = ace.evalId, iid = detail.image_id;
        backendJson(`/m31/ace/evaluations/${evalId}/work`).then(w => {
            if (ace.evalId !== evalId || ace.image?.image_id !== iid) return;
            const item = w.per_image?.[iid];
            element('correction-observed').textContent = item ? 'C. Thao tác quan sát được: ' +
                Object.entries(item.ops).map(([k, v]) => `${k}: ${v}`).join(' · ') + ' (không phải dự đoán/GT)' :
                'C. Chưa có snapshot review để ghi nhận thao tác; không mặc định là 0.';
        }).catch(error => { if (ace.image?.image_id === iid) element('correction-observed').textContent = 'C. Chưa đọc được nhật ký: ' + error.message; });
        renderProposals(detail.proposals);
        renderProposalOperation();
    }

    function correctionProbability(b, key) {
        const p = b.correction_probabilities;
        if (!p) return null;
        return {delete_boxes: p.delete, edited_boxes: p.relabel + p.resize + p.both,
            relabel_operations: p.relabel + p.both, resize_operations: p.resize + p.both, both_boxes: p.both}[key] ?? null;
    }
    function correctionFilteredBoxes(boxes) {
        if (!correctionFilter) return boxes;
        if (correctionFilter === 'add_boxes') return [];
        return boxes.filter(b => correctionProbability(b, correctionFilter) != null)
            .sort((a, b) => correctionProbability(b, correctionFilter) - correctionProbability(a, correctionFilter));
    }
    function appendCorrectionProbability(host, b) {
        if (!correctionFilter || correctionFilter === 'add_boxes') return;
        const p = correctionProbability(b, correctionFilter);
        if (p != null) host.appendChild(el('p', `${CORRECTION_LABELS[correctionFilter]}: ${fmt(100 * p, 1)}/100 theo classifier T-04; khác điểm TP CLC.`, {className: 'note'}));
    }

    async function showCorrectionSummary() {
        if (!ace.evalId) throw new Error('Chọn lần đánh giá trước.');
        const evalId = ace.evalId;
        const s = await backendJson(`/m31/ace/evaluations/${evalId}/correction`);
        if (evalId !== ace.evalId) return;
        const host = element('correction-summary-box'); host.replaceChildren();
        host.appendChild(el('strong', `Phạm vi: ${s.n_images_requested} ảnh của lần đánh giá/Job, ${s.n_images_stale} ảnh đã thay đổi`));
        for (const key of Object.keys(CORRECTION_LABELS)) {
            const n = s.coverage[key], total = s.dataset_totals[key];
            host.appendChild(el('p', `${CORRECTION_LABELS[key]}: ${total == null ? 'chưa có tổng đầy đủ' : '≈ ' + fmt(total, 1)} · ` +
                `coverage ${n}/${s.n_images_requested}` + (total == null && n ? `; phần ${n} ảnh hỗ trợ ≈ ${fmt(s.supported_subset_sums[key], 1)}` : '')));
        }
        host.appendChild(el('p', s.note));
    }

    function proposalUrl(j) {
        return `/m31/ace/evaluations/${j.evalId}/images/${encodeURIComponent(j.imageId)}/proposals/${encodeURIComponent(j.candidateId)}`;
    }
    async function markProposal(j, state, shape) {
        return backendJson(proposalUrl(j), {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({state, shape, op_id: j.opId, job_id: Number(j.jobId), verified: !!shape,
                confirmed_by_user: !!shape, labels: stateLabelsForProposal()})});
    }
    function stateLabelsForProposal() { return state.labels.map(l => ({id: l.id, name: l.name})); }
    function renderProposals(data) {
        const host = element('correction-proposals'); host.replaceChildren();
        host.appendChild(el('strong', 'Vùng nghi thiếu box — cần duyệt'));
        host.appendChild(el('p', data?.note || 'Chưa có cache ứng viên. Số đếm không tạo ra tọa độ.', {className: 'note'}));
        for (const c of data?.candidates || []) {
            const card = el('div', null, {className: 'ace-box'});
            card.appendChild(el('strong', `${c.candidate_id} · ${c.class_name || 'Chưa rõ lớp'} · ${c.state}`));
            card.appendChild(el('p', `${c.reason} · nguồn ${c.source.name}/${c.source.version}` +
                (c.source_score == null ? '' : ` · điểm nguồn ${fmt(c.source_score, 2)} (không phải p_tp)`), {className: 'note'}));
            if (!['pending', 'undone'].includes(c.state)) {
                if (c.state === 'ignored') card.appendChild(el('button', 'Xem lại ứng viên đã bỏ qua', {onclick: () => exclusive(async () => {
                    assertNoOpenJournal();
                    await markProposal({evalId: ace.evalId, imageId: ace.image.image_id, candidateId: c.candidate_id}, 'pending');
                    await openImage(ace.image.image_id, {keepZoom: true});
                })}));
                host.appendChild(card); continue;
            }
            const label = el('select'); label.appendChild(el('option', 'Chọn nhãn', {value: ''}));
            for (const l of state.labels || []) { const o = el('option', l.name, {value: String(l.id)}); label.appendChild(o); if (l.name === c.class_name) label.value = String(l.id); }
            card.appendChild(label);
            const coordHost = el('div', null, {className: 'correction-coordinates'}); card.appendChild(coordHost);
            const coords = c.xyxy.map((v, i) => {
                const field = el('label', ['x1', 'y1', 'x2', 'y2'][i]);
                const input = el('input', null, {type: 'number', step: '0.1', min: '0'}); input.value = String(v);
                field.appendChild(input); coordHost.appendChild(field); return input;
            });
            const read = () => {
                const xyxy = coords.map(i => Number(i.value));
                if (coords.some(i => i.value.trim() === '') || !xyxy.every(Number.isFinite) ||
                    !(0 <= xyxy[0] && xyxy[0] < xyxy[2] && xyxy[2] <= ace.image.image_width &&
                      0 <= xyxy[1] && xyxy[1] < xyxy[3] && xyxy[3] <= ace.image.image_height)) throw new Error('Tọa độ phải nằm trong ảnh và có diện tích dương.');
                return {xyxy, labelId: Number(label.value)};
            };
            card.appendChild(el('button', 'Xem gần / xem trước tọa độ', {onclick: () => guarded(() => {
                const v = read(); proposalPreview = {...c, xyxy: v.xyxy};
                const [x1, y1, x2, y2] = v.xyxy, px = Math.max(40, (x2 - x1) * 0.5), py = Math.max(40, (y2 - y1) * 0.5);
                ace.zoom = `${x1 - px} ${y1 - py} ${x2 - x1 + 2 * px} ${y2 - y1 + 2 * py}`;
                root.querySelector('#autocvat-ace-svg')?.setAttribute('viewBox', ace.zoom); renderCanvasBoxes();
            })}));
            card.appendChild(el('button', 'Bỏ qua', {onclick: () => exclusive(async () => {
                assertNoOpenJournal();
                await markProposal({evalId: ace.evalId, imageId: ace.image.image_id, candidateId: c.candidate_id}, 'ignored');
                await openImage(ace.image.image_id, {keepZoom: true});
            })}));
            card.appendChild(el('button', 'Xác nhận thêm', {onclick: () => exclusive(() => addProposal(c, read()))}));
            host.appendChild(card);
        }
    }
    function renderProposalLayer(layer, ns, stroke) {
        if (compareMode() || (correctionFilter && correctionFilter !== 'add_boxes')) return;
        for (const original of ace.image?.proposals?.candidates || []) {
            if (!['pending', 'undone'].includes(original.state)) continue;
            const c = proposalPreview?.candidate_id === original.candidate_id ? proposalPreview : original;
            const [x1, y1, x2, y2] = c.xyxy;
            const rect = document.createElementNS(ns, 'rect');
            for (const [k, v] of Object.entries({x: x1, y: y1, width: x2 - x1, height: y2 - y1, fill: 'none',
                stroke: '#0891b2', 'stroke-width': stroke, 'stroke-dasharray': `${stroke * 2} ${stroke * 3}`})) rect.setAttribute(k, v);
            const title = document.createElementNS(ns, 'title'); title.textContent = `Ứng viên thêm ${c.candidate_id}: chưa xác nhận, không phải annotation`; rect.appendChild(title);
            layer.appendChild(rect);
        }
    }

    function renderAddedShapeLayer(layer, ns, stroke) {
        if (compareMode()) return;
        for (const s of ace.image?.added_shapes_unscored || []) {
            if (s.type !== 'rectangle' || s.points?.length !== 4) continue;
            const [x1, y1, x2, y2] = s.points;
            const rect = document.createElementNS(ns, 'rect');
            for (const [k, v] of Object.entries({x:x1, y:y1, width:x2-x1, height:y2-y1, fill:'none', stroke:'#a855f7',
                'stroke-width':stroke, 'stroke-dasharray':`${stroke} ${stroke}`})) rect.setAttribute(k,v);
            if (s.rotation) rect.setAttribute('transform', `rotate(${s.rotation} ${(x1+x2)/2} ${(y1+y2)/2})`);
            const title = document.createElementNS(ns, 'title'); title.textContent = `${s.label} · shape ${s.shape_id} đã thêm, chưa có điểm CLC`;
            rect.appendChild(title); rect.addEventListener('click', () => activateCvatShape(s.shape_id)); layer.appendChild(rect);
        }
    }

    function readProposalOperation() { return JSON.parse(sessionStorage.getItem(CORRECTION_ADD_KEY) || 'null'); }
    const proposalOpen = j => j && !['done', 'failed'].includes(j.phase);
    function assertNoOpenProposalOperation() {
        if (proposalOpen(readProposalOperation())) throw new Error('Thao tác thêm/hoàn tác ứng viên chưa xác minh; bấm Kiểm tra thao tác dang dở, không gửi lại.');
    }
    function renderProposalOperation() {
        const j = readProposalOperation();
        element('correction-add-status').textContent = j ? `[${j.kind} · ${j.phase}] ${j.message}` : '';
        element('correction-add-recheck').hidden = !proposalOpen(j);
    }
    function saveProposalOperation(j) { sessionStorage.setItem(CORRECTION_ADD_KEY, JSON.stringify(j)); renderProposalOperation(); }
    function proposalOverlap(a, b) {
        const i = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
        return i / Math.max(1e-12, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i);
    }
    function matchesRequestedShape(actual, wanted) {
        return Object.keys(wanted).filter(k => !['id', 'source'].includes(k)).every(k =>
            JSON.stringify(canonicalJson(actual[k])) === JSON.stringify(canonicalJson(wanted[k])));
    }
    async function addProposal(c, approved) {
        assertNoOpenJournal();
        const jobId = ace.status?.cvat?.job_id, imageId = ace.image?.image_id, evalId = ace.evalId, frame = ace.image?.frame;
        const label = state.labels.find(l => l.id === approved.labelId);
        if (!jobId || frame == null || !label) throw new Error('Mở đúng Job/frame và chọn nhãn trước khi thêm.');
        if (!confirm(`Thêm 1 box ${label.name}, frame ${frame}, tọa độ ${approved.xyxy.join(', ')}?\nĐây là ứng viên chưa xác nhận; bạn chịu trách nhiệm duyệt. Có hoàn tác.`)) return;
        await assertSavedContext(jobId);
        const current = await cvatJson(jobPath(jobId));
        const sync = readSync();
        if (!sync || sync.evalId !== evalId || sync.jobId !== String(jobId) || sync.digest !== annotationDigest(current))
            throw new Error('Annotation đã đổi/chưa đồng bộ. Bấm Đồng bộ lại với CVAT và kiểm tra ứng viên trước khi thêm.');
        if ((current.shapes || []).some(s => s.frame === frame && s.type === 'rectangle' && s.points?.length === 4 && proposalOverlap(s.points, approved.xyxy) >= 0.9))
            throw new Error('Ứng viên trùng/chồng rất lớn (IoU ≥ 0,9) với box đã có. Kiểm tra bằng công cụ CVAT; không thêm tự động.');
        if (ace.evalId !== evalId || ace.image?.image_id !== imageId) throw new Error('Đã chuyển ảnh/phiên, không ghi.');
        const requested = bboxCreatePayload([{type: 'rectangle', label_id: label.id, points: approved.xyxy}], state.labels, frame, current.version).shapes[0];
        const j = {kind: 'add', phase: 'pending', opId: newOpId(), jobId: String(jobId), evalId, imageId,
            candidateId: c.candidate_id, frame, requested, beforeIds: (current.shapes || []).map(s => s.id),
            beforeDigest: annotationDigest(current), message: 'Đã lưu ý định và dữ liệu trước ghi; đang thêm 1 box.'};
        saveProposalOperation(j);
        await sendProposalWrite(j, current.version);
    }
    async function sendProposalWrite(j, version) {
        try {
            await cvatJson(jobPath(j.jobId) + '?action=' + (j.kind === 'add' ? 'create' : 'delete'),
                {method: 'PATCH', timeoutMs: ACE_WRITE_TIMEOUT_MS, body: JSON.stringify({version,
                    shapes: [j.kind === 'add' ? j.requested : j.shape]})});
        } catch (error) {
            j.phase = cvatWriteWasRejected(error) ? 'failed' : 'unknown';
            j.message = `${error.message}. ${j.phase === 'unknown' ? 'Kết quả chưa rõ; chỉ kiểm tra lại, không tự gửi lại.' : 'CVAT từ chối thao tác.'}`;
            saveProposalOperation(j); return;
        }
        j.phase = 'written'; j.message = 'CVAT nhận request; đang đọc lại để xác minh.'; saveProposalOperation(j);
        await finishProposalOperation(j);
    }
    async function finishProposalOperation(j) {
        if (String(j.jobId) !== String(getJobIdFromUrl()) || ace.evalId !== j.evalId) throw new Error('Mở đúng Job và lần đánh giá để đối soát thao tác thêm.');
        if (!['verified', 'log_failed', 'sync_failed'].includes(j.phase)) {
            let after;
            try { after = await cvatJson(jobPath(j.jobId)); } catch (error) {
                j.phase = 'unverified'; j.message = 'Chưa đọc lại được CVAT: ' + error.message; saveProposalOperation(j); return;
            }
            const beforeIds = new Set(j.beforeIds || []);
            const hits = j.kind === 'add' ? (after.shapes || []).filter(s => !beforeIds.has(s.id) && matchesRequestedShape(s, j.requested)) : [];
            const valid = j.kind === 'add' ? hits.length === 1 : !(after.shapes || []).some(s => s.id === j.shape.id);
            if (!valid) {
                j.phase = 'unknown'; j.message = 'Chưa xác minh được đúng một kết quả ghi. Không gửi lại để tránh box trùng; kiểm tra Network/CVAT rồi đối soát tiếp.';
                saveProposalOperation(j); return;
            }
            if (j.kind === 'add') j.shape = hits[0];
            const excluded = j.kind === 'add' ? new Set([j.shape.id]) : null;
            j.othersUnchanged = annotationDigest(after, excluded) === j.otherDigest || (j.kind === 'add' && annotationDigest(after, excluded) === j.beforeDigest);
            j.afterDigest = annotationDigest(after); j.phase = 'verified'; j.message = 'GET đã xác minh kết quả; đang ghi nhận liên kết candidate → shape.';
            saveProposalOperation(j);
        }
        try {
            await markProposal(j, j.kind === 'add' ? 'accepted' : 'undone', j.shape);
        } catch (error) {
            j.phase = 'log_failed'; j.message = `CVAT đã ghi nhưng chưa ghi nhận vào ACE: ${error.message}. Chỉ đối soát lại, không gửi PATCH.`;
            saveProposalOperation(j); return;
        }
        try { await syncCvat('proposal_' + j.kind, [j.frame], {reopen: false}); } catch (error) {
            j.phase = 'sync_failed'; j.message = 'Đã ghi và xác minh; chưa đồng bộ ACE: ' + error.message; saveProposalOperation(j); return;
        }
        const stack = JSON.parse(sessionStorage.getItem(CORRECTION_UNDO_KEY) || '[]');
        if (j.kind === 'add' && !stack.some(s => s.opId === j.opId)) stack.push(j);
        sessionStorage.setItem(CORRECTION_UNDO_KEY, JSON.stringify(j.kind === 'undo' ? stack.filter(s => s.opId !== j.undoOf) : stack));
        j.phase = 'done'; j.message = `Đã ${j.kind === 'add' ? 'thêm' : 'hoàn tác'} shape ${j.shape.id}, đọc lại và đồng bộ ACE.` +
            (j.othersUnchanged ? '' : ' Có thay đổi khác trên Job, hãy kiểm tra.'); saveProposalOperation(j);
        await openImage(j.imageId, {keepZoom: true}); await refreshQueue();
        try { await assertSavedContext(j.jobId); window.location.reload(); } catch { status(j.message + ' CVAT có chỉnh sửa chưa lưu; lưu rồi tải lại để đồng bộ canvas.', true); }
    }
    async function undoProposal() {
        assertNoOpenJournal();
        const stack = JSON.parse(sessionStorage.getItem(CORRECTION_UNDO_KEY) || '[]'), last = stack[stack.length - 1];
        if (!last) throw new Error('Chưa có lần thêm ứng viên để hoàn tác trong tab này.');
        if (String(last.jobId) !== String(getJobIdFromUrl()) || last.evalId !== ace.evalId) throw new Error('Mở đúng Job và phiên của lần thêm.');
        if (!confirm(`Hoàn tác lần thêm candidate ${last.candidateId}, chỉ xóa shape ${last.shape.id}?`)) return;
        await assertSavedContext(last.jobId);
        const current = await cvatJson(jobPath(last.jobId));
        const shape = (current.shapes || []).find(s => s.id === last.shape.id);
        if (!shape || shapeContentKey(shape) !== shapeContentKey(last.shape) || annotationDigest(current) !== last.afterDigest)
            throw new Error('Annotation đã đổi sau lần thêm; không hoàn tác tự động.');
        const j = {...last, kind: 'undo', undoOf: last.opId, opId: newOpId(), phase: 'pending',
            otherDigest: annotationDigest(current, new Set([shape.id])), message: 'Đã lưu snapshot; đang hoàn tác lần thêm ứng viên.'};
        saveProposalOperation(j); await sendProposalWrite(j, current.version);
    }

    element('correction-summary').addEventListener('click', () => guarded(showCorrectionSummary));
    element('correction-generate').addEventListener('click', () => exclusive(async () => {
        assertNoOpenJournal();
        const evalId = ace.evalId, iid = ace.image?.image_id, frame = ace.image?.frame, job = ace.status?.cvat?.job_id;
        if (!iid || frame == null || String(job) !== String(getJobIdFromUrl())) throw new Error('Mở đúng Job/ảnh trước.');
        if (!confirm('Chạy thêm 1 lượt detector conf thấp trên ảnh này bằng CPU để tìm ứng viên nghi thiếu?\nKhông thay pre-label gốc; có thể chậm và có cảnh báo nhầm.')) return;
        element('correction-add-status').textContent = 'Đang tạo/đọc cache ứng viên; không sửa annotation…';
        const form = new FormData(); form.append('file', await frameBlob(job, frame), iid + '.jpg');
        const res = await backendJson(`/m31/ace/evaluations/${evalId}/images/${encodeURIComponent(iid)}/proposal-pass`, {method: 'POST', body: form});
        status(`${res.cached ? 'Đọc cache' : 'Đã chạy lượt bổ sung'}: ${res.n_candidates} ứng viên, không phải số FN thật.`);
        if (ace.evalId === evalId && ace.image?.image_id === iid) await openImage(iid, {keepZoom: true});
    }));
    element('correction-import').addEventListener('change', event => guarded(async () => {
        assertNoOpenJournal();
        if (!ace.evalId) throw new Error('Chọn lần đánh giá trước.');
        const file = event.target.files[0]; if (!file) return;
        if (file.size > 20 * 1024 * 1024) throw new Error('Cache quá lớn; chia thành các gói dưới 20MB.');
        const result = await backendJson(`/m31/ace/evaluations/${ace.evalId}/proposals/import`,
            {method: 'POST', headers: {'Content-Type': 'application/json'}, body: await file.text()});
        status(`Đã nạp ${result.n_candidates} ứng viên; đây không phải số FN đã xác nhận.`);
        if (ace.image) await openImage(ace.image.image_id, {keepZoom: true});
    }));
    element('correction-add-recheck').addEventListener('click', () => exclusive(async () => {
        const j = readProposalOperation(); if (proposalOpen(j)) await finishProposalOperation(j);
    }));
    element('correction-add-undo').addEventListener('click', () => exclusive(undoProposal));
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
