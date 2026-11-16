/**
 * AutoCVAT Extension Content Loader (v2.7.0)
 * Chạy trực tiếp trong world: "MAIN" của trang CVAT.
 * Tự động nạp bản cập nhật mới nhất từ server backend 127.0.0.1:5000,
 * có dự phòng nạp offline từ bundle.js tích hợp sẵn.
 */

(function () {
    'use strict';

    // Tránh nạp trùng lặp trên cùng 1 frame
    if (window.__AUTOCVAT_EXTENSION_LOADED__) return;
    window.__AUTOCVAT_EXTENSION_LOADED__ = true;

    console.log('[AutoCVAT Extension v2.7] Đã kích hoạt trên trang:', window.location.href);

    async function loadAutoCvatWidget() {
        // Chỉ nạp khi trang là CVAT (có dấu hiệu job/task hoặc các phần tử CVAT)
        const isCvatPage = window.location.pathname.includes('/jobs/') ||
                           window.location.pathname.includes('/tasks/') ||
                           document.getElementById('cvat-app') ||
                           document.querySelector('.cvat-app') ||
                           document.title.includes('CVAT');

        if (!isCvatPage) {
            // Theo dõi nếu người dùng chuyển hướng SPA sang trang Job
            return;
        }

        const serverUrl = 'http://127.0.0.1:5000';
        try {
            // ƯU TIÊN 1: Kéo trực tiếp widget mới nhất từ server backend
            // Nhờ đó khi server backend có bản update, người dùng không cần cài lại Extension!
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
            console.warn('[AutoCVAT Extension] Không kết nối được tới server 127.0.0.1:5000, chuyển sang nạp local bundle:', e.message);
        }

        // ƯU TIÊN 2: Nạp từ file bundle.js cục bộ của Extension
        try {
            const bundleUrl = chrome.runtime.getURL('bundle.js');
            const resp = await fetch(bundleUrl);
            if (resp.ok) {
                const code = await resp.text();
                const scriptEl = document.createElement('script');
                scriptEl.id = 'autocvat-local-script';
                scriptEl.textContent = code;
                document.body.appendChild(scriptEl);
                console.log('[AutoCVAT Extension] Đã nạp bundle cục bộ!');
            }
        } catch (err) {
            console.error('[AutoCVAT Extension] Lỗi nạp bundle cục bộ:', err);
        }
    }

    // Đợi DOM sẵn sàng rồi khởi chạy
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
            if (lastUrl.includes('/jobs/') && !document.getElementById('autocvat-widget-root')) {
                loadAutoCvatWidget();
            }
        }
    }, 1500);
})();
