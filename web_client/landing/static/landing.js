/* M31 landing — reveal, counters, QR state machine & countdowns */
(function () {
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const qrEntry = ['scan', 'qr'].includes(new URLSearchParams(location.search).get('from'));
  let cmsReady = window.acvTribute?.fetchCms(false) || Promise.resolve(null);
  const LETTER_SEEN = 'acv_landing_tribute_seen';
  const letterBtn = $('btn-landing-tribute');
  const letterMenu = $('landing-tribute-menu');
  const letterOptions = $('landing-tribute-options');
  const letterAvailable = window.acvTribute?.available();
  const mobileQrIntro = qrEntry && letterAvailable === false;
  const letterVisit = letterAvailable ? window.acvTribute.visitStatus() : Promise.resolve(null);
  let remindAboutLetter = false;
  let openedHere = false;

  function landingLetterSeen(visit) {
    if (openedHere || visit?.seen) return true;
    if (visit?.viewer) return false;
    try { return localStorage.getItem(LETTER_SEEN) === '1'; } catch { return false; }
  }

  function rememberLetter(visit) {
    openedHere = true;
    if (visit?.viewer) return;
    try { localStorage.setItem(LETTER_SEEN, '1'); } catch {}
  }

  function openLandingLetter(cms, visit, { replay = false, onFinished } = {}) {
    return window.acvTribute.open({
      scope: 'landing', cms, replay, firstView: !replay && !visit?.viewed_before,
      userName: visit?.viewer?.name, onStarted: () => rememberLetter(visit),
      onFinished: () => {
        onFinished?.();
        landingIntroDone.then(() => {
          if (replay) return showLandingTipsReminder();
          const tips = window.acvScreenTips;
          if (tips && !tips.isActive() && !$('modal-tribute')) tips.start('landing');
        });
      },
    });
  }

  function setLetterMenu(open) {
    letterOptions.hidden = !open;
    letterBtn.setAttribute('aria-expanded', String(open));
    if (open) placeLetterMenu();
  }

  function placeLetterMenu() {
    if (letterOptions.hidden) return;
    letterOptions.style.translate = '';
    const box = letterOptions.getBoundingClientRect();
    const shift = Math.max(0, 8 - box.left) - Math.max(0, box.right + 8 - window.innerWidth);
    if (shift) letterOptions.style.translate = `calc(-50% + ${shift}px)`;
  }

  function syncLandingCms(force = false) {
    if (force && window.acvTribute) cmsReady = window.acvTribute.fetchCms(true);
    const request = cmsReady;
    request.then(cms => {
      if (request !== cmsReady || !letterAvailable || !letterMenu) return;
      letterMenu.hidden = !cms?.tribute || cms.tribute.enabled === false;
      if (letterMenu.hidden) setLetterMenu(false);
    });
  }
  syncLandingCms();

  if (letterAvailable && letterMenu) {
    letterVisit.then(visit => {
      const name = visit?.viewer?.name;
      if (name) $('landing-tribute-note').textContent = `${name}, bạn có thể mở lại thư tri ân của Team A-005.`;
    });
    window.addEventListener('resize', placeLetterMenu);
    letterBtn.addEventListener('click', () => setLetterMenu(letterOptions.hidden));
    $('btn-open-landing-letter').addEventListener('click', async () => {
      setLetterMenu(false);
      const [cms, visit] = await Promise.all([cmsReady, letterVisit]);
      if (!cms?.tribute || cms.tribute.enabled === false) return;
      window.acvScreenTips?.stop();
      openLandingLetter(cms, visit, { replay: landingLetterSeen(visit) });
    });
    document.addEventListener('click', (event) => { if (!letterMenu.contains(event.target)) setLetterMenu(false); });
    letterMenu.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !letterOptions.hidden) { setLetterMenu(false); letterBtn.focus(); }
    });
  }

  async function showFirstLandingLetter() {
    if (!letterAvailable) return;
    const [cms, visit] = await Promise.all([cmsReady, letterVisit]);
    if (!cms?.tribute || cms.tribute.enabled === false) return;
    if (landingLetterSeen(visit)) {
      remindAboutLetter = true;
      return;
    }
    await new Promise((done) => {
      openLandingLetter(cms, visit, { onFinished: done }).then((opened) => {
        if (!opened) done();
      }, done);
    });
  }

  /* ---------- Haptic engine dùng chung (Android vibrate + iOS 17.4+ Taptic 2 công tắc độc lập) ---------- */
  const HAPTIC = (window.__m31Haptic = (() => {
    const mkLbl = (id) => {
      if (!$(id)) return null;
      const l = document.createElement('label');
      l.setAttribute('for', id);
      l.setAttribute('aria-hidden', 'true');
      l.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0.001;pointer-events:none;z-index:-1';
      document.body.appendChild(l);
      return l;
    };
    const lbl1 = mkLbl('ios-haptic-sw');
    const lbl2 = mkLbl('ios-haptic-sw2');
    let lastAt = 0;

    function fireIos(strong) {
      try { if (lbl1) lbl1.click(); } catch {}
      if (strong) { try { if (lbl2) lbl2.click(); } catch {} }
    }
    function trigger(androidPat, strong, minGap = 45) {
      const now = performance.now();
      if (now - lastAt < minGap) return;
      lastAt = now;
      try { if (navigator.vibrate && navigator.vibrate(androidPat)) return; } catch {}
      fireIos(strong);
    }
    return {
      light()  { trigger(45, false, 40); },
      medium() { trigger(90, true, 55); },
      heavy()  { trigger([120, 45, 180], true, 80); },
      // Khi người dùng đã chạm trực tiếp vào label của sw1 (màn hình loading), chỉ kích thêm sw2 độc lập để không tự huỷ sw1
      iosSecond() {
        try { if (navigator.vibrate) return; } catch {}
        try { if (lbl2) lbl2.click(); } catch {}
      },
    };
  })());

  // Phản hồi rung nhẹ cho mọi nút bấm chính trên trang
  document.addEventListener('click', (e) => {
    if (e.target.closest('#intro-haptic-layer')) return;
    const b = e.target.closest('.btn, .arch-tab, .game-sfx-btn, .spoiler-hit, .g-label, .sys-node, .member, .intro-skip');
    if (b) HAPTIC.medium();
  }, { passive: true });
  const TEL = (window.__m31Telemetry = {
    t0: performance.now(), maxScroll: 0, eggTaps: 0, qrReveal: false,
    used3d: false, fps3d: 0, tabs: new Set(), clicks: [], err: '', lcp: 0, cls: 0,
    flushNow: null,
  });
  function trackClick(label, immediate) {
    if (!label) return;
    const clean = String(label).trim().slice(0, 28);
    if (clean && TEL.clicks[TEL.clicks.length - 1] !== clean) {
      TEL.clicks.push(clean);
      if (TEL.clicks.length > 8) TEL.clicks.shift();
    }
    if (immediate && TEL.flushNow) TEL.flushNow();
  }
  window.addEventListener('error', (e) => {
    if (!TEL.err && e && e.message) TEL.err = String(e.message).slice(0, 90);
  });

  /* ---------- Crack The Egg intro preloader (loading + chạm trứng đập nhanh + búa đập vỡ) ---------- */
  function startLandingIntro(done, returningQrVisitor) {
    const splash = $('intro-splash');
    if (!splash) { done(); return; }
    const choices = $('intro-choices');
    function showQrChoices() {
      splash.classList.add('is-qr-entry');
      splash.setAttribute('aria-label', 'Điều hướng AutoCVAT Studio');
      choices.hidden = false;
      const dismiss = () => { splash.remove(); done(); };
      const showSection = (id) => {
        dismiss();
        $(id)?.scrollIntoView({ behavior: reduce ? 'instant' : 'smooth' });
      };
      $('intro-skip').hidden = true;
      $('choice-info').addEventListener('click', () => {
        trackClick('Chọn:Thông tin dự án', true);
        dismiss();
      });
      $('choice-game').addEventListener('click', () => {
        trackClick('Chọn:Mô phỏng 3D', true);
        showSection('arch');
      });
      const repoBtn = $('choice-repo');
      if (choices.dataset.repo) {
        repoBtn.href = choices.dataset.repo;
        repoBtn.target = '_blank';
        repoBtn.rel = 'noopener';
        repoBtn.addEventListener('click', () => trackClick('Chọn:Mã nguồn GitHub', true));
      } else {
        repoBtn.lastChild.textContent = ' Xem mã nguồn (Quét QR)';
        repoBtn.addEventListener('click', (event) => {
          event.preventDefault();
          trackClick('Chọn:QR mã nguồn', true);
          showSection('qr');
        });
      }
    }

    function finishIntro() {
      if (qrEntry && choices) splash.style.display = 'none';
      else splash.remove();
      showFirstLandingLetter().finally(() => {
        if (qrEntry && choices) {
          splash.classList.remove('is-done');
          splash.style.removeProperty('display');
          showQrChoices();
        } else {
          done();
        }
      });
    }

    if (qrEntry && choices && !mobileQrIntro && (!letterAvailable || returningQrVisitor)) {
      remindAboutLetter = letterAvailable;
      return showQrChoices();
    }
    if (window.acvPageLoad?.entering) {
      splash.style.display = 'none';
      document.addEventListener('DOMContentLoaded', () => {
        const transition = document.querySelector('.acv-page-transition');
        if (!transition) return finishIntro();
        const observer = new MutationObserver(() => {
          if (transition.isConnected) return;
          observer.disconnect();
          finishIntro();
        });
        observer.observe(document.body, { childList: true });
      }, { once: true });
      return;
    }
    const navEntry = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
    const isReload = (navEntry && navEntry.type === 'reload') || (performance.navigation && performance.navigation.type === 1);
    let introSeen = false;
    try { introSeen = sessionStorage.getItem('acq_intro_seen') === '1'; } catch (_) {}
    if (!mobileQrIntro && (reduce || (!isReload && introSeen))) return finishIntro();
    try { sessionStorage.setItem('acq_intro_seen', '1'); } catch (_) {}
    const fill = $('intro-fill'), pct = $('intro-pct'), msg = $('intro-msg');
    const runners = $('intro-runners'), pack = $('runner-pack');
    const eggHit = $('intro-egg-hit'), tapFx = $('intro-tap-fx'), tapHint = $('intro-tap-hint');
    let closed = false, smashed = false, progress = 0, taps = 0, lastT = performance.now();

    // Âm thanh gõ trứng nhẹ (chỉ phát khi người dùng chủ động chạm)
    let actx = null;
    function knockSfx(big) {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        if (!actx) actx = new AC();
        if (actx.state === 'suspended') actx.resume();
        const t = actx.currentTime;
        const o = actx.createOscillator(), g = actx.createGain();
        o.type = big ? 'sawtooth' : 'triangle';
        o.frequency.setValueAtTime(big ? 220 : 420 + Math.min(260, taps * 28), t);
        o.frequency.exponentialRampToValueAtTime(big ? 70 : 180, t + (big ? 0.22 : 0.08));
        g.gain.setValueAtTime(0.0001, t);
        g.gain.linearRampToValueAtTime(big ? 0.16 : 0.12, t + 0.008);
        g.gain.exponentialRampToValueAtTime(0.0001, t + (big ? 0.24 : 0.09));
        o.connect(g); g.connect(actx.destination);
        o.start(t); o.stop(t + (big ? 0.26 : 0.1));
      } catch { /* bỏ qua */ }
    }

    function close() {
      if (closed) return;
      closed = true;
      if (mobileQrIntro && choices) return showQrChoices();
      splash.classList.add('is-done');
      setTimeout(finishIntro, reduce ? 0 : 400);
    }
    const skip = $('intro-skip');
    if (skip) skip.addEventListener('click', () => { trackClick('Bỏ qua intro', true); close(); });

    const ic = (name) => `<svg class="ic"><use href="#ic-${name}"/></svg>`;
    const POP_WORDS = ['+12%!', 'BỘP!', 'NỨT RỒI!', 'NHANH NỮA!', '+12%!'];
    function tapEgg() {
      if (closed || smashed) return;
      taps++;
      TEL.eggTaps = taps;
      progress = Math.min(1, progress + 0.12);
      // Android rung mạnh; iPhone đã kích sw1 qua label trực tiếp, kích thêm sw2 độc lập để tăng cảm giác rung
      try { if (navigator.vibrate) navigator.vibrate(progress >= 0.7 ? 120 : 90); } catch {}
      HAPTIC.iosSecond();
      knockSfx(false);
      if (eggHit) {
        eggHit.classList.remove('is-tap');
        void eggHit.offsetWidth;
        eggHit.classList.add('is-tap');
      }
      const stage = $('intro-stage');
      if (stage) {
        stage.classList.remove('is-bump');
        void stage.offsetWidth;
        stage.classList.add('is-bump');
      }
      if (tapFx) {
        const el = document.createElement('span');
        el.className = 'tap-pop';
        el.textContent = POP_WORDS[taps % POP_WORDS.length];
        el.style.setProperty('--dx', ((Math.random() - 0.5) * 60).toFixed(0) + 'px');
        el.style.setProperty('--rot', ((Math.random() - 0.5) * 20).toFixed(0) + 'deg');
        tapFx.appendChild(el);
        setTimeout(() => el.remove(), 580);
      }
      if (tapHint) tapHint.innerHTML = `${ic('hammer')} Đã gõ ${taps} lần — tiếp tục bấm để đập nhanh!`;
    }
    const hapticLayer = $('intro-haptic-layer');
    if (hapticLayer) {
      hapticLayer.addEventListener('click', () => { tapEgg(); });
    } else if (splash) {
      splash.style.touchAction = 'manipulation';
      splash.addEventListener('click', (e) => {
        if (smashed || closed) return;
        if (e.target.closest('#intro-skip, #intro-choices')) return;
        tapEgg();
      });
    }
    if (eggHit) {
      eggHit.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); tapEgg(); } });
    }

    // Tự động nạp chậm (~5.6 giây) để người dùng có thể bấm tương tác tăng tốc
    const passiveSpeed = 1 / 5.6;
    function step(t) {
      if (closed || smashed) return;
      const dt = Math.min(0.08, (t - lastT) / 1000);
      lastT = t;
      progress = Math.min(1, progress + dt * passiveSpeed);
      const p = Math.round(progress * 100);
      if (fill) fill.style.width = p + '%';
      if (pct) pct.textContent = p + '%';
      splash.classList.toggle('crack-1', p >= 35);
      splash.classList.toggle('crack-2', p >= 70);
      if (runners && pack) {
        const trackW = Math.max(120, runners.clientWidth - pack.offsetWidth);
        pack.style.transform = `translate3d(${(progress * trackW).toFixed(1)}px, 0, 0)`;
      }
      if (msg) {
        if (p < 30) msg.textContent = 'Đang nạp M31 Engine…';
        else if (p < 65) msg.textContent = 'Khởi động AutoCVAT Studio + PAL v2.23…';
        else if (p < 95) msg.textContent = 'Đuổi bắt frame lỗi…';
        else msg.innerHTML = `Sẵn sàng đập trứng! ${ic('hammer')}`;
      }
      if (progress < 1) {
        requestAnimationFrame(step);
      } else {
        smashed = true;
        if (taps > 0) { knockSfx(true); HAPTIC.heavy(); }
        if (msg) msg.innerHTML = `${ic('sparkles')} CRACK THE EGG!`;
        splash.classList.add('is-smash');

        setTimeout(close, mobileQrIntro && reduce ? 0 : 1000);
      }
    }
    requestAnimationFrame(step);
  }
  const landingIntroDone = qrEntry && letterAvailable
    ? letterVisit.then(visit => new Promise(done => startLandingIntro(done, landingLetterSeen(visit))))
    : new Promise(done => startLandingIntro(done, false));
  landingIntroDone.then(async () => {
    if (!remindAboutLetter || letterMenu.hidden) return;
    const visit = await letterVisit;
    try {
      const key = visit?.viewer?.username ? 'acv_landing_letter_replay_hint_' + visit.viewer.username : 'acv_landing_letter_replay_hint';
      if (localStorage.getItem(key)) return;
      localStorage.setItem(key, '1');
      setLetterMenu(true);
    } catch (_) {}
  });

  const studioNotice = $('home-studio-notice');
  function suggestDesktopStudio() {
    if (studioNotice && !studioNotice.open) studioNotice.showModal();
  }
  document.querySelectorAll('.studio-nav-btn').forEach(link => {
    link.addEventListener('click', event => {
      if (!matchMedia('(max-width: 860px) and (pointer: coarse) and (hover: none)').matches) return;
      event.preventDefault();
      suggestDesktopStudio();
    });
  });
  if (new URLSearchParams(location.search).get('studio') === 'desktop') landingIntroDone.then(suggestDesktopStudio);

  /* ---------- luôn cuộn về đầu trang khi load lại ---------- */
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
  function scrollToTopNow() {
    try { window.scrollTo({ top: 0, left: 0, behavior: 'instant' }); }
    catch { window.scrollTo(0, 0); }
  }
  if (!qrEntry) {
    scrollToTopNow();
    addEventListener('load', () => requestAnimationFrame(scrollToTopNow));
    addEventListener('pageshow', (e) => { if (e.persisted) scrollToTopNow(); });
  }

  /* ---------- scroll: progress bar + sticky topbar + scrollspy ---------- */
  const topbar = document.querySelector('.topbar');
  const navLinks = [...document.querySelectorAll('.topbar .nav a[data-nav]')];
  const spySections = ['story', 'problem', 'arch', 'team'].map((id) => ({ id, el: $(id) })).filter((s) => s.el);

  function setActiveNav(key) {
    navLinks.forEach((a) => {
      const on = a.dataset.nav === key;
      a.classList.toggle('is-active', on);
      if (on) a.setAttribute('aria-current', 'location');
      else a.removeAttribute('aria-current');
    });
  }

  function updateScrollSpy() {
    const y = window.scrollY || document.documentElement.scrollTop;
    const h = document.documentElement;
    const offset = (topbar ? topbar.offsetHeight : 76) + 70;
    let active = 'qr';
    if (y + window.innerHeight >= h.scrollHeight - 40) {
      active = 'team';
    } else {
      for (const s of spySections) {
        const top = s.el.getBoundingClientRect().top + y;
        if (y + offset >= top) active = s.id;
      }
    }
    if (active === 'arch') {
      const modelsTab = document.querySelector('.arch-tab[data-tab="models"]');
      if (modelsTab && modelsTab.classList.contains('is-active')) active = 'models';
    }
    setActiveNav(active);
  }

  function onScroll() {
    const h = document.documentElement;
    const p = h.scrollTop / Math.max(1, h.scrollHeight - h.clientHeight);
    if (p * 100 > TEL.maxScroll) TEL.maxScroll = Math.round(p * 100);
    $('progress-line').style.width = (p * 100).toFixed(2) + '%';
    topbar.classList.toggle('scrolled', h.scrollTop > 10);
    updateScrollSpy();
  }
  addEventListener('scroll', onScroll, { passive: true });
  addEventListener('resize', updateScrollSpy, { passive: true });
  document.querySelectorAll('.arch-tab, [data-goto-tab]').forEach((el) =>
    el.addEventListener('click', () => setTimeout(updateScrollSpy, 30))
  );
  onScroll();

  /* ---------- reveal on scroll (stagger trong cùng hàng) ---------- */
  const io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      const el = e.target;
      const sibs = el.parentElement ? [...el.parentElement.children].filter((c) => c.classList.contains('reveal')) : [];
      const idx = Math.max(0, sibs.indexOf(el));
      el.style.transitionDelay = reduce ? '0s' : Math.min(idx * 0.08, 0.4) + 's';
      el.classList.add('in');
      el.querySelectorAll('[data-count]').forEach(countUp);
      io.unobserve(el);
    });
  }, { threshold: 0.01, rootMargin: '0px 0px -30px 0px' });
  document.querySelectorAll('.reveal').forEach((el) => io.observe(el));
  // phần tử đã nằm trong màn hình lúc tải trang thì hiện ngay
  function revealVisible() {
    document.querySelectorAll('.reveal:not(.in)').forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.top < innerHeight && r.bottom > 0) {
        el.classList.add('in');
        el.querySelectorAll('[data-count]').forEach(countUp);
        io.unobserve(el);
      }
    });
  }
  requestAnimationFrame(revealVisible);
  addEventListener('load', revealVisible);

  function countUp(el) {
    const target = Number(el.dataset.count);
    if (reduce) { el.textContent = target; return; }
    const t0 = performance.now(), dur = 1200;
    (function step(t) {
      const k = Math.min(1, (t - t0) / dur);
      el.textContent = Math.round(target * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(step);
    })(t0);
  }

  /* ---------- QR state machine ---------- */
  const card = $('qr');
  const col = card.closest('.qr-col');
  let status = null;
  let offset = 0;            // server_now - client_now (ms)
  let openSeenAt = null;     // để tính thanh tiến trình khi không có open_at
  let refreshing = false;
  const now = () => Date.now() + offset;

  /* ---------- QR privacy shield (pure CSS, 0% CPU) ---------- */
  const qrFrame = $('qr-frame');
  let revealed = false;
  function setRevealed(on) {
    revealed = on;
    if (on) TEL.qrReveal = true;
    $('qr-toggle').innerHTML = on
      ? '<svg class="ic"><use href="#ic-eye-off"/></svg> Ẩn mã QR'
      : '<svg class="ic"><use href="#ic-eye"/></svg> Hiện mã QR';
    if (on) {
      loadQr();
      qrFrame.classList.remove('is-hidden');
    } else {
      qrFrame.classList.add('is-hidden');
      $('qr-img').removeAttribute('src');
      shownVer = null;
    }
  }
  $('qr-reveal-hit').addEventListener('click', () => setRevealed(true));
  $('qr-toggle').addEventListener('click', () => setRevealed(!revealed));

  let shownVer = null;
  function loadQr() {
    if (!status || status.view !== 'open') return;
    if (shownVer === status.qr_ver && $('qr-img').getAttribute('src')) return;
    shownVer = status.qr_ver;
    $('qr-img').src = '/qr.svg?v=' + status.qr_ver; // đổi URL khi mã được thay -> tải mã mới
  }

  const MSG = {
    scanned: ['<svg class="ic"><use href="#ic-check"/></svg>', 'Bạn đã quét mã rồi', 'Mỗi thiết bị chỉ được quét một lần — nhường lượt cho người khác nhé!', 'done'],
    full:    ['<svg class="ic"><use href="#ic-ban"/></svg>', 'Đã hết lượt quét', 'Mã QR đã đạt giới hạn số người quét.', 'off'],
    closed:  ['<svg class="ic"><use href="#ic-pause"/></svg>', 'Mã QR đang tạm đóng', 'Ban tổ chức đã tạm khoá mã. Quay lại sau nhé.', 'off'],
    expired: ['<svg class="ic"><use href="#ic-clock"/></svg>', 'Phiên quét đã kết thúc', 'Thời gian mở mã đã hết. Cảm ơn bạn đã quan tâm M31!', 'off'],
  };
  const LABEL = {
    open: ['online', 'Đang mở'], scheduled: ['', 'Sắp mở'], full: ['offline', 'Hết lượt'],
    closed: ['offline', 'Đã đóng'], expired: ['offline', 'Hết giờ'], scanned: ['online', 'Đã quét'],
  };

  let repeatStatusRefresh = false;
  async function refresh() {
    if (document.hidden) return;
    if (refreshing) {
      repeatStatusRefresh = true;
      return;
    }
    refreshing = true;
    try {
      const r = await fetch('/api/status', { cache: 'no-store' });
      if (!r.ok) throw Error('Không đọc được trạng thái QR');
      const s = await r.json();
      if (s.site_mode !== document.body.dataset.siteMode) {
        location.reload();
        return;
      }
      offset = s.server_now * 1000 - Date.now();
      apply(s);
    } catch (e) {
      $('qr-dot').className = 'status-dot';
      $('qr-state').textContent = 'Mất kết nối';
      return false;
    } finally {
      refreshing = false;
      if (repeatStatusRefresh) {
        repeatStatusRefresh = false;
        refresh();
      }
    }
  }

  function apply(s) {
    const prev = status && status.view;
    s.view = s.scanned ? 'scanned' : s.state;
    status = s;
    const [dot, label] = LABEL[s.view];
    $('qr-dot').className = 'status-dot ' + dot + (s.view === 'open' ? ' pulse' : '');
    $('qr-state').textContent = label;

    let mode = 'message';
    if (s.view === 'open') mode = 'open';
    else if (s.view === 'scheduled') mode = 'scheduled';
    card.dataset.mode = mode;
    col.classList.toggle('is-open', s.view === 'open');

    if (mode === 'open') {
      if (prev !== 'open') openSeenAt = now();
      if (revealed) loadQr();
    } else {
      $('qr-img').removeAttribute('src'); // không để lộ mã khi chưa mở / đã quét
      shownVer = null;
    }
    scheduleStatusChange(s);
    if (mode === 'message') {
      const [icon, title, text, cls] = MSG[s.view];
      $('msg-icon').innerHTML = icon;
      $('msg-title').textContent = title;
      $('msg-text').textContent = text;
      document.querySelector('.msg-box').className = 'msg-box ' + cls;
    }

    const unit = s.count_mode === 'device' ? 'người' : 'lượt';
    if (s.limit === 0) {
      $('qr-used').textContent = s.used + ' ' + unit + ' đã quét';
      $('qr-remaining').textContent = 'Không giới hạn';
      $('qr-meter').style.width = '100%';
    } else {
      $('qr-used').textContent = s.used + ' / ' + s.limit + ' ' + unit;
      $('qr-remaining').textContent = 'Còn ' + s.remaining + ' lượt';
      $('qr-meter').style.width = Math.min(100, s.used / s.limit * 100) + '%';
    }
    $('qr-tip').textContent = s.count_mode === 'device'
      ? 'Mở camera điện thoại và quét mã. Mỗi thiết bị chỉ quét được 1 lần — quét xong mã sẽ ẩn trên máy bạn.'
      : 'Mở camera điện thoại và quét mã để mở kho mã nguồn.';
    tick();
  }

  const pad = (n) => String(n).padStart(2, '0');
  function setDigit(unit, val) {
    const b = document.querySelector('#open-cd b[data-u="' + unit + '"]');
    if (b.textContent !== val) {
      b.textContent = val;
      if (!reduce) { b.classList.remove('tick'); void b.offsetWidth; b.classList.add('tick'); }
    }
  }

  function tick() {
    if (!status) return;
    const t = now() / 1000;
    if (status.view === 'scheduled' && status.open_at) {
      const left = Math.max(0, Math.ceil(status.open_at - t));
      setDigit('h', pad(Math.floor(left / 3600)));
      setDigit('m', pad(Math.floor(left % 3600 / 60)));
      setDigit('s', pad(left % 60));
    }
    const closing = $('closing');
    if (status.view === 'open' && status.close_at) {
      closing.hidden = false;
      const left = Math.max(0, status.close_at - t);
      const m = Math.floor(left / 60), sec = Math.floor(left % 60);
      $('close-cd').textContent = (m >= 60 ? Math.floor(m / 60) + ':' + pad(m % 60) : pad(m)) + ':' + pad(sec);
      const start = status.open_at || (openSeenAt / 1000);
      const total = Math.max(1, status.close_at - start);
      $('close-meter').style.width = Math.max(0, Math.min(100, left / total * 100)) + '%';
      closing.classList.toggle('urgent', left <= 30);
    } else {
      closing.hidden = true;
    }
  }

  let statusTimer;
  function scheduleStatusChange(s) {
    clearTimeout(statusTimer);
    const boundary = s.view === 'scheduled' ? s.open_at : s.view === 'open' ? s.close_at : null;
    if (boundary) statusTimer = setTimeout(refresh, Math.max(0, boundary * 1000 - now()) + 100);
  }
  const initialStatus = refresh();
  window.acvPageLoad?.track(initialStatus);
  setInterval(tick, 250);

  /* ---------- thẻ thành viên: tự quay lại avatar sau 5s không tương tác ---------- */
  const teamCards = $('team-cards');
  function bindTeamCards() {
    const cards = [...teamCards.querySelectorAll('.member')];
    const IDLE_MS = 5000;
    const timers = new WeakMap();

    function closeCard(card) {
      clearTimeout(timers.get(card));
      timers.delete(card);
      card.classList.remove('show-info');
      if (document.activeElement === card) card.blur();
    }
    function armTimer(card) {
      clearTimeout(timers.get(card));
      timers.set(card, setTimeout(() => closeCard(card), IDLE_MS));
    }
    function openCard(card) {
      cards.forEach((other) => { if (other !== card) closeCard(other); });
      card.classList.add('show-info');
      armTimer(card);
    }

    cards.forEach((card) => {
      const info = card.querySelector('.m-info');
      card.addEventListener('pointerenter', (e) => {
        if (e.pointerType !== 'touch') openCard(card);
      });
      card.addEventListener('pointerleave', (e) => {
        if (e.pointerType !== 'touch') closeCard(card);
      });
      card.addEventListener('click', (e) => {
        e.stopPropagation();
        if (card.classList.contains('show-info')) armTimer(card);
        else openCard(card);
      });
      card.addEventListener('focus', () => openCard(card));
      card.addEventListener('pointermove', () => {
        if (card.classList.contains('show-info')) armTimer(card);
      }, { passive: true });
      card.addEventListener('touchstart', () => {
        if (card.classList.contains('show-info')) armTimer(card);
      }, { passive: true });
      if (info) {
        info.addEventListener('scroll', () => {
          if (card.classList.contains('show-info')) armTimer(card);
        }, { passive: true });
        info.addEventListener('wheel', () => {
          if (card.classList.contains('show-info')) armTimer(card);
        }, { passive: true });
      }
    });

    teamCards.onclick = event => { if (!event.target.closest('.member')) cards.forEach(closeCard); };
    return () => cards.forEach(closeCard);
  }

  let resetTeamCards = teamCards ? bindTeamCards() : null;
  document.addEventListener('click', event => { if (!teamCards?.contains(event.target)) resetTeamCards?.(); });
  let teamRequest = 0;
  async function refreshTeamCards() {
    if (!teamCards) return;
    const request = ++teamRequest;
    try {
      const response = await fetch('/api/team?' + new URLSearchParams({ view: 'cards', rev: teamCards.dataset.rev }), { cache: 'no-store' });
      if (!response.ok) return;
      const team = await response.json();
      if (request !== teamRequest || typeof team.html !== 'string' || team.rev === teamCards.dataset.rev) return;
      const active = document.activeElement?.dataset.memberId;
      resetTeamCards?.();
      teamCards.innerHTML = team.html;
      teamCards.dataset.rev = team.rev;
      teamCards.querySelectorAll('.member').forEach(card => card.classList.add('in'));
      resetTeamCards = bindTeamCards();
      if (active) teamCards.querySelector(`[data-member-id="${CSS.escape(active)}"]`)?.focus({ preventScroll: true });
    } catch (_) {}
  }

  let landingStreamReady = false;
  window.acvSubscribe?.('landing', changes => {
    if (!changes || changes.has('qr')) refresh();
    if (!changes || changes.has('team')) refreshTeamCards();
    if ((!changes && landingStreamReady) || changes?.has('cms')) syncLandingCms(true);
    if (!changes) landingStreamReady = true;
  });

  /* ---------- gửi bổ sung thông tin thiết bị + hiệu năng (RUM) + hành vi (UX) ---------- */
  (async function sendVisitMeta() {
    try {
      const conn = navigator.connection || {};
      let refHost = '';
      if (document.referrer) {
        try {
          const u = new URL(document.referrer);
          if (u.host && u.host !== location.host) refHost = u.host;
        } catch {}
      }
      const meta = {
        sw: screen.width || 0, sh: screen.height || 0, dpr: window.devicePixelRatio || 1,
        vw: window.innerWidth || 0, vh: window.innerHeight || 0,
        cores: navigator.hardwareConcurrency || 0, mem: navigator.deviceMemory || 0,
        net: conn.effectiveType || '', rtt: conn.rtt || 0, down: conn.downlink || 0,
        saveData: !!conn.saveData, reducedMotion: !!reduce,
        lang: navigator.language || '',
        tz: (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch { return ''; } })(),
        bat: '', ref: refHost, gpu: '', webgl: '', model: '', platformVersion: '',
        ttfb: 0, fcp: 0, lcp: 0, cls: 0, load: 0, fps: 0, fps3d: 0,
        dwell: 0, scroll: 0, eggTaps: 0, qrReveal: false, used3d: false, tabs: '', clicks: '', err: '',
      };

      // Core Web Vitals: LCP & CLS
      if (typeof PerformanceObserver !== 'undefined') {
        try {
          new PerformanceObserver((list) => {
            const es = list.getEntries();
            if (es.length) TEL.lcp = Math.round(es[es.length - 1].startTime);
          }).observe({ type: 'largest-contentful-paint', buffered: true });
        } catch {}
        try {
          new PerformanceObserver((list) => {
            for (const e of list.getEntries()) if (!e.hadRecentInput) TEL.cls += e.value;
          }).observe({ type: 'layout-shift', buffered: true });
        } catch {}
      }

      if (navigator.userAgentData && navigator.userAgentData.getHighEntropyValues) {
        try {
          const hv = await navigator.userAgentData.getHighEntropyValues(['model', 'platformVersion']);
          if (hv.model) meta.model = hv.model;
          if (hv.platformVersion) meta.platformVersion = hv.platformVersion;
        } catch {}
      }
      if (navigator.getBattery) {
        try {
          const b = await navigator.getBattery();
          meta.bat = Math.round(b.level * 100) + '%' + (b.charging ? '⚡' : '');
        } catch {}
      }
      try {
        const c = document.createElement('canvas');
        const gl2 = c.getContext('webgl2');
        const gl = gl2 || c.getContext('webgl') || c.getContext('experimental-webgl');
        meta.webgl = gl2 ? 'WebGL2' : (gl ? 'WebGL1' : 'NoGL');
        if (gl) {
          const ext = gl.getExtension('WEBGL_debug_renderer_info');
          if (ext) meta.gpu = gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || '';
        }
      } catch {}

      const syncDynamic = () => {
        meta.vw = window.innerWidth || meta.vw;
        meta.vh = window.innerHeight || meta.vh;
        meta.lcp = TEL.lcp || meta.lcp;
        meta.cls = +(TEL.cls || 0).toFixed(3);
        meta.fps3d = TEL.fps3d || meta.fps3d;
        meta.dwell = Math.round((performance.now() - TEL.t0) / 1000);
        meta.scroll = TEL.maxScroll;
        meta.eggTaps = TEL.eggTaps;
        meta.qrReveal = TEL.qrReveal;
        meta.used3d = TEL.used3d;
        meta.tabs = [...TEL.tabs].join(',');
        meta.clicks = TEL.clicks.join(' → ');
        meta.err = TEL.err;
        try {
          const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
          if (nav) {
            if (nav.responseStart > 0) meta.ttfb = Math.round(nav.responseStart - nav.requestStart);
            if (nav.loadEventEnd > 0) meta.load = Math.round(nav.loadEventEnd - nav.startTime);
          }
          const fcp = performance.getEntriesByName && performance.getEntriesByName('first-contentful-paint')[0];
          if (fcp) meta.fcp = Math.round(fcp.startTime);
        } catch {}
      };

      const send = (useBeacon) => {
        syncDynamic();
        const payload = JSON.stringify(meta);
        if (useBeacon && navigator.sendBeacon) {
          navigator.sendBeacon('/api/visit-meta', new Blob([payload], { type: 'application/json' }));
        } else {
          fetch('/api/visit-meta', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: payload, keepalive: true,
          }).catch(() => {});
        }
      };
      send(false);

      // Đo FPS thực tế đầu trang trong ~1s
      setTimeout(() => {
        let frames = 0; const t0 = performance.now();
        function countFps(t) {
          frames++;
          if (t - t0 >= 900) {
            meta.fps = Math.round(frames * 1000 / (t - t0));
            send(false);
          } else requestAnimationFrame(countFps);
        }
        requestAnimationFrame(countFps);
      }, 1400);

      TEL.flushNow = () => send(true);

      // Chạm để mở/đóng thẻ chi tiết (.x-card) trên điện thoại / cảm ứng (hoặc click bàn phím)
      document.addEventListener('click', (e) => {
        const xc = e.target.closest('.x-card');
        if (!xc || e.target.closest('a, button')) return;
        xc.classList.toggle('is-open');
        if (window.__m31Haptic) window.__m31Haptic.light();
      });

      // Ghi nhận các nút chính người dùng bấm trên trang
      document.addEventListener('click', (e) => {
        const btn = e.target.closest('.topbar .nav a, .cta-row a, #qr-reveal-hit, #qr-toggle, .arch-tab, [data-spawn], #h-3d, #h-view, #h-sfx');
        if (!btn) return;
        let lbl = '';
        if (btn.id === 'qr-reveal-hit' || btn.id === 'qr-toggle') lbl = 'Hiện/Ẩn QR';
        else if (btn.id === 'h-3d') lbl = 'Đổi 2D/3D';
        else if (btn.id === 'h-view') lbl = 'Đổi góc nhìn';
        else if (btn.id === 'h-sfx') lbl = 'Âm thanh';
        else if (btn.dataset.spawn) lbl = 'Thả:' + btn.dataset.spawn;
        else if (btn.dataset.tab) lbl = 'Tab:' + btn.dataset.tab;
        else lbl = (btn.textContent || '').replace(/\s+/g, ' ').trim();
        if (lbl) trackClick(lbl, false);
      }, { passive: true });

      // Gửi cập nhật hành vi + FPS 3D khi người dùng rời tab hoặc đóng trang
      let lastFlush = 0;
      const flush = () => {
        if (performance.now() - lastFlush < 1500) return;
        lastFlush = performance.now();
        send(true);
      };
      document.addEventListener('visibilitychange', () => { if (document.hidden) flush(); });
      window.addEventListener('pagehide', flush);
    } catch {}
  })();

  /* ---------- Screen Tips button, Mobile First-Visit Auto-Tips & 3D Simulator Quest on Landing ---------- */
  const tipsBtn = $('btn-landing-tips');
  window.acvScreenTips?.bindMenu(tipsBtn, 'landing', { ready: cmsReady });
  const tipsReminderKey = 'acv_landing_tips_reminder_at';
  function showLandingTipsReminder() {
    const tips = window.acvScreenTips;
    if (!tipsBtn || !tips || document.hidden || tips.isActive() || $('modal-tribute')
        || tipsBtn.getAttribute('aria-expanded') === 'true') return;
    const bounds = tipsBtn.getBoundingClientRect();
    if (!bounds.height || bounds.bottom <= 0 || bounds.top >= innerHeight) return;
    tips.hintBeacon('#btn-landing-tips', 'Bạn có thể xem lại hướng dẫn tại đây', 'Bấm Hướng dẫn trên thanh đầu trang để mở chỉ dẫn.', { duration: 8000, beaconLabel: 'Nút Hướng dẫn trên thanh đầu trang' });
    try { localStorage.setItem(tipsReminderKey, String(Date.now())); } catch (_) {}
  }
  landingIntroDone.then(() => {
    if (!tipsBtn || !window.acvScreenTips?.seen('landing')) return;
    setTimeout(() => {
      try {
        if (Date.now() - Number(localStorage.getItem(tipsReminderKey) || 0) < 86_400_000) return;
      } catch (_) {}
      showLandingTipsReminder();
    }, 45_000);
  });

  // Trên điện thoại: mặc định khi truy cập lần đầu (sau khi intro kết thúc), tự động mở Screen Tips
  (function autoStartMobileLandingTips() {
    if (letterAvailable !== false) return;
    landingIntroDone.then(async () => {
      const cms = await cmsReady;
      const resetEp = Math.max(1, Number((cms && cms.tips_reset_epoch) || 0));
      const seenEp = Number(localStorage.getItem('acv_landing_mobile_tips_ep') || 0);
      if (seenEp >= resetEp) return;
      function startTips() {
        if (studioNotice?.open) {
          studioNotice.addEventListener('close', startTips, { once: true });
          return;
        }
        if (window.acvScreenTips && !$('intro-splash') && !window.acvScreenTips.isActive()) {
          try { localStorage.setItem('acv_landing_mobile_tips_ep', String(resetEp)); } catch {}
          window.acvScreenTips.start('landing');
        }
      }
      setTimeout(startTips, 480);
    });
  })();
  const qParam = new URLSearchParams(location.search).get('quest');
  const archEl = $('arch');
  if (qParam === '3d' && archEl) {
    setTimeout(() => archEl.scrollIntoView({ behavior: 'smooth', block: 'start' }), 350);
  }
  const gameEl = $('game');
  if (gameEl) {
    let sim3dDone = false;
    const mark3d = (detail) => {
      if (sim3dDone) return;
      sim3dDone = true;
      if (window.acvCompleteQuest) window.acvCompleteQuest('Xem mô phỏng 3D', detail || 'Tương tác Mô phỏng 3D trên Landing Page');
    };
    gameEl.addEventListener('pointerdown', () => mark3d('Tương tác trực tiếp trên khu vực Mô phỏng 3D'), { once: true, passive: true });
    let viewTimer = null;
    if ('IntersectionObserver' in window) {
      const io = new IntersectionObserver((entries) => {
        const visible = entries.some(e => e.isIntersecting && e.intersectionRatio >= 0.35);
        if (visible && !sim3dDone) {
          if (!viewTimer) viewTimer = setTimeout(() => mark3d('Xem khu vực Mô phỏng 3D trên Landing Page'), 2400);
        } else if (viewTimer) {
          clearTimeout(viewTimer);
          viewTimer = null;
        }
      }, { threshold: [0.35] });
      io.observe(gameEl);
    }
  }
})();
