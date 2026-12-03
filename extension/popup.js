document.addEventListener('DOMContentLoaded', () => {
    const serverDot = document.getElementById('server-dot');
    const serverText = document.getElementById('server-text');
    const btnShowWidget = document.getElementById('btn-show-widget');
    const widgetEnabled = document.getElementById('widget-enabled');
    const widgetEnabledStatus = document.getElementById('widget-enabled-status');
    let savedWidgetEnabled = true;
    async function updateOpenTabs(enabled) {
        const tabs = await chrome.tabs.query({});
        let failed = 0;
        await Promise.all(tabs.filter(tab => tab.id && /^https?:/i.test(tab.url || '') &&
            (/cvat|edufun\.ai|localhost:8080|127\.0\.0\.1:8080|\/tasks\/\d+\/jobs\/\d+/i.test(tab.url))).map(async tab => {
            const send = async () => {
                const response = await chrome.tabs.sendMessage(tab.id, { action: 'SET_WIDGET_ENABLED', enabled });
                if (!response?.ok || response.enabled !== enabled) throw new Error('Chưa xác nhận được trạng thái widget.');
            };
            try {
                try { await send(); }
                catch {
                    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['content_bridge.js'] });
                    await send();
                }
            } catch { failed++; }
        }));
        return failed;
    }
    function renderWidgetEnabled(enabled) {
        savedWidgetEnabled = enabled;
        widgetEnabled.checked = enabled;
        btnShowWidget.disabled = !enabled;
        widgetEnabledStatus.textContent = enabled ? 'Đang bật trên các trang CVAT' : 'Đã tắt trên các trang CVAT';
    }
    chrome.storage.local.get({ autocvat_widget_enabled: true }, settings => {
        if (chrome.runtime.lastError) {
            widgetEnabledStatus.textContent = 'Không đọc được cài đặt. Mở lại popup để thử lại.';
            return;
        }
        renderWidgetEnabled(settings.autocvat_widget_enabled !== false);
        widgetEnabled.disabled = false;
    });
    widgetEnabled.addEventListener('change', () => {
        const enabled = widgetEnabled.checked;
        widgetEnabled.disabled = true;
        chrome.storage.local.set({ autocvat_widget_enabled: enabled }, async () => {
            const error = chrome.runtime.lastError;
            if (error) {
                widgetEnabled.disabled = false;
                widgetEnabled.checked = savedWidgetEnabled;
                widgetEnabledStatus.textContent = 'Chưa lưu được cài đặt. Vui lòng thử lại.';
                return;
            }
            renderWidgetEnabled(enabled);
            widgetEnabledStatus.textContent = 'Đang áp dụng cho các tab CVAT…';
            try {
                const failed = await updateOpenTabs(enabled);
                renderWidgetEnabled(enabled);
                if (failed) widgetEnabledStatus.textContent = 'Đã lưu. Tải lại ' + failed + ' tab CVAT để áp dụng.';
            } catch {
                widgetEnabledStatus.textContent = 'Đã lưu. Tải lại tab CVAT để áp dụng.';
            } finally {
                widgetEnabled.disabled = false;
            }
        });
    });
    const btnOpenCvat = document.getElementById('btn-open-cvat');
    const btnCheckServer = document.getElementById('btn-check-server');
    const popupCmdFallback = document.getElementById('popup-cmd-fallback');
    const btnPopupCopyCmd = document.getElementById('btn-popup-copy-cmd');
    const btnPopupCopyCmdText = document.getElementById('btn-popup-copy-cmd-text');

    let currentProjectDir = '';
    try {
        currentProjectDir = localStorage.getItem('autocvat_project_dir') || '';
    } catch(e) {}

    // Tự động nạp project_config.json nếu có
    if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.getURL) {
        fetch(chrome.runtime.getURL('project_config.json'))
            .then(r => r.json())
            .then(cfg => {
                if (cfg && cfg.project_dir) {
                    currentProjectDir = cfg.project_dir;
                    try { localStorage.setItem('autocvat_project_dir', cfg.project_dir); } catch(e) {}
                }
            }).catch(() => {});
    }

    function getCmdString() {
        let pDir = currentProjectDir;
        try {
            if (!pDir) pDir = localStorage.getItem('autocvat_project_dir') || '';
        } catch(e) {}

        if (pDir) {
            pDir = pDir.replace(/\//g, '\\').replace(/\\\\/g, '\\').trim();
            return `cd /d "${pDir}" && Start_AutoCVAT_Server.bat`;
        }
        return `powershell -ExecutionPolicy Bypass -Command "$f = Get-ChildItem -Path $HOME\\Downloads, $HOME\\Desktop, $HOME -Filter Start_AutoCVAT_Server.bat -Recurse -Depth 4 -ErrorAction SilentlyContinue | Select-Object -First 1; if ($f) { cd $f.DirectoryName; & $f.FullName } else { Write-Host 'Vui long mo thu muc AutoCVAT va chay Start_AutoCVAT_Server.bat' }"`;
    }

    if (btnPopupCopyCmd) {
        btnPopupCopyCmd.addEventListener('click', () => {
            const cmd = getCmdString();
            const cmdToCopy = cmd + '\r\n';
            navigator.clipboard.writeText(cmdToCopy).then(() => {
                if (btnPopupCopyCmdText) btnPopupCopyCmdText.textContent = 'Đã sao chép! Mở CMD & Ctrl+V để chạy';
                setTimeout(() => {
                    if (btnPopupCopyCmdText) btnPopupCopyCmdText.textContent = 'Sao chép lệnh CMD (Tự chạy khi paste)';
                }, 4000);
            }).catch(() => {
                prompt('Sao chép lệnh CMD bên dưới:', cmdToCopy);
            });
        });
    }

    async function checkHealth() {
        serverText.textContent = 'Đang kiểm tra...';
        serverDot.className = 'status-dot';

        // 1. Ưu tiên kiểm tra qua Background Service Worker (vượt qua hoàn toàn hạn chế CORS / PNA của Chrome)
        if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.sendMessage) {
            try {
                chrome.runtime.sendMessage({ action: 'CHECK_SERVER_STATUS' }, (res) => {
                    if (chrome.runtime.lastError || !res || !res.ok) {
                        directFetchHealth();
                    } else {
                        serverDot.className = 'status-dot online';
                        serverText.textContent = `Online (${res.data?.device || 'OK'})`;
                        if (res.data?.project_dir) {
                            currentProjectDir = res.data.project_dir;
                            try { localStorage.setItem('autocvat_project_dir', res.data.project_dir); } catch(e) {}
                        }
                        if (popupCmdFallback) popupCmdFallback.style.display = 'none';
                    }
                });
                return;
            } catch (e) {
                directFetchHealth();
                return;
            }
        }
        directFetchHealth();
    }

    async function directFetchHealth() {
        try {
            const resp = await fetch('http://127.0.0.1:5000/health', { method: 'GET', cache: 'no-store' });
            if (resp.ok) {
                const data = await resp.json();
                serverDot.className = 'status-dot online';
                serverText.textContent = `Online (${data.device || 'OK'})`;
                if (data.project_dir) {
                    currentProjectDir = data.project_dir;
                    try { localStorage.setItem('autocvat_project_dir', data.project_dir); } catch(e) {}
                }
                if (popupCmdFallback) popupCmdFallback.style.display = 'none';
            } else {
                serverDot.className = 'status-dot offline';
                serverText.textContent = `Lỗi (${resp.status})`;
                if (popupCmdFallback) popupCmdFallback.style.display = 'block';
            }
        } catch (e) {
            serverDot.className = 'status-dot offline';
            serverText.textContent = 'Chưa bật Server';
            if (popupCmdFallback) popupCmdFallback.style.display = 'block';
        }
    }

    // Nút mở/hiện widget ngay trên tab hiện tại
    if (btnShowWidget) {
        btnShowWidget.addEventListener('click', () => {
            chrome.tabs.query({ activeTab: true, currentWindow: true }, (tabs) => {
                if (!tabs || !tabs[0] || !tabs[0].id) return;
                const tab = tabs[0];

                chrome.tabs.sendMessage(tab.id, { action: 'SHOW_OR_TOGGLE_WIDGET' }, (res) => {
                    if (chrome.runtime.lastError || !res) {
                        // Nếu trang mở trước khi load extension, tiêm content script ngay
                        if (chrome.scripting && chrome.scripting.executeScript) {
                            chrome.scripting.executeScript({
                                target: { tabId: tab.id },
                                files: ['content_bridge.js']
                            }, () => {
                                setTimeout(() => {
                                    chrome.tabs.sendMessage(tab.id, { action: 'SHOW_OR_TOGGLE_WIDGET' }, () => {});
                                }, 150);
                            });
                        }
                    }
                });
                window.close();
            });
        });
    }

    // Nút mở CVAT localhost:8080
    if (btnOpenCvat) {
        btnOpenCvat.addEventListener('click', () => {
            chrome.tabs.create({ url: 'http://localhost:8080' });
            window.close();
        });
    }

    const btnOpenHub = document.getElementById('btn-open-hub');
    if (btnOpenHub) {
        btnOpenHub.addEventListener('click', () => {
            chrome.tabs.create({ url: 'http://127.0.0.1:5000/hub' });
            window.close();
        });
    }

    if (btnCheckServer) {
        btnCheckServer.addEventListener('click', checkHealth);
    }

    checkHealth();
});
