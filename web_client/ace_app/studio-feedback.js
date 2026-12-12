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
  const banner = $('studio-error-report');
  const tabs = { import: 'Nhập dữ liệu', review: 'Đánh giá & duyệt', transfer: 'Gửi sang CVAT' };
  let submission, lastError, sending = false, claiming = false;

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

  function detected(context) {
    const signature = JSON.stringify(context);
    const repeat = lastError && JSON.stringify(lastError) === signature;
    lastError = context;
    banner.hidden = false;
    $('studio-error-summary').textContent = [context.feature, context.error_code, context.detail].filter(Boolean).join(' · ');
    if (!repeat) open('error', context);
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
