import re

# Read current devtools_snippet.js
with open('web_client/devtools_snippet.js', 'r', encoding='utf-8') as f:
    code = f.read()

# 1. Update panel width
old_panel = """        #autocvat-panel {
            width: 385px;"""
new_panel = """        #autocvat-panel {
            width: 530px;
            max-width: calc(100vw - 32px);"""
assert old_panel in code, "old_panel not found"
code = code.replace(old_panel, new_panel, 1)

# 2. Update th nowrap
old_th = """        .autocvat-table th {
            background: #e2e8f0;
            padding: 6px 8px;
            text-align: left;
            border-bottom: 2px solid #000000;
            color: #000000;
            font-weight: 800;
            
            font-size: 10px;
            position: sticky;
            top: 0;
            z-index: 2;
        }"""
new_th = """        .autocvat-table th {
            background: #e2e8f0;
            padding: 7px 10px;
            text-align: left;
            border-bottom: 2px solid #000000;
            color: #000000;
            font-weight: 800;
            font-size: 11px;
            position: sticky;
            top: 0;
            z-index: 2;
            white-space: nowrap !important;
        }"""
assert old_th in code, "old_th not found"
code = code.replace(old_th, new_th, 1)

# 3. Add custom checkbox and custom dropdown styles right after .autocvat-table td
old_td = """        .autocvat-table td {
            padding: 5px 8px;
            border-bottom: 1px solid #e2e8f0;
            color: #000000;
            font-weight: 600;
        }"""
new_td_plus_styles = """        .autocvat-table td {
            padding: 6px 10px;
            border-bottom: 1px solid #e2e8f0;
            color: #000000;
            font-weight: 600;
            vertical-align: middle;
        }

        /* Custom Neo-Brutalist Checkbox: Dấu V (✓) và Dấu X (✕) */
        .autocvat-custom-chk {
            appearance: none !important;
            -webkit-appearance: none !important;
            width: 22px !important;
            height: 22px !important;
            border: 2px solid #000000 !important;
            border-radius: 4px !important;
            background-color: #fee2e2 !important; /* Đỏ nhạt khi chưa tích */
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            cursor: pointer !important;
            box-shadow: 2px 2px 0px #000000 !important;
            transition: all 0.12s ease !important;
            margin: 0 !important;
            vertical-align: middle !important;
            position: relative !important;
            outline: none !important;
            flex-shrink: 0;
        }
        .autocvat-custom-chk:hover {
            transform: translate(-1px, -1px);
            box-shadow: 3px 3px 0px #000000 !important;
        }
        .autocvat-custom-chk:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000 !important;
        }
        /* Chưa tích: Dấu X đỏ đậm */
        .autocvat-custom-chk::before {
            content: '✕';
            font-size: 12px;
            font-weight: 900;
            color: #dc2626;
            line-height: 1;
            display: block;
        }
        /* Đã tích: Dấu V (✓) xanh lá đậm trên nền xanh mint */
        .autocvat-custom-chk:checked {
            background-color: #dcfce7 !important;
            border-color: #000000 !important;
        }
        .autocvat-custom-chk:checked::before {
            content: '✓';
            font-size: 14px;
            font-weight: 900;
            color: #15803d;
        }

        /* Custom Neo-Brutalist Dropdown Selector */
        .autocvat-dropdown-wrapper {
            position: relative;
            width: 100%;
        }
        .autocvat-dropdown-btn {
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
        }
        .autocvat-dropdown-btn:hover {
            background: #fef08a !important; /* Vàng an toàn hover */
            transform: translate(-1px, -1px);
            box-shadow: 3px 3px 0px #000000 !important;
        }
        .autocvat-dropdown-btn:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000 !important;
        }
        .autocvat-dropdown-text {
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            margin-right: 6px;
            text-align: left;
        }
        .autocvat-dropdown-arrow {
            font-size: 9px;
            color: #000000;
            font-weight: 900;
            flex-shrink: 0;
        }

        /* Global Floating Popover Menu */
        #autocvat-global-popover {
            position: fixed;
            z-index: 2147483647;
            background: #ffffff;
            border: 2.5px solid #000000;
            border-radius: 6px;
            box-shadow: 5px 5px 0px #000000;
            max-height: 290px;
            overflow-y: auto;
            width: 250px;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
            display: none;
        }
        .autocvat-popover-group {
            padding: 6px 10px;
            background: #f1f5f9;
            font-size: 10px;
            font-weight: 800;
            color: #334155;
            border-top: 1.5px solid #000000;
            border-bottom: 1px solid #cbd5e1;
            letter-spacing: 0.3px;
            white-space: nowrap;
        }
        .autocvat-popover-group:first-child {
            border-top: none;
        }
        .autocvat-popover-item {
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
        }
        .autocvat-popover-item:hover {
            background: #fef08a !important; /* Vàng rực rỡ phong cách Crack The Egg */
            color: #000000 !important;
            font-weight: 800;
        }
        .autocvat-popover-item.selected {
            background: #fef9c3;
            font-weight: 800;
            color: #000000;
        }
        .autocvat-popover-item .check-badge {
            color: #15803d;
            font-weight: 900;
            font-size: 13px;
            margin-left: 8px;
        }"""
assert old_td in code, "old_td not found"
code = code.replace(old_td, new_td_plus_styles, 1)

# 4. Update Table HTML header
old_table_html = """                        <table class="autocvat-table">
                            <thead>
                                <tr>
                                    <th width="28">Dùng</th>
                                    <th width="32">ID</th>
                                    <th>Nhãn CVAT</th>
                                    <th width="125">Tham chiếu Model</th>
                                    <th>Thuộc tính CVAT</th>
                                </tr>
                            </thead>
                            <tbody id="autocvat-labels-tbody">
                                <tr><td colspan="4" style="text-align:center; color: #94a3b8;">Đang đọc nhãn từ CVAT...</td></tr>
                            </tbody>
                        </table>"""
new_table_html = """                        <table class="autocvat-table">
                            <thead>
                                <tr>
                                    <th style="width: 44px; text-align: center; white-space: nowrap;">Dùng</th>
                                    <th style="width: 50px; text-align: center; white-space: nowrap;">ID</th>
                                    <th style="min-width: 110px; white-space: nowrap;">Nhãn CVAT</th>
                                    <th style="min-width: 175px; white-space: nowrap;">Tham chiếu Model</th>
                                    <th style="min-width: 130px; white-space: nowrap;">Thuộc tính CVAT</th>
                                </tr>
                            </thead>
                            <tbody id="autocvat-labels-tbody">
                                <tr><td colspan="5" style="text-align:center; color: #94a3b8;">Đang đọc nhãn từ CVAT...</td></tr>
                            </tbody>
                        </table>"""
assert old_table_html in code, "old_table_html not found"
code = code.replace(old_table_html, new_table_html, 1)

# 5. Update renderLabelsTable implementation
old_render_labels = """    function renderLabelsTable() {
        labelsTbody.innerHTML = '';
        CONFIG.cvatLabels.forEach((l, index) => {
            const tr = document.createElement('tr');
            
            // Generate Mapping options HTML
            const currentRef = l.target_ref || 'auto';
            let optionsHtml = '';
            MODEL_TARGET_OPTIONS.forEach(opt => {
                if (opt.optgroup) {
                    optionsHtml += `<optgroup label="${opt.optgroup}">`;
                } else {
                    const sel = (opt.value === currentRef) ? 'selected' : '';
                    optionsHtml += `<option value="${opt.value}" ${sel}>${opt.label}</option>`;
                }
            });

            // Format attributes cleanly from actual CVAT definition
            let attrHtml = '';
            if (Array.isArray(l.attributes) && l.attributes.length > 0) {
                attrHtml = l.attributes.map(a => {
                    const vals = Array.isArray(a.values) && a.values.length > 0 ? ` (${a.values.join('/')})` : '';
                    return `<span class="autocvat-chip" style="background:#e0f2fe; color:#0369a1; border-color:#0284c7;" title="Loại: ${a.input_type}">${a.name}${vals}</span>`;
                }).join(' ');
            } else {
                attrHtml = '<span style="color:#94a3b8; font-size:10px;">Không có</span>';
            }

            tr.innerHTML = `
                <td style="text-align: center;">
                    <input type="checkbox" class="autocvat-label-chk" data-idx="${index}" ${l.enabled ? 'checked' : ''}>
                </td>
                <td style="font-weight: 800; font-size: 10px; color: #64748b;">
                    #${l.id}
                </td>
                <td>
                    <span class="autocvat-badge" style="background-color: ${l.color}; color: #ffffff;">
                        ${l.name}
                    </span>
                </td>
                <td>
                    <select class="autocvat-select-mapping" data-idx="${index}">
                        ${optionsHtml}
                    </select>
                </td>
                <td style="font-size: 10px; line-height: 1.4;">
                    ${attrHtml}
                </td>
            `;

            tr.querySelector('.autocvat-label-chk').addEventListener('change', (e) => {
                CONFIG.cvatLabels[index].enabled = e.target.checked;
                updateActiveLabelsSummary();
                updateModelRecommendationCard();
            });

            tr.querySelector('.autocvat-select-mapping').addEventListener('change', (e) => {
                const val = e.target.value;
                applyTargetRefToLabel(CONFIG.cvatLabels[index], val);
                saveLabelMappings();
                updateActiveLabelsSummary();
                updateModelRecommendationCard();
            });

            labelsTbody.appendChild(tr);
        });
    }"""

new_render_labels = """    // Khởi tạo Popover Dropdown toàn cục cho bộ chọn mô hình tham chiếu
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
    window.addEventListener('resize', closeGlobalPopover);

    function renderLabelsTable() {
        labelsTbody.innerHTML = '';
        CONFIG.cvatLabels.forEach((l, index) => {
            const tr = document.createElement('tr');
            const currentRef = l.target_ref || 'auto';

            // Tìm nhãn text tương ứng từ MODEL_TARGET_OPTIONS
            let currentLabelText = '✨ Tự động nhận diện (Auto)';
            const matchedOpt = MODEL_TARGET_OPTIONS.find(o => o.value === currentRef);
            if (matchedOpt) currentLabelText = matchedOpt.label;

            // Định dạng thuộc tính từ CVAT API sạch sẽ, chống tràn dòng
            let attrHtml = '';
            if (Array.isArray(l.attributes) && l.attributes.length > 0) {
                attrHtml = l.attributes.map(a => {
                    const vals = Array.isArray(a.values) && a.values.length > 0 ? ` (${a.values.join('/')})` : '';
                    return `<span class="autocvat-chip" style="background:#e0f2fe; color:#0369a1; border-color:#0284c7; white-space:nowrap; display:inline-block;" title="Loại: ${a.input_type}">${a.name}${vals}</span>`;
                }).join(' ');
            } else {
                attrHtml = '<span style="color:#94a3b8; font-size:10.5px; white-space:nowrap;">Không có</span>';
            }

            tr.innerHTML = `
                <td style="text-align: center; width: 44px; white-space: nowrap;">
                    <input type="checkbox" class="autocvat-custom-chk autocvat-label-chk" data-idx="${index}" ${l.enabled ? 'checked' : ''} title="${l.enabled ? 'Đang bật (Nhấp để tắt)' : 'Đang tắt (Nhấp để bật)'}">
                </td>
                <td style="font-weight: 800; font-size: 10.5px; color: #64748b; text-align: center; width: 50px; white-space: nowrap;">
                    #${l.id}
                </td>
                <td style="white-space: nowrap;">
                    <span class="autocvat-badge" style="background-color: ${l.color}; color: #ffffff; white-space: nowrap;">
                        ${l.name}
                    </span>
                </td>
                <td style="min-width: 175px; white-space: nowrap;">
                    <div class="autocvat-dropdown-wrapper">
                        <button type="button" class="autocvat-dropdown-btn" data-idx="${index}" title="Chọn mô hình AI tham chiếu">
                            <span class="autocvat-dropdown-text">${currentLabelText}</span>
                            <span class="autocvat-dropdown-arrow">▼</span>
                        </button>
                    </div>
                </td>
                <td style="font-size: 10.5px; line-height: 1.4; min-width: 130px; white-space: nowrap;">
                    ${attrHtml}
                </td>
            `;

            tr.querySelector('.autocvat-label-chk').addEventListener('change', (e) => {
                CONFIG.cvatLabels[index].enabled = e.target.checked;
                updateActiveLabelsSummary();
                updateModelRecommendationCard();
            });

            tr.querySelector('.autocvat-dropdown-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                openGlobalPopover(index, e.currentTarget);
            });

            labelsTbody.appendChild(tr);
        });
    }"""
assert old_render_labels in code, "old_render_labels not found"
code = code.replace(old_render_labels, new_render_labels, 1)

# 6. Also update .autocvat-row-chk in preview modal to use .autocvat-custom-chk
code = code.replace('<input type="checkbox" class="autocvat-row-chk"', '<input type="checkbox" class="autocvat-custom-chk autocvat-row-chk"')
code = code.replace('<input type="checkbox" id="autocvat-preview-select-all" checked>', '<input type="checkbox" class="autocvat-custom-chk" id="autocvat-preview-select-all" checked>')

with open('web_client/devtools_snippet.js', 'w', encoding='utf-8') as f:
    f.write(code)

print('devtools_snippet.js updated successfully!')
