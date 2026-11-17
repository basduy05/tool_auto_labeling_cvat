import re

with open('web_client/devtools_snippet.js', 'r', encoding='utf-8') as f:
    code = f.read()

# 1. Inject Google Fonts link in JS right before styleElement
old_font_inject = """    // Giao diện sáng màu (Light Theme)
    // Giao diện Neo-Brutalist Technical Pixel Gaming & Safety Playbook (Team A-005 Crack The Egg)
    const styleElement = document.createElement('style');"""

new_font_inject = """    // Tải & Tiêm Google Fonts: VT323 & Readex Pro chuẩn tiếng Việt (Latin)
    let fontLink = document.getElementById('autocvat-google-fonts');
    if (!fontLink) {
        fontLink = document.createElement('link');
        fontLink.id = 'autocvat-google-fonts';
        fontLink.rel = 'stylesheet';
        fontLink.href = 'https://fonts.googleapis.com/css2?family=Readex+Pro:wght@300;400;500;600;700;800&family=VT323&display=swap';
        document.head.appendChild(fontLink);
    }

    // Giao diện sáng màu (Light Theme)
    // Giao diện Neo-Brutalist Technical Pixel Gaming & Safety Playbook (Team A-005 Crack The Egg)
    const styleElement = document.createElement('style');"""

assert old_font_inject in code, "old_font_inject not found"
code = code.replace(old_font_inject, new_font_inject, 1)

# 2. Add @import, CSS variables, and font updates to styleElement.textContent
old_root_css = """        #autocvat-widget-root {
            position: fixed;
            top: 70px;
            right: 20px;
            z-index: 2147483647;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            color: #000000;
            user-select: none;
            font-size: 11.5px;
        }"""

new_root_css = """        @import url('https://fonts.googleapis.com/css2?family=Readex+Pro:wght@300;400;500;600;700;800&family=VT323&display=swap');

        :root {
            --autocvat-font-pixel: 'VT323', 'Courier New', monospace;
            --autocvat-font-body: 'Readex Pro', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }

        #autocvat-widget-root {
            position: fixed;
            top: 70px;
            right: 20px;
            z-index: 2147483647;
            font-family: var(--autocvat-font-body);
            color: #000000;
            user-select: none;
            font-size: 11.5px;
        }"""

assert old_root_css in code, "old_root_css not found"
code = code.replace(old_root_css, new_root_css, 1)

# 3. Update Badge, Title, Banner, Version fonts to VT323
code = code.replace(
    """        #autocvat-badge-btn {
            background: #fbbf24;
            color: #000000;
            border: 2.5px solid #000000;
            border-radius: 6px;
            padding: 8px 14px;
            font-weight: 900;
            cursor: grab;
            display: flex;
            align-items: center;
            gap: 8px;
            box-shadow: 4px 4px 0px #000000;
            transition: transform 0.1s, box-shadow 0.1s;
            font-size: 11.5px;
        }""",
    """        #autocvat-badge-btn {
            background: #fbbf24;
            color: #000000;
            border: 2.5px solid #000000;
            border-radius: 6px;
            padding: 8px 14px;
            font-family: var(--autocvat-font-pixel);
            font-size: 16px;
            letter-spacing: 0.5px;
            font-weight: 400;
            cursor: grab;
            display: flex;
            align-items: center;
            gap: 8px;
            box-shadow: 4px 4px 0px #000000;
            transition: transform 0.1s, box-shadow 0.1s;
        }"""
)

code = code.replace(
    """        .autocvat-title {
            font-size: 12.5px;
            font-weight: 900;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 7px;
        }""",
    """        .autocvat-title {
            font-family: var(--autocvat-font-pixel);
            font-size: 17px;
            letter-spacing: 0.5px;
            font-weight: 400;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 7px;
        }"""
)

code = code.replace(
    """        .autocvat-motto-banner {
            background: #000000;
            color: #fbbf24;
            font-size: 9.5px;
            font-weight: 900;
            padding: 4px 10px;
            text-align: center;
            letter-spacing: 0.6px;
            border-bottom: 2px solid #000000;
            user-select: none;
        }""",
    """        .autocvat-motto-banner {
            background: #000000;
            color: #fbbf24;
            font-family: var(--autocvat-font-pixel);
            font-size: 14.5px;
            letter-spacing: 0.8px;
            font-weight: 400;
            padding: 4px 10px;
            text-align: center;
            border-bottom: 2px solid #000000;
            user-select: none;
        }"""
)

# 4. Modals and Popover typography
code = code.replace(
    """        .autocvat-modal-title {
            font-size: 13px;
            font-weight: 900;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 8px;
        }""",
    """        .autocvat-modal-title {
            font-family: var(--autocvat-font-pixel);
            font-size: 18px;
            letter-spacing: 0.5px;
            font-weight: 400;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 8px;
        }"""
)

# 5. Popover menu styling with VT323 headers and Readex Pro items
code = code.replace(
    """        .autocvat-popover-group {
            padding: 6px 10px;
            background: #f1f5f9;
            font-size: 10px;
            font-weight: 800;
            color: #334155;
            border-top: 1.5px solid #000000;
            border-bottom: 1px solid #cbd5e1;
            letter-spacing: 0.3px;
            white-space: nowrap;
        }""",
    """        .autocvat-popover-group {
            padding: 5px 10px;
            background: #f1f5f9;
            font-family: var(--autocvat-font-pixel);
            font-size: 14px;
            letter-spacing: 0.8px;
            font-weight: 400;
            color: #0f172a;
            border-top: 1.5px solid #000000;
            border-bottom: 1px solid #cbd5e1;
            text-transform: uppercase;
            white-space: nowrap;
        }"""
)

code = code.replace(
    """        .autocvat-popover-item {
            padding: 7px 12px;
            font-size: 11px;
            font-weight: 600;
            color: #0f172a;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: space-between;
            transition: background 0.1s ease;
            border-bottom: 1px solid #f8fafc;
            white-space: nowrap;
        }""",
    """        .autocvat-popover-item {
            padding: 7px 12px;
            font-family: var(--autocvat-font-body);
            font-size: 11.5px;
            font-weight: 500;
            color: #0f172a;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: space-between;
            transition: background 0.1s ease;
            border-bottom: 1px solid #f8fafc;
            white-space: nowrap;
        }"""
)

# 6. Unified Dropdown styling (Applied to all dropdown buttons)
old_dd_btn = """        .autocvat-dropdown-btn {
            width: 100% !important;
            min-width: 170px !important;
            box-sizing: border-box !important;
            padding: 4px 8px !important;
            font-size: 11px !important;
            font-weight: 700 !important;
            border: 2px solid #000000 !important;
            box-shadow: 2px 2px 0px #000000 !important;
            background: #ffffff !important;
            color: #0f172a !important;
            border-radius: 4px !important;
            display: flex !important;
            align-items: center !important;
            justify-content: space-between !important;
            cursor: pointer !important;
            outline: none !important;
            white-space: nowrap !important;
            transition: all 0.12s ease !important;
        }"""

new_dd_btn = """        .autocvat-dropdown-btn {
            width: 100% !important;
            box-sizing: border-box !important;
            padding: 6px 10px !important;
            font-family: var(--autocvat-font-body) !important;
            font-size: 11px !important;
            font-weight: 600 !important;
            border: 2px solid #000000 !important;
            box-shadow: 2px 2px 0px #000000 !important;
            background: #ffffff !important;
            color: #0f172a !important;
            border-radius: 4px !important;
            display: flex !important;
            align-items: center !important;
            justify-content: space-between !important;
            cursor: pointer !important;
            outline: none !important;
            white-space: nowrap !important;
            transition: all 0.12s ease !important;
        }"""
assert old_dd_btn in code, "old_dd_btn not found"
code = code.replace(old_dd_btn, new_dd_btn, 1)

# 7. Replace openGlobalPopover with universal openUnifiedDropdown and custom select binder
old_popover_code = """    // Khởi tạo Popover Dropdown toàn cục cho bộ chọn mô hình tham chiếu
    let globalPopover = document.getElementById('autocvat-global-popover');
    if (!globalPopover) {
        globalPopover = document.createElement('div');
        globalPopover.id = 'autocvat-global-popover';
        document.body.appendChild(globalPopover);
    }

    let currentPopoverIdx = null;

    function closeGlobalPopover() {
        if (globalPopover) {
            globalPopover.style.display = 'none';
            currentPopoverIdx = null;
        }
    }

    function openGlobalPopover(idx, triggerEl) {
        currentPopoverIdx = idx;
        const labelObj = CONFIG.cvatLabels[idx];
        const currentVal = labelObj.target_ref || 'auto';

        let html = '';
        MODEL_TARGET_OPTIONS.forEach(opt => {
            if (opt.optgroup) {
                html += `<div class="autocvat-popover-group">${opt.optgroup}</div>`;
            } else {
                const isSel = opt.value === currentVal;
                html += `
                    <div class="autocvat-popover-item ${isSel ? 'selected' : ''}" data-value="${opt.value}">
                        <span>${opt.label}</span>
                        ${isSel ? '<span class="check-badge">✓</span>' : ''}
                    </div>
                `;
            }
        });

        globalPopover.innerHTML = html;

        // Bắt sự kiện chọn mục trong Popover
        globalPopover.querySelectorAll('.autocvat-popover-item').forEach(item => {
            item.addEventListener('click', (e) => {
                e.stopPropagation();
                const val = item.getAttribute('data-value');
                applyTargetRefToLabel(CONFIG.cvatLabels[currentPopoverIdx], val);
                saveLabelMappings();
                renderLabelsTable();
                updateActiveLabelsSummary();
                updateModelRecommendationCard();
                closeGlobalPopover();
            });
        });

        // Tính toán vị trí hiển thị Popover
        const rect = triggerEl.getBoundingClientRect();
        const popoverWidth = 260;
        let top = rect.bottom + 4;
        let left = rect.left;

        if (left + popoverWidth > window.innerWidth - 10) {
            left = window.innerWidth - popoverWidth - 10;
        }
        if (top + 290 > window.innerHeight) {
            top = rect.top - 295;
            if (top < 10) top = 10;
        }

        globalPopover.style.top = `${top}px`;
        globalPopover.style.left = `${left}px`;
        globalPopover.style.display = 'block';
    }

    // Đóng Popover khi click ra ngoài hoặc đổi kích thước cửa sổ
    document.addEventListener('click', (e) => {
        if (globalPopover && globalPopover.style.display === 'block') {
            if (!e.target.closest('#autocvat-global-popover') && !e.target.closest('.autocvat-dropdown-btn')) {
                closeGlobalPopover();
            }
        }
    });
    window.addEventListener('resize', closeGlobalPopover);"""

new_popover_code = """    // =========================================================================
    // HỆ THỐNG UNIVERSAL DROPDOWN NEO-BRUTALIST (ĐỒNG BỘ 100% MỌI DROPFIELD)
    // =========================================================================
    let globalPopover = document.getElementById('autocvat-global-popover');
    if (!globalPopover) {
        globalPopover = document.createElement('div');
        globalPopover.id = 'autocvat-global-popover';
        document.body.appendChild(globalPopover);
    }

    function closeGlobalPopover() {
        if (globalPopover) {
            globalPopover.style.display = 'none';
        }
    }

    function openUnifiedDropdown({ title, items, currentVal, triggerEl, onSelect }) {
        let html = '';
        if (title) {
            html += `<div class="autocvat-popover-group" style="background:#e2e8f0; font-size:12px;">${title}</div>`;
        }
        items.forEach(item => {
            if (item.optgroup) {
                html += `<div class="autocvat-popover-group">${item.optgroup}</div>`;
            } else {
                const isSel = String(item.value) === String(currentVal);
                html += `
                    <div class="autocvat-popover-item ${isSel ? 'selected' : ''}" data-value="${item.value}">
                        <span>${item.label}</span>
                        ${isSel ? '<span class="check-badge">✓</span>' : ''}
                    </div>
                `;
            }
        });

        globalPopover.innerHTML = html;

        globalPopover.querySelectorAll('.autocvat-popover-item').forEach(el => {
            el.addEventListener('click', (e) => {
                e.stopPropagation();
                const val = el.getAttribute('data-value');
                onSelect(val);
                closeGlobalPopover();
            });
        });

        const rect = triggerEl.getBoundingClientRect();
        const popoverWidth = Math.max(triggerEl.offsetWidth, 250);
        globalPopover.style.width = `${popoverWidth}px`;

        let top = rect.bottom + 4;
        let left = rect.left;

        if (left + popoverWidth > window.innerWidth - 10) {
            left = window.innerWidth - popoverWidth - 10;
        }
        if (left < 10) left = 10;

        if (top + 290 > window.innerHeight) {
            top = rect.top - 295;
            if (top < 10) top = 10;
        }

        globalPopover.style.top = `${top}px`;
        globalPopover.style.left = `${left}px`;
        globalPopover.style.display = 'block';
    }

    // Đóng Popover khi click ra ngoài hoặc đổi kích thước cửa sổ
    document.addEventListener('click', (e) => {
        if (globalPopover && globalPopover.style.display === 'block') {
            if (!e.target.closest('#autocvat-global-popover') && !e.target.closest('.autocvat-dropdown-btn')) {
                closeGlobalPopover();
            }
        }
    });
    window.addEventListener('resize', closeGlobalPopover);

    // Hàm chuyển đổi thẻ <select class="autocvat-select"> thành Custom Neo-Brutalist Dropdown
    function bindCustomSelect(selectEl) {
        if (!selectEl) return;
        selectEl.style.display = 'none';

        let wrapper = selectEl.nextElementSibling;
        if (!wrapper || !wrapper.classList.contains('autocvat-dropdown-wrapper')) {
            wrapper = document.createElement('div');
            wrapper.className = 'autocvat-dropdown-wrapper';
            selectEl.parentNode.insertBefore(wrapper, selectEl.nextSibling);
        }

        const getSelectedText = () => {
            const opt = selectEl.options[selectEl.selectedIndex];
            return opt ? opt.text : (selectEl.value || 'Chọn...');
        };

        wrapper.innerHTML = `
            <button type="button" class="autocvat-dropdown-btn" id="${selectEl.id}-trigger" title="Nhấp để thay đổi tùy chọn">
                <span class="autocvat-dropdown-text">${getSelectedText()}</span>
                <span class="autocvat-dropdown-arrow">▼</span>
            </button>
        `;

        const btn = wrapper.querySelector('.autocvat-dropdown-btn');
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const items = [];
            Array.from(selectEl.children).forEach(child => {
                if (child.tagName === 'OPTGROUP') {
                    items.push({ optgroup: child.label });
                    Array.from(child.children).forEach(o => {
                        items.push({ value: o.value, label: o.text });
                    });
                } else {
                    items.push({ value: child.value, label: child.text });
                }
            });

            openUnifiedDropdown({
                items: items,
                currentVal: selectEl.value,
                triggerEl: btn,
                onSelect: (val) => {
                    selectEl.value = val;
                    const txt = selectEl.options[selectEl.selectedIndex]?.text || val;
                    btn.querySelector('.autocvat-dropdown-text').textContent = txt;
                    selectEl.dispatchEvent(new Event('change', { bubbles: true }));
                }
            });
        });

        // Đồng bộ nhãn khi giá trị thay đổi từ bên ngoài
        selectEl.addEventListener('change', () => {
            const txt = btn.querySelector('.autocvat-dropdown-text');
            if (txt) txt.textContent = getSelectedText();
        });
    }"""
assert old_popover_code in code, "old_popover_code not found"
code = code.replace(old_popover_code, new_popover_code, 1)

# 8. Update renderLabelsTable tr dropdown click handler
old_tr_dropdown = """            tr.querySelector('.autocvat-dropdown-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                openGlobalPopover(index, e.currentTarget);
            });"""

new_tr_dropdown = """            tr.querySelector('.autocvat-dropdown-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                const btn = e.currentTarget;
                const labelObj = CONFIG.cvatLabels[index];
                const currentVal = labelObj.target_ref || 'auto';

                const items = [];
                MODEL_TARGET_OPTIONS.forEach(opt => {
                    if (opt.optgroup) {
                        items.push({ optgroup: opt.optgroup });
                    } else {
                        items.push({ value: opt.value, label: opt.label });
                    }
                });

                openUnifiedDropdown({
                    items: items,
                    currentVal: currentVal,
                    triggerEl: btn,
                    onSelect: (val) => {
                        applyTargetRefToLabel(CONFIG.cvatLabels[index], val);
                        saveLabelMappings();
                        renderLabelsTable();
                        updateActiveLabelsSummary();
                        updateModelRecommendationCard();
                    }
                });
            });"""
assert old_tr_dropdown in code, "old_tr_dropdown not found"
code = code.replace(old_tr_dropdown, new_tr_dropdown, 1)

# 9. Bind all native selects inside init()
old_init_call = """    async function init() {
        console.log('[AutoCVAT v2.8] Đang khởi động widget...');"""

new_init_call = """    async function init() {
        console.log('[AutoCVAT v2.8] Đang khởi động widget...');
        // Kích hoạt giao diện Neo-Brutalist Dropdown đồng bộ cho mọi <select>
        document.querySelectorAll('.autocvat-select').forEach(bindCustomSelect);"""

assert old_init_call in code, "old_init_call not found"
code = code.replace(old_init_call, new_init_call, 1)

with open('web_client/devtools_snippet.js', 'w', encoding='utf-8') as f:
    f.write(code)

print('devtools_snippet.js updated successfully with VT323, Readex Pro, and unified dropfields!')
