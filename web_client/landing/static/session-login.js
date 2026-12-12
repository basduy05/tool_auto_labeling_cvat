(function () {
  'use strict';

  window.acvOfferGuestLink = async function offerGuestLink() {
    const options = document.querySelectorAll('[data-guest-claim]');
    if (!options.length) return;
    try {
      const response = await fetch('/api/visit/context', { cache: 'no-store' });
      const enabled = response.ok && (await response.json()).link_available;
      for (const label of options) {
        label.hidden = !enabled;
        if (!enabled) label.querySelector('input').checked = false;
      }
    } catch (_) {}
  };

  window.acvLogin = async function login(path, credentials) {
    credentials = { ...credentials, time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone };
    let payload = credentials;
    for (;;) {
      const response = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        cache: 'no-store',
      });
      const data = await response.json().catch(() => ({}));
      if (response.ok) return true;
      if (response.status !== 409 || data.code !== 'SESSION_CONFLICT') {
        throw new Error(data.error || 'Chưa đăng nhập được. Vui lòng thử lại.');
      }

      const active = data.active_session || {};
      const confirm = await window.acvConfirm(
        'Tài khoản này đang có một phiên hoạt động. Nếu chuyển sang đây, phiên trên thiết bị kia sẽ kết thúc.',
        {
          title: 'Đã đăng nhập trên thiết bị khác',
          icon: 'lock',
          okText: 'Chuyển sang thiết bị này',
          cancelText: 'Giữ phiên hiện tại',
          safeFocus: true,
          details: [
            ['Thiết bị', active.device || 'Chưa xác định'],
            ['Vị trí gần đúng', active.location || 'Chưa xác định'],
            ['Địa chỉ IP', active.ip || 'Chưa xác định'],
            ...(active.time_zone ? [['Múi giờ trình duyệt', active.time_zone]] : []),
            ['Đăng nhập lúc', active.created ? new Date(active.created * 1000)
              .toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' }) : 'Chưa xác định'],
          ],
        },
      );
      if (!confirm) return false;
      payload = { ...credentials, switch_session: data.switch_session };
    }
  };
})();
