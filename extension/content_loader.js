/**
 * AutoCVAT Extension Content Loader (v2.8.0)
 * Chạy trực tiếp trong world: "MAIN" của trang CVAT.
 * Tự động nạp bản cập nhật mới nhất từ server backend 127.0.0.1:5000 hoặc bundle.js tích hợp sẵn.
 */

(function () {
    'use strict';

    if (window.__AUTOCVAT_EXTENSION_LOADED__) return;
    window.__AUTOCVAT_EXTENSION_LOADED__ = true;
    window.__AUTOCVAT_EXTENSION_ACTIVE__ = true;

    console.log('[AutoCVAT Extension v2.8] Đã kích hoạt trên trang:', window.location.href);

    function checkIsCvatPage() {
        return window.location.pathname.includes('/jobs/') ||
               window.location.pathname.includes('/tasks/') ||
               window.location.href.includes('cvat') ||
               document.getElementById('cvat-app') ||
               document.querySelector('.cvat-app') ||
               document.querySelector('.cvat-canvas-container') ||
               document.querySelector('.cvat-objects-sidebar') ||
               (document.title && document.title.includes('CVAT'));
    }

    async function loadAutoCvatWidget() {
        if (!checkIsCvatPage()) {
            return;
        }

        if (document.getElementById('autocvat-widget-root')) {
            return;
        }

        // ƯU TIÊN 1: Thử nạp từ backend server nếu cùng HTTP hoặc server HTTPS
        if (window.location.protocol === 'http:') {
            try {
                const serverUrl = 'http://127.0.0.1:5000';
                const resp = await fetch(`${serverUrl}/widget.js?t=${Date.now()}`, { cache: 'no-store' });
                if (resp.ok) {
                    const code = await resp.text();
                    const scriptEl = document.createElement('script');
                    scriptEl.id = 'autocvat-dynamic-script';
                    scriptEl.textContent = code;
                    document.body.appendChild(scriptEl);
                    console.log('[AutoCVAT Extension] Nạp thành công phiên bản mới nhất từ backend server!');
                    return;
                }
            } catch (e) {
                // Tiếp tục nạp local bundle
            }
        }

        // ƯU TIÊN 2: Nạp từ file bundle.js cục bộ của Extension (luôn hoạt động 100% trên cả HTTPS online)
        try {
            const bundleUrl = chrome.runtime.getURL('bundle.js');
            const resp = await fetch(bundleUrl);
            if (resp.ok) {
                const code = await resp.text();
                const scriptEl = document.createElement('script');
                scriptEl.id = 'autocvat-local-script';
                scriptEl.textContent = code;
                document.body.appendChild(scriptEl);
                console.log('[AutoCVAT Extension v2.8] Đã nạp bundle cục bộ hoàn tất!');
            }
        } catch (err) {
            console.error('[AutoCVAT Extension] Lỗi nạp bundle cục bộ:', err);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(loadAutoCvatWidget, 500));
    } else {
        setTimeout(loadAutoCvatWidget, 300);
    }

    // Lắng nghe sự kiện đổi URL (SPA Navigation) trong CVAT
    let lastUrl = window.location.href;
    setInterval(() => {
        if (window.location.href !== lastUrl) {
            lastUrl = window.location.href;
            if (checkIsCvatPage() && !document.getElementById('autocvat-widget-root')) {
                loadAutoCvatWidget();
            }
        }
    }, 1500);
})();
