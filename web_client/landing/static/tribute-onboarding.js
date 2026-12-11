/* ===== Tribute Storytelling: Natural Paper Envelope + Theme Music + Transparent Logos + Live Interactive Onboarding ===== */
(function () {
  'use strict';
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const TEAM_LOGO_URL = '/static/tribute/crack-the-egg-v1.webp';
  const TEAM_LOGO_WIDE_URL = '/static/tribute/crack-the-egg-wide-v1.webp';
  const PARTNER_LOGO_URL = '/static/tribute/vinuni-ai-in-action-v1.webp';
  const THEME_AUDIO_URL = '/static/tribute/theme-v2.mp3';

  let cachedCms = null;

  async function fetchCms(force) {
    if (cachedCms && !force) return cachedCms;
    const request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 4000);
    try {
      const r = await fetch('/api/cms/public', { cache: 'no-store', signal: request.signal });
      if (r.ok) {
        cachedCms = await r.json();
        window.acvCmsData = cachedCms;
      }
    } catch (_) {} finally { clearTimeout(timeout); }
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
    if (document.getElementById('modal-tribute')) return Promise.resolve(false);
    const isReplay = Boolean(o.replay);
    const isLanding = o.scope === 'landing';
    const canDismiss = isReplay || isLanding;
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
      const chMs = { 1: 0, 2: 0, 3: 0, 4: 0 };

      function recordChapterTime() {
        if (!chEnter) return;
        const now = performance.now();
        chMs[chapter] = (chMs[chapter] || 0) + Math.max(0, Math.round(now - chEnter));
        chEnter = now;
      }

      async function closeAndLog(completed) {
        if (closing) return;
        closing = true;
        recordChapterTime();
        const totalMs = startedAt ? Math.max(100, Math.round(performance.now() - startedAt)) : 0;
        audio.stopSmooth();
        bg.classList.add('is-closing');
        const removed = new Promise((resolve) => setTimeout(() => { bg.remove(); resolve(); }, 340));
        if (startedAt && !isLanding) {
          try {
            await fetch('/api/tribute/log', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                total_ms: totalMs,
                chapters: { '1': chMs[1], '2': chMs[2], '3': chMs[3], '4': chMs[4] },
                completed: Boolean(completed),
                replay: isReplay,
              }),
            });
          } catch (_) {}
        }
        await removed;
        if (onFinished) onFinished({ completed, totalMs, requireSetup: tr.require_setup !== false });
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
            <div class="trb-env-wrap" id="trb-env-wrap" role="button" tabindex="0" aria-label="Mở lá thư tri ân từ Team A-005">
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
              <button type="button" class="trb-open-btn" id="trb-open-letter-btn">Mở thư →</button>
            </div>
          </div>
          ${canDismiss ? `<button type="button" class="trb-close trb-env-close-fixed" id="trb-env-close">Đóng</button>` : ''}`;

        const wrap = bg.querySelector('#trb-env-wrap');
        setTimeout(() => { if (wrap && wrap.isConnected) wrap.classList.add('is-floating'); }, 980);

        let opened = false;
        const triggerOpen = () => {
          if (opened) return;
          opened = true;
          const sc = bg.querySelector('#trb-env-scene');
          if (sc) sc.classList.add('is-opening');
          audio.playChime('open');
          audio.startMusic();
          setTimeout(() => {
            if (closing) return;
            startedAt = performance.now();
            chEnter = startedAt;
            chapter = 1;
            slideDir = 'next';
            renderChapter();
          }, 720);
        };

        wrap.addEventListener('click', triggerOpen);
        wrap.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); triggerOpen(); } });
        bg.querySelector('#trb-open-letter-btn').addEventListener('click', (e) => { e.stopPropagation(); triggerOpen(); });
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
                <p class="trb-lead" style="margin-bottom:0">Tụi em đã cùng nhau mày mò, thử sai rồi sửa lại từng chút một để làm nên AutoCVAT Studio.</p>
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
                <img src="${TEAM_LOGO_WIDE_URL}" width="850" height="272" decoding="async" alt="Crack The Egg · Team A-005">
              </div>
            </div>`;
        }

        const dots = [1, 2, 3, 4].map(i => `<span class="trb-dot ${i === chapter ? 'is-active' : (i < chapter ? 'is-done' : '')}"></span>`).join('');
        const isMuted = audio.isMuted();
        bg.innerHTML = `
          ${buildMotesHtml()}
          <div class="trb-stage">
            <div class="trb-top">
              <span class="trb-kicker">Tri ân · Team A-005</span>
              <div class="trb-dots" aria-hidden="true">${dots}</div>
              <div class="trb-top-right">
                <button type="button" class="trb-audio-btn ${isMuted ? 'is-muted' : ''}" id="trb-audio-toggle" title="Bật / Tắt nhạc nền">
                  <span class="trb-eq" aria-hidden="true"><i></i><i></i><i></i></span>
                  <span>${isMuted ? 'Đang tắt nhạc' : 'Nhạc nền'}</span>
                </button>
                <span style="font-size:13.5px;font-weight:800;color:#64748b">${chapter} / 4</span>
              </div>
            </div>
            <div class="trb-chapter ${slideDir === 'prev' ? 'dir-prev' : 'dir-next'}">${content}</div>
            <div class="trb-foot">
              <button type="button" class="trb-btn" id="trb-prev" ${chapter === 1 ? 'disabled' : ''}>← Quay lại</button>
              <button type="button" class="trb-btn is-primary" id="trb-next">${chapter < 4 ? 'Tiếp tục →' : isLanding ? 'Khám phá trang giới thiệu →' : 'Bắt đầu khám phá Studio →'}</button>
            </div>
          </div>
          ${canDismiss ? `<button type="button" class="trb-close trb-env-close-fixed" id="trb-close-btn">Đóng</button>` : ''}`;

        bg.querySelector('#trb-audio-toggle').onclick = () => {
          const m = audio.toggleMute();
          const btn = bg.querySelector('#trb-audio-toggle');
          if (btn) {
            btn.classList.toggle('is-muted', m);
            btn.querySelector('span:last-child').textContent = m ? 'Đang tắt nhạc' : 'Nhạc nền';
          }
        };
        if (bg.querySelector('#trb-close-btn')) {
          bg.querySelector('#trb-close-btn').onclick = () => closeAndLog(chapter === 4);
        }
        bg.querySelector('#trb-prev').onclick = () => {
          if (chapter > 1) {
            recordChapterTime();
            chapter--;
            slideDir = 'prev';
            audio.playChime('page');
            renderChapter();
          }
        };
        bg.querySelector('#trb-next').onclick = () => {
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

  /* ---------- Interactive Live Post-Tribute Onboarding Flow ---------- */
  function startPostTributeOnboarding(requireSetup) {
    if (!window.acvScreenTips || !window.acvScreenTips.pointTo) return;
    // 1. Nhắc vị trí xem lại Tri ân (nháy ngay nút Hồ sơ)
    window.acvScreenTips.pointTo(
      '#profile-btn',
      'Xem lại lá thư tri ân bất kỳ lúc nào',
      'Bạn luôn có thể mở lại lá thư tri ân của Team A-005 bất kỳ lúc nào trong Hồ sơ → Xem lại tri ân hoặc trong Cài đặt tài khoản.',
      requireSetup ? 'Tiếp tục thiết lập tài khoản →' : 'Bắt đầu hướng dẫn →',
      () => {
        if (requireSetup) {
          // 2a. Bấm thật vào nút Hồ sơ đang có dấu nháy để mở menu
          window.acvScreenTips.pointTo(
            '#profile-btn',
            'Bước bắt buộc (1/2) · Mở menu Hồ sơ',
            'Hãy bấm trực tiếp vào nút Hồ sơ đang nhấp nháy phía trên để mở bảng tùy chọn tài khoản nhé!',
            'Mở menu Hồ sơ →',
            () => {
              const dd = document.getElementById('profile-dd');
              const pb = document.getElementById('profile-btn');
              if (dd && dd.hidden && pb) pb.click();
              // 2b. Bấm thật vào nút Cài đặt tài khoản ngay trong menu vừa mở
              setTimeout(() => {
                window.acvScreenTips.pointTo(
                  '#btn-open-settings',
                  'Bước bắt buộc (2/2) · Mở Cài đặt tài khoản',
                  'Bấm vào "Cài đặt tài khoản" đang nhấp nháy để chọn Avatar hoặc viết câu Quote cá nhân của bạn!',
                  'Mở Cài đặt →',
                  () => {
                    window._acvOnboardingAwaitingSetup = true;
                    const openSet = document.getElementById('btn-open-settings');
                    const m = document.getElementById('modal-user-settings');
                    if (m && m.hidden && openSet) openSet.click();
                    // 2c. Gợi ý nổi gọn (không che form) gắn dấu nháy vào nút Lưu cài đặt
                    setTimeout(() => {
                      if (window.acvScreenTips.hintBeacon) {
                        window.acvScreenTips.hintBeacon(
                          '#user-settings-form button[type="submit"]',
                          'Thiết lập hồ sơ của bạn',
                          'Hãy chọn Avatar hoặc viết câu Quote yêu thích ở trên, rồi bấm nút "Lưu cài đặt" đang nhấp nháy để hoàn tất!'
                        );
                      }
                    }, 180);
                  },
                  { mandatory: true, interactiveClick: true, beaconLabel: 'Bấm Cài đặt' }
                );
              }, 120);
            },
            { mandatory: true, interactiveClick: true, beaconLabel: 'Bấm Hồ sơ' }
          );
        } else {
          launchOptionalStudioTips();
        }
      },
      { mandatory: true, beaconLabel: 'Xem lại ở đây' }
    );
  }

  function launchOptionalStudioTips() {
    if (!window.acvScreenTips) return;
    window.acvScreenTips.start('studio', {
      onSkip: () => {
        if (window.acvScreenTips.pointTo) {
          window.acvScreenTips.pointTo(
            '#profile-btn',
            'Xem lại Screen Tips bất kỳ lúc nào',
            'Bạn đã tạm bỏ qua hướng dẫn. Khi cần, bạn luôn có thể mở lại trong Hồ sơ → Cài đặt tài khoản hoặc bấm nút "Hướng dẫn" trên thanh điều hướng!',
            'Đã hiểu ✓',
            null,
            { beaconLabel: 'Mở lại ở đây' }
          );
        }
      },
    });
  }

  window.acvTribute = {
    fetchCms,
    open: openTribute,
    startPostTributeOnboarding,
    launchOptionalStudioTips,
  };
})();
