/**
 * AutoCVAT Extension Content Bridge (Manifest V3 - v2.8.0)
 * Chạy trong world: "ISOLATED" trên mọi trang web.
 * 
 * 1. Tự động tiêm bundle.js của AutoCVAT an toàn vào trang CVAT (hỗ trợ cả localhost và cvat.edufun.ai / cvat.ai).
 * 2. Cầu nối PROXY_FETCH vượt rào cản Mixed-Content (HTTPS CVAT gọi HTTP 127.0.0.1:5000 backend).
 */

(function () {
    'use strict';

    // =========================================================================
    // 1. TỰ ĐỘNG TIÊM BUNDLE VÀO TRANG CVAT
    // =========================================================================
    function checkIsCvatPage() {
        const href = (window.location.href || '').toLowerCase();
        const pathname = (window.location.pathname || '').toLowerCase();
        return pathname.includes('/jobs/') ||
               pathname.includes('/tasks/') ||
               href.includes('cvat') ||
               href.includes('edufun.ai') ||
               document.getElementById('cvat-app') ||
               document.querySelector('.cvat-app') ||
               document.querySelector('.cvat-canvas-container') ||
               document.querySelector('.cvat-objects-sidebar') ||
               (document.title && document.title.toLowerCase().includes('cvat'));
    }

    function injectBundleScript() {
        if (!checkIsCvatPage()) return;
        if (document.getElementById('autocvat-injected-bundle')) return;

        try {
            const bundleUrl = chrome.runtime.getURL('bundle.js');
            const script = document.createElement('script');
            script.id = 'autocvat-injected-bundle';
            script.src = bundleUrl;
            script.onload = () => {
                console.log('[AutoCVAT Extension v2.8] Đã nạp thành công bundle.js vào CVAT!');
            };
            (document.head || document.documentElement).appendChild(script);
        } catch (err) {
            console.error('[AutoCVAT Extension] Lỗi khi tiêm bundle:', err);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(injectBundleScript, 100));
    } else {
        setTimeout(injectBundleScript, 50);
    }

    // Lắng nghe đổi URL (SPA Navigation)
    let lastUrl = window.location.href;
    setInterval(() => {
        if (window.location.href !== lastUrl) {
            lastUrl = window.location.href;
            if (checkIsCvatPage() && !document.getElementById('autocvat-injected-bundle')) {
                injectBundleScript();
            }
        }
    }, 1000);

    // =========================================================================
    // 2. CẦU NỐI PROXY FETCH (VƯỢT LỖI MIXED CONTENT HTTPS)
    // =========================================================================
    window.addEventListener('message', (event) => {
        if (event.source !== window || !event.data || event.data.type !== 'AUTOCVAT_PROXY_REQUEST') {
            return;
        }

        const { reqId, url, options } = event.data;

        chrome.runtime.sendMessage({
            action: 'PROXY_FETCH',
            url: url,
            options: options
        }, (response) => {
            const lastErr = chrome.runtime.lastError;
            window.postMessage({
                type: 'AUTOCVAT_PROXY_RESPONSE',
                reqId: reqId,
                response: response || { ok: false, error: lastErr ? lastErr.message : 'Extension background error' }
            }, '*');
        });
    });

    window.postMessage({ type: 'AUTOCVAT_EXTENSION_BRIDGE_READY' }, '*');
})();
