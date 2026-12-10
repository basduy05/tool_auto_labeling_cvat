/* AutoCVAT standalone review app: upload -> validate -> preview -> score/route -> draft -> confirm -> CVAT.
   Pure logic (aceAppLogic) is separated from the DOM so it can be tested in Node. Requires ace-status.js. */
(function (global) {
    'use strict';

    // ------------------------------------------------------------------ pure logic
    const logic = {
        // Box ids the draft sends. No route chosen / Manual -> none. A route the decision does not allow sends nothing.
        sentIds(dec, draft) {
            if (!dec || !draft?.route || draft.route === 'Manual' || !dec.allowed_routes?.[draft.route]) return new Set();
            if (draft.route === 'Full') return new Set(dec.draft.Full);
            return new Set([...draft.selected].filter(id => dec.draft.Full.includes(id)));
        },
        // Changing the recommendation is an override. Without a recommendation the choice is the user's (not an override).
        isOverride(dec, draft) {
            if (!dec?.route) return false;
            if (draft.route !== dec.route) return true;
            if (draft.route !== 'Hybrid') return false;
            return [...logic.sentIds(dec, draft)].sort().join('|') !== [...dec.draft.Hybrid].sort().join('|');
        },
        needsReason(dec, draft) {
            return logic.isOverride(dec, draft) || (!dec?.route && ['Full', 'Hybrid'].includes(draft.route));
        },
        // Giữ / Chọn loại. Leaving a box out of Full turns the draft into Hybrid (never "Full" with a part).
        toggle(dec, draft, boxId) {
            if (!['Full', 'Hybrid'].includes(draft.route) || !dec.allowed_routes[draft.route] || !dec.draft.Full.includes(boxId))
                throw new Error('Box này không chọn được trong tuyến hiện tại.');
            if (draft.route === 'Full') {
                draft.route = 'Hybrid';
                draft.selected = new Set(dec.draft.Full.filter(id => id !== boxId));
                draft.notice = 'Bạn loại một box khỏi Full nên bản nháp chuyển sang Hybrid (chỉ gửi phần đã chọn).';
            } else {
                if (draft.selected.has(boxId)) draft.selected.delete(boxId); else draft.selected.add(boxId);
                draft.notice = logic.sentIds(dec, draft).size ? '' : 'Không còn box nào được giữ: nên chuyển bản nháp sang Manual.';
            }
            draft.dirty = true;
            return draft;
        },
        setRoute(dec, draft, route) {
            draft.route = route || null;
            if (route === 'Hybrid' && !logic.sentIds(dec, draft).size)
                draft.selected = new Set(dec.draft.Hybrid.length ? dec.draft.Hybrid : dec.draft.Full);
            draft.showOriginal = false; draft.notice = ''; draft.dirty = true;
            return draft;
        },
        mark(dec, draft, b) {
            if (!draft.route) return {kind: 'raw', tag: dec.auto_blocked ? 'CHƯA CÓ ĐIỂM' : 'GỐC'};
            if (draft.route === 'Manual') return {kind: 'raw', tag: 'GỐC (không dùng)'};
            if (logic.sentIds(dec, draft).has(b.box_id)) return {kind: 'send', tag: 'GIỮ'};
            if ((b.reason_codes || []).includes('invalid_geometry')) return {kind: 'bad', tag: 'LỖI TOẠ ĐỘ'};
            if (b.decision === 'review') return {kind: 'review', tag: 'CẦN KIỂM TRA (chưa dùng)'};
            return {kind: 'exclude', tag: 'KHÔNG DÙNG'};
        },
        boxLine(dec, b) {
            const scoreBased = ['high_p_tp', 'mid_p_tp', 'low_p_tp', 'high_reference_score', 'mid_reference_score', 'low_reference_score', 'no_score'];
            const codes = dec.auto_blocked || aceBoxScore(b) == null ? (b.reason_codes || []).filter(c => !scoreBased.includes(c)) : b.reason_codes;
            const verdict = aceVerdict(b, dec.auto_blocked), why = aceReasonPlain(codes);
            return `${b.class_name} · ${aceBoxScoreText(b)}${verdict && verdict !== 'Chưa có điểm' ? ' · ' + verdict : ''}${why ? ' (' + why + ')' : ''}`;
        },
        overlayItems(item, source, mode, result, draft) {
            const out = [];
            if (mode === 'original') {
                if (source === 'annotation') {
                    const assessed = new Map((result?.decision?.boxes || []).map(b => [b.box_id, b]));
                    for (const b of item.annotation_original?.boxes || []) {
                        const bad = (b.issues || []).length > 0;
                        if (!Array.isArray(b.xyxy)) continue;
                        const judged = assessed.get(b.box_id), score = aceScore100(aceBoxScore(judged));
                        out.push({box_id: b.box_id, xyxy: b.xyxy, kind: bad ? 'bad' : 'raw',
                            tag: (bad ? 'LỖI: ' + b.issues.join(', ') : 'GỐC') + ` · ${b.label_raw}` + (score == null ? '' : ` · ${judged?.score_kind === 'reference_agreement' ? 'khớp ' : ''}${score}/100`),
                            title: judged ? logic.boxLine(result.decision, judged) : `${b.label_raw} · chưa có điểm`});
                    }
                } else {
                    for (const b of result?.prediction || []) out.push({box_id: b.box_id, xyxy: b.xyxy, kind: 'raw', tag: 'GỐC',
                        title: `${b.class_name} · confidence detector ${Number(b.conf).toFixed(2)}`});
                }
                return out;
            }
            const dec = result?.decision;
            if (!dec || !draft) return out;
            if (draft.route === 'Manual' && !draft.showOriginal) return out;   // Manual: the draft preview has no box
            const sent = logic.sentIds(dec, draft);
            for (const b of dec.boxes) {
                const e = draft.edits[b.box_id];
                const xyxy = (sent.has(b.box_id) && e?.xyxy) || b.xyxy;
                if (!Array.isArray(xyxy) || xyxy.length !== 4) continue;
                const m = logic.mark(dec, draft, b);
                const s100 = aceScore100(aceBoxScore(b));
                out.push({box_id: b.box_id, xyxy, kind: m.kind,
                    tag: `${m.tag}${sent.has(b.box_id) && e ? ' (đã sửa)' : ''} · ${e?.class_name || b.class_name} · ${s100 == null ? 'chưa có điểm' : s100 + '/100'}`,
                    title: logic.boxLine(dec, b) + (sent.has(b.box_id) && e ? ' · điểm là điểm trước sửa, không còn hợp lệ' : '')});
            }
            return out;
        },
        draftBody(result, draft, source) {
            const sent = logic.sentIds(result.decision, draft);
            const edits = {};
            for (const [id, e] of Object.entries(draft.edits)) if (sent.has(id)) edits[id] = e;
            return {source, result_id: result.result_id, route: draft.route,
                selected_box_ids: draft.route === 'Hybrid' ? [...sent] : null,
                override_reason: draft.reason || null, edits};
        },
        countsText(result, draft) {
            const dec = result.decision, n = dec.boxes.length;
            const sent = logic.sentIds(dec, draft);
            if (!draft.route) return `Chưa chọn tuyến: chưa dùng box nào (${n} box gốc giữ nguyên).`;
            if (draft.route === 'Manual') return `Manual: bản nháp dùng 0 box, không dùng ${n} box. Annotation gốc không bị xóa.`;
            const nEdit = [...sent].filter(id => draft.edits[id]).length;
            return `${ACE_ROUTE_NAME[draft.route]}: sẽ dùng ${sent.size} box · không dùng ${n - sent.size} box` +
                (nEdit ? ` · ${nEdit} box đã sửa (điểm cũ của chúng không còn hợp lệ)` : '') + '.';
        },
        metricsText(result) {
            if (!aceIsScored(result)) return 'Chưa đánh giá: chưa có điểm và chưa ước lượng được công sửa.';
            const im = result.decision.image;
            const label = result.decision.scorer?.score_kind === 'reference_agreement' ? 'box có đối chứng mạnh' : 'box nên giữ';
            return `${im.n_keep}/${im.n_boxes} ${label}. ${aceDecisionScoreHelp(result.decision)}`;
        },
        draftFromServer(result) {
            const dec = result.decision, dr = result.draft || {};
            const route = dr.saved ? dr.route : (dr.route ?? dec.route ?? null);
            const selected = new Set(route === 'Hybrid' && dr.selected_box_ids ? dr.selected_box_ids : dec.draft.Hybrid);
            return {route, selected, edits: JSON.parse(JSON.stringify(dr.edits || {})), reason: dr.override_reason || '', dirty: false,
                saved: !!dr.saved, showOriginal: false, notice: dr.note || ''};
        },
    };
    global.aceAppLogic = logic;
    if (typeof module !== 'undefined' && module.exports) module.exports = {logic};
    if (typeof document === 'undefined' || global.ACE_APP_NO_BOOT) return;

    // ------------------------------------------------------------------ DOM
    const $ = id => document.getElementById(id);
    const el = (tag, text, attrs = {}) => {
        const n = document.createElement(tag);
        if (text != null) n.textContent = String(text);
        for (const [k, v] of Object.entries(attrs)) {
            if (k === 'onclick') n.addEventListener('click', v); else if (v !== undefined && v !== null) n.setAttribute(k, v);
        }
        return n;
    };
    const S = {profile: null, dsId: null, summary: null, order: [], cur: null, stop: false, plan: null, pf: null, classes: []};

    async function api(path, opts = {}) {
        let r;
        try { r = await fetch(path, opts); } catch (e) { throw new Error(`Không gọi được máy chủ AutoCVAT (${e.message}). Kiểm tra server đang chạy.`); }
        let data = null;
        try { data = await r.json(); } catch { /* non-JSON */ }
        if (!r.ok) {
            const d = data?.detail;
            const msg = d?.message || (typeof d === 'string' ? d : d ? JSON.stringify(d) : r.statusText);
            const err = new Error(`${msg}${d?.error_code ? ` [${d.error_code}]` : ''} (HTTP ${r.status})`);
            err.status = r.status; err.code = d?.error_code; throw err;
        }
        return data;
    }
    const json = (method, body, extraHeaders = {}) => ({method, headers: {'Content-Type': 'application/json', ...extraHeaders}, body: JSON.stringify(body)});
    function guard(button, fn) {   // one run at a time per button (double click safe)
        button.addEventListener('click', async () => {
            if (button.dataset.busy === '1') return;
            button.dataset.busy = '1'; button.disabled = true;
            try { await fn(); } catch (e) { report(e); } finally { button.dataset.busy = '0'; button.disabled = false; refreshApplyButton(); }
        });
    }
    function report(e) {
        const where = S.cur ? $('draft-status') : $('upload-status');
        where.textContent = 'Lỗi: ' + e.message; where.classList.add('err');
        console.error(e);
    }
    const ok = (node, text) => { node.textContent = text; node.classList.remove('err'); };

    // ---------- profile + preflight
    async function boot() {
        try {
            const h = await api('/health');
            ok($('server'), `Đã kết nối · ${h.device_name || h.device || 'CPU'} · catalog /predict: ${(h.installed_models || []).length} model (không dùng để chấm ACE)`);
        } catch (e) { $('server').textContent = e.message; }
        const prof = await api('/m31/ace/profiles').catch(() => ({profiles: []}));
        const sel = $('profile'); sel.replaceChildren();
        for (const p of prof.profiles || []) sel.appendChild(el('option', `${p.name}${p.ready ? '' : ' (lỗi: ' + (p.error || 'chưa sẵn sàng') + ')'}`, {value: p.name}));
        if (!sel.options.length) sel.appendChild(el('option', 'Server chưa có profile ACE', {value: ''}));
        S.profile = sel.value;
        $('cvat-url').value = localStorage.getItem('ace_app_cvat_url') || '';
        await preflight();
        await refreshDatasetList();
        const last = localStorage.getItem('ace_app_last_ds');
        if (last) await openDataset(last).catch(() => localStorage.removeItem('ace_app_last_ds'));
    }
    async function preflight() {
        const host = $('preflight'); host.replaceChildren(el('div', 'Đang kiểm tra cấu hình…'));
        if (!S.profile) { host.replaceChildren(el('div', 'Chưa có profile.')); return; }
        S.pf = await api(`/m31/ace/preflight?profile=${encodeURIComponent(S.profile)}`);
        host.replaceChildren(el('div', aceCapabilityText(S.pf), {class: 'outcome'}));
        for (const line of acePreflightLines(S.pf)) host.appendChild(el('div', line));
        host.appendChild(el('div', S.pf.note, {class: 'note'}));
    }
    async function refreshDatasetList() {
        const r = await api('/m31/ace/ds');
        const sel = $('ds-list'); sel.replaceChildren();
        for (const d of r.datasets) sel.appendChild(el('option', `${d.name} · ${d.n_images} ảnh · ${d.annotation_format || 'không có annotation'} · ${d.created_at}`, {value: d.dataset_id}));
        if (!sel.options.length) sel.appendChild(el('option', 'Chưa có dataset nào', {value: ''}));
    }

    // ---------- upload
    async function upload() {
        const files = $('files').files;
        if (!files.length) throw new Error('Chọn ảnh/ZIP (và file annotation nếu có) trước.');
        if (!S.profile) throw new Error('Chưa có profile ACE trên server.');
        const fd = new FormData();
        fd.append('profile', S.profile); fd.append('name', $('ds-name').value.trim());
        for (const f of files) fd.append('files', f, f.name);
        ok($('upload-status'), `Đang upload ${files.length} file và kiểm tra…`);
        const r = await api('/m31/ace/ds', {method: 'POST', body: fd});
        ok($('upload-status'), `Đã tạo dataset ${r.dataset.dataset_id}: ${r.n_images} ảnh. Chưa có gì được gửi lên CVAT.`);
        await refreshDatasetList();
        await openDataset(r.dataset.dataset_id, r);
    }
    async function openDataset(id, pre) {
        S.dsId = id; localStorage.setItem('ace_app_last_ds', id);
        S.summary = pre || await api(`/m31/ace/ds/${id}?scoring_method=${$('scoring-method').value}`);
        S.classes = S.summary.dataset.validation.model_classes || [];
        $('sec-dataset').hidden = false; $('sec-cvat').hidden = false;
        $('ds-title').textContent = `${S.summary.dataset.name} (${id})`;
        $('task-name').value ||= S.summary.dataset.name;
        renderValidation(); renderDataset();
    }
    function renderValidation() {
        const v = S.summary.dataset.validation, host = $('validation');
        host.replaceChildren();
        host.appendChild(el('div', `Định dạng annotation: ${v.format || 'không có (dùng detector để tạo pre-label)'} · ${v.n_images} ảnh · ` +
            `${v.n_annotated} ảnh có annotation (${v.n_empty_annotation} ảnh annotation rỗng) · ${v.n_boxes} box · ` +
            `${v.n_invalid_geometry} box lỗi hình học · ${v.n_unsupported_class} box có lớp ngoài model · ${v.n_missing_confidence} box thiếu confidence.`));
        for (const e of v.errors) host.appendChild(el('div', '✗ ' + e, {class: 'err'}));
        for (const w of v.warnings.slice(0, 20)) host.appendChild(el('div', '! ' + w));
        if (v.unmatched_annotation_entries.length) host.appendChild(el('div', `! ${v.unmatched_annotation_entries.length} mục annotation không khớp ảnh nào: ${v.unmatched_annotation_entries.slice(0, 10).join(', ')}`));
        if (v.images_without_annotation.length) host.appendChild(el('div', `! ${v.images_without_annotation.length} ảnh không có mục annotation: ${v.images_without_annotation.slice(0, 10).join(', ')}`));
        for (const b of v.bad_images) host.appendChild(el('div', `✗ Ảnh lỗi ${b.file}: ${b.error}`, {class: 'err'}));
        host.appendChild(el('div', `Lớp của model: ${(v.model_classes || []).join(', ')}`, {class: 'note'}));
    }
    function source() { return $('source').value; }
    function renderDataset() {
        const src = source(), c = S.summary.counts[src], n = S.summary.n_images;
        $('counts').textContent = `Nguồn “${$('source').selectedOptions[0].textContent}”: đã xử lý ${c.processed}/${n} ảnh · ` +
            `đã chấm ${c.scored} · chưa chấm được ${c.unscored} · chưa xử lý ${n - c.processed}. Đề xuất: Full ${c.Full} · Hybrid ${c.Hybrid} · ` +
            `Manual ${c.Manual} · chưa có đề xuất ${c.no_recommendation ?? 0}. ${S.summary.coverage_note}`;
        const filt = $('filter').value;
        S.order = S.summary.items.filter(it => {
            const s = it.sources[src];
            if (filt === '__none') return !s;
            if (filt === 'none') return !!s && !s.suggested_route;
            return !filt || s?.suggested_route === filt;
        }).map(it => it.image_id);
        const host = $('image-list'); host.replaceChildren();
        for (const it of S.summary.items.filter(i => S.order.includes(i.image_id))) {
            const s = it.sources[src];
            const txt = `${it.file_name} · ` + (s ? `${ACE_OUTCOME_SHORT[s.outcome] || s.outcome} · ${s.suggested_route ? 'đề xuất ' + s.suggested_route : 'chưa có đề xuất'}` +
                (s.draft_saved ? ` · nháp: ${s.chosen_route}${s.override ? ' (override)' : ''}, gửi ${s.n_sent}` : '') : 'chưa xử lý');
            host.appendChild(el('button', txt, {type: 'button', 'data-active': String(S.cur?.image_id === it.image_id),
                onclick: () => openImage(it.image_id).catch(report)}));
        }
    }
    const ACE_OUTCOME_SHORT = {SCORED: 'đã chấm', ANNOTATION_REVIEWED: 'đã đối chiếu annotation', ANNOTATION_REFERENCE_EMPTY: 'chưa có đối chứng', NO_DETECTION: 'đã chấm, 0 detection', PREDICTION_UNSCORED: 'có prediction, chưa chấm',
        ANNOTATION_UNSCORED: 'annotation chưa chấm được', EMPTY_UNSCORED: 'chưa chấm, 0 detection', PRELABEL_NOT_RUN: 'chưa tạo pre-label',
        TECHNICAL_ERROR: 'lỗi kỹ thuật', INPUT_ERROR: 'đầu vào lỗi'};
    async function reloadSummary() {
        S.summary = await api(`/m31/ace/ds/${S.dsId}?scoring_method=${$('scoring-method').value}`);
        renderDataset();
    }

    // ---------- image
    async function openImage(imageId) {
        if (S.cur?.draft?.dirty && !confirm('Bản nháp ảnh hiện tại chưa lưu. Bỏ thay đổi và mở ảnh khác?')) return;
        const item = await api(`/m31/ace/ds/${S.dsId}/item/${encodeURIComponent(imageId)}`);
        const stored = item.results[source()] || null;
        const result = source()==='annotation' && stored?.scoring_method!==$('scoring-method').value ? null : stored;
        S.cur = {image_id: imageId, item, result, draft: result ? logic.draftFromServer(result) : null, active: null};
        $('sec-image').hidden = false;
        $('img-title').textContent = `${item.image.file_name} (${item.image.width}×${item.image.height})`;
        $('img').src = `/m31/ace/ds/${S.dsId}/image/${encodeURIComponent(imageId)}`;
        $('override-reason').value = S.cur.draft?.reason || '';
        renderImage(); renderDataset();
    }
    function viewMode() { return document.querySelector('input[name="view"]:checked').value; }
    function renderImage() {
        const cur = S.cur; if (!cur) return;
        const r = cur.result;
        $('outcome').dataset.outcome = r?.outcome || '';
        $('outcome').textContent = r ? `${r.scoring_method==='reference'?'Đối chiếu thử nghiệm':'CLC theo kế hoạch'}: ${aceOutcomeText(r)}` : `Chưa có kết quả cho cách chấm đang chọn. Bấm “Xử lý ảnh này”.`;
        const st = $('stages'); st.replaceChildren();
        if (r) for (const line of aceStageLines(r.stages)) st.appendChild(el('div', line));
        const badge = $('badge');
        $('sec-draft').hidden = !r;
        if (r) {
            const d = r.decision, dr = cur.draft;
            badge.dataset.route = d.route || 'none';
            badge.textContent = aceRouteBadge(d);
            $('why').textContent = aceRouteWhy(d);
            $('warning').textContent = d.route ? ACE_MODEL_WARNING : '';
            const eff = $('effort'); eff.replaceChildren();
            if (!aceIsScored(r)) eff.appendChild(el('li', 'Công sửa: chưa ước lượng được vì ảnh chưa có điểm hợp lệ.'));
            else { const e = aceEffortLines(d.estimates); for (const l of e.lines) eff.appendChild(el('li', l));
                eff.appendChild(el('li', `${e.basis} ${ACE_EFFORT_HELP}`, {class: 'note', title: e.detail})); }
            $('metrics').textContent = logic.metricsText(r);
            $('policy-label').textContent = `${d.policy.label} · policy ${d.policy.policy_id} · ${d.scorer.note || ''}`;
            const ul = $('reasons'); ul.replaceChildren();
            for (const x of d.reasons) ul.appendChild(el('li', `[${x.code}] ${x.text}` + (x.detail ? ' — ' + [].concat(x.detail).join('; ') : '') +
                (x.value != null ? ` (giá trị ${Number(x.value).toFixed(2)}${x.limit != null ? ', mức ' + Number(x.limit).toFixed(2) : ''})` : '')));
            $('tech-effort').textContent = `Công sửa chi tiết: ${aceEffortLines(d.estimates).detail} · trạng thái ${d.estimates.status}.`;
            for (const opt of $('route').options) opt.disabled = !!opt.value && !d.allowed_routes[opt.value];
            $('route').value = dr.route || '';
            $('manual-note').hidden = dr.route !== 'Manual';
            $('btn-show-original').textContent = dr.showOriginal ? 'Ẩn nhãn gốc' : 'Xem nhãn gốc';
            $('notice').textContent = dr.notice || '';
            $('draft-counts').textContent = logic.countsText(r, dr) +
                (logic.needsReason(d, dr) ? (d.route ? ' Khác đề xuất: cần ghi lý do.' : ' Gửi box chưa có điểm: cần ghi lý do.') : '') + (dr.dirty ? ' · Chưa lưu.' : '');
            $('btn-save-draft').disabled = !dr.route;
        } else {
            badge.textContent = '';
        }
        renderBoxes(); renderOverlay();
    }
    function renderOverlay() {
        const cur = S.cur, host = $('overlay'); host.replaceChildren();
        if (!cur) return;
        const im = cur.item.image;
        for (const o of logic.overlayItems(cur.item, source(), viewMode(), cur.result, cur.draft || {route: 'Manual', selected: new Set(), edits: {}})) {
            const p = aceBoxPercent(o.xyxy, im.width, im.height);
            const n = el('div', null, {class: 'ob', 'data-kind': o.kind, 'data-box-id': o.box_id, title: o.title,
                'data-active': String(cur.active === o.box_id)});
            Object.assign(n.style, {left: p.left + '%', top: p.top + '%', width: p.width + '%', height: p.height + '%'});
            n.appendChild(el('span', o.tag));
            n.addEventListener('click', () => highlight(o.box_id));
            host.appendChild(n);
        }
    }
    function highlight(id) {
        S.cur.active = id;
        for (const n of document.querySelectorAll('[data-box-id]')) n.dataset.active = String(n.dataset.boxId === id);
        document.querySelector(`.brow[data-box-id="${CSS.escape(id)}"]`)?.scrollIntoView({block: 'nearest'});
    }
    function renderBoxes() {
        const cur = S.cur, host = $('boxes'); host.replaceChildren();
        if (!cur?.result) return;
        const d = cur.result.decision, dr = cur.draft, sent = logic.sentIds(d, dr);
        if (dr.route === 'Manual' && !dr.showOriginal) return;   // Manual: no per-box actions
        for (const b of d.boxes) {
            const row = el('div', null, {class: 'brow', 'data-box-id': b.box_id, 'data-active': String(cur.active === b.box_id)});
            row.addEventListener('mouseenter', () => highlight(b.box_id));
            const m = logic.mark(d, dr, b);
            const e = dr.edits[b.box_id];
            const head = el('div');
            head.appendChild(el('span', m.tag, {class: 'tag', 'data-kind': m.kind}));
            head.appendChild(el('span', ' ' + logic.boxLine(d, b) +
                (e ? ` · ĐÃ SỬA (${e.class_name || b.class_name}${e.xyxy ? ', toạ độ mới' : ''}; điểm cũ không còn hợp lệ)` : ''),
                {title: `${aceDecisionScoreHelp(d)} Confidence nguồn annotation/detector: ${b.conf == null ? 'không có' : Number(b.conf).toFixed(2)} (không phải điểm đánh giá).`}));
            row.appendChild(head);
            const canToggle = ['Full', 'Hybrid'].includes(dr.route) && d.allowed_routes[dr.route] && d.draft.Full.includes(b.box_id);
            if (canToggle) {
                const t = el('button', sent.has(b.box_id) ? 'Chọn loại' : 'Giữ', {type: 'button', 'data-toggle': b.box_id});
                t.addEventListener('click', () => { try { logic.toggle(d, dr, b.box_id); renderImage(); } catch (err) { report(err); } });
                row.appendChild(t);
            }
            if (sent.has(b.box_id)) {
                const edit = el('div', null, {class: 'edit'});
                const cls = el('select'); for (const c of S.classes) cls.appendChild(el('option', c, {value: c}));
                cls.value = e?.class_name || b.class_name;
                cls.addEventListener('change', () => setEdit(b, {class_name: cls.value}));
                edit.appendChild(el('span', 'Lớp')); edit.appendChild(cls);
                const xy = (e?.xyxy || b.xyxy).map(v => Math.round(v * 10) / 10);
                const inputs = xy.map((v, k) => { const i = el('input', null, {type: 'number', step: '0.1', value: v, 'aria-label': ['x1', 'y1', 'x2', 'y2'][k]}); edit.appendChild(i); return i; });
                const apply = el('button', 'Áp toạ độ', {type: 'button'});
                apply.addEventListener('click', () => setEdit(b, {xyxy: inputs.map(i => Number(i.value))}));
                edit.appendChild(apply);
                row.appendChild(edit);
            }
            host.appendChild(row);
        }
    }
    function setEdit(b, patch) {
        const cur = S.cur, im = cur.item.image;
        const e = {...(cur.draft.edits[b.box_id] || {}), ...patch};
        if (e.xyxy) {
            const [x1, y1, x2, y2] = e.xyxy;
            if (![x1, y1, x2, y2].every(Number.isFinite) || x1 >= x2 || y1 >= y2 || x2 <= 0 || y2 <= 0 || x1 >= im.width || y1 >= im.height) {
                report(new Error('Toạ độ không hợp lệ (cần x1 < x2, y1 < y2, nằm trong ảnh).')); return;
            }
        }
        if (e.class_name === b.class_name) delete e.class_name;
        if (e.xyxy && e.xyxy.every((v, k) => Math.abs(v - b.xyxy[k]) < 1e-6)) delete e.xyxy;
        if (Object.keys(e).length) cur.draft.edits[b.box_id] = e; else delete cur.draft.edits[b.box_id];
        cur.draft.dirty = true; renderImage();
    }
    async function processCurrent() {
        if (!S.cur) throw new Error('Chọn một ảnh trước.');
        ok($('draft-status'), 'Đang xử lý (detector chạy trên CPU có thể mất vài giây)…');
        const r = await api(`/m31/ace/ds/${S.dsId}/item/${encodeURIComponent(S.cur.image_id)}/process`, json('POST', {source: source(),scoring_method:$('scoring-method').value}));
        ok($('draft-status'), aceOutcomeText(r) + ' Chưa có gì được gửi lên CVAT.');
        S.cur.draft = null;
        await openImage(S.cur.image_id); await reloadSummary();
    }
    async function saveDraft() {
        const cur = S.cur;
        if (!cur?.result) throw new Error('Ảnh chưa được xử lý.');
        cur.draft.reason = $('override-reason').value.trim();
        if (!cur.draft.route) throw new Error('Chọn tuyến cho bản nháp trước.');
        if (cur.draft.route === 'Hybrid' && !logic.sentIds(cur.result.decision, cur.draft).size) throw new Error('Không còn box nào được giữ: chọn Manual thay cho Hybrid rỗng.');
        if (logic.needsReason(cur.result.decision, cur.draft) && !cur.draft.reason) throw new Error('Bản nháp khác đề xuất (hoặc gửi box chưa có điểm): ghi lý do trước khi lưu.');
        const r = await api(`/m31/ace/ds/${S.dsId}/item/${encodeURIComponent(cur.image_id)}/draft`, json('PUT', logic.draftBody(cur.result, cur.draft, source())));
        cur.draft.dirty = false; cur.draft.saved = true;
        ok($('draft-status'), `Đã lưu bản nháp: ${r.route}${r.override ? ' (khác đề xuất)' : ''}, dùng ${r.n_sent} box, không dùng ${r.n_not_sent}. Chưa ghi CVAT.`);
        await reloadSummary(); renderImage();
    }
    async function processAll() {
        S.stop = false;
        const ids = [...S.order], src = source(),method=$('scoring-method').value;
        let n = 0, scored = 0, unscored = 0, failed = 0;
        for (const id of ids) {
            if (S.stop || $('scoring-method').value!==method) break;
            ok($('batch-status'), `Đang xử lý ${n + 1}/${ids.length}: ${id}…`);
            try {
                const r = await api(`/m31/ace/ds/${S.dsId}/item/${encodeURIComponent(id)}/process`, json('POST', {source: src,scoring_method:method}));
                if (aceIsScored(r)) scored++; else if (r.outcome === 'TECHNICAL_ERROR') failed++; else unscored++;
            } catch (e) { failed++; $('batch-status').textContent = `${id}: ${e.message}`; }
            n++;
        }
        ok($('batch-status'), `Đã xử lý ${n}/${ids.length} ảnh: đã chấm ${scored} · chưa chấm được ${unscored} · lỗi ${failed}${S.stop ? ' · đã dừng' : ''}. Chưa có gì được gửi lên CVAT.`);
        await reloadSummary();
        if (S.cur) await openImage(S.cur.image_id);
    }

    // ---------- CVAT
    function cvatTarget() {
        const mode = document.querySelector('input[name="target"]:checked').value;
        return mode === 'existing_job' ? {mode, job_id: Number($('job-id').value)} :
            {mode, task_name: $('task-name').value.trim(), project_id: $('project-id').value ? Number($('project-id').value) : null};
    }
    function cvatHeaders() {
        const token = $('cvat-token').value.trim();
        if (!token) throw new Error('Nhập token CVAT (chỉ giữ trong trang này).');
        return {'X-CVAT-Token': token};
    }
    function scopeIds() {
        const s = $('scope').value;
        if (s === 'current') { if (!S.cur) throw new Error('Chưa mở ảnh nào.'); return [S.cur.image_id]; }
        return s === 'filtered' ? [...S.order] : S.summary.items.map(i => i.image_id);
    }
    async function makePlan() {
        if (S.cur?.draft?.dirty) throw new Error('Bản nháp ảnh đang mở chưa lưu; lưu trước khi lập kế hoạch.');
        const url = $('cvat-url').value.trim();
        localStorage.setItem('ace_app_cvat_url', url);
        S.plan = null; refreshApplyButton();
        const p = await api(`/m31/ace/ds/${S.dsId}/cvat/plan`, json('POST', {cvat_url: url, source: source(),scoring_method:$('scoring-method').value, image_ids: scopeIds(), target: cvatTarget()}, cvatHeaders()));
        S.plan = p;
        const host = $('plan'); host.replaceChildren();
        const t = p.target;
        host.appendChild(el('div', t.mode === 'existing_job' ? `Đích: Job #${t.job_id} (Task #${t.task_id}, ${t.n_frames} frame, stage ${t.stage}, state ${t.state}) trên ${p.cvat_url}`
            : `Đích: Task MỚI “${t.task_name}”${t.project_id ? ' trong Project #' + t.project_id : ''} trên ${p.cvat_url}; nhãn: ${t.labels_source}`, {class: 'outcome'}));
        host.appendChild(el('div', `${p.counts.images} ảnh · gửi ${p.counts.boxes_to_send} box · ${p.counts.images_manual} ảnh Manual (không gửi box) · ` +
            `${p.counts.images_blocked} ảnh bị chặn${t.mode === 'new_task' ? ` · tải ${p.counts.images_new_task_upload} ảnh lên Task mới` : ''}.`));
        for (const it of p.items) {
            const line = `${it.file_name}${it.frame != null ? ' → frame ' + it.frame : ''} · ${it.route || 'chưa xử lý'} · gửi ${it.status === 'ok' ? it.boxes.length : 0} box`;
            host.appendChild(el('div', it.problems.length ? `✗ ${line}: ${it.problems.join('; ')}` : line, {class: it.problems.length ? 'err' : ''}));
        }
        host.appendChild(el('div', p.ready ? p.warning + ' ' + p.writes : 'Kế hoạch còn mục bị chặn: sửa bản nháp hoặc đích rồi lập lại. Không thể ghi.', {class: p.ready ? '' : 'err'}));
        refreshApplyButton();
    }
    function refreshApplyButton() { const b = $('btn-apply'); if (b && b.dataset.busy !== '1') b.disabled = !(S.plan && S.plan.ready); }
    function showJournal(j) {
        const host = $('apply-status'); host.replaceChildren();
        const good = j.phase === 'verified' || j.phase === 'undone';
        host.appendChild(el('div', `[${j.phase}] ${j.message || ''}`, {class: good ? 'outcome' : 'err'}));
        if (j.task_id) host.appendChild(el('div', `Task #${j.task_id}${j.job_ids ? ' · Job ' + j.job_ids.join(', ') : ''}`));
        if (j.box_to_shape) host.appendChild(el('div', `Box → shape ID: ${Object.entries(j.box_to_shape).map(([b, s]) => `${b}→#${s}`).join(', ')}`));
        if (j.phase === 'unknown') host.appendChild(el('div', 'Kết quả chưa rõ: KHÔNG bấm ghi lại. Bấm “Đối soát” để đọc lại CVAT.'));
        if (j.phase === 'verified') host.appendChild(el('div', 'Mở CVAT và tải lại trang Job để thấy box (CVAT không tự cập nhật canvas đang mở).'));
    }
    async function applyPlan() {
        const p = S.plan;
        if (!p?.ready) throw new Error('Lập kế hoạch hợp lệ trước.');
        const t = p.target;
        const where = t.mode === 'existing_job' ? `Job #${t.job_id}` : `Task MỚI “${t.task_name}”`;
        if (!confirm(`Ghi vào CVAT (${p.cvat_url}) — ${where}:\n• gửi ${p.counts.boxes_to_send} box trên ${p.counts.images - p.counts.images_manual} ảnh\n` +
            `• ${p.counts.images_manual} ảnh Manual: không gửi box\n• không xóa annotation có sẵn, không đánh dấu Job hoàn thành\nTiếp tục?`)) return;
        const j = await api(`/m31/ace/ds/${S.dsId}/cvat/apply`, json('POST', {cvat_url: p.cvat_url, plan_id: p.plan_id, confirm: true}, cvatHeaders()));
        S.plan = {...p, ready: false};   // never the same plan twice
        showJournal(j);
    }
    async function reconcile() {
        if (!S.plan) throw new Error('Chưa có kế hoạch/lần áp dụng trong trang này.');
        showJournal(await api(`/m31/ace/ds/${S.dsId}/cvat/reconcile`, json('POST', {cvat_url: S.plan.cvat_url, plan_id: S.plan.plan_id}, cvatHeaders())));
    }
    async function undo() {
        if (!S.plan) throw new Error('Chưa có lần áp dụng trong trang này.');
        if (!confirm('Hoàn tác: chỉ xóa các shape do lần áp dụng này tạo (nếu chưa bị sửa). Task mới (nếu có) không bị xóa. Tiếp tục?')) return;
        showJournal(await api(`/m31/ace/ds/${S.dsId}/cvat/undo`, json('POST', {cvat_url: S.plan.cvat_url, plan_id: S.plan.plan_id}, cvatHeaders())));
    }

    // ---------- wiring
    $('profile').addEventListener('change', () => { S.profile = $('profile').value; preflight().catch(report); });
    guard($('btn-preflight'), preflight);
    guard($('btn-upload'), upload);
    guard($('btn-open'), () => openDataset($('ds-list').value));
    $('source').addEventListener('change', () => { renderDataset(); if (S.cur) openImage(S.cur.image_id).catch(report); });
    $('filter').addEventListener('change', renderDataset);
    guard($('btn-process-all'), processAll);
    $('btn-stop').addEventListener('click', () => { S.stop = true; });
    guard($('btn-process'), processCurrent);
    $('scoring-method').addEventListener('change',async()=>{S.stop=true;S.plan=null;refreshApplyButton();$('plan').replaceChildren();
        if(S.dsId)await reloadSummary();if(S.cur)await openImage(S.cur.image_id);});
    guard($('btn-save-draft'), saveDraft);
    guard($('btn-prev'), () => { const k = S.order.indexOf(S.cur?.image_id); if (k > 0) return openImage(S.order[k - 1]); });
    guard($('btn-next'), () => { const k = S.order.indexOf(S.cur?.image_id); if (k >= 0 && k < S.order.length - 1) return openImage(S.order[k + 1]); });
    for (const r of document.querySelectorAll('input[name="view"]')) r.addEventListener('change', renderOverlay);
    $('show-labels').addEventListener('change', () => $('overlay').classList.toggle('labels', $('show-labels').checked));
    $('zoom').addEventListener('input', () => { $('canvas').style.width = $('zoom').value + '%'; });
    $('route').addEventListener('change', () => {
        const cur = S.cur; if (!cur?.draft) return;
        logic.setRoute(cur.result.decision, cur.draft, $('route').value); renderImage();
    });
    $('btn-show-original').addEventListener('click', () => { if (S.cur?.draft) { S.cur.draft.showOriginal = !S.cur.draft.showOriginal; renderImage(); } });
    guard($('btn-reset-draft'), async () => {
        const cur = S.cur; if (!cur?.result) return;
        await api(`/m31/ace/ds/${S.dsId}/item/${encodeURIComponent(cur.image_id)}/draft?source=${source()}`, {method: 'DELETE'});
        cur.draft = null; await openImage(cur.image_id); await reloadSummary();
        ok($('draft-status'), 'Đã khôi phục bản nháp theo đề xuất (annotation gốc không đổi).');
    });
    $('override-reason').addEventListener('input', () => { if (S.cur?.draft) { S.cur.draft.reason = $('override-reason').value; S.cur.draft.dirty = true; } });
    guard($('btn-plan'), makePlan);
    guard($('btn-apply'), applyPlan);
    guard($('btn-reconcile'), reconcile);
    guard($('btn-undo'), undo);
    window.addEventListener('beforeunload', e => { if (S.cur?.draft?.dirty) { e.preventDefault(); e.returnValue = ''; } });
    boot().catch(report);
})(typeof window !== 'undefined' ? window : globalThis);
