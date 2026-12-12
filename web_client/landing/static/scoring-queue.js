/* Shared queue browser for the signed-in user's log and the Admin view. */
(function () {
  'use strict';
  const labels = {
    queued: 'Đang đợi', running: 'Đang chấm', cancelling: 'Đang dừng', completed: 'Đã xử lý',
    partial: 'Có ảnh lỗi', failed: 'Thất bại', cancelled: 'Đã huỷ', interrupted: 'Máy chủ đã gián đoạn',
    ok: 'Đã chấm', unscored: 'Chưa có điểm', error: 'Lỗi',
  };
  const label = status => labels[status] || status || 'Chưa xử lý';
  const active = status => ['queued','running','cancelling'].includes(status);
  const ms = value => value == null ? '—' : Number(value).toLocaleString('vi-VN') + ' ms';
  const at = value => value ? new Date(value * 1000).toLocaleString('vi-VN') : '—';
  const stages = {
    prepare: 'Chuẩn bị', load_dataset: 'Đọc bộ dữ liệu', load_profile: 'Nạp cấu hình model',
    read_image: 'Đọc ảnh', decode_image: 'Giải mã ảnh', score_annotation: 'Đối chiếu ảnh và nhãn',
    generate_prelabel: 'Tạo nhãn trước', build_result: 'Tổng hợp kết quả', save_result: 'Lưu kết quả',
    load_draft: 'Đọc bản nháp', classify_result: 'Phân loại kết quả hàng đợi',
    input: 'Đầu vào', prelabel: 'Tạo nhãn', scoring: 'Chấm điểm', routing: 'Xác định tuyến',
  };
  const stageLabel = key => stages[key] || key || '';
  function diagnosticRows(d = {}) {
    const fields = [
      ['Mã lượt chấm', d.job_id], ['Mã bộ dữ liệu', d.dataset_id],
      ['Ảnh', d.image_name], ['Mã ảnh', d.image_id], ['Thứ tự ảnh', d.image_number],
      ['Kích thước ảnh', d.width && d.height ? `${d.width} × ${d.height} px` : ''],
      ['Cấu hình', d.profile], ['Nguồn nhãn', { annotation: 'Nhãn có sẵn', detector: 'Tạo nhãn trước' }[d.source] || d.source],
      ['Cách chấm', d.scoring_method], ['Luồng tạo nhãn', d.prelabel_pipeline],
      ['Model theo lượt', d.model], ['Detector', d.detector], ['Model đối chiếu', d.evaluator], ['Bộ ước lượng', d.estimator],
      ['Checkpoint', d.checkpoint], ['Checkpoint đối chiếu', d.reference_checkpoint],
      ['Định dạng nhãn', d.annotation_format], ['Box đầu vào', d.annotation_boxes], ['Số box xử lý', d.box_count],
      ['Mã kết quả', d.result_id], ['Thiết bị', d.device],
      ['Chuyển sang CPU', d.fallback === true ? 'Có' : ''],
      ['Xử lý ảnh', d.elapsed_ms == null ? '' : ms(d.elapsed_ms)],
      ['Xử lý cả lượt', d.run_elapsed_ms == null ? '' : ms(d.run_elapsed_ms)],
      ['Chờ trong hàng đợi', d.wait_ms == null ? '' : ms(d.wait_ms)],
      ['Đã xử lý', d.total == null ? '' : `${d.done}/${d.total} ảnh`],
      ['Ảnh lỗi', d.failed], ['Ảnh chưa có điểm', d.unscored], ['HTTP', d.http_status],
      ['Loại ngoại lệ', d.exception_type], ['Vị trí trong mã', d.origin], ['Thông báo kỹ thuật', d.technical_detail],
    ];
    for (const [stage, value] of Object.entries(d.stages || {})) {
      fields.push([stageLabel(stage), [value.status, value.code, value.message].filter(Boolean).join(' · ')]);
    }
    return fields.filter(([, value]) => value !== undefined && value !== null && value !== '');
  }
  const node = (tag, text, className) => {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (className) element.className = className;
    return element;
  };
  const button = (text, handler) => {
    const el = node('button', text, 'btn btn-secondary btn-sm');
    el.type = 'button';
    el.onclick = handler;
    return el;
  };
  function statusBadge(status) {
    const badge = node('span', label(status), 'queue-status');
    badge.dataset.status = status;
    return badge;
  }
  function facts(fields) {
    const list = node('dl', null, 'queue-facts');
    for (const [term, value] of fields) list.append(node('dt', term), node('dd', value));
    return list;
  }
  async function request(path, method) {
    const response = await fetch(path, { method, cache: 'no-store' });
    if (!response.ok) throw Error('Không tải được hàng đợi (HTTP ' + response.status + ').');
    return response.json();
  }

  function mount(host, { base = '/api/scoring-queue', fetchData = request, filters = false, onVisit } = {}) {
    const notice = node('span', 'Đang tải hàng đợi…', 'queue-notice');
    notice.setAttribute('role', 'status');
    const list = node('div', '', 'queue-jobs');
    const dialog = node('dialog', null, 'queue-dialog acv-modal');
    const title = node('h3', 'Chi tiết lượt chấm');
    title.id = host.id + '-detail-title';
    dialog.setAttribute('aria-labelledby', title.id);
    const header = node('header', null, 'acv-modal-heading');
    header.append(title);
    if (window.acvIcon) title.insertAdjacentHTML('afterbegin', window.acvIcon('clock') + ' ');
    const footer = node('footer', null, 'acv-modal-actions');
    const close = button('Đóng', () => dialog.close());
    footer.append(close);
    const detail = node('section', '', 'queue-detail');
    dialog.append(header, detail, footer);
    document.body.append(dialog);
    let page = 1, sequence = 0, detailSequence = 0, selected = null, detailKey = '';
    dialog.addEventListener('close', () => {
      const previous = selected;
      selected = null;
      if (previous) {
        const target = previous.trigger?.isConnected ? previous.trigger : list.querySelector(`[data-queue-id="${CSS.escape(previous.id)}"]`);
        target?.focus({ preventScroll: true });
      }
    });
    const prev = button('Trước', () => refresh(page - 1));
    const next = button('Sau', () => refresh(page + 1));
    prev.disabled = next.disabled = true;
    const pager = node('div', '', 'queue-pager');
    pager.append(notice, prev, next, button('Tải lại', () => refresh()));
    host.replaceChildren(list, pager);
    let status, model, search, searchTimer;
    if (filters) {
      const bar = node('div', null, 'an-filter-bar');
      const controls = node('div', null, 'activity-filter-inputs');
      const caption = node('span', 'Lọc hàng đợi');
      if (window.acvIcon) caption.insertAdjacentHTML('afterbegin', window.acvIcon('sliders') + ' ');
      status = node('select', null, 'input');
      model = node('select', null, 'input');
      search = node('input', null, 'input');
      status.setAttribute('aria-label', 'Trạng thái lượt chấm');
      model.setAttribute('aria-label', 'Model chấm điểm');
      search.setAttribute('aria-label', 'Tìm lượt chấm');
      search.type = 'search';
      search.placeholder = 'Tên, ID, dataset…';
      status.add(new Option('Tất cả trạng thái', ''));
      for (const key of ['queued', 'running', 'cancelling', 'completed', 'partial', 'failed', 'cancelled', 'interrupted']) {
        status.add(new Option(label(key), key));
      }
      model.add(new Option('Tất cả model', ''));
      status.onchange = model.onchange = () => refresh(1);
      search.oninput = () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => refresh(1), 200);
      };
      controls.append(caption, status, model, search);
      bar.append(controls);
      host.prepend(bar);
    }

    async function cancel(job, control) {
      control.disabled = true;
      try {
        await fetchData(base+'/'+job.id+'/cancel', 'POST');
        await refresh();
      } catch (error) {
        notice.textContent = error.message;
        notice.classList.add('is-error');
        control.disabled = false;
      }
    }

    function summary(job) {
      return [job.status === 'queued' && job.position ? 'Vị trí '+job.position : '',
        job.done+'/'+job.total+' ảnh', job.failed ? job.failed+' lỗi' : '', job.unscored ? job.unscored+' chưa có điểm' : '',
        'Chấm '+ms(job.elapsed_ms), job.wait_ms != null ? 'Đợi '+ms(job.wait_ms) : ''].filter(Boolean).join(' · ');
    }

    function paintDetail(job) {
      const shown = new Set([...detail.querySelectorAll('details[open]')].map(el => el.dataset.image));
      if (selected.imageId) shown.add(selected.imageId);
      const heading = node('h4', '', 'queue-job-title');
      heading.append(node('span', job.dataset), statusBadge(job.status));
      detail.replaceChildren(
        heading,
        node('p', [job.owner.name, '@'+job.owner.username, 'ID '+job.owner.id, job.model, job.profile].join(' · ')),
        node('p', summary(job), 'queue-summary'),
        facts([
          ...diagnosticRows({job_id:job.id,dataset_id:job.dataset_id,source:job.source,
            scoring_method:job.scoring_method,prelabel_pipeline:job.prelabel_pipeline}),
          ['Vào hàng', at(job.created_at)], ['Bắt đầu', at(job.started_at)], ['Kết thúc', at(job.finished_at)],
        ]),
      );
      if (job.current) detail.append(node('p', 'Đang chấm '+job.current.name+' · '+ (job.device === 'gpu_wait' ? 'chờ GPU' : job.device || 'chuẩn bị ảnh')));
      const items = node('div', '', 'queue-images');
      for (const image of job.images || []) {
        const row = node('details');
        row.dataset.image = image.id;
        const header = node('summary');
        const imageInfo = node('span', null, 'queue-image-label');
        imageInfo.append(node('strong', image.name), statusBadge(image.status));
        const timing = [image.device, image.elapsed_ms != null ? ms(image.elapsed_ms) : '', image.error_code].filter(Boolean).join(' · ');
        if (timing) imageInfo.append(node('small', timing));
        header.append(imageInfo);
        row.append(header);
        const picture = () => {
          if (!row.open || row.querySelector('img')) return;
          const img = node('img');
          img.alt = image.name;
          img.loading = 'lazy';
          img.onerror = () => img.replaceWith(node('p', 'Ảnh không còn trong bộ dữ liệu trên máy chủ.'));
          img.src = base+'/'+job.id+'/image/'+encodeURIComponent(image.id);
          row.append(img);
        };
        row.append(facts([
          ['Giai đoạn', stageLabel(image.stage)], ['Kết quả', image.outcome], ['Mã lỗi', image.error_code],
          ['Chi tiết', image.detail],
          ...diagnosticRows({
            image_id:image.id,width:image.width,height:image.height,device:image.device,fallback:image.fallback,
            elapsed_ms:image.elapsed_ms,detector:image.detector,estimator:image.estimator,checkpoint:image.checkpoint,
            ...image.diagnostics,
          }),
        ].filter(([, value]) => value != null && value !== '')));
        row.addEventListener('toggle', picture);
        if (shown.has(image.id)) row.open = true;
        items.append(row);
      }
      detail.append(items);
      if (selected.imageId) {
        const image = items.querySelector(`[data-image="${CSS.escape(selected.imageId)}"]`);
        if (image) image.scrollIntoView({ block: 'nearest' });
        selected.imageId = '';
      }
    }

    async function refreshDetail() {
      const selection = selected;
      const current = ++detailSequence;
      try {
        const job = await fetchData(base+'/'+encodeURIComponent(selection.id));
        if (current !== detailSequence || selected !== selection || !dialog.open) return;
        selection.status = job.status;
        const key = JSON.stringify([job.status,job.done,job.current?.id,job.device,job.fallback,job.finished_at]);
        if (key !== detailKey) {
          detailKey = key;
          const scroll = detail.querySelector('.queue-images') ? detail.scrollTop : null;
          const focusImage = detail.contains(document.activeElement) ? document.activeElement.closest('[data-image]')?.dataset.image : null;
          paintDetail(job);
          if (scroll != null) detail.scrollTop = scroll;
          if (focusImage) detail.querySelector(`[data-image="${CSS.escape(focusImage)}"] summary`)?.focus({preventScroll:true});
        }
      } catch (error) {
        if (current === detailSequence && selected === selection && dialog.open) {
          detailKey = '';
          detail.replaceChildren(node('p', error.message, 'queue-notice is-error'));
        }
      }
    }

    function open(id, imageId = '', trigger = document.activeElement) {
      selected = {id, imageId, trigger};
      detailKey = '';
      const loading = node('p', 'Đang tải chi tiết lượt chấm…', 'queue-notice');
      loading.setAttribute('role', 'status');
      detail.replaceChildren(loading);
      if (!dialog.open) dialog.showModal();
      close.focus();
      return refreshDetail();
    }

    async function refresh(targetPage = page) {
      const current = ++sequence;
      try {
        const params = new URLSearchParams({ page: targetPage });
        if (filters) {
          params.set('status', status.value);
          params.set('model', model.value);
          params.set('search', search.value.trim());
        }
        const data = await fetchData(base + '?' + params);
        if (current !== sequence) return;
        page = data.page;
        notice.textContent = `${data.total} lượt chấm · Trang ${page}/${data.pages}`;
        notice.classList.remove('is-error');
        prev.disabled = page <= 1;
        next.disabled = page >= data.pages;
        if (filters && document.activeElement !== model) {
          const selectedModel = model.value;
          model.replaceChildren(new Option('Tất cả model', ''),
            ...(data.models || []).map(value => new Option(value, value)));
          model.value = (data.models || []).includes(selectedModel) ? selectedModel : '';
        }
        list.replaceChildren();
        for (const job of data.rows) {
          const row = node('article', '', 'queue-job');
          const title = node('div', '', 'queue-job-info');
          const heading = node('div', '', 'queue-job-title');
          heading.append(node('strong', job.dataset), statusBadge(job.status));
          title.append(heading, node('small', `${job.owner.name} · ${job.model} · ${at(job.created_at)}`),
            node('p', summary(job)));
          if (active(job.status)) {
            const progress = node('progress');
            progress.value = job.done;
            progress.max = job.total;
            progress.setAttribute('aria-label', 'Tiến trình chấm điểm');
            title.append(progress);
          }
          const actions = node('div', '', 'queue-job-actions');
          const show = button('Xem ảnh & chi tiết', () => open(job.id, '', show));
          show.dataset.queueId = job.id;
          show.setAttribute('aria-haspopup', 'dialog');
          actions.append(show);
          if (onVisit && job.visit_id) actions.append(button('Lượt truy cập', () => onVisit(job)));
          if (active(job.status)) {
            const stop = button(job.status === 'queued' ? 'Huỷ lượt đợi' : 'Dừng sau ảnh này', () => cancel(job, stop));
            stop.disabled = job.status === 'cancelling';
            stop.classList.replace('btn-secondary', 'btn-danger');
            actions.append(stop);
          }
          row.append(title, actions);
          list.append(row);
        }
        if (!data.rows.length) list.append(node('p', filters && (status.value || model.value || search.value.trim()) ?
          'Không có lượt chấm phù hợp với bộ lọc.' : 'Chưa có lượt chấm trong hàng đợi.', 'queue-empty'));
        if (dialog.open && selected?.status && (active(selected.status) ||
            data.rows.some(job => job.id === selected.id && job.status !== selected.status))) {
          await refreshDetail();
        }
      } catch (error) {
        if (current === sequence) {
          notice.textContent = error.message;
          notice.classList.add('is-error');
        }
      }
    }
    return { refresh, open };
  }

  window.acvScoringQueue = { label, stageLabel, diagnosticRows, mount };
})();
