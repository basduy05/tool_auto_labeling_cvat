/* Feedback and consent for sending a Studio error report. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const dialog = $('studio-feedback-dialog');
  const form = $('studio-feedback-form');
  const comment = $('studio-feedback-comment');
  const status = $('studio-feedback-status');
  const send = $('studio-feedback-submit');
  const cancel = $('studio-feedback-cancel');
  const templateButton = $('studio-feedback-template');
  const banner = $('studio-error-report');
  const tabs = { datasets: 'Chọn dữ liệu', import: 'Nhập dữ liệu', review: 'Đánh giá & duyệt', transfer: 'Gửi sang CVAT' };
  let submission, lastError, sending = false, claiming = false;
  const reportPrompts = {
    QUEUE_SCORING_ERROR: 'Lượt chấm: [Ảnh đầu tiên bị lỗi, nguồn nhãn và số ảnh bị ảnh hưởng]',
    DS_BAD_ZIP: 'Tệp ZIP: [Tên tệp, cách tạo ZIP và ảnh bên trong có đọc được không?]',
    DS_IMAGE_UNREADABLE: 'Ảnh đầu vào: [Tên ảnh, định dạng và ảnh có mở được ngoài Studio không?]',
    CVAT_HTTP_401: 'Kết nối CVAT: [Đăng nhập CVAT qua máy chủ nào và lỗi xuất hiện ở bước kiểm tra hay bước gửi?]',
    CVAT_RESULT_UNKNOWN: 'Đối soát CVAT: [Job/Task đích và ảnh hoặc nhãn đã xuất hiện ở CVAT hay chưa?]',
  };

  function reportTemplate(context) {
    const code = String(context.error_code || '');
    const scoring = /^(QUEUE_|SCORING_|PAL_|DET_|GPU_)/.test(code);
    const importing = /^(DS_|XML_)/.test(code);
    const cvat = /^CVAT_/.test(code);
    const more = Object.hasOwn(reportPrompts, code) ? reportPrompts[code]
      : scoring ? 'Phạm vi lỗi: [Một ảnh hay cả lượt chấm? Dùng nguồn nhãn hoặc cấu hình nào?]'
      : importing ? 'Tệp liên quan: [Tên tệp, định dạng, dung lượng hoặc số ảnh]'
      : cvat ? 'Đích CVAT: [Job/Task liên quan và bước đang thực hiện]'
      : 'Tần suất: [Xảy ra mỗi lần, thỉnh thoảng hay lần đầu?]';
    const detail = String(context.detail || '').replace(/\s+/g, ' ')
      .replace(/\b(bearer|token|password|api[_-]?key)(?:\s*[:=]\s*|\s+)[^\s,;]+/gi, '$1 [đã ẩn]')
      .replace(/(https?:\/\/)[^/\s@]+@/gi, '$1').slice(0, 460);
    const where = [tabs[context.tab], context.feature, window.acvScoringQueue.stageLabel(context.stage)]
      .filter(Boolean).join(' · ').slice(0, 180);
    const dataset = String(context.dataset_id || context.diagnostics?.dataset_id || '').slice(0, 100);
    const image = String(context.diagnostics?.image_name || context.image_id || '').slice(0, 100);
    return [
      `Mã lỗi: ${code.slice(0, 80) || '[Nếu có]'}`,
      `Vị trí: ${where || '[Tab và chức năng gặp lỗi]'}`,
      dataset && `Dataset: ${dataset}`,
      image && `Ảnh: ${image}`,
      `Kết quả thực tế: ${detail || '[Mô tả hiện tượng hoặc thông báo hiện trên màn hình]'}`,
      'Các bước dẫn đến lỗi: [Ghi thao tác ngay trước khi lỗi xuất hiện]',
      'Kết quả mong đợi: [Bạn muốn hệ thống làm gì?]',
      more,
    ].filter(Boolean).join('\n');
  }

  async function submit(body) {
    const response = await fetch('/api/studio/feedback', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Chưa gửi được. Vui lòng thử lại.');
    return data;
  }

  function open(kind, context, automatic = false) {
    if (dialog.open) return;
    const id = crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
    submission = { id, kind, context };
    const isError = kind === 'error';
    $('studio-feedback-title').textContent = isError ? (context.detail ? 'Studio phát hiện lỗi' : 'Báo lỗi') : 'Góp ý';
    $('studio-feedback-intro').textContent = isError
      ? (context.detail ? 'Bạn có muốn gửi lỗi này cho quản trị viên không?' : 'Mô tả lỗi và các bước để quản trị viên kiểm tra.')
      : (automatic ? 'Bạn vừa hoàn tất chấm điểm và gửi sang CVAT. Bạn thấy quy trình này thế nào?' : 'Bạn muốn cải thiện điều gì trong Studio?');
    const list = $('studio-feedback-context');
    const fields = [
      ['Tab', tabs[context.tab] || 'Studio'], ['Chức năng', context.feature], ['Giai đoạn', window.acvScoringQueue.stageLabel(context.stage)],
      ['Mã lỗi', context.error_code], ['Chi tiết', context.detail],
    ];
    setFacts(list, fields.filter(([, value]) => value));
    const expanded = $('studio-feedback-diagnostics');
    const diagnostics = window.acvScoringQueue.diagnosticRows(context.diagnostics);
    expanded.open = false;
    expanded.hidden = !diagnostics.length;
    setFacts(expanded.querySelector('dl'), diagnostics);
    comment.value = '';
    comment.required = !isError || !context.detail;
    templateButton.hidden = !isError;
    templateButton.disabled = false;
    status.textContent = '';
    send.textContent = isError ? 'Gửi báo lỗi' : 'Gửi góp ý';
    dialog.showModal();
  }

  function setFacts(list, fields) {
    list.replaceChildren();
    for (const [label, value] of fields) {
      const term = document.createElement('dt'), desc = document.createElement('dd');
      term.textContent = label;
      desc.textContent = value;
      list.append(term, desc);
    }
  }

  let bannerTimer;
  function scheduleBannerDismissal() {
    clearTimeout(bannerTimer);
    if (banner.hidden || dialog.open || banner.matches(':hover, :focus-within')) return;
    bannerTimer = setTimeout(() => {
      if (!dialog.open && !banner.matches(':hover, :focus-within')) banner.hidden = true;
    }, 12000);
  }

  function detected(context) {
    const signature = JSON.stringify(context);
    const repeat = lastError && JSON.stringify(lastError) === signature;
    lastError = context;
    banner.hidden = false;
    $('studio-error-summary').textContent = [context.feature, context.error_code, context.detail].filter(Boolean).join(' · ');
    if (!repeat) open('error', context);
    scheduleBannerDismissal();
  }

  async function offer(context) {
    if (claiming || dialog.open) return;
    claiming = true;
    try {
      const response = await submit({ operation: 'claim' });
      if (response.show) open('feedback', context, true);
    } catch (_) {
      // Successful scoring/transfers remain usable when the feedback service is unavailable.
    } finally {
      claiming = false;
    }
  }

  function manual(kind) {
    const current = window.acvStudioContext?.() || {};
    open(kind, kind === 'error' && lastError?.tab === current.tab ? lastError : current);
  }

  $('btn-studio-feedback').onclick = () => manual('feedback');
  $('btn-studio-report').onclick = () => manual('error');
  $('btn-report-detected').onclick = () => { if (lastError) open('error', lastError); };
  dialog.addEventListener('close', scheduleBannerDismissal);
  banner.addEventListener('pointerleave', scheduleBannerDismissal);
  banner.addEventListener('focusout', () => requestAnimationFrame(scheduleBannerDismissal));
  templateButton.onclick = () => {
    if (sending || submission?.kind !== 'error') return;
    const template = reportTemplate(submission.context);
    const prefix = comment.value.trim() ? comment.value.trimEnd() + '\n\n' : '';
    if (prefix.length + template.length > comment.maxLength) {
      status.textContent = 'Nội dung hiện tại gần đủ giới hạn ký tự để chèn mẫu.';
      return;
    }
    comment.value = prefix + template;
    const hint = template.match(/\[(Ghi thao tác[^\]]+)\]/);
    const start = prefix.length + hint.index;
    comment.focus();
    comment.setSelectionRange(start, start + hint[0].length);
    templateButton.disabled = true;
    status.textContent = 'Đã chèn mẫu. Bạn có thể chỉnh nội dung trước khi gửi.';
  };
  comment.addEventListener('input', () => {
    if (!sending && !comment.value.trim()) templateButton.disabled = false;
  });
  cancel.onclick = () => dialog.close();
  dialog.addEventListener('cancel', event => { if (sending) event.preventDefault(); });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (sending || !submission) return;
    sending = send.disabled = cancel.disabled = true;
    status.textContent = 'Đang gửi…';
    try {
      await submit({ ...submission, comment: comment.value.trim() });
      if (submission.kind === 'error' && submission.context === lastError) banner.hidden = true;
      dialog.close();
      const notice = $('global-status');
      notice.classList.remove('error');
      notice.textContent = submission.kind === 'error' ? 'Đã gửi báo lỗi cho quản trị viên.' : 'Cảm ơn bạn đã gửi góp ý.';
      notice.hidden = false;
    } catch (error) {
      status.textContent = error.message;
    } finally {
      sending = send.disabled = cancel.disabled = false;
    }
  });

  window.acvStudioFeedback = { detected, offer };
})();
