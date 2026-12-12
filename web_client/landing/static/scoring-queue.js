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
  async function request(path, method) {
    const response = await fetch(path, { method, cache: 'no-store' });
    if (!response.ok) throw Error('Không tải được hàng đợi (HTTP ' + response.status + ').');
    return response.json();
  }

  function mount(host, { base = '/api/scoring-queue', fetchData = request } = {}) {
    const notice = node('span', 'Đang tải hàng đợi…', 'queue-notice');
    notice.setAttribute('role', 'status');
    const list = node('div', '', 'queue-jobs');
    const detail = node('section', '', 'queue-detail');
    let page = 1, selected = '', sequence = 0;
    const prev = button('Trước', () => refresh(page - 1));
    const next = button('Sau', () => refresh(page + 1));
    prev.disabled = next.disabled = true;
    const pager = node('div', '', 'queue-pager');
    pager.append(notice, prev, next, button('Tải lại', () => refresh()));
    host.replaceChildren(list, pager, detail);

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
      const heading = node('h4', '', 'queue-job-title');
      heading.append(node('span', job.dataset), statusBadge(job.status));
      detail.replaceChildren(
        heading,
        node('p', [job.owner.name, '@'+job.owner.username, 'ID '+job.owner.id, job.model, job.profile].join(' · ')),
        node('p', summary(job)),
        node('p', 'Vào hàng '+at(job.created_at)+' · Bắt đầu '+at(job.started_at)+' · Kết thúc '+at(job.finished_at)),
      );
      if (job.current) detail.append(node('p', 'Đang chấm '+job.current.name+' · '+ (job.device === 'gpu_wait' ? 'chờ GPU' : job.device || 'chuẩn bị ảnh')));
      const items = node('div', '', 'queue-images');
      for (const image of job.images) {
        const row = node('details');
        row.dataset.image = image.id;
        row.append(node('summary', [image.name, label(image.status), image.device, image.elapsed_ms != null ? ms(image.elapsed_ms) : '', image.error_code].filter(Boolean).join(' · ')));
        const picture = () => {
          if (!row.open || row.querySelector('img')) return;
          const img = node('img');
          img.src = base+'/'+job.id+'/image/'+encodeURIComponent(image.id);
          img.alt = image.name;
          img.onerror = () => img.replaceWith(node('p', 'Ảnh không còn trong bộ dữ liệu trên máy chủ.'));
          row.append(img);
        };
        row.append(node('p', [image.stage, image.outcome, image.detail, image.detector, image.estimator, image.checkpoint].filter(Boolean).join(' · ')));
        row.addEventListener('toggle', picture);
        if (shown.has(image.id)) row.open = true;
        items.append(row);
      }
      detail.append(items);
      detail.append(button('Đóng chi tiết', () => { selected = ''; detail.replaceChildren(); }));
    }

    async function refresh(targetPage = page) {
      const current = ++sequence;
      try {
        const data = await fetchData(base+'?page='+targetPage);
        if (current !== sequence) return;
        page = data.page;
        notice.textContent = `${data.total} lượt chấm · Trang ${page}/${data.pages}`;
        notice.classList.remove('is-error');
        prev.disabled = page <= 1;
        next.disabled = page >= data.pages;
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
          actions.append(button('Xem ảnh & chi tiết', async () => {
            selected = job.id;
            await refresh();
            detail.scrollIntoView({ block: 'nearest' });
          }));
          if (active(job.status)) {
            const stop = button(job.status === 'queued' ? 'Huỷ lượt đợi' : 'Dừng sau ảnh này', () => cancel(job, stop));
            stop.disabled = job.status === 'cancelling';
            stop.classList.replace('btn-secondary', 'btn-danger');
            actions.append(stop);
          }
          row.append(title, actions);
          list.append(row);
        }
        if (!data.rows.length) list.append(node('p', 'Chưa có lượt chấm trong hàng đợi.', 'queue-empty'));
        if (selected) {
          const id = selected;
          const result = await fetchData(base+'/'+id);
          if (current === sequence && selected === id) paintDetail(result);
        }
      } catch (error) {
        if (current === sequence) {
          notice.textContent = error.message;
          notice.classList.add('is-error');
        }
      }
    }
    return { refresh };
  }

  window.acvScoringQueue = { label, mount };
})();
