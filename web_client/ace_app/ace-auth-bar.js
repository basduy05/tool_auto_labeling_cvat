/* Unified topbar auth state, profile dropdown, settings modal (avatar + password), & right presence rail */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const KEY_STORE = 'autocvat_qr_admin_key';
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  let meData = null;
  let wasAuthenticated = false;
  let forcedLogoutShown = false;
  let loggingOut = false;
  let gifAvatars = [];
  let pickedAvatar = '';
  let setupRequired = false;
  let setupComplete;
  let unlockStudioSetup = () => {};

  function lockStudioSetup(...controls) {
    unlockStudioSetup();
    // Only the active controls and their branches can stay interactive.
    const allowed = new Set();
    const parents = new Set();
    for (const control of controls) {
      for (let node = control; node !== document.body; node = node.parentElement) {
        allowed.add(node);
        parents.add(node.parentElement);
      }
    }
    const locked = new Set();
    function lockSiblings() {
      for (const parent of parents) {
        for (const child of parent.children) {
          if (!(child instanceof HTMLElement) || allowed.has(child) || child.inert) continue;
          child.inert = true;
          locked.add(child);
        }
      }
    }
    lockSiblings();
    const observer = new MutationObserver(lockSiblings);
    parents.forEach(parent => observer.observe(parent, { childList: true }));
    unlockStudioSetup = () => {
      observer.disconnect();
      locked.forEach(child => { child.inert = false; });
      unlockStudioSetup = () => {};
    };
  }

  // Record AutoCVAT Studio visit + online presence ping
  if (window.location.pathname.startsWith('/studio') || window.location.pathname.startsWith('/m31/ace/app')) {
    fetch('/api/studio-visit', { method: 'POST', keepalive: true }).catch(() => {});
  }
  // Profile dropdown toggle
  const profMenu = $('profile-menu');
  const profBtn = $('profile-btn');
  const profDd = $('profile-dd');
  const profileOverlays = 'dialog, .modal-backdrop, .trb-backdrop, .acv-page-transition';
  let profileActionSelected = false;
  function setProfileDropdown(open) {
    if (profDd) profDd.hidden = !open;
    if (profBtn) profBtn.setAttribute('aria-expanded', String(open));
  }
  function closeDropdown(force = false) {
    if (!force && setupRequired && $('modal-user-settings')?.hidden) return;
    setProfileDropdown(false);
    if ($('studio-tribute-replay-note')) $('studio-tribute-replay-note').hidden = true;
  }
  if (profBtn && profDd) {
    profBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (profDd.hidden) setProfileDropdown(true);
      else closeDropdown();
    });
    profDd.addEventListener('click', (event) => {
      const action = event.target.closest('button');
      if (setupRequired) {
        if (action?.id === 'btn-open-settings') return;
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      if (!action || action.disabled) return;
      profileActionSelected = true;
    }, true);
    document.addEventListener('click', (e) => {
      if (profMenu && !profMenu.contains(e.target) && !e.target.closest?.(profileOverlays)) closeDropdown();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      const settings = $('modal-user-settings');
      if (settings && !settings.hidden && !setupRequired) {
        settings.hidden = true;
        return;
      }
      if (e.target.closest?.(profileOverlays)
          || document.querySelector('dialog[open], .modal-backdrop:not([hidden]), .trb-backdrop')) return;
      closeDropdown();
    });
  }

  function fmtAgo(sec) {
    sec = Math.max(0, Math.floor(sec));
    if (sec < 60) return `${sec}s trước`;
    const m = Math.floor(sec / 60);
    if (m < 60) return `${m}p trước`;
    return `${Math.floor(m / 60)}g trước`;
  }
  function fmtDur(sec) {
    sec = Math.max(0, Math.floor(sec));
    if (sec < 60) return `${sec} giây`;
    const m = Math.floor(sec / 60);
    if (m < 60) return `${m} phút`;
    const h = Math.floor(m / 60), rm = m % 60;
    return rm ? `${h}g ${rm}p` : `${h} giờ`;
  }

  let presencePeople = [];
  let presenceNowS = Date.now() / 1000;
  let presenceMode = 'online';
  let hoverCard = null;
  let hoverHideT = null;

  function applyNameMarquee(root) {
    if (!root) return;
    requestAnimationFrame(() => {
      root.querySelectorAll('.mq-box').forEach(box => {
        const txt = box.querySelector('.mq-txt');
        if (!txt) return;
        const diff = Math.ceil(txt.scrollWidth - box.clientWidth);
        if (diff > 2) {
          box.classList.add('is-marquee');
          box.style.setProperty('--mq-dist', `-${diff + 6}px`);
          box.style.setProperty('--mq-dur', `${Math.max(4, Math.min(10, 2.6 + diff / 18)).toFixed(1)}s`);
        } else {
          box.classList.remove('is-marquee');
        }
      });
    });
  }

  function renderPresenceList() {
    const list = $('presence-list');
    if (!list) return;
    if (!presencePeople.length) {
      list.innerHTML = '<li class="presence-empty">Chưa có thành viên nào.</li>';
      return;
    }
    const rankedOrder = [...presencePeople].sort((a, b) =>
      (Number(b.exp || 0) - Number(a.exp || 0)) ||
      (Number(b.level || 1) - Number(a.level || 1)) ||
      (Number(b.action_count || 0) - Number(a.action_count || 0)) ||
      (b.online ? 1 : 0) - (a.online ? 1 : 0)
    );
    const rankMap = new Map();
    rankedOrder.forEach((p, i) => rankMap.set(p.id || p.name, i + 1));
    const ordered = presenceMode === 'rank'
      ? rankedOrder
      : [...presencePeople].sort((a, b) =>
          ((b.online ? 1 : 0) - (a.online ? 1 : 0)) ||
          (Number(b.last_seen || 0) - Number(a.last_seen || 0)) ||
          (Number(b.exp || 0) - Number(a.exp || 0))
        );
    list.innerHTML = ordered.slice(0, 10).map((p, idx) => {
      const rank = rankMap.get(p.id || p.name) || (idx + 1);
      const rCls = rank === 1 ? 'r1' : (rank === 2 ? 'r2' : (rank === 3 ? 'r3' : ''));
      const avtInner = p.avatar
        ? `<span class="avt"><img src="${esc(p.avatar)}" alt=""></span>`
        : `<span class="avt">${esc((p.name || '?').slice(0, 2).toUpperCase())}</span>`;
      const dotCls = p.online ? 'online pulse' : 'offline';
      const metaLeft = presenceMode === 'rank'
        ? `LV.${Number(p.level || 1)} · ${esc(p.level_title || 'Tân binh')}`
        : (p.online ? `${esc(p.role_label)} · Online` : `${esc(p.role_label)} · ${p.last_seen ? fmtAgo(presenceNowS - p.last_seen) : 'Offline'}`);
      return `<li class="presence-item ${p.online ? 'is-on' : 'is-off'}" data-oidx="${idx}" tabindex="0" aria-label="${esc(p.name)} · ${p.online ? 'Đang trực tuyến' : 'Ngoại tuyến'}">
        <span class="avt-rank-wrap"><span class="avt-rank-badge ${rCls}">#${rank}</span>${avtInner}</span>
        <div class="presence-info">
          <span class="presence-name"><span class="status-dot ${dotCls}"></span><span class="mq-box"><span class="mq-txt">${esc(p.name)}</span></span></span>
          <span class="presence-meta"><span class="presence-meta-txt">${metaLeft}</span><span class="lb-exp">${Number(p.exp || 0)} EXP</span></span>
        </div>
      </li>`;
    }).join('');
    list.querySelectorAll('.presence-item').forEach(el => {
      const p = ordered[Number(el.dataset.oidx)];
      if (!p) return;
      el.addEventListener('mouseenter', () => showHoverCard(p, el));
      el.addEventListener('mouseleave', hideHoverCard);
      el.addEventListener('focus', () => showHoverCard(p, el));
      el.addEventListener('blur', hideHoverCard);
    });
    applyNameMarquee(list);
  }

  document.querySelectorAll('[data-pmode]').forEach(btn => {
    btn.addEventListener('click', () => {
      presenceMode = btn.dataset.pmode || 'rank';
      document.querySelectorAll('[data-pmode]').forEach(b => b.classList.toggle('is-active', b === btn));
      renderPresenceList();
    });
  });

  const BANNER_FX = ['fx-dots', 'fx-stripes', 'fx-grid', 'fx-geo'];
  function pickBannerFx(id) {
    const s = String(id || '');
    let h = 0;
    for (let i = 0; i < s.length; i++) h = ((h * 31) + s.charCodeAt(i)) >>> 0;
    return BANNER_FX[h % BANNER_FX.length];
  }
  const GEO_SVG = '<svg class="phc-geo-svg" viewBox="0 0 286 52" fill="none" stroke="#0f172a" stroke-width="2"><rect class="g1" x="28" y="12" width="12" height="12" rx="2"/><circle class="g2" cx="112" cy="24" r="6"/><path class="g3" d="M180 14v12M174 20h12"/><rect class="g2" x="234" y="18" width="10" height="10" transform="rotate(20 239 23)"/><circle class="g1" cx="74" cy="36" r="3" fill="#0f172a"/></svg>';

  function ensureHoverCard() {
    if (hoverCard) return hoverCard;
    hoverCard = document.createElement('div');
    hoverCard.id = 'presence-hover-card';
    hoverCard.className = 'phc-card';
    hoverCard.setAttribute('aria-hidden', 'true');
    hoverCard.addEventListener('mouseenter', () => clearTimeout(hoverHideT));
    hoverCard.addEventListener('mouseleave', hideHoverCard);
    document.body.appendChild(hoverCard);
    return hoverCard;
  }

  const QUOTE_IC = '<svg class="phc-quote-ic" viewBox="0 0 24 18" fill="#fbbf24" stroke="#000" stroke-width="2" stroke-linejoin="round"><path d="M2 16V9.5C2 4.8 4.8 2 9.5 2v3.2C7.2 5.4 6.2 6.8 6.2 9H10v7H2zm12 0V9.5C14 4.8 16.8 2 21.5 2v3.2c-2.3.2-3.3 1.6-3.3 3.8H22v7h-8z"/></svg>';
  const memberHoverTrack = new Map();

  function openAvatarLightbox(p, host = document.body) {
    if (window.acvTrack) window.acvTrack('Xem ảnh đại diện', p.name || p.username || 'Thành viên');
    const old = $('modal-avt-preview');
    if (old) old.remove();
    const bg = document.createElement('div');
    bg.id = 'modal-avt-preview';
    bg.className = 'modal-backdrop';
    bg.style.zIndex = '998';
    const avt = p.avatar
      ? `<img src="${esc(p.avatar)}" alt="${esc(p.name)}">`
      : esc((p.name || '?').slice(0, 2).toUpperCase());
    bg.innerHTML = `
      <div class="modal-box" style="width:min(380px,100%);text-align:center">
        <div class="modal-head">
          <h3>${esc(p.name)}</h3>
          <button class="btn-sm" type="button" id="btn-close-avt-lb">Đóng</button>
        </div>
        <div class="avt-lightbox-img">${avt}</div>
        <div style="margin-top:12px;display:flex;justify-content:center;gap:6px;flex-wrap:wrap">
          <span class="phc-role">${esc(p.role_label || 'Thành viên')}</span>
          <span class="phc-lvl-badge">LV.${Number(p.level || 1)} · ${esc(p.level_title || 'Tân binh')}</span>
        </div>
        ${p.quote ? `<div class="phc-quote" style="text-align:left;margin-top:10px">${QUOTE_IC}<span>${esc(p.quote)}</span></div>` : ''}
      </div>`;
    host.appendChild(bg);
    const closeLb = () => {
      bg.remove();
      document.removeEventListener('keydown', onEsc);
    };
    const onEsc = (e) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      closeLb();
    };
    $('btn-close-avt-lb').onclick = closeLb;
    bg.addEventListener('click', (e) => { if (e.target === bg) closeLb(); });
    document.addEventListener('keydown', onEsc);
    $('btn-close-avt-lb').focus({ preventScroll: true });
  }

  function showHoverCard(p, anchorEl) {
    const dialog = anchorEl.closest('.presence-dialog');
    if (!dialog && anchorEl.closest('.is-manual-compact')) return;
    clearTimeout(hoverHideT);
    const nowMs = Date.now();
    const mKey = p.id || p.name;
    if (window.acvTrack && nowMs - (memberHoverTrack.get(mKey) || 0) > 4000) {
      memberHoverTrack.set(mKey, nowMs);
      window.acvTrack('Hover thành viên', p.name || p.username || 'Thành viên');
    }
    const card = ensureHoverCard();
    const host = dialog || document.body;
    if (card.parentNode !== host) host.appendChild(card);
    const fx = pickBannerFx(p.id || p.name);
    const avt = p.avatar
      ? `<img src="${esc(p.avatar)}" alt="">`
      : esc((p.name || '?').slice(0, 2).toUpperCase());
    const dotCls = p.online ? 'online pulse' : 'offline';
    const stText = p.online ? 'Đang trực tuyến' : 'Ngoại tuyến';
    const timeVal = p.online
      ? fmtDur(p.online_sec || 0)
      : (p.last_seen ? fmtAgo(presenceNowS - p.last_seen) : 'Chưa hoạt động');
    const timeLbl = p.online ? 'Thời gian online' : 'Hoạt động gần nhất';
    const roleIco = window.acvIcon ? window.acvIcon(p.is_admin ? 'crown' : 'user') : '';
    const lvl = Number(p.level || 1);
    const expTotal = Number(p.exp || 0);
    const expIn = Number(p.exp_in_level || 0);
    const expNext = Math.max(1, Number(p.exp_next || 50));
    const expPct = Math.min(100, Math.max(4, Math.round(expIn / expNext * 100)));
    const quoteHtml = p.quote ? `<div class="phc-quote">${QUOTE_IC}<span>${esc(p.quote)}</span></div>` : '';
    const draftsCvat = `${Number(p.drafts_count || 0)} / ${Number(p.cvat_count || 0)}`;
    const joinedDay = p.joined_at ? p.joined_at.slice(0, 10) : 'Chưa đăng nhập';
    const fourthVal = Number(p.scores_count || 0) > 0 ? String(p.scores_count) : joinedDay;
    const fourthLbl = Number(p.scores_count || 0) > 0 ? 'Lượt chấm AI' : 'Ngày tham gia';
    const lastStMap = {
      ok: ['Thành công', '#dcfce7', '#047857'],
      error: ['Thất bại', '#fee2e2', '#b91c1c'],
      unknown: ['Không rõ', '#fef3c7', '#92400e'],
    };
    const [lsTxt, lsBg, lsCol] = lastStMap[p.last_action_status] || lastStMap.ok;
    const lsBadge = p.last_action
      ? ` <span style="display:inline-block;padding:0 5px;border:1.5px solid #000;border-radius:3px;font-size:10px;font-weight:800;background:${lsBg};color:${lsCol}">${lsTxt}</span>`
      : '';
    const lastHtml = p.last_action
      ? `<div class="phc-last">Gần nhất: <b>${esc(p.last_action)}</b>${lsBadge}${p.last_action_t ? ` · ${esc(p.last_action_t.slice(11, 16))}` : ''}</div>`
      : `<div class="phc-last">Tham gia: <b>${esc(joinedDay)}</b></div>`;
    card.innerHTML = `
      <div class="phc-banner ${fx}">${fx === 'fx-geo' ? GEO_SVG : ''}</div>
      <div class="phc-body">
        <div class="phc-top">
          <div class="phc-avt" title="Bấm để xem ảnh đại diện">${avt}</div>
          <span class="phc-status-pill ${p.online ? 'is-on' : ''}"><span class="status-dot ${dotCls}" style="width:8px;height:8px;border-width:1px;box-shadow:none"></span>${stText}</span>
        </div>
        <div class="phc-name">${esc(p.name)}</div>
        ${p.username ? `<div class="phc-uname">@${esc(p.username)}</div>` : ''}
        <div class="phc-badges">
          <span class="phc-role">${roleIco} ${esc(p.role_label || 'Thành viên')}</span>
          <span class="phc-lvl-badge">LV.${lvl} · ${esc(p.level_title || 'Tân binh')}</span>
        </div>
        <div class="phc-exp-wrap">
          <div class="phc-exp-head"><span>EXP cấp ${lvl}</span><b>${expIn} / ${expNext} (Tổng ${expTotal})</b></div>
          <div class="phc-exp-bar"><i style="width:${expPct}%"></i></div>
        </div>
        ${quoteHtml}
        <div class="phc-stats">
          <div class="phc-stat"><b>${esc(timeVal)}</b><span>${timeLbl}</span></div>
          <div class="phc-stat"><b>${Number(p.action_count || 0)}</b><span>Thao tác Studio</span></div>
          <div class="phc-stat"><b>${draftsCvat}</b><span>Bản nháp / CVAT</span></div>
          <div class="phc-stat"><b>${esc(fourthVal)}</b><span>${fourthLbl}</span></div>
        </div>
        ${lastHtml}
      </div>`;
    const avtEl = card.querySelector('.phc-avt');
    if (avtEl) avtEl.onclick = (e) => { e.stopPropagation(); openAvatarLightbox(p, host); };
    const rect = anchorEl.getBoundingClientRect();
    const cw = Math.min(286, window.innerWidth - 24);
    const ch = card.offsetHeight || 310;
    let left = rect.left - cw - 8;
    let top = rect.top - 10;
    if (left < 12) {
      left = Math.min(window.innerWidth - cw - 12, Math.max(12, rect.left));
      top = rect.top - ch - 8;
      if (top < 12) top = rect.bottom + 8;
    } else {
      top = Math.min(window.innerHeight - ch - 12, Math.max(12, top));
    }
    card.style.left = Math.max(12, left) + 'px';
    card.style.top = Math.max(12, Math.min(top, window.innerHeight - ch - 12)) + 'px';
    card.classList.add('is-show');
  }

  function hideHoverCard() {
    clearTimeout(hoverHideT);
    hoverHideT = setTimeout(() => {
      if (hoverCard) hoverCard.classList.remove('is-show');
    }, 180);
  }

  async function syncPresence() {
    const list = $('presence-list');
    if (!list) return;
    try {
      const r = await fetch('/api/presence?scope=studio', { cache: 'no-store' });
      const d = await r.json();
      presencePeople = d.people || [];
      presenceNowS = d.server_now || (Date.now() / 1000);
      const count = `${d.online_count || 0} online`;
      document.querySelectorAll('[data-presence-count]').forEach(el => {
        if (el.textContent !== count) el.textContent = count;
      });
      renderPresenceList();
    } catch (_) {}
  }

  let authRequest = 0;
  let authApplied = 0;
  let authPending;
  let switchNotice;
  let loginNotices = [];
  let loginToastTimer;
  const shownLogins = new Set();

  function paintDeviceOption(user) {
    const button = $('btn-profile-devices');
    if (!button) return;
    const allowed = user?.can_set_multi_device;
    button.hidden = !allowed && !user?.multi_device_managed;
    button.setAttribute('aria-disabled', String(!allowed));
    button.setAttribute('aria-pressed', String(Boolean(user?.multi_device_login)));
    button.querySelector('.profile-device-state').textContent = user?.multi_device_login ? 'Bật' : 'Tắt';
    button.title = allowed ? 'Tuỳ chọn đăng nhập' : 'Do Admin thiết lập';
  }

  function receiveLoginNotice(notice) {
    if (notice.switched) {
      switchNotice = notice;
      return;
    }
    if (!loginNotices.some(item => item.id === notice.id)) loginNotices = [...loginNotices.slice(-19), notice];
    updateAnnouncementBadge();
    if (!$('modal-notifications').hidden) renderNotifications();
    const key = 'acv_login_shown_' + notice.id;
    if (shownLogins.has(key)) return;
    try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, '1'); } catch (_) {}
    shownLogins.add(key);
    const panel = $('studio-login-toast') || document.createElement('div');
    panel.id = 'studio-login-toast';
    panel.className = 'login-notice-toast';
    panel.setAttribute('role', 'status');
    panel.innerHTML = '<b>Có đăng nhập mới vào tài khoản</b>' + window.acvLoginNoticeDetails(notice)
      .map(([label, value]) => `<span>${esc(label)} · ${esc(value)}</span>`).join('');
    document.body.append(panel);
    clearTimeout(loginToastTimer);
    loginToastTimer = setTimeout(() => panel.remove(), 9000);
  }

  window.addEventListener('acv:login-notice', event => receiveLoginNotice(event.detail));
  $('btn-profile-devices')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const user = meData?.user;
    if (!user?.can_set_multi_device || button.disabled) return;
    const enable = !user.multi_device_login;
    const message = $('profile-login-notice');
    button.disabled = true;
    message.hidden = true;
    try {
      const response = await fetch('/api/me/settings', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ multi_device_login: enable }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Chưa lưu được tuỳ chọn đăng nhập.');
      if (meData?.user) meData.user.multi_device_login = data.user.multi_device_login;
      paintDeviceOption(meData?.user);
    } catch (error) {
      message.textContent = error.message;
      message.hidden = false;
    } finally {
      button.disabled = false;
    }
  });

  function paintProfile(user, isAdmin) {
    const role = user.role_name || (isAdmin ? 'Quản trị viên' : (user.role === 'reviewer' ? 'Người duyệt' : 'Người gán nhãn'));
    const ico = user.avatar ? `<span class="avt avt-sm"><img src="${esc(user.avatar)}" alt=""></span>`
      : (window.acvIcon ? window.acvIcon(isAdmin ? 'crown' : 'user') : '');
    if ($('profile-ico') && $('profile-ico').innerHTML !== ico) $('profile-ico').innerHTML = ico;
    $('profile-label').textContent = user.name || 'Tài khoản';
    $('profile-name').textContent = user.name;
    const username = $('profile-username');
    username.textContent = user.username ? `@${user.username}` : '';
    username.hidden = !user.username;
    $('profile-role').textContent = role;
    paintDeviceOption(user);
    const pill = $('auth-user-pill');
    if (pill) {
      pill.hidden = false;
      pill.innerHTML = (ico ? ico + ' ' : '') + esc(user.name || '');
    }
  }
  function syncAuthBar() {
    if (authPending?.request === authRequest) return authPending.promise;
    const request = ++authRequest;
    const promise = loadAuthBar(request).finally(() => {
      if (authPending?.request === request) authPending = null;
    });
    authPending = { request, promise };
    return promise;
  }

  async function loadAuthBar(request) {
    const loginBtn = $('nav-login');
    const adminBtn = $('nav-admin');
    const userPill = $('auth-user-pill');
    try {
      const r = await fetch('/api/me', { cache: 'no-store' });
      if (!r.ok) return false;
      const d = await r.json();
      if (request < authApplied) return false;
      authApplied = request;
      meData = d;
      window.dispatchEvent(new CustomEvent('acv:studio-account', {
        detail: d.authenticated && d.user?.id != null ? `${d.account_type}:${d.user.id}` : null,
      }));
      window.acvSetStudioTracking?.(d.authenticated && d.tracking_enabled !== false, d.session_id);
      if (d.authenticated && d.user) {
        wasAuthenticated = true;
        if (loginBtn) loginBtn.hidden = true;
        if (profMenu) profMenu.hidden = false;
        if (adminBtn) adminBtn.hidden = !d.is_admin;
        paintProfile(d.user, d.is_admin);
        loginNotices = d.login_notices || [];
        if (loginNotices.length) receiveLoginNotice(loginNotices[loginNotices.length - 1]);
        updateQuestBadgesAndCelebrate(d);
        if (d.account_type === 'user' && !d.user.terms_accepted) {
          openFirstLoginTermsModal();
        } else {
          maybeStartFirstLoginTribute(d);
        }
      } else {
        if (wasAuthenticated && !loggingOut && !forcedLogoutShown && (window.location.pathname.startsWith('/studio') || window.location.pathname.startsWith('/m31/ace/app'))) {
          forcedLogoutShown = true;
          if (setupRequired) {
            setupRequired = false;
            unlockStudioSetup();
            window.acvScreenTips?.stop();
            if (settingsModal) settingsModal.hidden = true;
          }
          sessionStorage.removeItem(KEY_STORE);
          if (window.acvAlert) {
            const notice = d.switch_notice || switchNotice;
            await window.acvAlert(notice ? 'Một thiết bị khác đã đăng nhập và tiếp tục phiên của tài khoản này.'
              : 'Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại.', {
              title: 'Phiên đăng nhập kết thúc', icon: 'lock', okText: 'Về trang đăng nhập', danger: true,
              details: notice ? window.acvLoginNoticeDetails(notice) : [],
            });
          }
          window.location.href = '/login';
          return;
        }
        if (loginBtn) loginBtn.hidden = false;
        if (profMenu) profMenu.hidden = true;
        if (adminBtn) adminBtn.hidden = true;
        if (userPill) userPill.hidden = true;
      }
    } catch (_) { return false; }
  }

  // Settings Modal (Recent Avatars + Avatar GIF + Upload + Quote + Change Password)
  function renderRecentAvatars() {
    const wrap = $('u-avt-recent-wrap');
    const el = $('u-avt-recent');
    if (!wrap || !el) return;
    const rec = (meData && meData.user && Array.isArray(meData.user.recent_avatars)) ? meData.user.recent_avatars.slice(0, 5) : [];
    wrap.hidden = rec.length === 0;
    if (!rec.length) return;
    el.innerHTML = rec.map((u, i) =>
      `<button type="button" class="avt-opt ${pickedAvatar === u ? 'is-sel' : ''}" data-url="${esc(u)}" title="Avatar gần đây #${i + 1}"><img src="${esc(u)}" alt="" loading="lazy"></button>`
    ).join('');
    el.querySelectorAll('.avt-opt').forEach(b => b.onclick = () => {
      pickedAvatar = b.dataset.url;
      renderRecentAvatars();
      renderPicker();
      refreshSetupGuidance();
    });
  }
  function renderPicker() {
    const el = $('u-avt-picker');
    if (!el) return;
    el.innerHTML = gifAvatars.map(a =>
      `<button type="button" class="avt-opt ${pickedAvatar === a.url ? 'is-sel' : ''}" data-url="${esc(a.url)}" title="${esc(a.name)}"><img src="${esc(a.preview_url || a.url)}" alt="${esc(a.name)}" loading="lazy" decoding="async"></button>`
    ).join('') || '<small class="note">Chưa có ảnh GIF trong gifavt/</small>';
    el.querySelectorAll('.avt-opt').forEach(b => b.onclick = () => {
      pickedAvatar = b.dataset.url;
      el.querySelectorAll('.avt-opt').forEach(x => x.classList.toggle('is-sel', x.dataset.url === pickedAvatar));
      renderRecentAvatars();
      refreshSetupGuidance();
    });
  }

  function compressImage(file) {
    return new Promise((res, rej) => {
      const img = new Image(), url = URL.createObjectURL(file);
      img.onload = () => {
        const s = Math.min(img.naturalWidth, img.naturalHeight), N = Math.min(320, s);
        const c = document.createElement('canvas'); c.width = c.height = N;
        c.getContext('2d').drawImage(img, (img.naturalWidth - s) / 2, (img.naturalHeight - s) / 2, s, s, 0, 0, N, N);
        URL.revokeObjectURL(url);
        res(c.toDataURL('image/jpeg', 0.85));
      };
      img.onerror = () => { URL.revokeObjectURL(url); rej(new Error('Không đọc được ảnh')); };
      img.src = url;
    });
  }

  const countWords = (s) => { const t = String(s || '').trim(); return t ? t.split(/\s+/).length : 0; };
  function updateQuoteCounter() {
    if (!$('u-quote') || !$('u-quote-cnt')) return;
    const w = countWords($('u-quote').value);
    $('u-quote-cnt').textContent = `${w} / 50 từ`;
    $('u-quote-cnt').style.color = w > 50 ? '#b91c1c' : 'var(--muted)';
    refreshSetupGuidance();
  }
  if ($('u-quote')) $('u-quote').addEventListener('input', updateQuoteCounter);
  if ($('u-random-quote')) $('u-random-quote').onclick = () => {
    const quote = window.acvPageLoad?.randomMemeQuote?.();
    if (!quote) return;
    $('u-quote').value = quote;
    updateQuoteCounter();
    $('u-quote').focus();
  };

  const openSettingsBtn = $('btn-open-settings');
  const settingsModal = $('modal-user-settings');
  const settingsForm = $('user-settings-form');
  let savingSettings = false;

  function refreshSetupGuidance() {
    if (!settingsModal) return;
    const progress = meData?.user?.setup_progress || {};
    const avatarMissing = setupRequired && meData?.user?.id !== 'env' && !progress.avatar &&
      (!pickedAvatar || pickedAvatar === meData?.user?.avatar);
    const words = countWords($('u-quote').value);
    const quoteMissing = setupRequired && (words < 1 || words > 50);
    $('u-avatar-group').classList.toggle('is-pending', avatarMissing);
    $('u-quote-group').classList.toggle('is-pending', quoteMissing);
    $('u-avatar-help').hidden = !avatarMissing;
    $('u-quote-help').hidden = !quoteMissing;
    settingsModal.toggleAttribute('data-required-setup', setupRequired);
    if (setupRequired) $('u-settings-required').textContent = 'Bấm Lưu cài đặt để xác nhận thiết lập.';
  }

  function lockToSettingsForm() {
    $('btn-close-settings').hidden = true;
    const hint = $('u-settings-required');
    hint.hidden = false;
    settingsModal.setAttribute('data-profile-quest', '');
    refreshSetupGuidance();
    lockStudioSetup(settingsModal);
    $('u-quote')?.focus();
  }

  async function openUserSettings(highlightProfile = false) {
    if (!settingsModal) return;
    if (setupRequired) closeDropdown(true);
    const quoteOnly = meData?.user?.id === 'env';
    $('u-avatar-group').hidden = quoteOnly;
    $('u-cur-pw').closest('label').hidden = quoteOnly;
    $('u-new-pw').closest('label').hidden = quoteOnly;
    settingsModal.toggleAttribute('data-profile-quest', highlightProfile || setupRequired);
    pickedAvatar = (meData && meData.user && meData.user.avatar) || '';
    if ($('u-display-name')) {
      $('u-display-name').value = meData?.user?.name || '';
      $('u-display-name').readOnly = quoteOnly || meData?.user?.can_edit_name === false;
      $('u-name-locked').hidden = quoteOnly || !$('u-display-name').readOnly;
    }
    if ($('u-username')) $('u-username').value = meData?.user?.username || '';
    if ($('u-quote')) { $('u-quote').value = (meData && meData.user && meData.user.quote) || ''; updateQuoteCounter(); }
    if ($('u-cur-pw')) $('u-cur-pw').value = '';
    if ($('u-new-pw')) $('u-new-pw').value = '';
    if ($('u-avt-file')) $('u-avt-file').value = '';
    if ($('u-settings-msg')) { $('u-settings-msg').textContent = ''; $('u-settings-msg').style.color = ''; }
    settingsModal.hidden = false;
    if (setupRequired) lockToSettingsForm();
    else if (highlightProfile) $('u-quote')?.focus({ preventScroll: true });
    if (!quoteOnly && !gifAvatars.length) {
      try {
        const r = await fetch('/api/avatars', { cache: 'no-store' });
        gifAvatars = (await r.json()).avatars || [];
      } catch (_) {}
    }
    renderRecentAvatars();
    renderPicker();
    if (window.acvTrack) window.acvTrack('Mở cài đặt tài khoản', 'Xem/sửa hồ sơ');
  }

  if (openSettingsBtn && settingsModal) {
    openSettingsBtn.addEventListener('click', () => openUserSettings());
    if ($('btn-close-settings')) $('btn-close-settings').onclick = () => { if (!setupRequired) settingsModal.hidden = true; };
    settingsModal.addEventListener('click', (e) => { if (!setupRequired && e.target === settingsModal) settingsModal.hidden = true; });
    if ($('u-avt-file')) $('u-avt-file').onchange = async (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      try {
        pickedAvatar = await compressImage(f);
        refreshSetupGuidance();
        if ($('u-settings-msg')) { $('u-settings-msg').style.color = '#047857'; $('u-settings-msg').textContent = 'Đã chọn ảnh từ máy — bấm Lưu cài đặt.'; }
      } catch (err) {
        if ($('u-settings-msg')) { $('u-settings-msg').style.color = '#b91c1c'; $('u-settings-msg').textContent = err.message; }
      }
    };
    if (settingsForm) settingsForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (savingSettings) return;
      const msg = $('u-settings-msg');
      const nameInput = $('u-display-name');
      const displayName = nameInput && !nameInput.readOnly ? nameInput.value.trim() : '';
      if (nameInput && !nameInput.readOnly && !displayName) { msg.style.color = '#b91c1c'; msg.textContent = 'Tên hiển thị không được để trống'; return; }
      const quoteVal = $('u-quote') ? $('u-quote').value.trim() : '';
      if (countWords(quoteVal) > 50) { msg.style.color = '#b91c1c'; msg.textContent = 'Câu quote tối đa 50 từ'; return; }
      const curPw = $('u-cur-pw').value, newPw = $('u-new-pw').value;
      if (newPw && newPw.length < 6) { msg.style.color = '#b91c1c'; msg.textContent = 'Mật khẩu mới cần ít nhất 6 ký tự'; return; }
      if (newPw && !curPw) { msg.style.color = '#b91c1c'; msg.textContent = 'Cần nhập mật khẩu hiện tại để đổi mật khẩu'; return; }
      const saveBtn = settingsForm.querySelector('button[type="submit"]');
      savingSettings = true;
      saveBtn.disabled = true;
      msg.style.color = 'var(--muted)';
      msg.textContent = 'Đang lưu…';
      try {
        const payload = { quote: quoteVal };
        if (meData?.user?.id !== 'env') {
          payload.avatar = pickedAvatar;
          if (displayName) payload.name = displayName;
          if (newPw) { payload.current_password = curPw; payload.new_password = newPw; }
        }
        const r = await fetch('/api/me/settings', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) { msg.style.color = '#b91c1c'; msg.textContent = d.error || 'Không thể lưu'; return; }
        if ($('u-cur-pw')) $('u-cur-pw').value = '';
        if ($('u-new-pw')) $('u-new-pw').value = '';
        if ($('u-avt-file')) $('u-avt-file').value = '';
        if (d.changed) {
          msg.style.color = '#047857';
          msg.textContent = d.exp_gained ? `Đã lưu cài đặt thành công! (+${d.exp_gained} EXP)` : 'Đã lưu cài đặt thành công!';
        } else {
          msg.style.color = 'var(--muted)';
          msg.textContent = 'Không có thay đổi nào mới.';
        }
        if (d.avatar_changed) avatarSaveNotice = { avatar: d.user?.avatar || '', exp: d.exp_gained || 0 };
        if (d.user && meData?.user) {
          authApplied = ++authRequest;
          Object.assign(meData.user, d.user);
          paintProfile(meData.user, meData.is_admin);
        }
        if (setupRequired) await syncAuthBar();
        else if (d.changed) void syncAuthBar();
        refreshSetupGuidance();
        renderRecentAvatars();
        renderPicker();
        if (setupRequired) {
          const setup = await fetch('/api/me/onboarding-done', { method: 'POST' });
          if (!setup.ok) {
            const failure = await setup.json().catch(() => ({}));
            msg.style.color = '#b91c1c';
            msg.textContent = failure.error || 'Chưa xác nhận được thiết lập. Vui lòng thử lại.';
            return;
          }
          setupRequired = false;
          refreshSetupGuidance();
          if (meData?.user) {
            meData.user.onboarding_done = true;
            meData.user.can_set_multi_device = Boolean(meData.user.created_by_admin && !meData.user.multi_device_managed);
            paintDeviceOption(meData.user);
          }
          unlockStudioSetup();
          $('btn-close-settings').hidden = false;
          $('u-settings-required').hidden = true;
          settingsModal.hidden = true;
          profBtn?.focus();
          const afterSetup = setupComplete;
          setupComplete = null;
          if (meData?.user?.can_set_multi_device) {
            await window.acvAlert('Bạn có thể tự chọn đăng nhập trên một hay nhiều thiết bị.', {
              title: 'Đã hoàn tất thiết lập', icon: 'devices', okText: 'Tiếp tục',
              details: [['Mở', 'Menu tài khoản ở góc trên bên phải'], ['Tuỳ chọn', 'Đăng nhập nhiều thiết bị']],
              highlightDetails: true,
            });
          }
          afterSetup?.();
          updateQuestBadgesAndCelebrate(meData);
        }
      } catch (_) {
        msg.style.color = '#b91c1c';
        msg.textContent = 'Không kết nối được server';
      } finally {
        savingSettings = false;
        saveBtn.disabled = false;
      }
    });
  }

  async function confirmAndLogout(event) {
    if (loggingOut) return;
    const trigger = event.currentTarget;
    loggingOut = true;
    trigger.disabled = true;
    try {
      const ok = await window.acvConfirm('Bạn có chắc muốn đăng xuất khỏi AutoCVAT Studio?', {
        title: 'Xác nhận đăng xuất',
        icon: 'lock',
        okText: 'Đăng xuất',
        cancelText: 'Ở lại',
        danger: true,
      });
      if (!ok) return;
      await window.acvPageLoad.requestLogout();
      sessionStorage.removeItem(KEY_STORE);
      window.acvPageLoad.navigate('/login');
    } catch (_) {
      await window.acvAlert('Máy chủ chưa xác nhận đăng xuất. Vui lòng thử lại.', {
        title: 'Chưa đăng xuất được',
        icon: 'alert',
      });
    } finally {
      loggingOut = false;
      trigger.disabled = false;
      trigger.focus();
    }
  }

  const logoutBtn = $('nav-logout');
  if (logoutBtn) {
    logoutBtn.addEventListener('click', confirmAndLogout);
  }

  function openFirstLoginTermsModal() {
    if ($('modal-first-terms')) return;
    const bg = document.createElement('div');
    bg.id = 'modal-first-terms';
    bg.className = 'modal-backdrop';
    bg.setAttribute('role', 'dialog');
    bg.setAttribute('aria-modal', 'true');
    bg.style.zIndex = '999';
    const scrollIco = window.acvIcon ? window.acvIcon('scroll') : '';
    const checkIco = window.acvIcon ? window.acvIcon('check') : '';
    bg.innerHTML = `
      <div class="modal-box" style="width:min(620px,100%)">
        <div class="modal-head">
          <h3>${scrollIco} Điều khoản sử dụng &amp; Chính sách thử nghiệm</h3>
        </div>
        <div style="font-size:13px;font-weight:700;color:#475569;background:#fffbeb;border:1.5px solid #000;border-radius:4px;padding:8px 10px;margin-bottom:10px">
          Chào mừng bạn đăng nhập lần đầu vào AutoCVAT Studio! Vui lòng đọc và xác nhận đồng ý điều khoản trước khi sử dụng hệ thống.
        </div>
        <div style="max-height:54vh;overflow:auto;padding-right:6px;display:grid;gap:12px;font-size:13.5px;line-height:1.55;color:#1e293b">
          <div><h4 style="font-size:14px;font-weight:800;margin:0 0 4px">1. Bản chất bản Demo (Product Demonstration Notice)</h4><p style="margin:0;font-weight:600">AutoCVAT Studio (Team A-005 · Crack The Egg) là <b>phiên bản demo thử nghiệm kỹ thuật</b> nhằm trình diễn quy trình chấm điểm và duyệt nhãn tiền xử lý. Bản demo này <b>không đại diện cho sản phẩm thương mại chính thức</b>, có thể thay đổi tính năng mà không báo trước và không đi kèm cam kết dịch vụ (SLA).</p></div>
          <div><h4 style="font-size:14px;font-weight:800;margin:0 0 4px">2. Phạm vi ghi nhận hoạt động hệ thống (Platform Telemetry &amp; Activity Logging)</h4><p style="margin:0 0 4px;font-weight:600">Nhằm mục đích đánh giá chất lượng và cải thiện tính năng, hệ thống sẽ tự động ghi nhận các dữ liệu vận hành trên nền tảng, bao gồm:</p><ul style="margin:0;padding-left:18px;font-weight:600"><li>Các thao tác chức năng trong Studio (tải bộ dữ liệu, chấm điểm ảnh, duyệt box, chọn tuyến Full/Hybrid/Manual, lưu bản nháp, xuất/gửi CVAT).</li><li>Thông số kỹ thuật thiết bị và hiệu năng hiển thị (độ phân giải màn hình, trình duyệt, thời gian phản hồi).</li><li>IP, vị trí gần đúng từ mạng và loại thiết bị để quản lý phiên, cảnh báo đăng nhập mới và hỗ trợ kiểm tra sự cố.</li></ul></div>
          <div><h4 style="font-size:14px;font-weight:800;margin:0 0 4px">3. Cam kết quyền riêng tư (Zero Personal Data Collection)</h4><p style="margin:0;font-weight:600">Hệ thống <b>tuyệt đối không thu thập, lưu trữ hay khai thác thông tin cá nhân nhạy cảm</b> của bạn (như CCCD, số điện thoại, email, địa chỉ thực, hay mật khẩu dạng rõ). Mọi mật khẩu đều được băm một chiều (SHA-256 + salt) và dữ liệu nhật ký chỉ phục vụ nghiên cứu, đánh giá nội bộ.</p></div>
          <div><h4 style="font-size:14px;font-weight:800;margin:0 0 4px">4. Trách nhiệm người dùng thử nghiệm (Acceptable Use)</h4><p style="margin:0;font-weight:600">Bạn có trách nhiệm bảo mật tài khoản được cấp và chỉ tải lên dữ liệu hình ảnh, tập nhãn hợp lệ, không vi phạm bản quyền hoặc quy định bảo mật dữ liệu của tổ chức.</p></div>
          <div><h4 style="font-size:14px;font-weight:800;margin:0 0 4px">5. Quyền quản trị &amp; Cập nhật điều khoản (Governance &amp; Amendments)</h4><p style="margin:0;font-weight:600">Quản trị viên có quyền phê duyệt, tạm khoá hoặc thu hồi tài khoản thử nghiệm khi cần thiết, cũng như điều chỉnh điều khoản này theo từng phiên bản cập nhật của hệ thống.</p></div>
        </div>
        <p id="first-terms-error" role="status" hidden style="color:#b91c1c;font-size:13px;font-weight:700;margin:10px 0 0"></p>
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;padding-top:12px;border-top:1.5px dashed #cbd5e1">
          <button class="btn-sm" type="button" id="btn-first-terms-logout">Đăng xuất</button>
          <button class="primary btn-sm" type="button" id="btn-first-terms-accept">${checkIco} Tôi đã hiểu &amp; Đồng ý</button>
        </div>
      </div>`;
    document.body.appendChild(bg);
    $('btn-first-terms-logout').onclick = confirmAndLogout;
    $('btn-first-terms-accept').onclick = async () => {
      const btn = $('btn-first-terms-accept');
      const error = $('first-terms-error');
      const label = btn.innerHTML;
      error.hidden = true;
      btn.disabled = true;
      btn.textContent = 'Đang lưu…';
      try {
        const r = await fetch('/api/me/accept-terms', { method: 'POST', signal: AbortSignal.timeout(10000) });
        if (r.ok) {
          if (meData && meData.user) meData.user.terms_accepted = true;
          bg.remove();
          maybeStartFirstLoginTribute(meData);
          return;
        }
      } catch (_) {}
      error.textContent = 'Chưa lưu được xác nhận điều khoản. Vui lòng thử lại.';
      error.hidden = false;
      btn.innerHTML = label;
      btn.disabled = false;
    };
  }

  /* ---------- Quests & Level-Up Notification System ---------- */
  let questReminderQueued = false;
  let avatarSaveNotice = null;
  let questReminderAt = 0;
  let questRefreshTimer;
  let questRows = '';

  function queueQuestReminder() {
    if (!meData?.pending_quests) return;
    questReminderQueued = true;
    clearTimeout(questRefreshTimer);
    questRefreshTimer = setTimeout(syncAuthBar, 250);
  }

  window.addEventListener('acv:studio-tips-skipped', queueQuestReminder);
  window.addEventListener('acv:studio-feature-used', queueQuestReminder);

  function updateQuestBadgesAndCelebrate(d) {
    if (!d || !d.user) return;
    const pending = studioQuestRows(d.quests || []).filter(q => !q.done);
    const pend = pending.length;
    const ddBadge = $('quest-dd-badge');
    $('profile-btn')?.classList.toggle('has-open-quests', pend > 0);
    updateAnnouncementBadge();
    if (ddBadge) {
      ddBadge.hidden = pend <= 0;
      ddBadge.textContent = String(pend);
    }
    if (setupRequired) return;
    if ($('modal-quests') && !$('modal-quests').hidden) {
      renderQuestsModal(d);
    }
    const uid = d.user.username || d.user.id || 'u';
    const lvlKey = 'acv_seen_lvl_' + uid;
    const qKey = 'acv_seen_q_' + uid;
    const curLvl = Number(d.level || 1);
    const avatarSaved = avatarSaveNotice?.avatar === (d.user.avatar || '') ? avatarSaveNotice : null;
    if (avatarSaved) avatarSaveNotice = null;
    const nextQuest = pending[0];
    const doneIds = (d.quests || []).filter(q => q.done).map(q => q.id);
    try {
      const prevLvlRaw = localStorage.getItem(lvlKey);
      const prevQRaw = localStorage.getItem(qKey);
      const prevSet = new Set(prevQRaw === null ? doneIds : JSON.parse(prevQRaw) || []);
      const newlyDone = (d.quests || []).filter(q => q.done && !prevSet.has(q.id));
      const promoted = prevLvlRaw !== null && curLvl > Number(prevLvlRaw);
      localStorage.setItem(lvlKey, String(curLvl));
      localStorage.setItem(qKey, JSON.stringify(doneIds));
      if (promoted && window.acvCelebrateLevelUp) {
        window.acvCelebrateLevelUp(curLvl, d.level_title, Number(d.exp || 0));
        questReminderQueued = Boolean(nextQuest);
        questReminderAt = Date.now();
      } else if (newlyDone.length && !avatarSaved) {
        window.acvNotifyQuest?.(newlyDone.map(q => q.title).join(' · '), newlyDone.reduce((exp, q) => exp + q.exp, 0), {
          next: nextQuest ? `Tiếp theo: ${nextQuest.title}` : '',
        });
        questReminderQueued = false;
        questReminderAt = Date.now();
      }
    } catch (_) {}
    if (avatarSaved) {
      window.acvNotifyQuest?.('Ảnh đại diện trên hồ sơ đã được lưu.', avatarSaved.exp, {
        avatar: true, next: nextQuest ? `Tiếp theo: ${nextQuest.title}` : '',
      });
      questReminderQueued = false;
      questReminderAt = Date.now();
    }
    if (!nextQuest) questReminderQueued = false;
    if (questReminderQueued && nextQuest && Date.now() - questReminderAt >= 60_000
        && !window.acvScreenTips?.isActive() && !document.querySelector('.modal-backdrop:not([hidden]), dialog[open], #modal-tribute, #modal-level-up')) {
      window.acvNotifyQuest?.(nextQuest.title, 0, { reminder: true, next: `Còn ${pend} nhiệm vụ. Hoàn thành tất cả để đạt ít nhất cấp 5.` });
      questReminderQueued = false;
      questReminderAt = Date.now();
    }
  }

  function runQuestAction(act) {
    const qModal = $('modal-quests');
    if (qModal) qModal.hidden = true;
    if (act === 'settings_profile' || act === 'settings_quote') {
      openUserSettings(true);
      return;
    }
    if (act === 'start_tips') {
      if (window.acvScreenTips) window.acvScreenTips.start('studio');
      return;
    }
    if (act === 'go_landing_3d') {
      if (window.acvPageLoad) window.acvPageLoad.navigate('/home?quest=3d');
      else window.location.href = '/home?quest=3d';
      return;
    }
    if (act === 'go_preflight') {
      document.querySelector('.nav-item[data-step="review"]')?.click();
      const det = $('scoring-model-status');
      if (det) {
        det.open = true;
        det.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      return;
    }
    if (act === 'go_import') {
      const impBtn = document.querySelector('.nav-item[data-step="import"]');
      if (impBtn) impBtn.click();
      $('sec-upload')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    if (act === 'go_review') {
      const revBtn = document.querySelector('.nav-item[data-step="review"]');
      if (revBtn && !revBtn.disabled) {
        revBtn.click();
      } else {
        document.querySelector('.nav-item[data-step="datasets"]')?.click();
      }
    }
  }

  function studioQuestRows(quests) {
    const avatar = quests.find(q => q.id === 'avatar');
    const quote = quests.find(q => q.id === 'quote');
    if (!avatar || !quote) return quests;
    const profile = {
      id: 'profile', title: 'Đổi ảnh đại diện và lưu Quote',
      desc: `Ảnh đại diện: ${avatar.done ? 'đã xong' : 'chưa đổi'} · Quote: ${quote.done ? 'đã xong' : 'chưa lưu'}`,
      exp: avatar.exp + quote.exp, icon: 'user', done: avatar.done && quote.done,
      cta_label: 'Cập nhật hồ sơ', cta_action: 'settings_profile',
    };
    return quests.filter(q => q !== quote).map(q => q === avatar ? profile : q);
  }

  function renderQuestsModal(d) {
    const hero = $('quests-hero');
    const list = $('quests-list');
    if (!hero || !list || !d) return;
    const lvl = Number(d.level || 1);
    const expTotal = Number(d.exp || 0);
    const expIn = Number(d.exp_in_level || 0);
    const expNext = Math.max(1, Number(d.exp_next || 50));
    const pct = Math.min(100, Math.max(4, Math.round((expIn / expNext) * 100)));
    const quests = studioQuestRows(d.quests || []);
    const doneCnt = quests.filter(q => q.done).length;
    const nextIndex = quests.findIndex(q => !q.done);
    const icon = window.acvIcon || (() => '');
    hero.innerHTML = `
      <div class="quests-hero-top">
        <span class="quests-lvl-pill">${icon('crown')} LV.${lvl} · ${esc(d.level_title || 'Tân binh')}</span>
        <span class="quests-exp-txt">${expIn} / ${expNext} EXP (Tổng ${expTotal} · ${doneCnt}/${quests.length} nhiệm vụ)</span>
      </div>
      <div class="quests-bar"><i style="width:${pct}%"></i></div>
      ${doneCnt < quests.length ? '<p class="acv-qtoast-next">Hoàn thành toàn bộ nhiệm vụ để đạt ít nhất cấp 5.</p>' : ''}`;
    const rows = quests.map((q, index) => {
      const next = index === nextIndex;
      const right = q.done
        ? `<span class="quest-done-tag">${icon('check')} Đã xong</span>`
        : `<button type="button" class="quest-go-btn" data-qact="${esc(q.cta_action)}">${esc(q.cta_label || 'Làm ngay')} ${icon('arrow-r')}</button>`;
      return `<li class="quest-item${q.done ? ' is-done' : ''}${next ? ' is-next' : ''}" data-quest-id="${esc(q.id)}">
        <div class="quest-left">
          <span class="quest-ico">${icon(q.icon || 'bolt')}</span>
          <div class="quest-info">
            ${next ? `<span class="quest-next-tag">${icon('target')} Nhiệm vụ tiếp theo</span>` : ''}
            <div class="quest-title"><span>${esc(q.title)}</span><span class="quest-exp-pill">+${Number(q.exp || 0)} EXP</span></div>
            <div class="quest-desc">${esc(q.desc)}</div>
          </div>
        </div>
        ${right}
      </li>`;
    }).join('');
    if (questRows === rows) return;
    const previousNext = list.querySelector('.is-next')?.dataset.questId;
    questRows = rows;
    list.innerHTML = rows;
    list.querySelectorAll('[data-qact]').forEach(btn => {
      btn.onclick = () => runQuestAction(btn.dataset.qact);
    });
    if (quests[nextIndex]?.id !== previousNext) revealNextQuest();
  }

  function revealNextQuest() {
    if ($('modal-quests')?.hidden) return;
    $('quests-list')?.querySelector('.is-next')?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'instant' });
  }

  function openQuestsModal() {
    const m = $('modal-quests');
    if (!m) return;
    if (meData && meData.authenticated) renderQuestsModal(meData);
    m.hidden = false;
    $('btn-close-quests')?.focus({ preventScroll: true });
    revealNextQuest();
    syncAuthBar();
  }

  function closeQuestsModal() {
    $('modal-quests').hidden = true;
    $('profile-btn')?.focus();
  }
  /* ---------- Announcements & First-Login Tribute Orchestration ---------- */
  let tributeTriggered = false;
  let cmsCache = null;

  async function loadCmsPublic(force = false) {
    if (window.acvTribute && window.acvTribute.fetchCms) {
      cmsCache = await window.acvTribute.fetchCms(force);
    } else {
      try { const r = await fetch('/api/cms/public', { cache: 'no-store' }); if (r.ok) cmsCache = await r.json(); } catch (_) {}
    }
    const replay = $('btn-replay-tribute');
    if (replay && cmsCache?.tribute) replay.hidden = !window.acvTribute?.available() || cmsCache.tribute.enabled === false;
    if ($('modal-notifications') && !$('modal-notifications').hidden) renderNotifications();
    updateAnnouncementBadge();
    return cmsCache || {};
  }

  function updateAnnouncementBadge() {
    const anns = (cmsCache && Array.isArray(cmsCache.announcements)) ? cmsCache.announcements : [];
    let seenIds = [];
    try { seenIds = JSON.parse(localStorage.getItem('acv_seen_anns') || '[]'); } catch (_) {}
    const seenSet = new Set(seenIds);
    const unread = anns.filter(a => !seenSet.has(a.id)).length + loginNotices.filter(a => !sessionStorage.getItem('acv_login_read_' + a.id)).length;
    const nb = $('notif-dd-badge');
    if (nb) {
      nb.textContent = unread > 99 ? '99+' : String(unread);
      nb.classList.toggle('is-empty', unread === 0);
      $('btn-open-notifs')?.setAttribute('aria-label', `Thông báo, ${unread} chưa đọc`);
    }
    const pendQ = studioQuestRows(meData?.quests || []).filter(q => !q.done).length;
    const totalTop = unread + pendQ;
    const topBadge = $('profile-notif-badge');
    if (topBadge) { topBadge.hidden = totalTop <= 0; topBadge.textContent = String(totalTop); }
  }

  function openNotifsModal() {
    const m = $('modal-notifications');
    if (!m) return;
    renderNotifications();
    m.hidden = false;
    $('btn-close-notifs')?.focus();
  }

  function renderNotifications() {
    const list = $('notifs-list');
    if (!list) return;
    const anns = (cmsCache && Array.isArray(cmsCache.announcements)) ? cmsCache.announcements : [];
    if (!anns.length && !loginNotices.length) {
      list.innerHTML = '<li class="presence-empty">Hiện chưa có thông báo hệ thống nào.</li>';
    } else {
      list.innerHTML = [...loginNotices].reverse().map(notice => `
        <li class="notif-card-item lvl-warning">
          <div class="notif-card-head"><span>Có đăng nhập mới vào tài khoản</span></div>
          <p class="notif-card-body">${window.acvLoginNoticeDetails(notice).map(([label, value]) => `${esc(label)} · ${esc(value)}`).join('<br>')}</p>
        </li>`).join('') + anns.map(a => `
        <li class="notif-card-item lvl-${esc(a.level || 'info')}">
          <div class="notif-card-head">
            <span>${esc(a.title)}</span>
            <span class="notif-card-time">${esc((a.created_at || '').slice(0, 16))}</span>
          </div>
          <p class="notif-card-body">${esc(a.body)}</p>
        </li>`).join('');
      try { localStorage.setItem('acv_seen_anns', JSON.stringify(anns.map(a => a.id))); } catch (_) {}
      for (const notice of loginNotices) sessionStorage.setItem('acv_login_read_' + notice.id, '1');
      updateAnnouncementBadge();
    }
  }

  function showStudioReplay(user) {
    const button = $('btn-replay-tribute');
    const note = $('studio-tribute-replay-note');
    if (profileActionSelected || !button || button.hidden || !note) return false;
    try {
      const key = 'acv_studio_letter_replay_hint_' + user.id;
      if (localStorage.getItem(key)) return false;
      localStorage.setItem(key, '1');
    } catch (_) {}
    setProfileDropdown(true);
    note.textContent = user.name
      ? `${user.name}, bạn có thể mở lại thư tri ân của Team A-005.`
      : 'Bạn có thể mở lại thư tri ân của Team A-005.';
    note.hidden = false;
    return true;
  }

  function requireStudioSetup(done) {
    if (!settingsModal || !openSettingsBtn) return;
    setupRequired = true;
    setupComplete = done;
    if (!settingsModal.hidden) {
      lockToSettingsForm();
      return;
    }
    setProfileDropdown(true);
    const tips = window.acvScreenTips;
    if (!tips) return openSettingsBtn.click();
    const setupGuide = meData?.user?.id === 'env'
      ? 'Mở Hồ sơ và lưu một câu Quote.'
      : 'Mở Hồ sơ, đổi ảnh đại diện và lưu một câu Quote.';
    tips.pointTo('#btn-open-settings', 'Thiết lập hồ sơ lần đầu',
      setupGuide,
      'Mở Cài đặt', null, {
        mandatory: true,
        interactiveClick: true,
        beaconLabel: 'Bấm Hồ sơ',
        onReady: pop => lockStudioSetup(openSettingsBtn, pop),
      });
  }

  async function maybeStartFirstLoginTribute(d) {
    if (tributeTriggered || !d?.authenticated || !d.user || !$('btn-screen-tips') || $('modal-first-terms')) return;
    if (d.account_type === 'user' && !d.user.terms_accepted) return;
    tributeTriggered = true;
    const user = d.user;
    const resetEp = Number(user.tips_reset_epoch || 0);
    const seenEpKey = 'acv_tips_epoch_' + (user.id || user.username || 'me');
    const firstTipsKey = 'acv_studio_tips_started_' + user.id;
    let seenEp = 0;
    let needsFirstTips = user.created_by_admin && !d.quests?.some(quest => quest.id === 'tips' && quest.done);
    try {
      seenEp = Number(localStorage.getItem(seenEpKey) || 0);
      if (needsFirstTips) needsFirstTips = localStorage.getItem(firstTipsKey) !== '1';
    } catch (_) {}
    const tipsNeedReplay = resetEp > seenEp;
    const markTipsEpoch = () => {
      if (resetEp > 0) try { localStorage.setItem(seenEpKey, String(resetEp)); } catch (_) {}
    };
    const letter = window.acvTribute;
    const [cms, visit] = await Promise.all([loadCmsPublic(), letter?.visitStatus()]);
    const config = cms?.tribute;
    if (!config) {
      tributeTriggered = false;
      return;
    }
    const viewed = user.created_by_admin ? user.studio_tribute_seen || visit?.studio_seen : user.tribute_seen || visit?.seen;
    const scope = user.created_by_admin ? 'studio' : undefined;
    const supported = config.enabled !== false && letter?.available(scope);
    const requireSetup = config.enabled !== false && config.require_setup !== false && !user.onboarding_done;
    const replayLandingLetter = supported && visit?.landing_seen && !user.created_by_admin;
    const launchTips = () => {
      markTipsEpoch();
      if (letter?.launchOptionalStudioTips(tipsNeedReplay || needsFirstTips) && needsFirstTips) {
        try { localStorage.setItem(firstTipsKey, '1'); } catch (_) {}
      }
    };

    if (supported && !viewed) {
      await letter.open({
        cms,
        scope,
        firstView: !(user.tribute_seen || user.tribute_views || visit?.viewed_before),
        userName: user.name || user.username,
        onFinished: () => {
          if (requireSetup) requireStudioSetup(launchTips);
          else launchTips();
        },
      });
      return;
    }
    if (requireSetup) {
      requireStudioSetup(() => {
        if (!(replayLandingLetter && showStudioReplay(user))) launchTips();
      });
      return;
    }
    if (viewed && replayLandingLetter && showStudioReplay(user)) return;
    if (tipsNeedReplay || (viewed && needsFirstTips)) launchTips();
  }

  function replayTribute() {
    if ($('modal-first-terms')) return;
    if ($('modal-user-settings')) $('modal-user-settings').hidden = true;
    if (window.acvTribute && window.acvTribute.open) {
      window.acvTribute.open({
        userName: (meData && meData.user && meData.user.name) || 'bạn',
        replay: true,
      });
    }
  }

  const notifications = $('modal-notifications');
  if (notifications) {
    const closeNotifs = () => {
      notifications.hidden = true;
      profBtn?.focus();
    };
    $('btn-open-notifs').addEventListener('click', openNotifsModal);
    $('btn-close-notifs').addEventListener('click', closeNotifs);
    notifications.addEventListener('click', e => { if (e.target === notifications) closeNotifs(); });
    notifications.addEventListener('keydown', e => { if (e.key === 'Escape') closeNotifs(); });
  }
  if ($('btn-replay-tribute')) $('btn-replay-tribute').addEventListener('click', replayTribute);
  if ($('btn-open-quests')) $('btn-open-quests').addEventListener('click', openQuestsModal);
  if ($('btn-close-quests')) $('btn-close-quests').addEventListener('click', closeQuestsModal);
  if ($('modal-quests')) {
    $('modal-quests').addEventListener('click', (e) => { if (e.target === $('modal-quests')) closeQuestsModal(); });
    $('modal-quests').addEventListener('keydown', (e) => { if (e.key === 'Escape') closeQuestsModal(); });
  }
  window.acvScreenTips?.bindMenu($('btn-screen-tips'), 'studio');
  if ($('btn-replay-tribute') && !window.acvTribute?.available()) $('btn-replay-tribute').hidden = true;
  window.acvOpenQuests = openQuestsModal;
  window.acvRefreshMe = () => { syncAuthBar(); syncPresence(); };

  const initialAccount = syncAuthBar();
  window.acvPageLoad?.track(initialAccount);
  syncPresence();
  if ($('btn-screen-tips')) initialAccount.then(() => {
    if (!meData?.authenticated) return;
    document.addEventListener('visibilitychange', () => { if (!document.hidden) syncAuthBar(); });
    window.acvSubscribe?.('studio', changes => {
      if (!changes || changes.has('state') || changes.has('quest') || changes.has('session_revoked')) syncAuthBar();
      if (!changes || changes.has('presence')) syncPresence();
      if (!changes || changes.has('cms')) loadCmsPublic(true);
    });
  });
})();
