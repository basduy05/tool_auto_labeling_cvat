(function () {
  const KEY = 'acv_page_transition';
  const MEME_KEY = 'acv_last_meme_idx';
  const LABELS = {
    landing: 'Trang giới thiệu',
    studio: 'AutoCVAT Studio',
    admin: 'Trang quản trị',
    login: 'Đăng nhập Studio',
  };
  const PAGES = {
    '/': 'landing',
    '/landing': 'landing',
    '/home': 'landing',
    '/m31/ace/landing': 'landing',
    '/studio': 'studio',
    '/m31/ace/app': 'studio',
    '/admin': 'admin',
    '/m31/ace/admin': 'admin',
    '/login': 'login',
    '/m31/ace/login': 'login',
  };

  const IT_MEMES = [
    'Trên máy tôi <del>lỗi đâu mà lỗi</del>:<br><mark>chạy bình thường mà...</mark>',
    'Fix xong 1 bug:<br><mark>tặng kèm ngay 3 bug mới hoàn toàn miễn phí.</mark>',
    'Đừng đụng vào <del>code cũ</del>:<br><mark>nó chạy được là nhờ phép màu.</mark>',
    'Push thẳng lên <del>dev</del> <mark>main vào chiều thứ 6</mark><br>— bộ môn thể thao mạo hiểm nhất ngành IT.',
    'AI predict <del>2 tiếng</del> <mark>2 giây</mark>,<br>còn dev debug CUDA <mark>mất cả buổi chiều.</mark>',
    'Không phải <del>bug</del>:<br><mark>là tính năng chưa kịp viết tài liệu thôi.</mark>',
    'Cà phê vào, <del>ngủ gật</del> <mark>code ra</mark><br>— định luật bảo toàn năng lượng của dev.',
    'Ctrl + F5:<br><mark>liều thuốc chữa bách bệnh của ngành Frontend.</mark>',
    'Gán nhầm <del>100 ảnh</del> <mark>1 cái box</mark>,<br>train lại model mất nguyên nửa ngày.',
    'Model đạt <mark>99% trên tập train</mark>…<br>và <del>99%</del> 12% ngoài đời thực.',
    'Hôm qua chỉ tôi và Chúa hiểu đoạn code này:<br><mark>hôm nay chỉ còn Chúa.</mark>',
    'Tạm thời dùng <del>clean code</del> <mark>if-else</mark>,<br>mai mình viết lại cho đẹp (lời nói dối kinh điển).',
    'Đọc log lỗi? <del>Có chứ</del><br><mark>Không, đoán mò sửa 5 lần trước đã.</mark>',
    'Ctrl + C và Ctrl + V:<br><mark>hai phím tắt gánh cả ngành công nghệ.</mark>',
    'Mở git blame để tìm thủ phạm.<br><mark>Thủ phạm là mình của ba tháng trước.</mark>',
    'Tưởng mất dữ liệu rồi.<br><mark>Hoá ra mình đang nhìn nhầm database.</mark>',
    'Docker báo đang chạy.<br><mark>Quên mất mình chưa mở cổng.</mark>',
    'Sửa đúng một dấu cách trong YAML.<br><mark>Pipeline bỗng dưng tha thứ cho tôi.</mark>',
    'Dev hỏi API trả gì.<br><mark>API trả về một trang HTML rất tự tin.</mark>',
    'Frontend căn giữa một nút.<br><mark>Ba lớp div xin tham gia cuộc họp.</mark>',
    'Chờ CI xanh để đi ngủ.<br><mark>CI cũng đang chờ có runner.</mark>',
    'Máy chủ báo còn 1 GB.<br><mark>File log nghe xong viết thêm 2 GB.</mark>',
    'Viết test cho ca hiếm gặp.<br><mark>Sáng hôm sau ca hiếm tự tới chào.</mark>',
    'Bấm Undo với tất cả niềm tin.<br><mark>Nhớ ra mình đang gõ trong terminal.</mark>',
    'Fix xong lỗi, vào lại thấy y nguyên.<br><mark>Cache vẫn trung thành với bản cũ.</mark>',
    'Đặt tên file là final_v2.<br><mark>Vẫn có ngày gặp final_v2_chốt_thật.</mark>',
    'Chờ GPU rảnh để chấm ảnh.<br><mark>CPU vừa uống hết ly cà phê.</mark>',
    'Model nhận ra mọi chiếc xe.<br><mark>Trừ chiếc xe đứng ngay trước camera.</mark>',
    'Mở CVAT để sửa nốt một nhãn.<br><mark>Hai mươi ảnh sau vẫn đang sửa nốt.</mark>',
    'Dùng dữ liệu thật để demo.<br><mark>Demo lập tức tìm ra ca chưa ai nghĩ tới.</mark>',
  ];

  const QUOTE_SVG = '<svg class="acv-quote-ic" viewBox="0 0 24 18" fill="#fbbf24" stroke="#000" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M2 16V9.5C2 4.8 4.8 2 9.5 2v3.2C7.2 5.4 6.2 6.8 6.2 9H10v7H2zm12 0V9.5C14 4.8 16.8 2 21.5 2v3.2c-2.3.2-3.3 1.6-3.3 3.8H22v7h-8z"/></svg>';

  const EGG_SVG = `<div class="acv-egg-art" aria-hidden="true">
    <svg class="acv-egg-svg" viewBox="0 0 260 190">
      <ellipse cx="118" cy="166" rx="46" ry="10" fill="rgba(15,23,42,.18)"/>
      <g class="acv-egg-boom">
        <polygon points="118,44 128,74 162,56 144,86 176,94 144,108 160,136 128,118 118,148 106,118 74,136 92,108 60,94 92,86 74,56 106,74" fill="#fbbf24" stroke="#000" stroke-width="3" stroke-linejoin="round"/>
        <text x="118" y="102" text-anchor="middle" font-family="Manrope, sans-serif" font-weight="800" font-size="18" fill="#0f172a">CRACK!</text>
      </g>
      <g class="acv-egg-bot">
        <path d="M74 114 L92 104 L106 118 L120 102 L134 118 L148 104 L162 114 C162 144 144 162 118 162 C92 162 74 144 74 114 Z" fill="#fef3c7" stroke="#000" stroke-width="4" stroke-linejoin="round"/>
      </g>
      <g class="acv-egg-top">
        <path d="M118 44 C92 44 74 84 74 114 L92 104 L106 118 L120 102 L134 118 L148 104 L162 114 C162 84 144 44 118 44 Z" fill="#fffbeb" stroke="#000" stroke-width="4" stroke-linejoin="round"/>
        <polygon points="112,72 115,80 124,80 117,85 119,93 112,88 105,93 107,85 100,80 109,80" fill="#fbbf24" stroke="#000" stroke-width="2" stroke-linejoin="round"/>
        <path class="acv-crack-1" d="M118 52 L112 66 L121 74" fill="none" stroke="#000" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
        <path class="acv-crack-2" d="M142 74 L132 84 L138 96 L128 104" fill="none" stroke="#000" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
      <g class="acv-egg-shards">
        <polygon points="62,78 72,72 74,84" fill="#fbbf24" stroke="#000" stroke-width="2.5"/>
        <polygon points="168,72 180,68 176,82" fill="#fffbeb" stroke="#000" stroke-width="2.5"/>
        <circle cx="80" cy="54" r="5" fill="#ef4444" stroke="#000" stroke-width="2"/>
        <circle cx="164" cy="48" r="4.5" fill="#22c55e" stroke="#000" stroke-width="2"/>
      </g>
      <g class="acv-hammer">
        <rect x="172" y="72" width="14" height="72" rx="4" fill="#d97706" stroke="#000" stroke-width="3.5"/>
        <rect x="150" y="42" width="58" height="32" rx="6" fill="#0f172a" stroke="#000" stroke-width="3.5"/>
        <rect x="150" y="42" width="16" height="32" rx="4" fill="#fbbf24" stroke="#000" stroke-width="3.5"/>
        <rect x="192" y="42" width="16" height="32" rx="4" fill="#fbbf24" stroke="#000" stroke-width="3.5"/>
      </g>
    </svg>
  </div>`;

  const RUNNERS_HTML = `<div class="acv-bar-section" aria-hidden="true">
    <div class="acv-runners">
      <div class="acv-runner-pack">
        <div class="mascot m-bot m-man">
          <i class="m-ant"></i>
          <span class="m-body"><i class="m-eye l"></i><i class="m-eye r"></i></span>
          <i class="m-leg l"></i><i class="m-leg r"></i>
        </div>
        <div class="mascot m-bot m-hy">
          <i class="m-ant"></i>
          <span class="m-body"><i class="m-eye l"></i><i class="m-eye r"></i></span>
          <i class="m-leg l"></i><i class="m-leg r"></i>
        </div>
        <div class="mascot m-bot m-full">
          <i class="m-ant"></i>
          <span class="m-body"><i class="m-eye l"></i><i class="m-eye r"></i></span>
          <i class="m-leg l"></i><i class="m-leg r"></i>
        </div>
        <div class="mascot m-shroom">
          <span class="m-cap"><i></i><i></i></span>
          <span class="m-stem"><i class="m-eye l"></i><i class="m-eye r"></i></span>
        </div>
      </div>
    </div>
    <div class="acv-intro-bar"><i></i></div>
    <div class="acv-transition-pct">0%</div>
  </div>`;

  const pageFor = (path) => PAGES[path.replace(/\/+$/, '') || '/'];
  const current = pageFor(location.pathname);
  const pending = [];
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  let intent = null;
  let overlay = null;
  let outgoingTimer = null;
  let readinessTimer = null;
  let rafId = 0;
  let progress = 0; // 0..1
  let dataReady = false;
  let finishing = false;

  try {
    intent = JSON.parse(sessionStorage.getItem(KEY) || 'null');
    sessionStorage.removeItem(KEY);
  } catch (_) {}

  const entering = Boolean(
    intent &&
    Date.now() - intent.at < 45000 &&
    (intent.page === current || (intent.page === 'studio' && current === 'login'))
  );

  function renderProgress(p01) {
    progress = Math.max(0, Math.min(1, p01));
    if (!overlay) return;
    const pct = Math.round(progress * 100);
    const fill = overlay.querySelector('.acv-intro-bar > i');
    const lbl = overlay.querySelector('.acv-transition-pct');
    const runners = overlay.querySelector('.acv-runners');
    const pack = overlay.querySelector('.acv-runner-pack');
    if (fill) fill.style.width = pct + '%';
    if (lbl) lbl.textContent = pct + '%';
    if (runners && pack) {
      const trackW = Math.max(80, runners.clientWidth - pack.offsetWidth);
      pack.style.transform = `translate3d(${(progress * trackW).toFixed(1)}px, 0, 0)`;
    }
    overlay.classList.toggle('crack-1', pct >= 35);
    overlay.classList.toggle('crack-2', pct >= 70);
  }

  // Chạy liên tục ~3.1 giây từ 0% -> 100% kèm 2 vùng chậm nhẹ (26-31% và 64-70%) cho cảm giác tải thật
  function startProgressLoop(fromPct01, allowFinish) {
    cancelAnimationFrame(rafId);
    renderProgress(fromPct01);
    let lastT = performance.now();
    let lastSave = 0;
    function tick(t) {
      if (!overlay || finishing || overlay.dataset.phase === 'error' || overlay.dataset.phase === 'leaving') return;
      const dt = Math.min(0.06, (t - lastT) / 1000);
      lastT = t;
      // Tốc độ nền ~3.1s đầy thanh; giảm tốc nhẹ ở 2 mốc chững tự nhiên
      let speed = 1 / 3.1;
      if (progress > 0.25 && progress < 0.31) speed *= 0.28;
      else if (progress > 0.63 && progress < 0.70) speed *= 0.25;
      else if (progress >= 0.88 && !(allowFinish && dataReady)) speed *= 0.08;

      const cap = (allowFinish && dataReady) ? 1.0 : 0.93;
      const next = Math.min(cap, progress + dt * speed);
      renderProgress(next);

      if (!allowFinish && t - lastSave > 140) {
        lastSave = t;
        try {
          const cur = JSON.parse(sessionStorage.getItem(KEY) || 'null');
          if (cur) { cur.pct = Math.round(next * 100); sessionStorage.setItem(KEY, JSON.stringify(cur)); }
        } catch (_) {}
      }

      if (allowFinish && dataReady && next >= 1.0) {
        finishing = true;
        close();
        return;
      }
      rafId = requestAnimationFrame(tick);
    }
    rafId = requestAnimationFrame(tick);
  }

  function pickMeme() {
    let prev = -1;
    try { prev = parseInt(sessionStorage.getItem(MEME_KEY) || '-1', 10); } catch (_) {}
    let idx = Math.floor(Math.random() * IT_MEMES.length);
    if (idx === prev && IT_MEMES.length > 1) idx = (idx + 1) % IT_MEMES.length;
    try { sessionStorage.setItem(MEME_KEY, String(idx)); } catch (_) {}
    return IT_MEMES[idx];
  }

  function remember(page, meme, at, pct) {
    try {
      sessionStorage.setItem(KEY, JSON.stringify({ page, meme, at, pct: pct || 0 }));
    } catch (_) {}
  }

  function show(page, phase, meme) {
    const mountTarget = document.body || document.documentElement;
    if (!mountTarget) return;
    const htmlMeme = meme || pickMeme();
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.className = 'acv-page-transition';
      overlay.innerHTML = `<div class="acv-transition-shell" aria-label="AutoCVAT">
        ${EGG_SVG}
        <span class="acv-transition-pill" role="status"></span>
        <div class="acv-transition-quote">
          ${QUOTE_SVG}
          <span class="acv-quote-text"></span>
        </div>
        ${RUNNERS_HTML}
        <div class="acv-transition-actions" hidden>
          <button type="button" data-retry>Thử lại</button>
          <button type="button" data-back>Quay lại</button>
        </div>
      </div>`;
      overlay.querySelector('[data-retry]').onclick = () => {
        remember(current, pickMeme(), Date.now(), 0);
        location.reload();
      };
      overlay.querySelector('[data-back]').onclick = () => {
        history.back();
        close(true);
      };
      mountTarget.appendChild(overlay);
    } else if (document.body && overlay.parentNode !== document.body) {
      document.body.appendChild(overlay);
    }
    overlay.dataset.phase = phase;
    overlay.querySelector('[role="status"]').textContent = 'Đang mở ' + (LABELS[page] || 'AutoCVAT') + '…';
    overlay.querySelector('.acv-quote-text').innerHTML = htmlMeme;
    overlay.querySelector('.acv-transition-actions').hidden = true;
  }

  function close(immediately = false) {
    clearTimeout(outgoingTimer);
    clearTimeout(readinessTimer);
    cancelAnimationFrame(rafId);
    if (!overlay) return;
    const previous = overlay;
    overlay = null;
    if (reduce || immediately) {
      previous.remove();
      return;
    }
    const fill = previous.querySelector('.acv-intro-bar > i');
    const lbl = previous.querySelector('.acv-transition-pct');
    if (fill) fill.style.width = '100%';
    if (lbl) lbl.textContent = '100%';
    previous.classList.add('crack-1', 'crack-2', 'is-smash');
    setTimeout(() => {
      previous.dataset.phase = 'leaving';
      setTimeout(() => previous.remove(), 540);
    }, 580);
  }

  function start(page) {
    const meme = pickMeme();
    const now = Date.now();
    remember(page, meme, now, 4);
    show(page, reduce ? 'outgoing' : 'entering-out', meme);
    if (!reduce) {
      requestAnimationFrame(() => {
        if (overlay && overlay.dataset.phase === 'entering-out') overlay.dataset.phase = 'outgoing';
      });
      startProgressLoop(0.02, false);
    } else {
      renderProgress(1);
    }
    clearTimeout(outgoingTimer);
    outgoingTimer = setTimeout(() => {
      try { sessionStorage.removeItem(KEY); } catch (_) {}
      close(true);
    }, 6000);
  }

  window.acvPageLoad = {
    entering,
    async requestLogout(key) {
      show(current, 'busy');
      overlay.querySelector('[role="status"]').textContent = 'Đang đăng xuất…';
      overlay.tabIndex = -1;
      overlay.addEventListener('keydown', (event) => {
        if (event.key === 'Tab') event.preventDefault();
      });
      overlay.focus();
      try {
        const response = await fetch('/api/logout', {
          method: 'POST',
          headers: key ? { 'X-Admin-Key': key } : {},
          signal: AbortSignal.timeout(10000),
        });
        if (!response.ok) throw new Error('Logout failed: HTTP ' + response.status);
      } finally {
        close(true);
      }
    },
    randomMemeQuote() {
      return pickMeme().replace(/<br>/g, '\n').replace(/<\/?(?:del|mark)>/g, '');
    },
    track(promise) {
      if (entering) pending.push(Promise.resolve(promise).catch(() => false));
    },
    navigate(path) {
      const url = new URL(path, location.href);
      const page = url.origin === location.origin && pageFor(url.pathname);
      if (page) start(page);
      location.assign(url.href);
    },
  };

  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.('a[href]');
    if (!link || (link.target && link.target !== '_self') || link.hasAttribute('download')) return;
    const url = new URL(link.href, location.href);
    const page = pageFor(url.pathname);
    if (url.origin !== location.origin || !page || page === current) return;
    start(page);
  });

  window.addEventListener('pageshow', (e) => {
    if (e.persisted) close(true);
  });

  if (!entering) return;

  function fail() {
    cancelAnimationFrame(rafId);
    if (!overlay || overlay.dataset.phase !== 'incoming') return;
    overlay.dataset.phase = 'error';
    overlay.querySelector('[role="status"]').textContent = 'Trang chưa tải xong';
    overlay.querySelector('.acv-quote-text').textContent = 'Có vẻ kết nối hơi chậm. Bấm Thử lại để tải lại trang nhé!';
    overlay.querySelector('.acv-transition-actions').hidden = false;
    overlay.querySelector('[data-retry]').focus();
  }

  function showIncoming() {
    show(current, 'incoming', intent.meme);
    if (reduce) {
      renderProgress(1);
    } else {
      const startP = Math.max(0.06, Math.min(0.45, Number(intent.pct || 8) / 100));
      startProgressLoop(startP, true);
    }
    clearTimeout(readinessTimer);
    readinessTimer = setTimeout(fail, 15000);
  }

  showIncoming();

  document.addEventListener('DOMContentLoaded', async () => {
    if (overlay && document.body && overlay.parentNode !== document.body) {
      document.body.appendChild(overlay);
    } else if (!overlay) {
      showIncoming();
    }
    const results = await Promise.all([document.fonts?.ready, ...pending]);
    if (pending.length && results.includes(false)) return fail();
    dataReady = true;
    if (reduce) close(true);
  }, { once: true });
})();
