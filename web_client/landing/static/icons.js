/* AutoCVAT Unified Duo-Tone Neo-Brutalist SVG Icon System (Team A-005)
   Injects one hidden SVG sprite, exposes window.acvIcon(name, cls), and
   auto-hydrates any <i data-ic="name"></i> elements in static HTML. */
(function () {
  'use strict';

  const SYMBOLS = {
    /* Navigation & Actions */
    'arrow-r': '<path d="M5 12h14" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/><polyline points="13 6 19 12 13 18" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    'arrow-l': '<path d="M19 12H5" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/><polyline points="11 6 5 12 11 18" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    'arrow-ur': '<path d="M7 17L17 7" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/><polyline points="8 7 17 7 17 16" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    'arrow-up': '<path d="M12 19V5" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/><polyline points="6 11 12 5 18 11" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    'arrow-down': '<path d="M12 5v14" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/><polyline points="6 13 12 19 18 13" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    'refresh': '<path d="M21 12a9 9 0 1 1-2.64-6.36" fill="none" stroke="#1e3a8a" stroke-width="2.2" stroke-linecap="round"/><polyline points="21 3 21 9 15 9" fill="#bfdbfe" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'reset': '<path d="M3 12a9 9 0 1 0 2.64-6.36" fill="none" stroke="#1e3a8a" stroke-width="2.2" stroke-linecap="round"/><polyline points="3 3 3 9 9 9" fill="#bfdbfe" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'download': '<path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" fill="#dbeafe" stroke="#000" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/><path d="M12 3v12" stroke="#1e3a8a" stroke-width="2.3" stroke-linecap="round"/><polyline points="7 11 12 16 17 11" fill="none" stroke="#1e3a8a" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    'save': '<path d="M5 3h11l4 4v14H4V3h1z" fill="#fef08a" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><rect x="7" y="13" width="10" height="8" fill="#fff" stroke="#000" stroke-width="1.9"/><rect x="8" y="3" width="7" height="5" fill="#93c5fd" stroke="#000" stroke-width="1.9"/>',
    'plus': '<circle cx="12" cy="12" r="9" fill="#bbf7d0" stroke="#000" stroke-width="2.1"/><path d="M12 8v8M8 12h8" stroke="#000" stroke-width="2.3" stroke-linecap="round"/>',
    'copy': '<rect x="9" y="9" width="12" height="12" rx="2" fill="#fef08a" stroke="#000" stroke-width="2.1"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" fill="#e2e8f0" stroke="#000" stroke-width="2.1"/>',

    /* Studio & Labeling */
    'folder-files': '<path d="M3 6.5h6.2L11 8.4h9v11.1H3z" fill="#fbbf24" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M12 3h4.5L20 6.5V14h-8z" fill="#dbeafe" stroke="#000" stroke-width="1.8" stroke-linejoin="round"/><path d="M4.8 11.2h16.5l-2.8 8.3H2.7z" fill="#fde68a" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'upload': '<path d="M3.5 14.5h4l1.6 2h5.8l1.6-2h4v4.3a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" fill="#93c5fd" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M12 3l5 5h-3v5h-4V8H7z" fill="#86efac" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'trash': '<path d="M5 7h14l-1.1 13H6.1z" fill="#fecaca" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M8 7V4h8v3" fill="#fde68a" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M4 7h16m-10 4v5m4-5v5" stroke="#000" stroke-width="2" stroke-linecap="round"/>',
    'upload-img': '<rect x="3" y="4" width="18" height="16" rx="2.5" fill="#fef08a" stroke="#000" stroke-width="2.1"/><circle cx="8.5" cy="9.5" r="2" fill="#fbbf24" stroke="#000" stroke-width="1.8"/><path d="M3 16l5-4.5L13 16l3-2.5L21 17v3H3z" fill="#60a5fa" stroke="#000" stroke-width="1.9" stroke-linejoin="round"/>',
    'annotation': '<rect x="3" y="3" width="18" height="18" rx="2.5" fill="#dcfce7" stroke="#000" stroke-width="2.1"/><rect x="6.5" y="6.5" width="7" height="6" rx="1" fill="#fbbf24" stroke="#000" stroke-width="1.8"/><rect x="11.5" y="11.5" width="6.5" height="6" rx="1" fill="#60a5fa" stroke="#000" stroke-width="1.8"/>',
    'cube': '<path d="m12 2.5 8.5 4.8v9.4L12 21.5l-8.5-4.8V7.3z" fill="#93c5fd" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="m12 2.5 8.5 4.8-8.5 4.9-8.5-4.9z" fill="#fef08a" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M12 12.2v9.3" stroke="#000" stroke-width="2"/>',
    'check': '<circle cx="12" cy="12" r="9.5" fill="#86efac" stroke="#000" stroke-width="2.1"/><polyline points="7.5 12.5 10.7 15.6 16.8 9" fill="none" stroke="#000" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>',
    'x-circle': '<circle cx="12" cy="12" r="9.5" fill="#fecaca" stroke="#000" stroke-width="2.1"/><path d="M9 9l6 6M15 9l-6 6" stroke="#991b1b" stroke-width="2.3" stroke-linecap="round"/>',
    'alert': '<polygon points="12 3 22 20 2 20" fill="#fde047" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><path d="M12 9v5" stroke="#000" stroke-width="2.3" stroke-linecap="round"/><circle cx="12" cy="17" r="1.2" fill="#000"/>',
    'dot-green': '<circle cx="12" cy="12" r="7" fill="#10b981" stroke="#000" stroke-width="2.2"/>',
    'dot-amber': '<circle cx="12" cy="12" r="7" fill="#f59e0b" stroke="#000" stroke-width="2.2"/>',
    'dot-red': '<circle cx="12" cy="12" r="7" fill="#ef4444" stroke="#000" stroke-width="2.2"/>',
    'box-dashed': '<rect x="4" y="4" width="16" height="16" rx="2" fill="#ede9fe" stroke="#6d28d9" stroke-width="2.2" stroke-dasharray="4 3"/>',

    /* Auth & Accounts */
    'key': '<circle cx="8" cy="15" r="5" fill="#fbbf24" stroke="#000" stroke-width="2.1"/><circle cx="7.5" cy="15" r="1.5" fill="#fff" stroke="#000" stroke-width="1.4"/><path d="M11.6 11.4L20 3M17 6l3 3M14.5 8.5l2.5 2.5" stroke="#000" stroke-width="2.2" stroke-linecap="round"/>',
    'lock': '<rect x="4" y="10" width="16" height="11" rx="2" fill="#fbbf24" stroke="#000" stroke-width="2.1"/><path d="M8 10V7a4 4 0 0 1 8 0v3" fill="none" stroke="#000" stroke-width="2.2" stroke-linecap="round"/><circle cx="12" cy="15.5" r="1.6" fill="#0f172a"/>',
    'user-plus': '<circle cx="9.5" cy="8" r="4" fill="#93c5fd" stroke="#000" stroke-width="2.1"/><path d="M3 20c0-3.3 2.9-5.5 6.5-5.5S16 16.7 16 20z" fill="#bfdbfe" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><path d="M19 8v6M16 11h6" stroke="#047857" stroke-width="2.4" stroke-linecap="round"/>',
    'user': '<circle cx="12" cy="8" r="4" fill="#93c5fd" stroke="#000" stroke-width="2.1"/><path d="M4.5 20c0-3.6 3.3-5.8 7.5-5.8s7.5 2.2 7.5 5.8z" fill="#bfdbfe" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/>',
    'users': '<circle cx="9" cy="8.5" r="3.5" fill="#fde047" stroke="#000" stroke-width="2"/><path d="M2.5 19.5c0-3 2.8-5 6.5-5s6.5 2 6.5 5z" fill="#fef08a" stroke="#000" stroke-width="2" stroke-linejoin="round"/><circle cx="16.5" cy="9" r="2.8" fill="#93c5fd" stroke="#000" stroke-width="1.9"/><path d="M16.5 14.5c2.6 0 5 1.5 5 4.5h-4.5" fill="#bfdbfe" stroke="#000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
    'crown': '<polygon points="3 18 5 7 9.5 12 12 5 14.5 12 19 7 21 18" fill="#fbbf24" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><line x1="4" y1="20.5" x2="20" y2="20.5" stroke="#000" stroke-width="2.2" stroke-linecap="round"/>',
    'edit': '<path d="M15.5 4.5l4 4L8 20H4v-4L15.5 4.5z" fill="#fdba74" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><line x1="13" y1="7" x2="17" y2="11" stroke="#000" stroke-width="2"/>',
    'eye': '<path d="M2 12s3.8-7 10-7 10 7 10 7-3.8 7-10 7S2 12 2 12z" fill="#dbeafe" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><circle cx="12" cy="12" r="3" fill="#2563eb" stroke="#000" stroke-width="1.9"/>',
    'eye-off': '<path d="M2 12s3.8-7 10-7 10 7 10 7-3.8 7-10 7S2 12 2 12z" fill="#e2e8f0" stroke="#000" stroke-width="2" stroke-linejoin="round"/><line x1="3" y1="3" x2="21" y2="21" stroke="#dc2626" stroke-width="2.3" stroke-linecap="round"/>',

    /* Admin & Tracking */
    'sliders': '<line x1="4" y1="7" x2="20" y2="7" stroke="#000" stroke-width="2.1" stroke-linecap="round"/><circle cx="9" cy="7" r="2.6" fill="#fbbf24" stroke="#000" stroke-width="2"/><line x1="4" y1="12" x2="20" y2="12" stroke="#000" stroke-width="2.1" stroke-linecap="round"/><circle cx="16" cy="12" r="2.6" fill="#60a5fa" stroke="#000" stroke-width="2"/><line x1="4" y1="17" x2="20" y2="17" stroke="#000" stroke-width="2.1" stroke-linecap="round"/><circle cx="11" cy="17" r="2.6" fill="#86efac" stroke="#000" stroke-width="2"/>',
    'phone': '<rect x="6" y="2.5" width="12" height="19" rx="2.5" fill="#bfdbfe" stroke="#000" stroke-width="2.1"/><rect x="8.5" y="5.5" width="7" height="10.5" fill="#fff" stroke="#000" stroke-width="1.5"/><circle cx="12" cy="18.5" r="1.1" fill="#000"/>',
    'devices': '<rect x="2.5" y="3.5" width="15" height="11.5" rx="2" fill="#bfdbfe" stroke="#000" stroke-width="2"/><path d="M6 19h7m-3.5-4v4" fill="none" stroke="#000" stroke-width="2" stroke-linecap="round"/><rect x="14" y="8" width="7.5" height="13" rx="1.7" fill="#fde68a" stroke="#000" stroke-width="2"/><path d="M17.2 17.5h1.1" stroke="#000" stroke-width="1.6" stroke-linecap="round"/>',
    'scroll': '<path d="M6 3h11a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z" fill="#fef3c7" stroke="#000" stroke-width="2.1"/><path d="M8 8h7M8 12h7M8 16h4" stroke="#000" stroke-width="2" stroke-linecap="round"/>',
    'quote': '<path d="M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-5 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" fill="#fef08a" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M10 9H7v4h3v-2H7m10-2h-3v4h3v-2h-3" fill="none" stroke="#000" stroke-width="1.6" stroke-linejoin="round"/>',
    'clock': '<circle cx="12" cy="12" r="9.5" fill="#fef08a" stroke="#000" stroke-width="2.1"/><polyline points="12 7 12 12 15.8 14" fill="none" stroke="#000" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    'target': '<circle cx="12" cy="12" r="9.5" fill="#fee2e2" stroke="#000" stroke-width="2.1"/><circle cx="12" cy="12" r="5.5" fill="#fde047" stroke="#000" stroke-width="1.9"/><circle cx="12" cy="12" r="2" fill="#ef4444"/>',
    'clipboard': '<rect x="5" y="4" width="14" height="17" rx="2" fill="#dbeafe" stroke="#000" stroke-width="2.1"/><rect x="8.5" y="2" width="7" height="4" rx="1" fill="#fbbf24" stroke="#000" stroke-width="1.9"/><path d="M8.5 10.5h7M8.5 14.5h5" stroke="#000" stroke-width="2" stroke-linecap="round"/>',
    'wrench': '<path d="M14.7 6.3a4.5 4.5 0 0 0-5.8 5.8l-5.3 5.3a1.8 1.8 0 0 0 2.5 2.5l5.3-5.3a4.5 4.5 0 0 0 5.8-5.8l-2.4 2.4-2.5-2.5 2.4-2.4z" fill="#fdba74" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'camera': '<path d="M3 8a2 2 0 0 1 2-2h2.5l1.5-2h6l1.5 2H19a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8z" fill="#93c5fd" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><circle cx="12" cy="13" r="3.5" fill="#fef08a" stroke="#000" stroke-width="2"/>',
    'bolt': '<polygon points="13 2 4 14 12 14 11 22 20 10 12 10 13 2" fill="#fbbf24" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'hourglass': '<path d="M6 3h12M6 21h12M7.5 3v3.5L12 11l4.5-4.5V3M7.5 21v-3.5L12 13l4.5 4.5V21" fill="#fef08a" stroke="#000" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    'bell': '<path d="M18 8a6 6 0 1 0-12 0c0 6-2.5 8-2.5 8h17S18 14 18 8z" fill="#fde047" stroke="#000" stroke-width="2.1" stroke-linejoin="round"/><path d="M9.5 19a2.5 2.5 0 0 0 5 0" fill="none" stroke="#000" stroke-width="2.1" stroke-linecap="round"/>',
    'sparkles': '<path d="M12 2.5l2 5.5 5.5 2-5.5 2-2 5.5-2-5.5-5.5-2 5.5-2 2-5.5z" fill="#fbbf24" stroke="#000" stroke-width="1.9" stroke-linejoin="round"/><path d="M18.5 15l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1 1-2.5z" fill="#93c5fd" stroke="#000" stroke-width="1.6" stroke-linejoin="round"/>',
    'book': '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v17H6.5A2.5 2.5 0 0 0 4 21.5V5.5z" fill="#fef08a" stroke="#000" stroke-width="2" stroke-linejoin="round"/><path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H12v17h5.5a2.5 2.5 0 0 1 2.5 1.5V5.5z" fill="#dbeafe" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
    'logout': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" fill="#fee2e2" stroke="#991b1b" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/><polyline points="15 17 20 12 15 7" fill="none" stroke="#991b1b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><line x1="20" y1="12" x2="9" y2="12" stroke="#991b1b" stroke-width="2.2" stroke-linecap="round"/>',

    /* Playback & Review Controls (CVAT-style crisp SVG) */
    'skip-start': '<rect x="4" y="5" width="2.8" height="14" rx="1" fill="currentColor"/><polygon points="19 5.5 9.5 12 19 18.5" fill="currentColor" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>',
    'rewind': '<polyline points="12.5 6 6.5 12 12.5 18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><polyline points="18.5 6 12.5 12 18.5 18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
    'chev-l': '<polyline points="15.5 5.5 8.5 12 15.5 18.5" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>',
    'play': '<polygon points="6.5 4.5 19.5 12 6.5 19.5" fill="currentColor" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>',
    'pause': '<rect x="6" y="4.5" width="4.2" height="15" rx="1.2" fill="currentColor"/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.2" fill="currentColor"/>',
    'chev-r': '<polyline points="8.5 5.5 15.5 12 8.5 18.5" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>',
    'chev-d': '<polyline points="5.5 8.5 12 15.5 18.5 8.5" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
    'fast-fwd': '<polyline points="5.5 6 11.5 12 5.5 18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><polyline points="11.5 6 17.5 12 11.5 18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
    'skip-end': '<polygon points="5 5.5 14.5 12 5 18.5" fill="currentColor" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/><rect x="17.2" y="5" width="2.8" height="14" rx="1" fill="currentColor"/>',
    'history': '<path d="M3.5 12a8.5 8.5 0 1 0 2.3-5.8" fill="none" stroke="#000" stroke-width="2.1" stroke-linecap="round"/><polyline points="3.5 4 3.5 8.5 8 8.5" fill="#fef08a" stroke="#000" stroke-width="1.9" stroke-linejoin="round"/><polyline points="12 7.5 12 12 15.2 13.8" fill="none" stroke="#1e3a8a" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    'filter': '<polygon points="3 4.5 21 4.5 14 12.5 14 19 10 20.5 10 12.5 3 4.5" fill="#dbeafe" stroke="#000" stroke-width="2" stroke-linejoin="round"/>',
  };

  function ensureSprite() {
    if (document.getElementById('acv-svg-sprite')) return;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.id = 'acv-svg-sprite';
    svg.setAttribute('aria-hidden', 'true');
    svg.style.display = 'none';
    svg.innerHTML = Object.keys(SYMBOLS)
      .map((k) => `<symbol id="acv-${k}" viewBox="0 0 24 24">${SYMBOLS[k]}</symbol>`)
      .join('');
    (document.body || document.documentElement).prepend(svg);
  }

  window.acvIcon = function (name, cls) {
    return `<svg class="acv-ic${cls ? ' ' + cls : ''}" aria-hidden="true"><use href="#acv-${name}"/></svg>`;
  };

  function attachPasswordToggles(root) {
    (root || document).querySelectorAll('input[type="password"]').forEach((inp) => {
      if (inp.dataset.pwReady || inp.hidden || inp.closest('.pw-wrap')) return;
      inp.dataset.pwReady = '1';
      const wrap = document.createElement('span');
      wrap.className = 'pw-wrap';
      if (inp.style.marginBottom) {
        wrap.style.marginBottom = inp.style.marginBottom;
        inp.style.marginBottom = '0';
      }
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(inp);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'pw-eye-btn';
      btn.setAttribute('aria-label', 'Hiện mật khẩu');
      btn.title = 'Hiện / ẩn mật khẩu';
      btn.innerHTML = window.acvIcon('eye');
      btn.addEventListener('click', () => {
        const show = inp.type === 'password';
        inp.type = show ? 'text' : 'password';
        btn.innerHTML = window.acvIcon(show ? 'eye-off' : 'eye');
        btn.setAttribute('aria-label', show ? 'Ẩn mật khẩu' : 'Hiện mật khẩu');
        inp.focus();
      });
      wrap.appendChild(btn);
    });
  }

  function hydrateIcons(root) {
    ensureSprite();
    (root || document).querySelectorAll('i[data-ic]').forEach((el) => {
      const name = el.getAttribute('data-ic');
      if (!name || !SYMBOLS[name]) return;
      const span = document.createElement('span');
      span.innerHTML = window.acvIcon(name, el.className);
      el.replaceWith(span.firstChild);
    });
    attachPasswordToggles(root);
  }

  window.acvHydrateIcons = hydrateIcons;

  function ensureDialogUi() {
    if (document.getElementById('acv-sys-dialog-style')) return;
    const st = document.createElement('style');
    st.id = 'acv-sys-dialog-style';
    st.textContent = `
      .acv-dlg-box{width:min(480px,calc(100% - 32px));max-height:calc(100dvh - 32px);margin:auto;background:#fff;color:#0f172a;border:2px solid #000;border-radius:6px;box-shadow:5px 5px 0 #000;padding:18px 20px;font-family:inherit}
      .acv-dlg-box[open]{display:grid;gap:14px}
      .acv-dlg-box::backdrop{background:rgba(15,23,42,.58)}
      .acv-dlg-head{display:flex;align-items:center;gap:9px;font-size:17px;font-weight:800;line-height:1.25}
      .acv-dlg-msg{font-size:14.5px;font-weight:700;color:#334155;line-height:1.55;white-space:pre-line}
      .acv-dlg-foot{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px;padding-top:10px;border-top:1.5px dashed #cbd5e1}
      .acv-dlg-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:38px;padding:6px 12px;border:2px solid #000;border-radius:4px;font:inherit;font-size:14px;font-weight:800;cursor:pointer;box-shadow:2px 2px 0 #000;background:#fff;color:#000;transition:transform .1s,box-shadow .1s,background .1s}
      .acv-dlg-btn:hover{transform:translate(-1px,-1px);box-shadow:3px 3px 0 #000;background:#fffbeb}
      .acv-dlg-btn.is-primary{background:#fbbf24;color:#000}
      .acv-dlg-btn.is-primary:hover{background:#f59e0b}
      .acv-dlg-btn.is-danger{background:#fee2e2;color:#b91c1c}
      .acv-dlg-btn.is-danger:hover{background:#fecaca}
      .acv-dlg-facts{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 12px;margin:0;padding:10px 12px;border:1px solid var(--line,#cbd5e1);border-radius:4px;background:var(--cream,#fffbeb);font-size:13px}
      .acv-dlg-facts dt{color:var(--muted,#475569);font-weight:700}
      .acv-dlg-facts dd{margin:0;overflow-wrap:anywhere;font-weight:800}
      .acv-dlg-facts mark{background:var(--yellow,#fbbf24);color:inherit;padding:1px 4px;border-radius:3px}
    `;
    document.head.appendChild(st);
  }

  function showDialog(mode, message, opts) {
    opts = opts || {};
    ensureSprite();
    ensureDialogUi();
    return new Promise((resolve) => {
      const box = document.createElement('dialog');
      box.className = 'acv-dlg-box';
      box.setAttribute('aria-label', opts.title || (mode === 'confirm' ? 'Xác nhận thao tác' : 'Thông báo'));
      const isDanger = !!opts.danger;
      const iconName = opts.icon || (isDanger ? 'alert' : (mode === 'confirm' ? 'alert' : 'check'));
      const title = opts.title || (mode === 'confirm' ? 'Xác nhận thao tác' : 'Thông báo');
      const okLabel = opts.okText || (mode === 'confirm' ? 'Xác nhận' : 'Đã hiểu');
      const cancelLabel = opts.cancelText || 'Huỷ';
      const head = document.createElement('div');
      head.className = 'acv-dlg-head';
      head.innerHTML = window.acvIcon(iconName);
      const tSpan = document.createElement('span');
      tSpan.textContent = title;
      head.appendChild(tSpan);
      const msg = document.createElement('div');
      msg.className = 'acv-dlg-msg';
      msg.textContent = String(message || '');
      const foot = document.createElement('div');
      foot.className = 'acv-dlg-foot';
      let done = false;
      function finish(val) {
        if (done) return;
        done = true;
        box.close();
        box.remove();
        resolve(val);
      }
      let cancel;
      if (mode === 'confirm') {
        cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'acv-dlg-btn';
        cancel.textContent = cancelLabel;
        cancel.onclick = () => finish(false);
        foot.appendChild(cancel);
      }
      const btnOk = document.createElement('button');
      btnOk.type = 'button';
      btnOk.className = 'acv-dlg-btn ' + (isDanger ? 'is-danger' : 'is-primary');
      btnOk.textContent = okLabel;
      btnOk.onclick = () => finish(true);
      foot.appendChild(btnOk);
      if (mode === 'confirm' && opts.alternateText) {
        const alternate = document.createElement('button');
        alternate.type = 'button';
        alternate.className = 'acv-dlg-btn is-primary';
        alternate.textContent = opts.alternateText;
        alternate.onclick = () => finish('alternate');
        foot.appendChild(alternate);
      }
      box.appendChild(head);
      box.appendChild(msg);
      if (opts.details?.length) {
        const facts = document.createElement('dl');
        facts.className = 'acv-dlg-facts';
        for (const [label, value] of opts.details) {
          const term = document.createElement('dt');
          const definition = document.createElement('dd');
          term.textContent = label;
          if (opts.highlightDetails) {
            const mark = document.createElement('mark');
            mark.textContent = value;
            definition.append(mark);
          } else definition.textContent = value;
          facts.append(term, definition);
        }
        box.appendChild(facts);
      }
      box.appendChild(foot);
      box.addEventListener('cancel', (e) => { e.preventDefault(); finish(false); });
      box.addEventListener('click', (event) => {
        if (event.target !== box) return;
        const rect = box.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom) finish(false);
      });
      box.addEventListener('close', () => finish(false));
      document.body.appendChild(box);
      box.showModal();
      (opts.safeFocus && cancel ? cancel : btnOk).focus();
    });
  }

  window.acvConfirm = (message, opts) => showDialog('confirm', message, opts);
  window.acvAlert = (message, opts) => showDialog('alert', message, opts);

  function initAll() {
    hydrateIcons(document);
    if (window.MutationObserver && document.body) {
      new MutationObserver(() => attachPasswordToggles(document)).observe(document.body, { childList: true, subtree: true });
    }
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAll);
  } else {
    initAll();
  }
})();
