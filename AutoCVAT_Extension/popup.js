document.addEventListener('DOMContentLoaded', () => {
    const serverDot = document.getElementById('server-dot');
    const serverText = document.getElementById('server-text');
    const btnShowWidget = document.getElementById('btn-show-widget');
    const btnOpenCvat = document.getElementById('btn-open-cvat');
    const btnCheckServer = document.getElementById('btn-check-server');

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
            } else {
                serverDot.className = 'status-dot offline';
                serverText.textContent = `Lỗi (${resp.status})`;
            }
        } catch (e) {
            serverDot.className = 'status-dot offline';
            serverText.textContent = 'Chưa bật Server';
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

    if (btnCheckServer) {
        btnCheckServer.addEventListener('click', checkHealth);
    }

    checkHealth();
});
