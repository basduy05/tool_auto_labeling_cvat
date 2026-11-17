import re

with open('web_client/devtools_snippet.js', 'r', encoding='utf-8') as f:
    code = f.read()

# 1. Update Google Fonts injection link
code = code.replace(
    "family=Readex+Pro:wght@300;400;500;600;700;800&family=VT323&display=swap",
    "family=Handjet:wght@400;500;600;700;800;900&family=Manrope:wght@400;500;600;700;800&display=swap"
)

# 2. Update CSS font variables
code = code.replace(
    "--autocvat-font-pixel: 'VT323', 'Courier New', monospace;",
    "--autocvat-font-pixel: 'Handjet', monospace;"
)
code = code.replace(
    "--autocvat-font-body: 'Readex Pro', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;",
    "--autocvat-font-body: 'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;"
)

# 3. Compact minimized badge styling
code = re.sub(
    r'#autocvat-badge-btn\s*\{[^}]+\}',
    """#autocvat-badge-btn {
            background: #fbbf24;
            color: #000000;
            border: 2px solid #000000;
            border-radius: 6px;
            padding: 4px 8px;
            font-family: var(--autocvat-font-pixel);
            font-size: 18px;
            letter-spacing: 0.5px;
            font-weight: 700;
            cursor: grab;
            display: flex;
            align-items: center;
            gap: 6px;
            box-shadow: 3px 3px 0px #000000;
            transition: transform 0.1s, box-shadow 0.1s;
            white-space: nowrap;
            width: fit-content;
        }""",
    code,
    count=1
)

# 4. Compact minimized badge HTML
old_badge_html = """        <div id="autocvat-badge-btn" style="display: none;">
            ${ICONS.pixelEgg}
            <span class="autocvat-status-dot" id="autocvat-badge-dot"></span>
            <span>TEAM A-005 • CRACK THE EGG</span>
            <span id="autocvat-badge-count" style="background: #000000; color: #fbbf24; border: 1.5px solid #000; border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 900;">0</span>
        </div>"""

new_badge_html = """        <div id="autocvat-badge-btn" style="display: none;" title="Team A-005 • Crack The Egg (Nhấp để mở bảng điều khiển)">
            ${ICONS.pixelEgg}
            <span class="autocvat-status-dot" id="autocvat-badge-dot"></span>
            <span style="font-weight: 800; font-size: 18px; letter-spacing: 0.5px;">A-005</span>
            <span id="autocvat-badge-count" style="background: #000000; color: #fbbf24; border: 1.5px solid #000; border-radius: 4px; padding: 0px 5px; font-size: 15px; font-family: var(--autocvat-font-pixel); font-weight: 700;">0</span>
        </div>"""
assert old_badge_html in code, "old_badge_html not found"
code = code.replace(old_badge_html, new_badge_html, 1)

# 5. Review toggle custom checkbox
old_review_html = """                        <label class="autocvat-switch-label">
                            <input type="checkbox" id="autocvat-review-toggle" ${CONFIG.reviewBeforeSave ? 'checked' : ''}>
                            <span><strong>Xem trước & Xác nhận</strong> trước khi ghi vào CVAT</span>
                        </label>"""

new_review_html = """                        <label class="autocvat-switch-label" style="display: flex; align-items: center; gap: 8px; cursor: pointer; user-select: none;">
                            <input type="checkbox" class="autocvat-custom-chk" id="autocvat-review-toggle" ${CONFIG.reviewBeforeSave ? 'checked' : ''}>
                            <span style="font-weight: 700; font-size: 11.5px; color: #000000;">Xem trước & Xác nhận trước khi ghi vào CVAT</span>
                        </label>"""
assert old_review_html in code, "old_review_html not found"
code = code.replace(old_review_html, new_review_html, 1)

# 6. Redesign Batch Labeling HTML
old_batch_html = """                    <div style="border-top: 2px solid #000000; padding-top: 10px; margin-top: 10px;">
                        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px;">
                            <label style="margin: 0; font-size: 11px; font-weight: 700; ">Gán nhãn hàng loạt (Batch):</label>
                            <input type="number" class="autocvat-input" id="autocvat-batch-count" value="5" min="1" max="100" style="width: 55px; padding: 3px 6px;">
                        </div>
                        <div style="display: flex; gap: 6px;">
                            <button class="autocvat-btn-secondary" id="autocvat-btn-batch" style="flex: 1;">
                                ${ICONS.batch} Chạy chuỗi liên tiếp
                            </button>
                            <button class="autocvat-btn-secondary" id="autocvat-btn-stop" style="display: none; background: #fee2e2; color: #ef4444; border-color: #000000;">
                                Dừng lại
                            </button>
                        </div>
                    </div>"""

new_batch_html = """                    <div style="border-top: 2px solid #000000; padding-top: 10px; margin-top: 10px;">
                        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px;">
                            <label style="margin: 0; font-size: 11.5px; font-weight: 800; display: flex; align-items: center; gap: 4px;">
                                ${ICONS.batch} Gán nhãn hàng loạt (Batch):
                            </label>
                            <span id="autocvat-batch-job-info" style="font-family: var(--autocvat-font-pixel); font-size: 16px; font-weight: 700; color: #475569;">
                                CVAT Job: Frame 0 → 0
                            </span>
                        </div>

                        <!-- Dropfield chọn dải Frame (Preset Range) -->
                        <div style="margin-bottom: 6px;">
                            <select class="autocvat-select" id="autocvat-batch-range-preset" title="Chọn khoảng Frame gán nhãn">
                                <option value="next5" selected>⚡ 5 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="next10">⚡ 10 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="next20">⚡ 20 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="toEnd">🏁 Đến hết Job (Từ hiện tại → Frame cuối)</option>
                                <option value="allJob">🌐 Toàn bộ Job (Từ đầu → Frame cuối)</option>
                                <option value="custom">✏️ Tùy chỉnh (Từ frame ... đến frame ...)</option>
                            </select>
                        </div>

                        <!-- Hàng chọn chi tiết: Từ Frame X đến Frame Y -->
                        <div id="autocvat-batch-custom-row" style="display: flex; align-items: center; gap: 8px; margin-bottom: 8px; background: #ffffff; padding: 6px 8px; border: 1.5px solid #000000; border-radius: 4px; box-shadow: 2px 2px 0px #000000;">
                            <div style="flex: 1; display: flex; align-items: center; gap: 4px;">
                                <span style="font-size: 10.5px; font-weight: 700; white-space: nowrap; color: #334155;">Từ Frame:</span>
                                <input type="number" class="autocvat-input" id="autocvat-batch-start-frame" value="0" min="0" style="padding: 3px 6px; font-weight: 700; font-family: var(--autocvat-font-pixel); font-size: 16px;">
                            </div>
                            <div style="flex: 1; display: flex; align-items: center; gap: 4px;">
                                <span style="font-size: 10.5px; font-weight: 700; white-space: nowrap; color: #334155;">Đến Frame:</span>
                                <input type="number" class="autocvat-input" id="autocvat-batch-stop-frame" value="5" min="0" style="padding: 3px 6px; font-weight: 700; font-family: var(--autocvat-font-pixel); font-size: 16px;">
                            </div>
                        </div>

                        <div style="display: flex; gap: 6px;">
                            <button class="autocvat-btn-secondary" id="autocvat-btn-batch" style="flex: 1;">
                                ${ICONS.batch} Chạy chuỗi liên tiếp (<span id="autocvat-batch-total-frames">5</span> frames)
                            </button>
                            <button class="autocvat-btn-secondary" id="autocvat-btn-stop" style="display: none; background: #fee2e2; color: #ef4444; border-color: #000000;">
                                Dừng lại
                            </button>
                        </div>
                    </div>"""
assert old_batch_html in code, "old_batch_html not found"
code = code.replace(old_batch_html, new_batch_html, 1)

# 7. Update Confidence value HTML tag font
code = code.replace(
    'Ngưỡng tin cậy (Confidence): <span id="autocvat-conf-val">0.20</span>',
    'Ngưỡng tin cậy (Confidence): <span id="autocvat-conf-val" style="font-family: var(--autocvat-font-pixel); font-size: 18px; font-weight: 700; color: #1e293b;">0.20</span>'
)

# 8. Add Confidence Slider event listener and Batch Frame logic in JS
old_batch_binds = """    const btnBatch = document.getElementById('autocvat-btn-batch');
    const btnStop = document.getElementById('autocvat-btn-stop');
    const batchCountInput = document.getElementById('autocvat-batch-count');"""

new_batch_binds = """    const btnBatch = document.getElementById('autocvat-btn-batch');
    const btnStop = document.getElementById('autocvat-btn-stop');
    const batchPresetSelect = document.getElementById('autocvat-batch-range-preset');
    const batchStartInput = document.getElementById('autocvat-batch-start-frame');
    const batchStopInput = document.getElementById('autocvat-batch-stop-frame');
    const batchTotalFramesSpan = document.getElementById('autocvat-batch-total-frames');
    const batchJobInfoSpan = document.getElementById('autocvat-batch-job-info');

    // Lắng nghe sự kiện kéo thanh trượt Ngưỡng tin cậy (Confidence)
    const confSlider = document.getElementById('autocvat-conf-slider');
    const confValSpan = document.getElementById('autocvat-conf-val');
    if (confSlider && confValSpan) {
        const updateConfVal = (e) => {
            const val = parseFloat(e.target.value);
            confValSpan.textContent = val.toFixed(2);
            CONFIG.confThresh = val;
            try { localStorage.setItem('autocvat_conf', String(val)); } catch (err) {}
        };
        confSlider.addEventListener('input', updateConfVal);
        confSlider.addEventListener('change', updateConfVal);
    }

    // Đồng bộ thông tin Frame chính xác từ CVAT
    function syncCvatJobFramesInfo() {
        let jobStart = 0;
        let jobStop = 0;
        const ctx = getCvatInternalContext();
        if (ctx.jobInstance) {
            jobStart = ctx.jobInstance.startFrame !== undefined ? ctx.jobInstance.startFrame : 0;
            jobStop = ctx.jobInstance.stopFrame !== undefined ? ctx.jobInstance.stopFrame : 0;
        }
        const cur = getCurrentFrameNumber();
        if (jobStop < cur) jobStop = cur + 50;

        if (batchJobInfoSpan) {
            batchJobInfoSpan.textContent = `Job: Frame ${jobStart} → ${jobStop}`;
        }

        updateBatchFrameInputsFromPreset();
    }

    function updateBatchFrameInputsFromPreset() {
        if (!batchPresetSelect || !batchStartInput || !batchStopInput) return;
        const preset = batchPresetSelect.value;
        const cur = getCurrentFrameNumber();
        let jobStart = 0;
        let jobStop = cur + 50;
        const ctx = getCvatInternalContext();
        if (ctx.jobInstance) {
            jobStart = ctx.jobInstance.startFrame !== undefined ? ctx.jobInstance.startFrame : 0;
            jobStop = ctx.jobInstance.stopFrame !== undefined ? ctx.jobInstance.stopFrame : cur + 50;
        }

        if (preset === 'next5') {
            batchStartInput.value = cur;
            batchStopInput.value = Math.min(jobStop, cur + 4);
        } else if (preset === 'next10') {
            batchStartInput.value = cur;
            batchStopInput.value = Math.min(jobStop, cur + 9);
        } else if (preset === 'next20') {
            batchStartInput.value = cur;
            batchStopInput.value = Math.min(jobStop, cur + 19);
        } else if (preset === 'toEnd') {
            batchStartInput.value = cur;
            batchStopInput.value = jobStop;
        } else if (preset === 'allJob') {
            batchStartInput.value = jobStart;
            batchStopInput.value = jobStop;
        }

        updateBatchTotalCount();
    }

    function updateBatchTotalCount() {
        if (!batchStartInput || !batchStopInput || !batchTotalFramesSpan) return;
        const s = parseInt(batchStartInput.value) || 0;
        const e = parseInt(batchStopInput.value) || 0;
        const count = Math.max(1, e - s + 1);
        batchTotalFramesSpan.textContent = count;
    }

    if (batchPresetSelect) {
        batchPresetSelect.addEventListener('change', updateBatchFrameInputsFromPreset);
    }
    if (batchStartInput) {
        batchStartInput.addEventListener('input', () => {
            if (batchPresetSelect) batchPresetSelect.value = 'custom';
            updateBatchTotalCount();
        });
    }
    if (batchStopInput) {
        batchStopInput.addEventListener('input', () => {
            if (batchPresetSelect) batchPresetSelect.value = 'custom';
            updateBatchTotalCount();
        });
    }"""
assert old_batch_binds in code, "old_batch_binds not found"
code = code.replace(old_batch_binds, new_batch_binds, 1)

# 9. Update runBatchAnnotation implementation to use startFrame -> stopFrame
old_run_batch = """async function runBatchAnnotation() {
        if (CONFIG.isProcessing) return;

        const count = parseInt(batchCountInput.value) || 5;
        const jobId = getJobIdFromUrl();
        if (!jobId) return alert('Không tìm thấy Job ID CVAT.');

        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        if (!enabledLabels.length) {
            return alert('Bạn chưa bật bất kỳ nhãn nào để gán. Hãy vào tab "Nhãn" và bật ít nhất một nhãn hoặc bấm "Nạp bộ nhãn Giao thông VN"!');
        }

        const ctx = getCvatInternalContext();
        const startFrame = getCurrentFrameNumber();
        const stopFrame = ctx.jobInstance ? ctx.jobInstance.stopFrame : (startFrame + count - 1);
        const actualCount = Math.min(count, Math.max(1, stopFrame - startFrame + 1));

        CONFIG.stopBatch = false;
        CONFIG.isProcessing = true;
        btnBatch.style.display = 'none';
        btnStop.style.display = 'inline-block';
        btnAnnotateCurrent.disabled = true;

        startLiveProgress(`Khởi động chuỗi ${actualCount} frame (bắt đầu từ frame ${startFrame})...`);"""

new_run_batch = """async function runBatchAnnotation() {
        if (CONFIG.isProcessing) return;

        const startFrame = parseInt(batchStartInput.value) || 0;
        const targetStopFrame = parseInt(batchStopInput.value) || startFrame;
        const jobId = getJobIdFromUrl();
        if (!jobId) return alert('Không tìm thấy Job ID CVAT.');

        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        if (!enabledLabels.length) {
            return alert('Bạn chưa bật bất kỳ nhãn nào để gán. Hãy vào tab "Nhãn" và bật ít nhất một nhãn hoặc bấm "Nạp bộ nhãn Giao thông VN"!');
        }

        const actualCount = Math.max(1, targetStopFrame - startFrame + 1);

        CONFIG.stopBatch = false;
        CONFIG.isProcessing = true;
        btnBatch.style.display = 'none';
        btnStop.style.display = 'inline-block';
        btnAnnotateCurrent.disabled = true;

        startLiveProgress(`Khởi động chuỗi từ frame ${startFrame} đến frame ${targetStopFrame} (${actualCount} frames)...`);"""
assert old_run_batch in code, "old_run_batch not found"
code = code.replace(old_run_batch, new_run_batch, 1)

# 10. Call syncCvatJobFramesInfo inside init()
code = code.replace(
    "await fetchCvatJobLabels(jobId);",
    "await fetchCvatJobLabels(jobId);\n        syncCvatJobFramesInfo();"
)

with open('web_client/devtools_snippet.js', 'w', encoding='utf-8') as f:
    f.write(code)

print('Updated devtools_snippet.js successfully with Handjet, Manrope, batch frame range, compact badge, and conf slider!')
