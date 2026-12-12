/* Comprehensive Studio activity telemetry for Admin analytics, error diagnosis & system evaluation.
   Covers 100% of UI controls (uploads, file removal, canvas box clicks, missing candidates,
   box review tools, filters, zoom, shortcuts, client-side validation errors, and all /m31/ace/* APIs)
   with explicit status (ok / error / unknown) and response duration (ms -> seconds).
   Account identity is resolved by the server from the signed-in session. */
(function () {
  'use strict';
  const origFetch = window.fetch.bind(window);
  let trackingEnabled = true;
  window.acvSetStudioTracking = enabled => { trackingEnabled = enabled; };
  const questFeatures = new Set(['Kiểm tra cấu hình', 'Tải dataset', 'Mở dataset', 'Nhập từ CVAT', 'Mở ảnh', 'Chấm điểm ảnh', 'Chấm toàn bộ', 'Xem gợi ý PAL5', 'Duyệt gợi ý PAL5', 'Lưu bản nháp', 'Xuất kết quả', 'Kiểm tra CVAT', 'Gửi CVAT']);
  const milestoneFeatures = new Set(['Kiểm tra cấu hình', 'Tải dataset', 'Mở dataset', 'Nhập từ CVAT', 'Chấm điểm ảnh', 'Chấm toàn bộ', 'Lưu bản nháp', 'Duyệt gợi ý PAL5']);

  function sendEvent(action, detail, route, durationMs, status, diagnosis) {
    // Weighted actions become successful only after a completed API response, never on the initiating click.
    if ((!status || status === 'ok') && durationMs == null && ['Gửi CVAT','Chấm toàn bộ','Lưu bản nháp','Tải dataset',
        'Nhập từ CVAT','Chấm điểm ảnh','Xuất kết quả','Đối soát CVAT','Mở dataset','Kiểm tra CVAT','Kiểm tra cấu hình'].includes(action)) status = 'unknown';
    if (!trackingEnabled && (status !== 'ok' || !milestoneFeatures.has(action))) return;
    const payload = {
      action,
      detail: detail || '',
      route: route || '',
      status: status || (String(action || '').startsWith('Lỗi') ? 'error' : 'ok'),
      ...(diagnosis ? { diagnosis } : {}),
    };
    if (typeof durationMs === 'number' && !isNaN(durationMs)) {
      payload.duration_ms = Math.max(0, Math.round(durationMs));
    }
    origFetch('/api/studio/event', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(trackingEnabled ? payload : { action, status }),
      keepalive: true,
    }).then(async (response) => {
      if (response.ok && payload.status === 'ok' && questFeatures.has(action)) {
        const result = await response.json();
        if (result.tracked !== false || result.quest_updated) window.dispatchEvent(new Event('acv:studio-feature-used'));
      }
    }).catch(() => {});
  }
  window.acvTrack = sendEvent;

  function apiError(result) {
    const detail = result?.detail;
    if (Array.isArray(detail)) {
      return { error_code: 'VALIDATION_ERROR', message: detail.map(item => `${(item.loc || []).join('.')}: ${item.msg || ''}`).join(' · ') };
    }
    return {
      error_code: detail?.error_code || result?.error_code || result?.code || '',
      message: detail?.message || (typeof detail === 'string' ? detail : '') || result?.message || (typeof result?.error === 'string' ? result.error : ''),
    };
  }

  function fmtBytes(bytes) {
    if (!bytes || bytes <= 0) return '0 B';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  function summarizeFiles(fileList) {
    const files = Array.from(fileList || []).filter(Boolean);
    if (!files.length) return '0 tệp';
    let totalBytes = 0;
    const exts = new Set();
    for (const f of files) {
      totalBytes += Number(f.size || 0);
      const m = String(f.name || '').match(/(\.[a-z0-9]+)$/i);
      if (m) exts.add(m[1].toLowerCase());
    }
    const sample = files.slice(0, 4).map(f => f.name).join(', ');
    const more = files.length > 4 ? ` (+${files.length - 4} tệp khác)` : '';
    const extStr = exts.size ? ` [${[...exts].slice(0, 5).join(', ')}]` : '';
    return `${files.length} tệp (${fmtBytes(totalBytes)})${extStr}: ${sample}${more}`;
  }

  function curImg() {
    const el = document.getElementById('img-title');
    return el ? el.textContent.trim() : '';
  }

  function describeEl(el) {
    if (!el) return '';
    const txt = (el.getAttribute('aria-label') || el.getAttribute('title') || el.textContent || '').replace(/\s+/g, ' ').trim();
    if (txt) return txt.slice(0, 80);
    return el.id ? ('#' + el.id) : el.tagName.toLowerCase();
  }

  // 1. Track ALL file inputs, selects, checkboxes, radios (capture phase so nothing is missed)
  document.addEventListener('change', (e) => {
    const el = e.target;
    if (!el || el.type === 'password') return;
    if (el.type === 'file') {
      const files = el.files;
      if (!files || !files.length) return;
      if (el.id === 'image-files') sendEvent('Chọn tệp ảnh', summarizeFiles(files), '', undefined, 'ok');
      else if (el.id === 'annotation-files') sendEvent('Chọn tệp nhãn', summarizeFiles(files), '', undefined, 'ok');
      else if (el.id === 'import-xml') sendEvent('Chọn XML CVAT', summarizeFiles(files), '', undefined, 'ok');
      else if (el.id !== 'u-avt-file') sendEvent('Chọn tệp', `${el.id || 'file'}: ${summarizeFiles(files)}`, '', undefined, 'ok');
      return;
    }
    if (el.closest && el.closest('#boxes')) {
      const img = curImg();
      if (el.tagName === 'SELECT') {
        sendEvent('Thao tác box', `${img ? img + ' · ' : ''}Đổi lớp → ${el.value}`, '', undefined, 'ok');
      } else if (el.type === 'checkbox') {
        sendEvent('Thao tác box', `${img ? img + ' · ' : ''}${describeEl(el.closest('label') || el)}: ${el.checked ? 'Giữ' : 'Loại'}`, '', undefined, 'ok');
      }
      return;
    }
    if (el.tagName === 'SELECT') {
      const opt = el.selectedOptions && el.selectedOptions[0] ? el.selectedOptions[0].textContent.trim() : el.value;
      sendEvent('Đổi tuỳ chọn', `${el.id || 'select'}: ${String(opt).slice(0, 65)}`, '', undefined, 'ok');
    } else if (el.type === 'checkbox' || el.type === 'radio') {
      const lbl = (el.closest('label') ? el.closest('label').textContent : (el.id || el.name || '')).replace(/\s+/g, ' ').trim();
      sendEvent('Đổi tuỳ chọn', `${lbl.slice(0, 55)}: ${el.checked ? 'Bật' : 'Tắt'}`, '', undefined, 'ok');
    }
  }, true);

  // 2. Track drag-and-drop onto image / annotation drop zones
  document.addEventListener('drop', (e) => {
    const zone = e.target && e.target.closest ? e.target.closest('#image-drop-zone, #annotation-drop-zone') : null;
    if (!zone) return;
    const files = e.dataTransfer && e.dataTransfer.files;
    if (!files || !files.length) return;
    const kind = zone.id === 'image-drop-zone' ? 'Vùng ảnh' : 'Vùng nhãn';
    sendEvent('Kéo thả tệp', `${kind} · ${summarizeFiles(files)}`, '', undefined, 'ok');
  }, true);

  // 3. Track debounced text inputs (search, dataset name, override reason, CVAT fields — NEVER tokens)
  const inputTimers = {};
  document.addEventListener('input', (e) => {
    const el = e.target;
    if (!el || el.type === 'password') return;
    if (!['image-search', 'ds-name', 'override-reason', 'import-cvat-url', 'import-job-id', 'cvat-url', 'job-id', 'task-name', 'project-id'].includes(el.id)) return;
    clearTimeout(inputTimers[el.id]);
    const val = el.value.trim();
    if (!val) return;
    inputTimers[el.id] = setTimeout(() => {
      if (el.id === 'image-search') sendEvent('Tìm ảnh', `Từ khoá: "${val.slice(0, 50)}"`, '', undefined, 'ok');
      else if (el.id === 'ds-name') sendEvent('Nhập tên dataset', `"${val.slice(0, 60)}"`, '', undefined, 'ok');
      else if (el.id === 'override-reason') sendEvent('Nhập ghi chú duyệt', `${curImg() ? curImg() + ' · ' : ''}"${val.slice(0, 70)}"`, '', undefined, 'ok');
      else if (el.id === 'import-cvat-url' || el.id === 'import-job-id') sendEvent('Nhập cấu hình CVAT', `${el.id}: ${val.slice(0, 80)}`, '', undefined, 'ok');
      else sendEvent('Nhập đích gửi CVAT', `${el.id}: ${val.slice(0, 80)}`, '', undefined, 'ok');
    }, 900);
  }, true);

  // 4. Track EVERY click across Studio (capture phase)
  document.addEventListener('click', (e) => {
    const t = e.target;
    if (!t || !t.closest) return;

    // SVG canvas box click
    if (t.tagName && t.tagName.toLowerCase() === 'rect' && t.closest('#canvas')) {
      sendEvent('Chọn box trên ảnh', `${curImg() || 'Canvas'} · bấm khung box`, '', undefined, 'ok');
      return;
    }
    // Remove staged file chip
    const remFile = t.closest('#selected-image-files button, #selected-annotation-files button');
    if (remFile) {
      sendEvent('Bỏ tệp đã chọn', describeEl(remFile), '', undefined, 'ok');
      return;
    }
    // Image rail thumbnail click
    const thumb = t.closest('#image-list button');
    if (thumb) {
      sendEvent('Chọn ảnh danh sách', describeEl(thumb), '', undefined, 'ok');
      return;
    }
    // Navigation tabs
    const nav = t.closest('.nav-item[data-step]');
    if (nav && !nav.disabled) {
      const map = { import: 'Nhập dữ liệu', review: 'Đánh giá & duyệt', transfer: 'Gửi sang CVAT' };
      sendEvent('Chuyển bước', map[nav.dataset.step] || nav.dataset.step, '', undefined, 'ok');
      return;
    }
    // Upload button (Step 1)
    if (t.closest('#btn-upload')) {
      const dsName = (document.getElementById('ds-name') && document.getElementById('ds-name').value.trim()) || '(tự đặt tên)';
      const prof = (document.getElementById('profile') && document.getElementById('profile').value) || '';
      const imgSt = (document.getElementById('image-files-status') && document.getElementById('image-files-status').textContent.trim()) || '';
      const annSt = (document.getElementById('annotation-files-status') && document.getElementById('annotation-files-status').textContent.trim()) || '';
      sendEvent('Bấm tải lên', `Tên: ${dsName} · Profile: ${prof} · ${imgSt} | ${annSt}`, '', undefined, 'ok');
      return;
    }
    // Import from CVAT button (Step 1)
    if (t.closest('#btn-import-cvat')) {
      const urlV = (document.getElementById('import-cvat-url') && document.getElementById('import-cvat-url').value.trim()) || '';
      const jidV = (document.getElementById('import-job-id') && document.getElementById('import-job-id').value.trim()) || '';
      const hasTok = Boolean(document.getElementById('import-cvat-token') && document.getElementById('import-cvat-token').value.trim());
      const hasXml = Boolean(document.getElementById('import-xml') && document.getElementById('import-xml').files && document.getElementById('import-xml').files.length);
      if (!hasTok) {
        sendEvent('Nhập từ CVAT', `Thiếu Token CVAT (URL: ${urlV || '—'}, Job: ${jidV || '—'})`, '', undefined, 'error');
      } else if (!jidV) {
        sendEvent('Nhập từ CVAT', `Thiếu Job ID (URL: ${urlV || '—'})`, '', undefined, 'error');
      } else {
        sendEvent('Nhập từ CVAT', `Bắt đầu đọc Job #${jidV} từ ${urlV}${hasXml ? ' (kèm XML thay thế)' : ''}`, '', undefined, 'ok');
      }
      return;
    }
    // Preflight / Check model buttons (Step 1 & 2)
    if (t.closest('#btn-preflight, #btn-check-models')) {
      const prof = (document.getElementById('profile') && document.getElementById('profile').value) || '';
      sendEvent('Kiểm tra cấu hình', `Yêu cầu kiểm tra cấu hình model (${prof || 'mặc định'})`, '', undefined, 'ok');
      return;
    }
    // Open existing dataset (Step 1)
    if (t.closest('#btn-open')) {
      const sel = document.getElementById('ds-list');
      const txt = sel && sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : '';
      sendEvent('Mở dataset', txt ? txt.slice(0, 90) : 'Chưa chọn dataset', '', undefined, txt ? 'ok' : 'error');
      return;
    }
    // Step 2: Process single image / Process all / Stop / Save draft / Reset draft / Export / Go to transfer
    if (t.closest('#btn-process')) {
      const src = (document.getElementById('source') && document.getElementById('source').value) || '';
      const mtd = (document.getElementById('scoring-method') && document.getElementById('scoring-method').value) || '';
      sendEvent('Chấm điểm ảnh', `Yêu cầu chấm ảnh ${curImg() || 'hiện tại'} · Nguồn: ${src} · ${mtd}`, '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-process-pending, #btn-process-all')) {
      const src = (document.getElementById('source') && document.getElementById('source').value) || '';
      const mtd = (document.getElementById('scoring-method') && document.getElementById('scoring-method').value) || '';
      const scope = t.closest('#btn-process-pending') ? 'Ảnh chưa xử lý' : 'Chấm lại cả bộ';
      sendEvent('Chấm toàn bộ', `${scope} · Nguồn: ${src} · Cách chấm: ${mtd}`, '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-stop')) {
      sendEvent('Dừng chấm hàng loạt', 'Người dùng yêu cầu dừng giữa chừng', '', undefined, 'unknown');
      return;
    }
    if (t.closest('#btn-save-draft, #btn-save-next')) {
      const rt = (document.getElementById('route') && document.getElementById('route').value) || '';
      sendEvent('Lưu bản nháp', `Bấm lưu bản nháp ảnh ${curImg() || 'hiện tại'}${rt ? ' · Tuyến ' + rt : ''}`, rt, undefined, 'ok');
      return;
    }
    if (t.closest('#btn-reset-draft')) {
      sendEvent('Khôi phục bản nháp', `Yêu cầu khôi phục gợi ý ảnh ${curImg() || 'hiện tại'}`, '', undefined, 'ok');
      return;
    }
    const exportButton = t.closest('[data-export-part]');
    if (exportButton) {
      const part = exportButton.dataset.exportPart;
      sendEvent('Xuất kết quả', `Yêu cầu tải kết quả (${part})`, '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-transfer')) {
      sendEvent('Chuyển bước', 'Đến bước Gửi sang CVAT', '', undefined, 'ok');
      return;
    }
    // Step 3: Back to review / Plan / Apply / Reconcile / Undo
    if (t.closest('#btn-back-review')) {
      sendEvent('Chuyển bước', 'Quay lại Đánh giá & duyệt', '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-plan')) {
      const sc = (document.getElementById('scope') && document.getElementById('scope').value) || '';
      const urlV = (document.getElementById('cvat-url') && document.getElementById('cvat-url').value.trim()) || '';
      sendEvent('Kiểm tra CVAT', `Kiểm tra bản gửi (${sc || 'reviewed'}) → ${urlV || 'CVAT'}`, '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-apply')) {
      sendEvent('Gửi CVAT', 'Bấm xác nhận gửi nhãn sang CVAT', '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-reconcile')) {
      sendEvent('Đối soát CVAT', 'Yêu cầu kiểm tra kết quả gửi CVAT', '', undefined, 'ok');
      return;
    }
    if (t.closest('#btn-undo')) {
      sendEvent('Hoàn tác CVAT', 'Yêu cầu hoàn tác lần gửi CVAT', '', undefined, 'ok');
      return;
    }
    // Route selection cards
    const routeBtn = t.closest('#route-cards button[data-route]');
    if (routeBtn) {
      const rt = routeBtn.dataset.route || '';
      sendEvent('Chọn tuyến', curImg() ? `${curImg()} → ${rt}` : rt, rt, undefined, 'ok');
      return;
    }
    // Box review tools
    const boxBtn = t.closest('#boxes button');
    if (boxBtn) {
      sendEvent('Thao tác box', `${curImg() ? curImg() + ' · ' : ''}${describeEl(boxBtn)}`, '', undefined, 'ok');
      return;
    }
    // Missing object candidate tools
    const missBtn = t.closest('#missing-candidates button');
    if (missBtn) {
      sendEvent('Vùng nghi thiếu', `${curImg() ? curImg() + ' · ' : ''}${describeEl(missBtn)}`, '', undefined, 'ok');
      return;
    }
    // Zoom & viewer buttons
    const zoomBtn = t.closest('#zoom-in, #zoom-out, #zoom-reset, #clear-focus, #btn-show-original');
    if (zoomBtn) {
      sendEvent('Điều khiển xem ảnh', `${curImg() ? curImg() + ' · ' : ''}${describeEl(zoomBtn)}`, '', undefined, 'ok');
      return;
    }
    // Prev / Next image or box
    const stepImgBtn = t.closest('#btn-prev, #btn-next, #btn-next-review, #btn-next-box');
    if (stepImgBtn) {
      sendEvent('Chuyển ảnh / box', describeEl(stepImgBtn), '', undefined, 'ok');
      return;
    }
    // Details summary toggle
    const summ = t.closest('details > summary');
    if (summ) {
      sendEvent('Mở mục nâng cao', describeEl(summ), '', undefined, 'ok');
      return;
    }
    // Any remaining button / link / profile button
    const btn = t.closest('button, a.btn, .profile-btn');
    if (btn && !btn.disabled && !btn.classList.contains('avt-opt') && !btn.classList.contains('pw-eye-btn')) {
      const lbl = describeEl(btn);
      if (lbl) sendEvent('Nhấn nút', lbl, '', undefined, 'ok');
    }
  }, true);

  // 5. Observe client-side status / error boxes (2s cooldown so repeated failures are always captured)
  function watchStatusBoxes() {
    const ids = ['global-status', 'upload-status', 'import-cvat-status', 'draft-status', 'draft-save-feedback', 'transfer-error', 'apply-status'];
    const lastSent = {};
    ids.forEach((id) => {
      const el = document.getElementById(id);
      if (!el || !window.MutationObserver) return;
      new MutationObserver(() => {
        const txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
        if (!txt) return;
        const now = Date.now();
        const prev = lastSent[id];
        if (prev && prev.txt === txt && now - prev.at < 2000) return;
        const isErr = el.classList.contains('error') || el.classList.contains('err')
          || /lỗi|không thể|chưa chọn|nhập token|tối đa|không hợp lệ|thất bại|cần/i.test(txt);
        if (isErr) {
          lastSent[id] = { txt, at: now };
          sendEvent('Lỗi thao tác', `[${id}] ${txt.slice(0, 180)}`, '', undefined, 'error');
        }
      }).observe(el, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class', 'hidden'] });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watchStatusBoxes);
  else watchStatusBoxes();

  // 6. Smart debounced hover tracking (>= 400ms, 5s cooldown per target)
  const hoverCooldown = new Map();
  let hoverTimer = null;
  let hoverTarget = null;
  document.addEventListener('mouseover', (e) => {
    const el = e.target && e.target.closest ? e.target.closest('button, .nav-item, .profile-btn, select, .drop-zone, .card-head, .presence-head, .phc-avt') : null;
    if (!el || el === hoverTarget || el.classList.contains('avt-opt') || el.classList.contains('pw-eye-btn')) return;
    hoverTarget = el;
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => {
      const lbl = describeEl(el);
      if (!lbl) return;
      const now = Date.now();
      if (now - (hoverCooldown.get(lbl) || 0) < 5000) return;
      hoverCooldown.set(lbl, now);
      sendEvent('Hover chức năng', lbl, '', undefined, 'ok');
    }, 400);
  });
  document.addEventListener('mouseout', (e) => {
    if (hoverTarget && !hoverTarget.contains(e.relatedTarget)) {
      clearTimeout(hoverTimer);
      hoverTarget = null;
    }
  });

  // 7. Track key shortcuts (debounced)
  let lastKeyAt = 0;
  document.addEventListener('keydown', (e) => {
    if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return;
    const interesting = (e.ctrlKey && e.key.toLowerCase() === 's') || ['ArrowLeft', 'ArrowRight', 'Delete', 'Escape'].includes(e.key);
    if (!interesting) return;
    const now = Date.now();
    if (now - lastKeyAt < 1500) return;
    lastKeyAt = now;
    sendEvent('Phím tắt', e.ctrlKey ? `Ctrl+${e.key.toUpperCase()}` : e.key, '', undefined, 'ok');
  });

  // 8. Track deep page scroll (throttled 15s)
  let lastScrollAt = 0;
  window.addEventListener('scroll', () => {
    const now = Date.now();
    if (now - lastScrollAt < 15000) return;
    const maxY = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const pct = Math.round(window.scrollY / maxY * 100);
    if (pct >= 30) {
      lastScrollAt = now;
      sendEvent('Cuộn trang', `Cuộn tới ${pct}% trang`, '', undefined, 'ok');
    }
  }, { passive: true });

  // 9. Track tab visibility switch
  document.addEventListener('visibilitychange', () => {
    sendEvent('Rời / Quay lại tab', document.hidden ? 'Chuyển sang tab khác' : 'Quay lại AutoCVAT Studio', '', undefined, 'ok');
  });

  // 10. Intercept ALL /m31/ace/* API calls with latency (ms), FormData details & ok/error/unknown status
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const method = ((init && init.method) || 'GET').toUpperCase();
    const isAce = url.includes('/m31/ace/') && !url.includes('/m31/ace/app/');
    const t0 = isAce ? performance.now() : 0;

    let reqBody = null;
    let formInfo = null;
    if (isAce && init && init.body) {
      if (typeof init.body === 'string') {
        try { reqBody = JSON.parse(init.body); } catch (_) {}
      } else if (typeof FormData !== 'undefined' && init.body instanceof FormData) {
        const files = init.body.getAll('files').filter(x => x && typeof x === 'object' && 'name' in x);
        formInfo = {
          name: String(init.body.get('name') || '').trim(),
          profile: String(init.body.get('profile') || '').trim(),
          filesSummary: summarizeFiles(files),
        };
      }
    }

    const p = origFetch(input, init);
    if (!isAce) return p;

    p.then(async (res) => {
      const ms = Math.round(performance.now() - t0);
      let resJson = null;
      try {
        const ct = (res.headers && res.headers.get('content-type')) || '';
        if (ct.includes('application/json')) resJson = await res.clone().json();
      } catch (_) {}

      const failure = apiError(resJson);
      const errMsg = [failure.error_code, failure.message].filter(Boolean).join(' · ');

      if (!res.ok) {
        if (method === 'POST' && /\/m31\/ace\/ds\/?$/.test(url)) {
          const meta = formInfo ? `${formInfo.name || '(không tên)'} · ${formInfo.filesSummary}` : '';
          sendEvent('Lỗi tải dataset', `HTTP ${res.status}${errMsg ? ': ' + errMsg : ''}${meta ? ' · ' + meta : ''}`, '', ms, 'error', { error_code: failure.error_code || 'HTTP_' + res.status });
        } else {
          sendEvent('Lỗi API', `${method} ${url.split('?')[0]} → HTTP ${res.status}${errMsg ? ': ' + errMsg : ''}`, '', ms, 'error', { error_code: failure.error_code || 'HTTP_' + res.status });
        }
        return;
      }

      if (url.includes('/m31/ace/preflight')) {
        const okFlag = resJson && resJson.ready !== false;
        sendEvent('Kiểm tra cấu hình', okFlag ? 'Model & cấu hình sẵn sàng' : 'Cấu hình chưa sẵn sàng', '', ms, okFlag ? 'ok' : 'unknown');
      } else if (method === 'POST' && /\/m31\/ace\/ds\/?$/.test(url)) {
        const ds = resJson && resJson.dataset;
        const nImg = ds && ds.n_images != null ? `${ds.n_images} ảnh hợp lệ` : '';
        const dsName = (ds && ds.name) || (formInfo && formInfo.name) || 'Dataset';
        const prof = (formInfo && formInfo.profile) ? `Profile: ${formInfo.profile}` : '';
        const parts = [`Tên: ${dsName}`, prof, formInfo ? formInfo.filesSummary : '', nImg].filter(Boolean);
        sendEvent('Tải dataset', parts.join(' · '), '', ms, 'ok');
      } else if (method === 'POST' && url.includes('/from-cvat')) {
        const ds = resJson && resJson.dataset;
        const jid = reqBody && reqBody.job_id ? `Job #${reqBody.job_id}` : 'CVAT';
        const nImg = ds && ds.n_images != null ? ` · ${ds.n_images} ảnh` : '';
        sendEvent('Nhập từ CVAT', `${jid}${nImg}`, '', ms, 'ok');
      } else if (method === 'GET' && /\/item\/[^/?]+/.test(url)) {
        const fn = (resJson && (resJson.file_name || resJson.image_id)) || decodeURIComponent(url.split('/item/')[1].split('?')[0]);
        sendEvent('Mở ảnh', `Ảnh: ${fn}`, '', ms, 'ok');
      } else if (method === 'POST' && url.includes('/process')) {
        const src = (reqBody && reqBody.source) || 'annotation';
        const imgId = decodeURIComponent((url.split('/item/')[1] || '').split('/')[0]);
        const sug = (resJson && (resJson.suggested_route || resJson.route)) || '';
        const stages = resJson?.stages || {};
        const failed = Object.entries(stages).find(([, step]) => ['failed', 'error'].includes(step?.status));
        const stage = failed?.[0] || 'scoring';
        const outcome = resJson?.outcome || '';
        const scored = ['ok', 'no_detection'].includes(stages.scoring?.status);
        const status = failed || ['TECHNICAL_ERROR', 'INPUT_ERROR'].includes(outcome) ? 'error' : scored ? 'ok' : 'unknown';
        const device = resJson?.compute?.device || '';
        const details = [`Ảnh: ${imgId}`, `Nguồn: ${src}`, reqBody?.prelabel_pipeline || reqBody?.scoring_method,
          resJson?.compute?.fallback ? 'ZeroGPU chuyển sang CPU' : device,
          Number.isFinite(resJson?.compute?.elapsed_ms) ? 'Xử lý: ' + resJson.compute.elapsed_ms + ' ms' : '',
          sug && 'Gợi ý: ' + sug,
          stages[stage]?.code, stages[stage]?.message].filter(Boolean).join(' · ');
        sendEvent('Chấm điểm ảnh', details, sug, ms, status, { stage, outcome, device, error_code: stages[stage]?.code });
      } else if (method === 'PUT' && url.includes('/draft')) {
        const rt = (reqBody && reqBody.route) || '';
        const imgId = decodeURIComponent((url.split('/item/')[1] || '').split('/')[0]);
        const kept = Array.isArray(reqBody && reqBody.boxes) ? reqBody.boxes.filter(b => b.decision !== 'exclude').length : null;
        const reason = reqBody && reqBody.override_reason ? ' · có ghi chú' : '';
        const pending = resJson && resJson.pending_edit_box_ids && resJson.pending_edit_box_ids.length;
        sendEvent('Lưu bản nháp', `Ảnh: ${imgId} · Tuyến ${rt || '—'}${kept !== null ? ` · ${kept} box giữ` : ''}${reason}`, rt, ms, pending ? 'unknown' : 'ok');
      } else if (method === 'DELETE' && url.includes('/draft')) {
        const imgId = decodeURIComponent((url.split('/item/')[1] || '').split('/')[0]);
        sendEvent('Khôi phục bản nháp', `Ảnh: ${imgId}`, '', ms, 'ok');
      } else if (method === 'GET' && url.includes('/export')) {
        const part = (new URL(url, window.location.origin)).searchParams.get('part') || 'export';
        sendEvent('Xuất kết quả', `Loại: ${part}`, '', ms, 'ok');
      } else if (method === 'POST' && url.includes('/cvat/plan')) {
        const cnt = resJson && resJson.counts ? `${resJson.counts.boxes_to_send || 0} box` : '';
        sendEvent('Kiểm tra CVAT', cnt ? `Dự kiến gửi ${cnt}` : 'Xem trước bản gửi CVAT', '', ms, resJson?.ready === true ? 'ok' : 'unknown');
      } else if (method === 'POST' && url.includes('/cvat/connect')) {
        sendEvent('Kết nối CVAT', resJson?.username ? `Đã xác minh tài khoản · ${resJson.auth_scheme || ''}` : 'Chưa xác minh tài khoản', '', ms, resJson?.username ? 'ok' : 'unknown');
      } else if (method === 'POST' && url.endsWith('/suggestions/approve')) {
        const saved = Number(resJson?.saved || 0), requested = Number(resJson?.requested || 0);
        sendEvent('Duyệt gợi ý PAL5', `Đã lưu ${saved}/${requested} ảnh`, '', ms, saved > 0 && saved === requested ? 'ok' : 'unknown');
      } else if (method === 'POST' && url.endsWith('/suggestions')) {
        sendEvent('Xem gợi ý PAL5', `Sẵn sàng: ${resJson?.ready_images || 0} ảnh`, '', ms, 'ok');
      } else if (method === 'POST' && url.includes('/cvat/apply')) {
        const ph = (resJson && resJson.phase) || '';
        const st = ph === 'failed' ? 'error' : (ph === 'verified' ? 'ok' : 'unknown');
        sendEvent('Gửi CVAT', ['Xác nhận gửi nhãn sang CVAT', ph, resJson?.events?.at(-1)?.message].filter(Boolean).join(' · '), '', ms, st,
          { stage: resJson?.error_stage || 'apply', outcome: ph, error_code: resJson?.error_code });
      } else if (method === 'POST' && url.includes('/cvat/reconcile')) {
        const ph = (resJson && resJson.phase) || '';
        const st = ph === 'failed' ? 'error' : (['verified','undone'].includes(ph) ? 'ok' : 'unknown');
        sendEvent('Đối soát CVAT', ['Kiểm tra kết quả gửi', ph, resJson?.events?.at(-1)?.message].filter(Boolean).join(' · '), '', ms, st, { stage: 'reconcile', outcome: ph });
      } else if (method === 'POST' && url.includes('/cvat/undo')) {
        const ph = (resJson && resJson.phase) || '';
        const st = ph === 'failed' ? 'error' : (ph === 'undone' ? 'ok' : 'unknown');
        sendEvent('Hoàn tác CVAT', ['Hoàn tác lần gửi CVAT', ph, resJson?.events?.at(-1)?.message].filter(Boolean).join(' · '), '', ms, st, { stage: 'undo', outcome: ph });
      }
    }).catch((err) => {
      const ms = Math.round(performance.now() - t0);
      const isAbort = err && err.name === 'AbortError';
      sendEvent('Lỗi kết nối API', `${method} ${url.split('?')[0]}: ${err && err.message ? err.message : 'Network error'}`, '', ms, isAbort ? 'unknown' : 'error');
    });
    return p;
  };
})();
