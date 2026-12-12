/* ===== Tribute Storytelling: Natural Paper Envelope + Theme Music + Transparent Logos + Live Interactive Onboarding ===== */
(function () {
  'use strict';
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const TEAM_LOGO_URL = '/static/tribute/crack-the-egg-v1.webp';
  const TEAM_LOGO_WIDE_URL = '/static/tribute/crack-the-egg-wide-v2.webp';
  const PARTNER_LOGO_URL = '/static/tribute/vinuni-ai-in-action-v1.webp';
  const THEME_AUDIO_URL = '/static/tribute/theme-v2.mp3';
  const FIRST_VIEW_PAUSE_MS = 1100;
  const available = () => !matchMedia('(pointer: coarse) and (hover: none)').matches &&
    navigator.userAgentData?.mobile !== true;
  const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const speakerIcon = muted => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M11 5 6 9H3v6h3l5 4z" fill="#fde68a"/>
    ${muted ? '<path d="m15 9 6 6m0-6-6 6"/>' : '<path d="M15 9a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12"/>'}
  </svg>`;

  let cachedCms = null;
  let cmsRequest = null;

  async function visitStatus() {
    try {
      const response = await fetch('/api/tribute/status', { signal: AbortSignal.timeout?.(2500), cache: 'no-store' });
      return response.ok ? await response.json() : null;
    } catch (_) { return null; }
  }

  async function fetchCms(force) {
    if (cachedCms && !force) return cachedCms;
    if (cmsRequest) return cmsRequest;
    cmsRequest = loadCms();
    try {
      return await cmsRequest;
    } finally {
      cmsRequest = null;
    }
  }

  async function loadCms() {
    for (let attempt = 0; attempt < 2; attempt++) {
      const request = new AbortController();
      const timeout = setTimeout(() => request.abort(), 4000);
      try {
        const response = await fetch('/api/cms/public', { cache: 'no-store', signal: request.signal });
        const cms = response.ok ? await response.json() : null;
        if (cms?.tribute) {
          cachedCms = cms;
          window.acvCmsData = cms;
          break;
        }
      } catch (_) {} finally { clearTimeout(timeout); }
      if (cachedCms) break;
    }
    return cachedCms || {};
  }

  /* ---------- Gentle Web Audio Chimes + Smooth Theme Music Engine ---------- */
  function createAudioController() {
    let audioEl = null;
    let fadeTimer = null;
    let muted = false;
    let actx = null;

    function getCtx() {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        if (!actx) actx = new AC();
        if (actx.state === 'suspended') actx.resume();
        return actx;
      } catch (_) { return null; }
    }

    function playChime(kind) {
      if (muted) return;
      const ctx = getCtx();
      if (!ctx) return;
      try {
        const now = ctx.currentTime;
        const notes = kind === 'open'
          ? [523.25, 659.25, 783.99, 987.77, 1046.5]
          : (kind === 'celebrate' ? [587.33, 739.99, 880, 1174.66] : [659.25, 880]);
        notes.forEach((freq, i) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = 'sine';
          const t0 = now + i * (kind === 'open' ? 0.085 : 0.055);
          osc.frequency.setValueAtTime(freq, t0);
          const dur = kind === 'open' ? 0.72 : 0.28;
          const peak = kind === 'open' ? 0.065 : 0.032;
          gain.gain.setValueAtTime(0.0001, t0);
          gain.gain.exponentialRampToValueAtTime(peak, t0 + 0.03);
          gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(t0);
          osc.stop(t0 + dur + 0.02);
        });
      } catch (_) {}
    }

    function preloadMusic() {
      if (audioEl) return;
      audioEl = new Audio();
      audioEl.loop = true;
      audioEl.preload = 'auto';
      audioEl.src = THEME_AUDIO_URL;
    }

    function startMusic() {
      try {
        preloadMusic();
        const el = audioEl;
        el.muted = muted;
        el.volume = 0.12;
        clearInterval(fadeTimer);
        el.play().then(() => {
          if (audioEl !== el || muted) return;
          fadeTimer = setInterval(() => {
            el.volume = Math.min(0.34, el.volume + 0.055);
            if (el.volume >= 0.34) clearInterval(fadeTimer);
          }, 80);
        }).catch(() => {});
      } catch (_) {}
    }

    function toggleMute() {
      muted = !muted;
      clearInterval(fadeTimer);
      if (audioEl) {
        audioEl.muted = muted;
        audioEl.volume = 0.34;
        if (!muted && audioEl.paused) {
          const p = audioEl.play();
          if (p && typeof p.catch === 'function') p.catch(() => {});
        }
      }
      return muted;
    }

    function stopSmooth() {
      clearInterval(fadeTimer);
      if (!audioEl) return;
      const el = audioEl;
      audioEl = null;
      const release = () => {
        el.pause();
        el.removeAttribute('src');
        el.load();
      };
      if (el.paused || el.muted) {
        release();
        return;
      }
      let volume = Math.min(el.volume, 0.34);
      const t = setInterval(() => {
        try {
          if (volume <= 0.03) {
            release();
            clearInterval(t);
          } else {
            volume = Math.max(0, volume - 0.05);
            el.volume = volume;
          }
        } catch (_) { clearInterval(t); }
      }, 70);
    }

    return { playChime, preloadMusic, startMusic, toggleMute, stopSmooth, isMuted: () => muted };
  }

  function buildMotesHtml() {
    const spots = [
      [8, 76, 6, 9.5, 0, 14, false], [18, 34, 4, 11, 1.2, -16, true], [28, 86, 5, 10, 2.4, 22, false],
      [42, 22, 4, 12, .6, -12, true], [62, 82, 6, 9.5, 1.8, 18, false], [74, 28, 5, 11, 3.1, -20, true],
      [86, 72, 6, 10.5, .9, 15, false], [92, 38, 4, 9, 2.2, -14, true], [52, 68, 5, 13, 3.6, 10, true],
    ];
    return `<div class="trb-motes" aria-hidden="true">${spots.map(([l, t, sz, dur, del, dx, star]) =>
      `<span class="trb-mote ${star ? 'is-star' : ''}" style="left:${l}%;top:${t}%;width:${sz}px;height:${sz}px;--dur:${dur}s;--del:${del}s;--dx:${dx}px"></span>`
    ).join('')}</div>`;
  }

  function buildConfettiHtml() {
    const colors = ['#fbbf24', '#60a5fa', '#ffffff', '#f87171', '#34d399', '#fde047'];
    let out = '<div class="trb-confetti-layer" aria-hidden="true">';
    for (let i = 0; i < 24; i++) {
      const left = 4 + ((i * 4.1) % 92);
      const col = colors[i % colors.length];
      const dur = (1.9 + (i % 5) * 0.28).toFixed(2);
      const del = ((i % 6) * 0.08).toFixed(2);
      const dx = ((i % 2 === 0 ? 1 : -1) * (12 + (i % 4) * 14));
      const rot = (i % 2 === 0 ? 1 : -1) * (200 + (i % 5) * 65);
      out += `<span class="trb-confetti" style="left:${left}%;background:${col};--cdur:${dur}s;--cdel:${del}s;--cx:${dx}px;--cr:${rot}deg"></span>`;
    }
    return out + '</div>';
  }

  function renderParagraphs(rawText) {
    const parts = String(rawText || '').split(/\n+/).map(s => s.trim()).filter(Boolean);
    if (!parts.length) return '';
    return parts.map(p => `<p class="trb-para">${esc(p)}</p>`).join('');
  }

  /* Format title highlighting {user} with yellow <mark> and styling "AutoCVAT Studio" badge */
  function fmtTitleWithMark(template, userName) {
    let html = esc(template || 'Cảm ơn {user} đã ghé thăm AutoCVAT Studio');
    const marked = `<mark>${esc(userName)}</mark>`;
    if (html.includes('{user}')) html = html.replace(/\{user\}/g, marked);
    html = html.replace(/AutoCVAT\s+Studio/gi, 'AutoCVAT<span class="trb-studio-tag">STUDIO</span>');
    return html;
  }

  function openTribute(opts) {
    const o = opts || {};
    if (!available(o.scope) || document.getElementById('modal-tribute')) return Promise.resolve(false);
    const isReplay = Boolean(o.replay);
    const delayControls = o.firstView ?? !isReplay;
    const initiallyInert = delayControls ? ' inert' : '';
    const revealAttributes = delayControls ? ' inert data-trb-reveal' : '';
    const isLanding = o.scope === 'landing';
    const canDismiss = isReplay;
    const userName = o.userName || 'bạn';
    const onFinished = typeof o.onFinished === 'function' ? o.onFinished : null;
    const preloadedImages = new Map();

    function preloadImage(url, priority = 'low') {
      if (!url || preloadedImages.has(url)) return;
      const img = new Image();
      img.fetchPriority = priority;
      img.src = url;
      preloadedImages.set(url, img);
      img.decode().catch(() => {});
    }

    preloadImage(PARTNER_LOGO_URL, 'high');
    preloadImage(TEAM_LOGO_URL, 'high');

    return (o.cms ? Promise.resolve(o.cms) : fetchCms(true)).then((cms) => {
      if (document.getElementById('modal-tribute')) return false;
      const tr = (cms && cms.tribute) || {};
      const members = Array.isArray(tr.members) ? tr.members : [];
      const leader = members.find((m) => m.role === 'leader');
      const leaderName = tr.leader_name || leader?.name || 'Nguyễn Bá Duy';
      const fmtUser = (s) => String(s || '').replace(/\{user\}/g, userName);
      const audio = createAudioController();

      const bg = document.createElement('div');
      bg.id = 'modal-tribute';
      bg.className = 'trb-backdrop';
      bg.setAttribute('role', 'dialog');
      bg.setAttribute('aria-modal', 'true');

      let startedAt = 0;
      let chapter = 1;
      let chEnter = 0;
      let slideDir = 'next';
      let closing = false;
      let logged = false;
      let controlsTimer;
      const chMs = { 1: 0, 2: 0, 3: 0, 4: 0 };

      async function revealControls(after, ...controls) {
        if (!delayControls) return;
        const animations = (after.getAnimations?.({ subtree: true }) || []).filter(animation =>
          animation.animationName && Number.isFinite(animation.effect.getComputedTiming().endTime));
        await Promise.allSettled(animations.map(animation => animation.finished));
        if (closing || !after.isConnected) return;
        controlsTimer = setTimeout(() => {
          if (closing || !after.isConnected) return;
          controls.forEach(control => { control.inert = false; });
        }, FIRST_VIEW_PAUSE_MS);
      }

      function recordChapterTime() {
        if (!chEnter) return;
        const now = performance.now();
        chMs[chapter] = (chMs[chapter] || 0) + Math.max(0, Math.round(now - chEnter));
        chEnter = now;
      }

      function logVisit(completed) {
        if (!startedAt || logged) return Promise.resolve();
        logged = true;
        recordChapterTime();
        const totalMs = Math.max(100, Math.round(performance.now() - startedAt));
        return fetch('/api/tribute/log', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          keepalive: true,
          body: JSON.stringify({ total_ms: totalMs, chapters: chMs, completed, replay: isReplay, scope: isLanding ? 'landing' : 'studio' }),
        }).catch(() => {});
      }

      const logOnLeave = () => { logVisit(false); };
      window.addEventListener('pagehide', logOnLeave, { once: true });

      async function closeAndLog(completed) {
        if (closing) return;
        closing = true;
        clearTimeout(controlsTimer);
        window.removeEventListener('pagehide', logOnLeave);
        audio.stopSmooth();
        bg.classList.add('is-closing');
        const removed = new Promise((resolve) => setTimeout(() => { bg.remove(); resolve(); }, 340));
        const loggedVisit = logVisit(completed);
        if (!isLanding) await loggedVisit;
        await removed;
        if (onFinished) onFinished({ completed, requireSetup: tr.require_setup !== false });
      }

      function portrait(member, name) {
        const initials = name.trim().split(/\s+/).slice(-2).map((part) => part[0]).join('').toUpperCase();
        const img = member?.photo ? `<img src="${esc(member.photo)}" alt="${esc(name)}" decoding="async" onerror="this.remove()">` : '';
        return `<span class="trb-photo-initials" aria-hidden="true">${esc(initials)}</span>${img}`;
      }

      /* ---------- STAGE 0: NATURAL TEXTURED PAPER ENVELOPE ---------- */
      function renderEnvelope() {
        bg.innerHTML = `
          ${buildMotesHtml()}
          <div class="trb-env-scene" id="trb-env-scene">
            <div class="trb-env-partner">
              <img src="${PARTNER_LOGO_URL}" width="1080" height="450" decoding="async" alt="Vingroup · VinUniversity · AI in Action">
            </div>
            <div class="trb-env-wrap" id="trb-env-wrap" role="button" tabindex="0" aria-label="Mở lá thư tri ân từ Team A-005"${initiallyInert}>
              <div class="trb-envelope">
                <div class="trb-env-paper">
                  <div class="trb-env-paper-greet">Gửi ${esc(userName)}…</div>
                  <div class="trb-env-paper-line is-gold"></div>
                  <div class="trb-env-paper-line"></div>
                  <div class="trb-env-paper-line is-short"></div>
                </div>
                <svg class="trb-env-pocket-svg" viewBox="0 0 468 294" preserveAspectRatio="none" aria-hidden="true">
                  <defs>
                    <linearGradient id="trbPaperLeft" x1="0" y1="0" x2="1" y2="1">
                      <stop offset="0%" stop-color="#fbf4e2"/>
                      <stop offset="100%" stop-color="#f2e4c4"/>
                    </linearGradient>
                    <linearGradient id="trbPaperRight" x1="1" y1="0" x2="0" y2="1">
                      <stop offset="0%" stop-color="#fbf4e2"/>
                      <stop offset="100%" stop-color="#efe0be"/>
                    </linearGradient>
                    <linearGradient id="trbPaperBot" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stop-color="#f6ebd0"/>
                      <stop offset="100%" stop-color="#efe0bc"/>
                    </linearGradient>
                  </defs>
                  <polygon points="0,0 234,154 0,294" fill="url(#trbPaperLeft)"/>
                  <polygon points="468,0 234,154 468,294" fill="url(#trbPaperRight)"/>
                  <polygon points="0,294 234,140 468,294" fill="url(#trbPaperBot)"/>
                  <path d="M0 294 L234 140 L468 294" fill="none" stroke="#d5c095" stroke-width="1.5"/>
                  <path d="M0 0 L195 162" fill="none" stroke="#dfcfa9" stroke-width="1.2"/>
                  <path d="M468 0 L273 162" fill="none" stroke="#dfcfa9" stroke-width="1.2"/>
                </svg>
                <div class="trb-env-flap">
                  <svg viewBox="0 0 468 168" preserveAspectRatio="none" aria-hidden="true">
                    <defs>
                      <linearGradient id="trbFlapPaper" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stop-color="#fffdf8"/>
                        <stop offset="100%" stop-color="#f5e9cc"/>
                      </linearGradient>
                    </defs>
                    <path d="M2 0 L466 0 L242 154 Q234 160 226 154 Z" fill="url(#trbFlapPaper)" stroke="#d4bf94" stroke-width="1.6" stroke-linejoin="round"/>
                    <path d="M22 10 L446 10 L234 146 Z" fill="none" stroke="#e8d9b5" stroke-width="1" stroke-dasharray="4 4"/>
                  </svg>
                </div>
                <div class="trb-env-seal" title="Team A-005 · Crack The Egg">
                  <img src="${TEAM_LOGO_URL}" width="256" height="256" decoding="async" alt="Crack The Egg">
                </div>
              </div>
            </div>
            <div class="trb-env-caption">
              <p class="trb-env-title">Nhóm A-005 gửi <mark>${esc(userName)}</mark> một lá thư nhỏ</p>
              <button type="button" class="trb-open-btn" id="trb-open-letter-btn"${revealAttributes}><svg class="trb-letter-icon" aria-hidden="true"><use href="/static/tribute-envelope.svg#envelope"/></svg> Mở thư →</button>
            </div>
          </div>
          ${canDismiss ? `<button type="button" class="trb-close trb-env-close-fixed" id="trb-env-close">Đóng</button>` : ''}`;

        const scene = bg.querySelector('#trb-env-scene');
        const wrap = scene.querySelector('#trb-env-wrap');
        const openButton = scene.querySelector('#trb-open-letter-btn');
        if (!reducedMotion()) wrap?.addEventListener('animationend', () => wrap.classList.add('is-floating'), { once: true });
        revealControls(scene, wrap, openButton);

        let opened = false;
        const triggerOpen = () => {
          if (opened || wrap.inert) return;
          opened = true;
          startedAt = performance.now();
          if (o.onStarted) o.onStarted();
          scene.classList.add('is-opening');
          const openMs = reducedMotion() ? 0 : Number(getComputedStyle(scene).getPropertyValue('--trb-open-ms'));
          audio.playChime('open');
          audio.startMusic();
          setTimeout(() => {
            if (closing) return;
            chEnter = performance.now();
            chapter = 1;
            slideDir = 'next';
            renderChapter();
          }, openMs);
        };

        wrap.addEventListener('click', triggerOpen);
        wrap.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); triggerOpen(); } });
        openButton.addEventListener('click', (e) => { e.stopPropagation(); triggerOpen(); });
        const envClose = bg.querySelector('#trb-env-close');
        if (envClose) envClose.addEventListener('click', (e) => { e.stopPropagation(); closeAndLog(false); });
      }

      /* ---------- STAGES 1..4: STORYTELLING CHAPTERS ---------- */
      function renderChapter() {
        let content = '';
        if (chapter === 1) {
          content = `
            <div class="trb-eyebrow">CHƯƠNG 01 / 04 · ĐỘI NGŨ PHÁT TRIỂN</div>
            <div class="trb-team-head">
              <div class="trb-team-logo"><img src="${TEAM_LOGO_URL}" width="256" height="256" decoding="async" alt="Crack The Egg"></div>
              <div>
                <h2 class="trb-h1" style="margin-bottom:4px">Team A-005 · <mark>Crack The Egg</mark></h2>
                <p class="trb-lead" style="margin-bottom:0">Tụi mình đã cùng nhau mày mò, thử sai rồi sửa lại từng chút một để làm nên AutoCVAT Studio.</p>
              </div>
            </div>
            <div class="trb-members">
              ${members.map((m) => {
                const isLead = m.role === 'leader';
                return `
                <div class="trb-member ${isLead ? 'is-leader' : ''}">
                  <span class="trb-member-role">${isLead ? 'Leader' : 'Member'}</span>
                  <div class="trb-member-img">${portrait(m, m.name)}</div>
                  <div class="trb-member-name">${esc(m.name)}</div>
                  ${m.code ? `<span class="trb-member-code">${esc(m.code)}</span>` : ''}
                </div>`;
              }).join('')}
            </div>`;
        } else if (chapter === 2) {
          content = `
            <div class="trb-eyebrow">CHƯƠNG 02 / 04 · LỜI CẢM ƠN TỪ LEADER</div>
            <div class="trb-partner-banner">
              <img src="${PARTNER_LOGO_URL}" width="1080" height="450" decoding="async" alt="Vingroup · VinUniversity · AI in Action">
            </div>
            <h2 class="trb-h1" style="font-size:clamp(21px,2.3vw,27px)">${esc(tr.leader_title || 'Đôi lời cảm ơn gửi Vingroup, VinUniversity & AI Thực Chiến')}</h2>
            <div class="trb-letter">
              <div class="trb-letter-body">${renderParagraphs(tr.leader_msg || '')}</div>
              <div class="trb-letter-sig">
                <div class="trb-sig-who">
                  <span class="trb-sig-avt">${portrait(leader, leaderName)}</span>
                  <span>
                    <strong class="trb-sig-name">${esc(leaderName)}</strong>
                    <small class="trb-sig-role">Leader · Team A-005${leader?.code ? ` · ${esc(leader.code)}` : ''}</small>
                  </span>
                </div>
                <span class="trb-sig-pill">AI Thực Chiến · VinUniversity</span>
              </div>
            </div>`;
        } else if (chapter === 3) {
          preloadImage(TEAM_LOGO_WIDE_URL);
          content = `
            <div class="trb-eyebrow">CHƯƠNG 03 / 04 · TRI ÂN NGƯỜI DẪN ĐƯỜNG</div>
            <h2 class="trb-h1">${esc(tr.mentor_title || 'Cảm ơn anh Mentor Doãn Thái Kiên')}</h2>
            <div class="trb-letter">
              <div class="trb-letter-body">${renderParagraphs(tr.mentor_msg || '')}</div>
              <div class="trb-letter-sig">
                <div class="trb-sig-who">
                  <span class="trb-sig-avt" style="display:grid;place-items:center;font-weight:900;font-size:16px">TK</span>
                  <span>
                    <strong class="trb-sig-name">${esc(tr.mentor_name || 'Anh Doãn Thái Kiên')}</strong>
                    <small class="trb-sig-role">Mentor hướng dẫn · Chương trình AI Thực Chiến</small>
                  </span>
                </div>
                <span class="trb-sig-pill">Tụi em cảm ơn anh rất nhiều</span>
              </div>
            </div>`;
        } else {
          content = `
            <div class="trb-eyebrow">CHƯƠNG 04 / 04 · BẮT ĐẦU HÀNH TRÌNH</div>
            <div class="trb-invite-box">
              ${buildConfettiHtml()}
              <div class="trb-invite-partner-top">
                <img src="${PARTNER_LOGO_URL}" width="1080" height="450" decoding="async" alt="Vingroup · VinUniversity · AI in Action">
              </div>
              <h2 class="trb-h1" style="margin-bottom:14px">${fmtTitleWithMark(tr.invite_title || 'Cảm ơn {user} đã ghé thăm AutoCVAT Studio', userName)}</h2>
              <p class="trb-invite-msg">${esc(fmtUser(tr.invite_msg || 'Mời {user} cùng tụi em bắt đầu khám phá nhé!'))}</p>
              <div class="trb-invite-team-foot">
                <img src="${TEAM_LOGO_WIDE_URL}" width="850" height="281" decoding="async" alt="Crack The Egg · Team A-005">
              </div>
            </div>`;
        }

        const dots = [1, 2, 3, 4].map(i => `<span class="trb-dot ${i === chapter ? 'is-active' : (i < chapter ? 'is-done' : '')}"></span>`).join('');
        const isMuted = audio.isMuted();
        bg.classList.add('is-reading');
        bg.innerHTML = `
          ${buildMotesHtml()}
          <div class="trb-stage">
            <div class="trb-top">
              <span class="trb-kicker">Tri ân · Team A-005</span>
              <div class="trb-dots" aria-hidden="true">${dots}</div>
              <div class="trb-top-right">
                <button type="button" class="trb-audio-btn ${isMuted ? 'is-muted' : ''}" id="trb-audio-toggle"
                  aria-label="Nhạc nền" aria-pressed="${!isMuted}" title="${isMuted ? 'Bật nhạc nền' : 'Tắt nhạc nền'}">
                  ${speakerIcon(isMuted)}
                </button>
                <span style="font-size:13.5px;font-weight:800;color:#64748b">${chapter} / 4</span>
                ${canDismiss ? '<button type="button" class="trb-close trb-chapter-close" data-trb-close>Đóng</button>' : ''}
              </div>
            </div>
            <div class="trb-reading-area">
              <div class="trb-chapter ${slideDir === 'prev' ? 'dir-prev' : 'dir-next'}">${content}</div>
            </div>
            <div class="trb-foot"${revealAttributes}>
              <button type="button" class="trb-btn" id="trb-prev" ${chapter === 1 ? 'disabled' : ''}>← Quay lại</button>
              <button type="button" class="trb-btn is-primary" id="trb-next">${chapter < 4 ? 'Tiếp tục →' : isLanding ? 'Khám phá trang giới thiệu →' : 'Bắt đầu khám phá Studio →'}</button>
            </div>
          </div>
          ${canDismiss ? '<button type="button" class="trb-close trb-env-close-fixed" id="trb-close-btn" data-trb-close>Đóng</button>' : ''}`;

        const stage = bg.querySelector('.trb-stage');
        const navigation = stage.querySelector('.trb-foot');
        revealControls(stage, navigation);

        bg.querySelector('#trb-audio-toggle').onclick = event => {
          const muted = audio.toggleMute();
          const btn = event.currentTarget;
          btn.classList.toggle('is-muted', muted);
          btn.setAttribute('aria-pressed', String(!muted));
          btn.title = muted ? 'Bật nhạc nền' : 'Tắt nhạc nền';
          btn.innerHTML = speakerIcon(muted);
        };
        bg.querySelectorAll('[data-trb-close]').forEach(button => {
          button.onclick = () => closeAndLog(chapter === 4);
        });
        bg.querySelector('#trb-prev').onclick = () => {
          if (navigation.inert) return;
          if (chapter > 1) {
            recordChapterTime();
            chapter--;
            slideDir = 'prev';
            audio.playChime('page');
            renderChapter();
          }
        };
        bg.querySelector('#trb-next').onclick = () => {
          if (navigation.inert) return;
          if (chapter < 4) {
            recordChapterTime();
            chapter++;
            slideDir = 'next';
            audio.playChime(chapter === 4 ? 'celebrate' : 'page');
            renderChapter();
          } else {
            closeAndLog(true);
          }
        };
      }

      document.body.appendChild(bg);
      renderEnvelope();
      members.forEach((member) => preloadImage(member.photo));
      audio.preloadMusic();
      return true;
    });
  }

  function launchOptionalStudioTips(force = false) {
    const tips = window.acvScreenTips;
    if (!tips || tips.isActive() || (!force && tips.seen('studio'))) return false;
    tips.start('studio');
    return tips.isActive();
  }

  window.acvTribute = {
    available,
    visitStatus,
    fetchCms,
    open: openTribute,
    launchOptionalStudioTips,
  };
})();
