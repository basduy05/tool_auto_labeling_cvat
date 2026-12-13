/* ===== AutoCVAT Screen Tips (Spotlight Guided Tour), Quest Completion Toast & Level-Up Celebration ===== */
(function () {
  'use strict';

  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  /* ---------- 1. Quest Completion Toast (works on Studio & Landing) ---------- */
  function ensureToastStack() {
    let stack = document.getElementById('acv-qtoast-stack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'acv-qtoast-stack';
      stack.className = 'acv-qtoast-stack';
      document.body.appendChild(stack);
    }
    return stack;
  }

  function showQuestToast(title, expGained, opts) {
    const o = opts || {};
    const onStudio = location.pathname.startsWith('/studio') || location.pathname.startsWith('/m31/ace/app');
    const stack = ensureToastStack();
    stack.querySelector('[data-quest-reminder]')?.remove();
    const el = document.createElement('div');
    el.className = 'acv-qtoast';
    if (o.reminder) el.dataset.questReminder = '';
    const studioBtn = !onStudio
      ? `<a class="is-primary" href="/studio">Quay lại Studio →</a>`
      : `<button type="button" class="is-primary" data-open-quests>Xem nhiệm vụ</button>`;
    el.innerHTML = `
      <div class="acv-qtoast-head">
        <span class="acv-qtoast-badge">${o.avatar ? '✓ Đã cập nhật ảnh đại diện' : o.reminder ? 'Nhiệm vụ tiếp theo' : '✓ Hoàn thành nhiệm vụ'}</span>
        ${expGained ? `<span class="acv-qtoast-exp">+${Number(expGained)} EXP</span>` : ''}
      </div>
      <div class="acv-qtoast-title">${esc(title)}</div>
      ${o.next ? `<p class="acv-qtoast-next">${esc(o.next)}</p>` : ''}
      <div class="acv-qtoast-actions">
        ${!o.avatar || o.next ? studioBtn : ''}
        <button type="button" data-dismiss>Đóng</button>
      </div>`;
    stack.appendChild(el);
    const remove = () => el.remove();
    el.querySelector('[data-dismiss]').onclick = remove;
    const openBtn = el.querySelector('[data-open-quests]');
    if (openBtn) openBtn.onclick = () => { remove(); if (window.acvOpenQuests) window.acvOpenQuests(); };
    setTimeout(remove, o.duration || 8500);
  }

  /* ---------- 2. Level-Up Celebration Popup + 60fps Confetti ---------- */
  function celebrateLevelUp(level, levelTitle, totalExp) {
    if (document.getElementById('modal-level-up')) return;
    const onStudio = location.pathname.startsWith('/studio') || location.pathname.startsWith('/m31/ace/app');
    const bg = document.createElement('div');
    bg.id = 'modal-level-up';
    bg.className = 'acv-lvlup-backdrop';
    bg.setAttribute('role', 'dialog');
    bg.setAttribute('aria-modal', 'true');
    const canvas = document.createElement('canvas');
    canvas.className = 'acv-lvlup-canvas';
    bg.appendChild(canvas);
    const box = document.createElement('div');
    box.className = 'acv-lvlup-box';
    box.innerHTML = `
      <div class="acv-lvlup-kicker">CHÚC MỪNG LÊN CẤP!</div>
      <div class="acv-lvlup-crest">LV.${Number(level || 2)}</div>
      <h3 class="acv-lvlup-title">Thăng hạng thành công!</h3>
      <div class="acv-lvlup-rank">${esc(levelTitle || 'Chuyên viên')} · ${Number(totalExp || 0)} EXP</div>
      <p class="acv-lvlup-desc">Tuyệt vời! Bạn vừa tích luỹ đủ điểm kinh nghiệm từ các thao tác thực tế trên AutoCVAT Studio để bước lên cấp độ mới.</p>
      <div class="acv-lvlup-btns">
        ${!onStudio ? `<a class="is-primary" href="/studio">Quay lại AutoCVAT Studio →</a>` : `<button type="button" class="is-primary" data-close>Tiếp tục trên Studio</button>`}
        ${!onStudio ? `<button type="button" data-close>Ở lại trang này</button>` : ''}
      </div>`;
    bg.appendChild(box);
    document.body.appendChild(bg);

    // Lightweight 60fps Neo-Brutalist confetti burst
    const ctx = canvas.getContext('2d');
    let raf = 0;
    const resize = () => { canvas.width = window.innerWidth; canvas.height = window.innerHeight; };
    resize();
    const colors = ['#fbbf24', '#0f172a', '#22c55e', '#3b82f6', '#ef4444', '#ffffff'];
    const parts = Array.from({ length: 75 }, () => ({
      x: canvas.width / 2 + (Math.random() - 0.5) * 160,
      y: canvas.height * 0.42,
      vx: (Math.random() - 0.5) * 12,
      vy: -Math.random() * 11 - 4,
      w: 7 + Math.random() * 6,
      h: 5 + Math.random() * 5,
      rot: Math.random() * 6.28,
      vr: (Math.random() - 0.5) * 0.25,
      c: colors[Math.floor(Math.random() * colors.length)],
    }));
    const draw = () => {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      let alive = false;
      for (const p of parts) {
        p.x += p.vx; p.y += p.vy; p.vy += 0.28; p.vx *= 0.99; p.rot += p.vr;
        if (p.y < canvas.height + 40) alive = true;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.c;
        ctx.strokeStyle = '#000';
        ctx.lineWidth = 1.2;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.strokeRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.restore();
      }
      if (alive) raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);

    const close = () => {
      cancelAnimationFrame(raf);
      bg.remove();
    };
    box.querySelectorAll('[data-close]').forEach(b => b.onclick = close);
    bg.addEventListener('click', (e) => { if (e.target === bg) close(); });
  }

  /* ---------- 3. Complete a one-time interactive quest ---------- */
  async function completeQuest(action, detail) {
    try {
      const r = await fetch('/api/quests/track', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, detail: detail || '', scope: document.getElementById('btn-landing-tips') ? 'landing' : 'studio' }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) return d;
      if (d.newly_completed) {
        if (window.acvRefreshMe) window.acvRefreshMe();
        else {
          showQuestToast(d.quest_title || action, d.exp_gained || 0);
          if (d.level_up) setTimeout(() => celebrateLevelUp(d.level, d.level_title, d.exp), 650);
        }
      }
      return d;
    } catch (_) {
      return null;
    }
  }

  /* ---------- 4. Comprehensive Screen Tips Definitions ---------- */
  function studioSteps() {
    return [
      {
        id: 'purpose',
        title: 'Một lô ảnh cần bàn giao hôm nay',
        body: 'Bạn có một lô ảnh đường phố và cần biết ảnh nào có thể duyệt nhanh, ảnh nào phải sửa kỹ. Studio tạo hoặc đọc nhãn, đối chiếu với model và gom phần việc cần kiểm tra. Bạn quyết định nhãn nào được giữ trước khi bàn giao sang CVAT.',
        tip: 'Ví dụ xuyên suốt là bộ ảnh đường phố chạng vạng với ô tô, người đi bộ và đèn giao thông.',
      },
      {
        id: 'images-only',
        title: 'Có ảnh nhưng chưa có nhãn',
        body: 'Bạn vừa nhận một thư mục ảnh thô. Nạp ảnh vào Studio và dùng nguồn Pre-label mặc định. YOLO11s tạo box ban đầu để bạn có điểm xuất phát, rồi PAL5 giúp nhận diện vùng cần xem kỹ. Nếu ảnh tối làm model bỏ sót người đi bộ, bạn vẫn có thể phát hiện và bổ sung khi duyệt.',
        tip: 'Nếu chưa quen, thử chấm một ảnh đại diện trước khi xử lý cả lô.',
      },
      {
        id: 'existing-labels',
        title: 'Đã có nhãn và muốn kiểm tra chất lượng',
        body: 'Bạn nhận một ZIP chứa ảnh và XML từ CVAT. Studio phân loại tệp và báo vấn đề đầu vào, chẳng hạn ảnh thiếu nhãn. Khi mục tiêu là kiểm tra bộ nhãn đã có, chọn nguồn nhãn tải lên để đối chiếu với PAL5. Bản gốc vẫn dùng được để so sánh với nháp.',
        tip: 'Bộ mới giới hạn 30 ảnh. Lô lớn được Studio tự chia để bạn xử lý từng phần.',
      },
      {
        id: 'prioritize',
        title: 'Nhiều ảnh, nên xem ảnh nào trước?',
        body: 'Sau khi chấm, dùng báo cáo để tìm ảnh và lớp cần chú ý. Ví dụ, nếu nhiều box đèn giao thông bị cảnh báo, mở vài ảnh minh họa để xem lỗi có lặp lại. Gợi ý công sửa giúp ưu tiên theo số thao tác ước tính. Điểm đối chiếu chỉ phản ánh mức khớp với model.',
        tip: 'Điểm thấp là tín hiệu cần kiểm tra. Điểm cao vẫn có thể đi cùng lỗi mà cả model và nhãn gốc cùng bỏ qua.',
      },
      {
        id: 'review-box',
        title: 'Một ảnh có box đúng, sai và nghi thiếu',
        body: 'Giả sử ảnh có ô tô được khoanh đúng, một box thừa và một người đi bộ bị bỏ sót. So sánh nháp với nhãn gốc, giữ box đúng, bỏ box thừa và kiểm tra vùng tím trước khi thêm. Với ảnh này, Hybrid giúp giữ phần làm được và sửa phần còn lại.',
        tip: 'Full phù hợp khi có thể dùng toàn bộ box đủ điều kiện. Chọn Manual khi ảnh cần vẽ lại trên CVAT.',
      },
      {
        id: 'batch-review',
        title: 'Nhiều ảnh có cùng kiểu sửa',
        body: 'Khi nhiều ảnh chỉ cần vài chỉnh sửa tương tự, xem trước gợi ý PAL5 để đối chiếu bản gốc và bản nháp. Bạn có thể lưu gợi ý cho các ảnh dễ xác nhận và bỏ chọn ảnh còn nghi ngờ để duyệt riêng. Chỉ những ảnh bạn chọn mới được áp dụng.',
        tip: 'Confidence, nếu có, là thông tin của nguồn tạo box. Mức độ khớp với model và quyết định duyệt vẫn cần được xem riêng.',
      },
      {
        id: 'resume',
        title: 'Đang duyệt dở và cần quay lại sau',
        body: 'Lưu bản nháp khi đã quyết định giữ, bỏ hoặc sửa nhãn của ảnh. Nếu tải lại trong cùng tab, Studio khôi phục ảnh và phần đang thao tác. Khi vào lại bộ từ thư viện, bạn có thể chọn tiếp tục tiến trình đã ghi nhận.',
        tip: 'Ghi lý do ngắn khi quyết định khác gợi ý, chẳng hạn giữ xe bị che vì vẫn nhìn thấy đủ phần thân xe.',
      },
      {
        id: 'handoff',
        title: 'Sẵn sàng bàn giao nhãn vào CVAT',
        body: 'Sau khi duyệt và lưu các ảnh trong bộ, kiểm tra nhãn sẽ gửi ở bước CVAT. Chọn Job có sẵn hoặc tạo Task mới, kiểm tra đúng máy chủ, đích và danh sách ảnh trước khi xác nhận. Studio chỉ dùng các bản nháp đã duyệt cho lượt gửi.',
        tip: 'Nếu chỉ cần trao đổi với nhóm trước khi ghi CVAT, xuất báo cáo hoặc nhãn từ Studio để kiểm tra chung.',
      },
    ];
  }

  function landingSteps() {
    return [
      {
        sel: '.topbar-inner',
        title: 'Thanh điều hướng & Truy cập Studio',
        body: 'Thanh đầu trang có lối tắt đến Thành viên, Mã QR, Hướng dẫn và AutoCVAT Studio. Các phần nội dung dự án nằm bên dưới.',
      },
      {
        sel: '.hero-title',
        title: 'Tổng quan dự án M31 × AutoCVAT Studio',
        body: 'Tái lập phương pháp PAL (CVPR 2026) để tách bạch ảnh đáng học và ảnh tốn công sửa, giúp tối ưu chi phí gán nhãn trên CVAT.',
      },
      {
        sel: '.cta-row',
        title: 'Các lối tắt chính',
        body: 'Quét QR lấy mã nguồn, nhảy nhanh tới Sơ đồ luồng & Mô phỏng 3D, hoặc mở trực tiếp AutoCVAT Studio.',
      },
      {
        sel: '.stats',
        title: 'Các chỉ số thực nghiệm cốt lõi',
        body: 'Tóm tắt quy mô thử nghiệm: 10k pool train / 1k test khoá SHA-256, 4 vòng Active Learning, 3 chỉ số chấm điểm và 5 luồng thực thi.',
      },
      {
        sel: '#qr',
        title: 'Thẻ Mã QR & Lá chắn bảo mật',
        body: 'Quét mã QR để lấy mã nguồn dự án. Có thể bấm nút bên dưới để bật/tắt lá chắn che QR khi trình chiếu nơi đông người.',
      },
      {
        sel: '#story',
        title: '01 · Câu chuyện phát triển',
        body: 'Theo dõi hành trình từ bài toán thực tế gán nhãn tốn thời gian đến giải pháp chấm điểm pre-label của Team A-005.',
      },
      {
        sel: '#problem',
        title: '02 · Vấn đề & Hướng đi PAL (CVPR 2026)',
        body: 'So sánh trực quan giữa cách gán nhãn truyền thống và phương pháp PAL ưu tiên đúng ảnh mang lại giá trị học cao nhất.',
      },
      {
        sel: '.hud-btns',
        title: '03 · Kiến trúc & Mô phỏng 3D tương tác',
        body: 'Dùng các nút dưới mô phỏng để thả khung hình qua từng tuyến. Tiếp theo, hướng dẫn sẽ mở Kiến trúc tổng thể và Chi tiết mô hình.',
        tip: 'Mẹo: Khám phá Mô phỏng 3D ở đây sẽ giúp bạn hoàn thành nhiệm vụ +10 EXP trên Studio!',
      },
      {
        sel: '#features',
        title: '04 · Nền tảng AutoCVAT Studio & Hướng dẫn cài đặt',
        body: 'Tổng hợp các tính năng nổi bật của hệ sinh thái AutoCVAT Studio cùng quy trình cài đặt 3 bước nhanh gọn.',
      },
      {
        sel: '#team',
        title: 'Đội ngũ Team A-005 · Crack The Egg',
        body: 'Thông tin các thành viên thực hiện dự án cùng vai trò và liên kết GitHub của từng người.',
      },
      { sel: '#btn-landing-tribute', title: 'Xem lại thư tri ân', body: 'Trên máy tính, bấm Xem lại thư trên thanh đầu trang để đọc lại lời cảm ơn và nghe nhạc nền.' },
      { sel: '#h-3d', title: 'Chuyển giữa 2D và 3D', body: 'Dùng nút này để đổi chế độ mô phỏng. Hai chế độ dùng chung các trạm và kịch bản.' },
      { sel: '#h-view', title: 'Toàn cảnh và Bám theo', body: 'Chọn Toàn cảnh để thấy toàn bộ luồng, hoặc Bám theo để quan sát từng khung hình đi qua các trạm.' },
      { sel: '.arch-tab[data-tab="system"]', title: 'Mở Kiến trúc tổng thể', body: 'Tab này hiển thị cách các khối xử lý nối với nhau, từ đầu vào đến kết quả trên CVAT.' },
      { sel: '#sys .sys-node', dock: true, nearby: true, title: 'Xem từng khối kiến trúc', body: 'Rê chuột hoặc chạm vào một khối để xem dữ liệu vào, dữ liệu ra và vai trò của khối đó.' },
      { sel: '.arch-tab[data-tab="models"]', title: 'Mở Chi tiết mô hình', body: 'Tab này liệt kê các mô hình, bộ trọng số và quy tắc đánh giá đang dùng.' },
      { sel: '#models .model:not([hidden]) .model-h', dock: true, nearby: true, title: 'Mở thông số của mô hình', body: 'Bấm vào thẻ để xem thông số. Dùng bộ lọc phía trên để chuyển nhóm mô hình.' },
      { sel: '#btn-landing-tips', title: 'Xem lại hướng dẫn Landing', body: 'Khi cần, bấm Hướng dẫn trên thanh đầu trang. Chọn Xem toàn bộ hướng dẫn hoặc chọn phần bạn muốn xem lại.' },
    ];
  }

  const tipSections = {
    landing: [
      ['overview', 'Tổng quan và điều hướng', [0, 1, 2, 3]],
      ['project', 'Mã QR và câu chuyện dự án', [4, 5, 6]],
      ['flow', 'Sơ đồ luồng, 2D/3D và Toàn cảnh', [7, 11, 12]],
      ['system', 'Kiến trúc tổng thể', [13, 14]],
      ['models', 'Chi tiết mô hình', [15, 16]],
      ['team', 'Cài đặt và thành viên', [8, 9]],
      ['letter', 'Xem lại thư tri ân', [10]],
      ['recap', 'Xem lại hướng dẫn', [17]],
    ],
    studio: [
      ['overview', 'Studio giúp gì khi bàn giao ảnh?', [0]],
      ['import', 'Có ảnh thô hoặc nhãn sẵn', [1, 2]],
      ['review', 'Ưu tiên ảnh và quyết định giữ nhãn', [3, 4, 5, 6]],
      ['transfer', 'Bàn giao vào CVAT', [7]],
    ],
  };

  function stepsFor(scope, section) {
    const raw = scope === 'landing' ? landingSteps() : studioSteps();
    const sections = section === 'flow' ? ['flow', 'system', 'models'] : [section];
    return applyOverrides(raw, scope).filter(s => !section || sections.includes(s.section));
  }

  function seenTour(scope) {
    try { return localStorage.getItem('acv_screen_tips_seen_' + scope) === '1'; } catch { return false; }
  }

  function bindTipsMenu(button, scope, options = {}) {
    if (!button) return;
    const wrap = document.createElement('div');
    wrap.className = 'st-menu-wrap';
    button.before(wrap);
    wrap.append(button);
    button.setAttribute('aria-expanded', 'false');
    const menu = document.createElement('div');
    menu.className = 'st-menu';
    menu.id = `st-menu-${scope}`;
    menu.hidden = true;
    button.setAttribute('aria-controls', menu.id);
    wrap.append(menu);
    const close = () => { menu.hidden = true; button.setAttribute('aria-expanded', 'false'); };
    const items = [['', scope === 'studio' ? 'Xem toàn bộ tình huống' : 'Xem toàn bộ hướng dẫn'], ...tipSections[scope].filter(([id]) => id !== 'recap')];
    for (const [section, label] of items) {
      const item = document.createElement('button');
      item.type = 'button';
      item.textContent = label;
      item.onclick = () => { close(); startScreenTips(scope, { section }); };
      if (section) item.dataset.section = section;
      menu.append(item);
    }
    button.onclick = async () => {
      await options.ready;
      if (!seenTour(scope)) return startScreenTips(scope);
      if (!menu.hidden) return close();
      for (const item of menu.querySelectorAll('[data-section]')) {
        const steps = stepsFor(scope, item.dataset.section);
        const available = steps.some(s => stepTarget(s));
        item.hidden = scope === 'landing' && !available;
      }
      menu.style.translate = '';
      menu.hidden = false;
      const box = menu.getBoundingClientRect();
      const shift = Math.max(0, 8 - box.left) - Math.max(0, box.right + 8 - window.innerWidth);
      if (shift) menu.style.translate = `${shift}px`;
      button.setAttribute('aria-expanded', 'true');
    };
    document.addEventListener('click', (e) => { if (!wrap.contains(e.target)) close(); });
    wrap.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !menu.hidden) { close(); button.focus(); }
    });
  }

  function isVisible(el) {
    if (!el) return false;
    if (el.closest('[hidden]')) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return r.width > 4 && r.height > 4;
  }

  function applyOverrides(steps, prefix) {
    const ov = (window.acvCmsData && window.acvCmsData.tips_overrides) || {};
    return tipSections[prefix].flatMap(([section, , indexes]) => indexes.map(i => {
      const s = steps[i];
      const key = prefix === 'studio' ? 'studio_scenario_' + s.id : `${prefix}_${i}`;
      const o = ov[key] || (prefix === 'landing' && ov.landing?.[i]);
      if (!o) return { ...s, section, scope: prefix };
      return {
        ...s,
        section,
        scope: prefix,
        disabled: o.enabled === false,
        title: o.title || s.title,
        body: o.body || s.body,
        tip: o.tip !== undefined && o.tip !== '' ? o.tip : s.tip,
      };
    })).filter(s => !s.disabled);
  }

  function stepTarget(step, activate = false) {
    let target = document.querySelector(step.sel);
    if (!target || target.hasAttribute('hidden')) return null;
    const pane = target.closest('.arch-pane');
    const page = target.closest('.page');
    const tab = pane?.dataset.pane || step.section;
    const control = step.scope === 'landing' ? document.querySelector(`.arch-tab[data-tab="${tab}"]`) : null;
    if (control?.disabled) return null;
    if (activate && (page?.hidden || control?.getAttribute('aria-selected') === 'false')) control?.click();
    if (!control && !isVisible(target)) return null;
    return target;
  }

  let activeTour = null;
  let activeHint = null;

  /* Force any .reveal ancestor/self/descendant to settle immediately (eliminates 22px transform drift) */
  function settleReveal(el) {
    if (!el) return;
    const nodes = [];
    let cur = el;
    while (cur && cur !== document.body) {
      if (cur.classList && cur.classList.contains('reveal') && !cur.classList.contains('in')) nodes.push(cur);
      cur = cur.parentElement;
    }
    el.querySelectorAll?.('.reveal:not(.in)').forEach(n => nodes.push(n));
    nodes.forEach(n => {
      n.style.transition = 'none';
      n.classList.add('in');
      void n.offsetHeight;
      n.style.transition = '';
    });
  }

  function getStickyHeaderHeight() {
    const hdr = document.querySelector('header.topbar, header.topbar-wrap, .topbar');
    if (!hdr) return 0;
    const cs = getComputedStyle(hdr);
    if (cs.position !== 'sticky' && cs.position !== 'fixed') return 0;
    const r = hdr.getBoundingClientRect();
    return r.bottom > 0 ? Math.ceil(r.bottom) : 0;
  }

  /* Smart scroll that accounts for sticky topbar & leaves space for popover */
  function scrollToTarget(el, bottomReserve) {
    if (!el) return;
    const inHeader = !!el.closest('header.topbar, header.topbar-wrap, .topbar');
    if (inHeader && el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom <= window.innerHeight) return;
    const hdrH = getStickyHeaderHeight();
    const r = el.getBoundingClientRect();
    const vh = window.innerHeight;
    const safeTop = hdrH + 18;
    const isMobile = window.innerWidth <= 760;
    const reserveBot = bottomReserve ?? (isMobile ? 250 : 120);
    const docTop = window.scrollY + r.top;
    let desired = window.scrollY;
    if (r.height > vh - safeTop - reserveBot) {
      // Tall element: align top cleanly just below sticky header
      desired = Math.max(0, docTop - safeTop);
    } else if (r.top < safeTop || r.bottom > vh - reserveBot) {
      // Medium/small element: place comfortably in upper-middle viewport
      const freeH = Math.max(80, vh - safeTop - reserveBot - r.height);
      desired = Math.max(0, docTop - safeTop - Math.min(freeH * 0.35, 90));
    }
    if (Math.abs(desired - window.scrollY) > 6) {
      window.scrollTo({ top: desired, behavior: 'smooth' });
    }
  }

  /* Continuous 60fps rAF rect tracker so spotlight/mask/beacon NEVER drift during smooth scroll or resize */
  function startTracker(getTarget, onLayout) {
    let rafId = 0;
    let lastSig = '';
    function tick() {
      const el = getTarget();
      if (el && isVisible(el)) {
        const r = el.getBoundingClientRect();
        const sig = `${Math.round(r.top * 2)}|${Math.round(r.left * 2)}|${Math.round(r.width * 2)}|${Math.round(r.height * 2)}|${window.innerWidth}|${window.innerHeight}|${el.getAttribute('aria-expanded')}`;
        if (sig !== lastSig) {
          lastSig = sig;
          onLayout(el, r);
        }
      }
      rafId = requestAnimationFrame(tick);
    }
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }

  /* Create 4-pane click-through mask around target rect so target stays 100% clickable */
  function createMaskSet() {
    const panes = ['t', 'r', 'b', 'l'].map(() => {
      const d = document.createElement('div');
      d.className = 'st-mask';
      document.body.appendChild(d);
      return d;
    });
    function layout(top, left, width, height) {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const right = left + width;
      const bottom = top + height;
      panes[0].style.cssText = `top:0;left:0;width:${vw}px;height:${Math.max(0, top)}px`;
      panes[2].style.cssText = `top:${Math.min(vh, bottom)}px;left:0;width:${vw}px;height:${Math.max(0, vh - bottom)}px`;
      panes[3].style.cssText = `top:${Math.max(0, top)}px;left:0;width:${Math.max(0, left)}px;height:${Math.max(0, bottom - top)}px`;
      panes[1].style.cssText = `top:${Math.max(0, top)}px;left:${Math.min(vw, right)}px;width:${Math.max(0, vw - right)}px;height:${Math.max(0, bottom - top)}px`;
    }
    function remove() { panes.forEach(p => p.remove()); }
    return { layout, remove };
  }

  function createBeacon() {
    const el = document.createElement('div');
    el.className = 'st-beacon';
    el.innerHTML = '<span class="st-beacon-dot"></span>';
    el.setAttribute('aria-hidden', 'true');
    document.body.appendChild(el);
    function place(clampedRect) {
      const right = clampedRect.left + clampedRect.width;
      const bottom = clampedRect.top + clampedRect.height;
      const bx = Math.max(10, Math.min(window.innerWidth - 10, right));
      const by = Math.max(10, Math.min(window.innerHeight - 10, bottom));
      el.style.left = bx + 'px';
      el.style.top = by + 'px';
    }
    return { el, place, remove: () => el.remove() };
  }

  function computeClampedSpot(r, targetEl) {
    const pad = 6;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const inHeader = !!targetEl.closest('header.topbar, header.topbar-wrap, .topbar');
    const minTop = inHeader ? 4 : Math.max(6, getStickyHeaderHeight() + 4);
    const rawTop = r.top - pad;
    const rawBot = r.bottom + pad;
    const top = Math.max(minTop, Math.min(vh - 48, rawTop));
    const maxBot = vh - 10;
    const bottom = Math.max(top + 28, Math.min(maxBot, rawBot));
    const left = Math.max(6, Math.min(vw - 48, r.left - pad));
    const right = Math.max(left + 32, Math.min(vw - 6, r.right + pad));
    return { top, left, width: right - left, height: bottom - top };
  }

  function placePopover(pop, spotRect, preferSide = false) {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const gap = 12;
    const pw = pop.offsetWidth;
    const content = pop.querySelector('.st-content');
    const ph = pop.scrollHeight + (content ? content.scrollHeight - content.clientHeight : 0) + 6;
    const bottom = spotRect.top + spotRect.height;
    const right = spotRect.left + spotRect.width;
    const above = spotRect.top - gap * 2;
    const below = vh - bottom - gap * 2;
    let height = Math.min(ph, vh - gap * 2);
    let left = vw > 760 ? spotRect.left : (vw - pw) / 2;
    let top;
    const spaceRight = vw - right >= pw + gap * 2;
    const spaceLeft = spotRect.left >= pw + gap * 2;
    if (preferSide && (spaceRight || spaceLeft)) {
      left = spaceLeft ? spotRect.left - pw - gap : right + gap;
      top = spotRect.top;
    } else if (below >= height) top = bottom + gap;
    else if (above >= height) top = spotRect.top - height - gap;
    else if (spaceRight || spaceLeft) {
      left = spaceRight ? right + gap : spotRect.left - pw - gap;
      top = spotRect.top;
    } else {
      height = Math.min(height, Math.max(110, above, below));
      top = above >= below ? spotRect.top - height - gap : bottom + gap;
    }
    pop.style.maxHeight = `${height}px`;
    pop.style.top = `${Math.round(Math.max(gap, Math.min(vh - height - gap, top)))}px`;
    pop.style.left = `${Math.round(Math.max(gap, Math.min(vw - pw - gap, left)))}px`;
  }

  function placeTourCard(pop, target, spot) {
    const profile = target.id === 'profile-btn';
    const dropdown = profile && document.getElementById('profile-dd');
    if (dropdown && isVisible(dropdown)) {
      const rect = dropdown.getBoundingClientRect();
      const left = Math.min(spot.left, rect.left);
      const right = Math.max(spot.left + spot.width, rect.right);
      const bottom = Math.max(spot.top + spot.height, rect.bottom);
      placePopover(pop, { ...spot, left, width: right - left, height: bottom - spot.top }, true);
    } else {
      placePopover(pop, spot, profile);
    }
  }

  function placeNearbyNext(button, panel, anchor, pointer) {
    const margin = 10;
    const gap = 12;
    const target = anchor.getBoundingClientRect();
    const model = anchor.closest('.model')?.getBoundingClientRect();
    const bounds = model || target;
    const minTop = Math.max(margin, getStickyHeaderHeight() + margin);
    button.hidden = true;
    if (bounds.bottom <= minTop || bounds.top >= innerHeight - margin) return;
    const detail = anchor.closest('#sys')?.querySelector('.sys-pop:not([hidden])');
    const obstacles = [panel.getBoundingClientRect(), detail?.getBoundingClientRect()].filter(Boolean);
    button.hidden = false;
    const w = button.offsetWidth;
    const h = button.offsetHeight;
    const maxLeft = innerWidth - w - margin;
    const maxTop = innerHeight - h - margin;
    const x = target.left + pointer.x;
    const y = target.top + pointer.y;
    const left = Math.max(margin, Math.min(maxLeft, x - w / 2));
    const top = Math.max(minTop, Math.min(maxTop, y - h / 2));
    const positions = [
      [left, target.top - h - gap],
      [left, bounds.bottom + gap],
      [target.right + gap, top],
      [target.left - w - gap, top],
    ];
    const distance = ([l, t]) => Math.hypot(Math.max(l - x, 0, x - l - w), Math.max(t - y, 0, y - t - h));
    const free = positions.filter(([l, t]) => l >= margin && t >= minTop && l <= maxLeft && t <= maxTop &&
      !obstacles.some(r => l < r.right + 5 && l + w > r.left - 5 && t < r.bottom + 5 && t + h > r.top - 5));
    free.sort((a, b) => distance(a) - distance(b));
    if (!free.length || distance(free[0]) > 180) {
      button.hidden = true;
      return;
    }
    button.style.left = `${Math.round(free[0][0])}px`;
    button.style.top = `${Math.round(free[0][1])}px`;
  }

  function stopHintBeacon() {
    if (activeHint) { activeHint.stop(); activeHint = null; }
  }

  /* Non-blocking companion beacon + corner hint while user actively interacts with UI */
  function hintBeacon(sel, title, body, opts) {
    stopHintBeacon();
    const o = opts || {};
    const target = document.querySelector(sel);
    if (!target) return;
    const beacon = createBeacon();
    const card = document.createElement('div');
    card.className = 'st-hint-float';
    card.innerHTML = `
      <div class="st-head">
        <span class="st-step-pill">Hướng dẫn trực tiếp</span>
        <button type="button" class="st-close-btn" data-hb-close>Đóng</button>
      </div>
      <h4 class="st-title">${esc(title)}</h4>
      <p class="st-body">${esc(body)}</p>
      <span class="st-live-note">${esc(o.beaconLabel || 'Bấm lưu ở nút được đánh dấu.')}</span>`;
    document.body.appendChild(card);
    let expiry;

    function sync() {
      const t = document.querySelector(sel);
      if (!t || !isVisible(t)) { stop(); return; }
      const spot = computeClampedSpot(t.getBoundingClientRect(), t);
      beacon.place(spot);
      placePopover(card, spot);
    }
    function onTargetClick() { setTimeout(stop, 260); }
    function stop() {
      clearTimeout(expiry);
      window.removeEventListener('resize', sync);
      window.removeEventListener('scroll', sync, true);
      target.removeEventListener('click', onTargetClick, true);
      beacon.remove();
      card.remove();
      if (activeHint && activeHint.stop === stop) activeHint = null;
    }
    card.querySelector('[data-hb-close]').onclick = stop;
    target.addEventListener('click', onTargetClick, true);
    window.addEventListener('resize', sync);
    window.addEventListener('scroll', sync, true);
    requestAnimationFrame(sync);
    activeHint = { stop };
    if (o.duration) expiry = setTimeout(stop, o.duration);
  }

  function pointTo(sel, title, body, okLabel, onDone, opts) {
    if (activeTour) activeTour.stop();
    stopHintBeacon();
    const o = opts || {};
    const target = document.querySelector(sel);
    if (!target) { if (onDone) onDone(); return; }
    settleReveal(target);
    const mask = createMaskSet();
    const spot = document.createElement('div');
    spot.className = 'st-spot';
    const beacon = createBeacon();
    beacon.el.style.display = o.interactiveClick ? '' : 'none';
    const pop = document.createElement('div');
    pop.className = 'st-popover';
    pop.setAttribute('role', 'dialog');
    document.body.append(spot, pop);

    function layoutNow(el, r) {
      const sr = computeClampedSpot(r, el);
      mask.layout(sr.top, sr.left, sr.width, sr.height);
      spot.style.top = sr.top + 'px'; spot.style.left = sr.left + 'px';
      spot.style.width = sr.width + 'px'; spot.style.height = sr.height + 'px';
      beacon.place(sr);
      placeTourCard(pop, el, sr);
    }
    let doneCalled = false;
    function finishStep() {
      if (doneCalled) return;
      doneCalled = true;
      stop();
      if (onDone) onDone();
    }
    function onLiveTargetClick() {
      if (o.mandatory) finishStep();
      else setTimeout(finishStep, 60);
    }
    let stopTrack = null;
    function stop() {
      if (stopTrack) stopTrack();
      if (o.interactiveClick) target.removeEventListener('click', onLiveTargetClick);
      mask.remove(); spot.remove(); beacon.remove(); pop.remove();
      activeTour = null;
    }
    pop.innerHTML = `
      <div class="st-head">
        <span class="st-step-pill">${o.mandatory ? 'Hướng dẫn tương tác' : 'Ghi chú nhanh'}</span>
        ${o.mandatory ? '' : '<button type="button" class="st-close-btn" data-pt-close>Đóng</button>'}
      </div>
      <div class="st-content">
        <h4 class="st-title">${esc(title)}</h4>
        <p class="st-body">${esc(body)}</p>
        ${o.interactiveClick ? `<div class="st-live-note">${esc(o.beaconLabel || 'Bấm trực tiếp vào nút được viền vàng.')}</div>` : ''}
      </div>
      <div class="st-foot" style="justify-content:flex-end">
        <button type="button" class="st-btn is-primary" data-pt-ok>${esc(okLabel || 'Tiếp tục →')}</button>
      </div>`;
    if (pop.querySelector('[data-pt-close]')) pop.querySelector('[data-pt-close]').onclick = stop;
    const confirm = pop.querySelector('[data-pt-ok]');
    confirm.onclick = o.interactiveClick ? () => target.click() : finishStep;
    if (o.interactiveClick) target.addEventListener('click', onLiveTargetClick);
    scrollToTarget(target);
    stopTrack = startTracker(() => document.querySelector(sel), layoutNow);
    activeTour = { stop, mandatory: o.mandatory };
    o.onReady?.(pop);
    if (o.mandatory) confirm.focus({ preventScroll: true });
  }

  function startStudioScenarios(options) {
    const steps = stepsFor('studio', options.section);
    if (!steps.length) return;
    const opener = document.activeElement;
    const dialog = document.createElement('dialog');
    dialog.className = 'st-popover st-scenario';
    dialog.setAttribute('aria-labelledby', 'st-scenario-title');
    dialog.setAttribute('aria-describedby', 'st-scenario-body');
    let index = 0;

    function stop() {
      dialog.close();
      dialog.remove();
      if (activeTour?.stop === stop) activeTour = null;
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    }

    function finish(completed) {
      stop();
      if (completed) {
        if (!options.section) completeQuest('Hoàn thành hướng dẫn', 'Screen Tips AutoCVAT Studio');
      } else {
        window.dispatchEvent(new Event('acv:studio-tips-skipped'));
        options.onSkip?.();
      }
    }

    function render() {
      const step = steps[index];
      const last = index === steps.length - 1;
      const canOpenDemo = last && document.getElementById('page-datasets')?.hidden === false
        && typeof window.acvStudioTourDemo === 'function';
      dialog.innerHTML = `
        <div class="st-head">
          <span class="st-step-pill">Studio · Tình huống ${index + 1} / ${steps.length}</span>
          <button type="button" class="st-close-btn" data-st-close>Bỏ qua</button>
        </div>
        <div class="st-content">
          <h2 class="st-title" id="st-scenario-title" tabindex="-1">${esc(step.title)}</h2>
          <p class="st-body" id="st-scenario-body">${esc(step.body)}</p>
          ${step.tip ? `<p class="st-tip-note">${esc(step.tip)}</p>` : ''}
        </div>
        <div class="st-prog" aria-hidden="true"><i style="width:${(index + 1) / steps.length * 100}%"></i></div>
        <div class="st-foot">
          <button type="button" class="st-btn" data-st-prev ${index === 0 ? 'disabled' : ''}>← Trước</button>
          <div class="st-foot-r">
            ${canOpenDemo ? '<button type="button" class="st-btn" data-st-demo>Thử trên bộ demo</button>' : ''}
            <button type="button" class="st-btn is-primary" data-st-next>${last ? 'Hoàn thành' : 'Tình huống tiếp →'}</button>
          </div>
        </div>`;
      dialog.querySelector('[data-st-close]').onclick = () => finish(false);
      dialog.querySelector('[data-st-prev]').onclick = () => { index--; render(); };
      dialog.querySelector('[data-st-next]').onclick = () => {
        if (last) finish(true);
        else { index++; render(); }
      };
      const demo = dialog.querySelector('[data-st-demo]');
      if (demo) demo.onclick = () => { finish(true); void window.acvStudioTourDemo(); };
      dialog.querySelector('#st-scenario-title').focus({ preventScroll: true });
    }

    dialog.addEventListener('cancel', event => { event.preventDefault(); finish(false); });
    dialog.addEventListener('keydown', event => {
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        dialog.querySelector(event.key === 'ArrowLeft' ? '[data-st-prev]' : '[data-st-next]').click();
      }
    });
    document.body.append(dialog);
    activeTour = { stop };
    dialog.showModal();
    render();
    try { localStorage.setItem('acv_screen_tips_seen_studio', '1'); } catch {}
  }

  function startScreenTips(mode, opts) {
    const o = opts || {};
    const isLanding = mode === 'landing';
    const scope = isLanding ? 'landing' : 'studio';
    if (!document.getElementById(isLanding ? 'btn-landing-tips' : 'btn-screen-tips')
        || document.querySelector('#modal-first-terms, #modal-tribute') || activeTour?.mandatory) return;
    if (activeTour) activeTour.stop();
    stopHintBeacon();
    if (!isLanding) return startStudioScenarios(o);
    const steps = stepsFor(scope, o.section).filter(s => stepTarget(s));
    if (!steps.length) return;

    const mask = createMaskSet();
    const spot = document.createElement('div');
    spot.className = 'st-spot';
    const beacon = createBeacon();
    const pop = document.createElement('div');
    pop.className = 'st-popover';
    pop.setAttribute('role', 'dialog');
    document.body.append(spot, pop);

    let idx = 0;
    let curTarget = null;
    let nearby = null;
    let hoverTimer;
    let nearFrame;
    const nearNext = document.createElement('button');
    nearNext.className = 'st-btn is-primary st-nearby-next';
    nearNext.type = 'button';
    nearNext.hidden = true;
    nearNext.tabIndex = -1;
    nearNext.onclick = () => pop.querySelector('[data-st-next]').click();

    function refreshNearby() {
      if (nearby && isVisible(nearby.anchor)) placeNearbyNext(nearNext, pop, nearby.anchor, nearby);
      else nearNext.hidden = true;
    }

    function showNearItem(event) {
      const step = steps[idx];
      if (!step.nearby || (event.type === 'pointerover' && event.pointerType === 'touch')) return;
      const item = event.target.closest('.model')?.querySelector('.model-h') || event.target.closest(step.sel);
      if (!item?.matches(step.sel)) return;
      if (event.type === 'pointerover' && (item === nearby?.anchor || (event.relatedTarget instanceof Node && item.contains(event.relatedTarget)))) return;
      if (event.type === 'click' && !event.detail) return;
      clearTimeout(hoverTimer);
      const move = () => {
        if (!isVisible(item)) return;
        const rect = item.getBoundingClientRect();
        nearby = { anchor: item, x: event.clientX - rect.left, y: event.clientY - rect.top };
        curTarget = item;
        cancelAnimationFrame(nearFrame);
        nearFrame = requestAnimationFrame(refreshNearby);
      };
      if (event.type === 'click') move();
      else hoverTimer = setTimeout(() => {
        if ((item.closest('.model') || item).matches(':hover')) move();
      }, 220);
    }

    function layoutNow(targetEl, r) {
      const sr = computeClampedSpot(r, targetEl);
      mask.layout(sr.top, sr.left, sr.width, sr.height);
      spot.style.top = sr.top + 'px';
      spot.style.left = sr.left + 'px';
      spot.style.width = sr.width + 'px';
      spot.style.height = sr.height + 'px';
      beacon.place(sr);
      if (!steps[idx].dock) placeTourCard(pop, targetEl, sr);
    }

    function render(direction = 1) {
      clearTimeout(hoverTimer);
      cancelAnimationFrame(nearFrame);
      nearby = null;
      nearNext.hidden = true;
      const s = steps[idx];
      const target = stepTarget(s, true);
      if (target && typeof s.before === 'function') s.before(target);
      if (!target || !isVisible(target)) {
        const next = idx + direction;
        if (next >= 0 && next < steps.length) { idx = next; render(direction); return; }
        stop();
        return;
      }
      curTarget = target;
      settleReveal(target);
      pop.classList.toggle('st-popover-docked', Boolean(s.dock));
      if (s.dock) {
        pop.style.removeProperty('top');
        pop.style.removeProperty('left');
        pop.style.removeProperty('max-height');
      }
      try { localStorage.setItem('acv_screen_tips_seen_' + scope, '1'); } catch {}

      const pct = Math.round(((idx + 1) / steps.length) * 100);
      const isLast = idx === steps.length - 1;
      nearNext.textContent = isLast ? 'Hoàn thành ✓' : 'Tiếp theo →';
      nearNext.setAttribute('aria-label', isLast ? 'Hoàn thành từ mục đang xem' : 'Tiếp theo từ mục đang xem');
      const isDirectControl = target.matches('button, a, label, summary, input, select, [role="button"]');
      beacon.el.style.display = isDirectControl && !target.disabled ? '' : 'none';

      pop.innerHTML = `
        <div class="st-head">
          <span class="st-step-pill">Screen Tips · Bước ${idx + 1} / ${steps.length}</span>
          <button type="button" class="st-close-btn" data-st-close>Bỏ qua</button>
        </div>
        <div class="st-content">
          <h4 class="st-title">${esc(s.title)}</h4>
          <p class="st-body">${esc(s.body)}</p>
          ${s.tip ? `<div class="st-tip-note">${esc(s.tip)}</div>` : ''}
          <div class="st-live-note">${isDirectControl && !target.disabled ? 'Bạn có thể bấm nút được viền vàng, rồi chọn Tiếp theo.' : 'Xem mục được viền vàng, rồi chọn Tiếp theo.'}</div>
        </div>
        <div class="st-prog"><i style="width:${pct}%"></i></div>
        <div class="st-foot">
          <button type="button" class="st-btn" data-st-prev ${idx === 0 ? 'disabled' : ''}>← Trước</button>
          <div class="st-foot-r">
            <button type="button" class="st-btn is-primary" data-st-next>${esc(isLast ? 'Hoàn thành ✓' : s.nextLabel || 'Tiếp theo →')}</button>
          </div>
        </div>`;
      pop.querySelector('[data-st-close]').onclick = skip;
      pop.querySelector('[data-st-prev]').onclick = () => { if (idx > 0) { idx--; render(-1); } };
      pop.querySelector('[data-st-next]').onclick = () => {
        if (isLast) stop();
        else { idx++; render(); }
      };
      scrollToTarget(target, s.dock ? pop.offsetHeight + 28 : undefined);
      requestAnimationFrame(() => { if (curTarget && isVisible(curTarget)) layoutNow(curTarget, curTarget.getBoundingClientRect()); });
    }

    function skip() {
      stop();
      if (typeof o.onSkip === 'function') o.onSkip();
    }

    function onKey(e) {
      if (e.key === 'Escape') skip();
      else if (e.key === 'ArrowRight' && pop.contains(e.target)) {
        if (idx === steps.length - 1) stop();
        else { idx++; render(); }
      } else if (e.key === 'ArrowLeft' && idx > 0 && pop.contains(e.target)) {
        idx--; render(-1);
      }
    }
    let stopTrack = null;
    function stop() {
      if (stopTrack) stopTrack();
      clearTimeout(hoverTimer);
      cancelAnimationFrame(nearFrame);
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerover', showNearItem);
      document.removeEventListener('click', showNearItem);
      window.removeEventListener('resize', refreshNearby);
      window.removeEventListener('scroll', refreshNearby, true);
      mask.remove(); spot.remove(); beacon.remove(); pop.remove(); nearNext.remove();
      activeTour = null;
    }
    document.addEventListener('keydown', onKey);
    if (steps.some(step => step.nearby)) {
      document.body.append(nearNext);
      document.addEventListener('pointerover', showNearItem);
      document.addEventListener('click', showNearItem);
      window.addEventListener('resize', refreshNearby);
      window.addEventListener('scroll', refreshNearby, { capture: true, passive: true });
    }
    activeTour = { stop };
    render();
    if (activeTour?.stop === stop) stopTrack = startTracker(() => {
      if (steps[idx].dock && curTarget?.closest('[hidden]')) {
        curTarget = stepTarget(steps[idx]);
        if (nearby) { nearby = null; nearNext.hidden = true; }
      }
      return curTarget;
    }, layoutNow);
  }

  window.acvScreenTips = {
    start: startScreenTips,
    bindMenu: bindTipsMenu,
    seen: seenTour,
    isActive: () => !!(activeTour || activeHint),
    isTourActive: () => !!activeTour,
    stop: () => { activeTour?.stop(); stopHintBeacon(); },
    pointTo,
    hintBeacon,
    stopHintBeacon,
    getStudioDefaultSteps: studioSteps,
    getLandingDefaultSteps: landingSteps,
  };
  window.acvNotifyQuest = showQuestToast;
  window.acvCelebrateLevelUp = celebrateLevelUp;
  window.acvCompleteQuest = completeQuest;
})();
