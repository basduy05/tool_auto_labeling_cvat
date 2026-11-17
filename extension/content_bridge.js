/**
 * AutoCVAT Extension Content Bridge (Manifest V3 - v2.8.12)
 * Chạy trong world: "ISOLATED" trên mọi trang web.
 * 
 * 1. Tự động tiêm bundle.js của AutoCVAT an toàn vào trang CVAT (hỗ trợ cả localhost và cvat.edufun.ai / cvat.ai).
 * 2. Cầu nối PROXY_FETCH vượt rào cản Mixed-Content (HTTPS CVAT gọi HTTP 127.0.0.1:5000 backend).
 * 3. Tự động phát hiện và dọn dẹp khi Extension Reload/Update để triệt tiêu lỗi "Extension context invalidated".
 */

(function () {
    'use strict';

    let isTerminated = false;
    let navTimerId = null;

    /**
     * Kiểm tra xem runtime context của Extension còn hợp lệ không.
     * Khi người dùng reload/update extension trên chrome://extensions, chrome.runtime.id sẽ trở thành undefined.
     */
    function isExtensionContextValid() {
        if (isTerminated) return false;
        try {
            return Boolean(typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.id);
        } catch (e) {
            return false;
        }
    }

    /**
     * Dọn dẹp listener và timer khi phát hiện context bị hủy để không spam console.
     */
    function cleanUpBridge() {
        if (isTerminated) return;
        isTerminated = true;

        if (navTimerId) {
            clearInterval(navTimerId);
            navTimerId = null;
        }
        window.removeEventListener('message', onBridgeMessage);

        console.warn('[AutoCVAT Extension] Extension vừa được cập nhật/nạp lại. Vui lòng F5 lại trang CVAT để tiếp tục sử dụng cầu nối.');
    }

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
        if (document.getElementById('autocvat-injected-bundle') || document.getElementById('autocvat-widget-root')) return;

        if (!isExtensionContextValid()) {
            cleanUpBridge();
            return;
        }

        // ƯU TIÊN 1: Thử lấy mã Live mới nhất trực tiếp từ Backend Server (127.0.0.1:5000/widget.js) qua Background Proxy
        // Đảm bảo 100% người dùng luôn chạy phiên bản mới nhất ngay sau khi cập nhật mà không bị dính cache bundle cũ!
        try {
            chrome.runtime.sendMessage({ action: 'GET_LIVE_WIDGET_CODE' }, (res) => {
                if (chrome.runtime.lastError || !res || !res.ok || !res.code) {
                    fallbackInjectLocalBundle();
                    return;
                }

                if (document.getElementById('autocvat-injected-bundle') || document.getElementById('autocvat-widget-root')) return;

                const script = document.createElement('script');
                script.id = 'autocvat-injected-bundle';
                script.textContent = res.code;
                (document.head || document.documentElement).appendChild(script);
                console.log('[AutoCVAT Extension v2.8] Đã nạp thành công mã nguồn Live từ Backend AI Server!');
            });
        } catch (e) {
            fallbackInjectLocalBundle();
        }
    }

    function fallbackInjectLocalBundle() {
        if (document.getElementById('autocvat-injected-bundle') || document.getElementById('autocvat-widget-root')) return;
        try {
            const bundleUrl = chrome.runtime.getURL('bundle.js?v=' + Date.now());
            const script = document.createElement('script');
            script.id = 'autocvat-injected-bundle';
            script.src = bundleUrl;
            script.onload = () => {
                console.log('[AutoCVAT Extension v2.8] Đã nạp thành công bundle.js nội bộ vào CVAT!');
            };
            (document.head || document.documentElement).appendChild(script);
        } catch (err) {
            cleanUpBridge();
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(injectBundleScript, 100));
    } else {
        setTimeout(injectBundleScript, 50);
    }

    // Lắng nghe đổi URL (SPA Navigation) an toàn
    let lastUrl = window.location.href;
    navTimerId = setInterval(() => {
        if (!isExtensionContextValid()) {
            cleanUpBridge();
            return;
        }
        if (window.location.href !== lastUrl) {
            lastUrl = window.location.href;
            if (checkIsCvatPage() && !document.getElementById('autocvat-injected-bundle')) {
                injectBundleScript();
            }
        }
    }, 1000);

    // =========================================================================
    // 2. CẦU NỐI PROXY FETCH (VƯỢT LỖI MIXED CONTENT HTTPS & CHỐNG LỖI CONTEXT)
    // =========================================================================
    function onBridgeMessage(event) {
        if (event.source !== window || !event.data) return;

        if (event.data.type === 'AUTOCVAT_RELOAD_EXTENSION_REQUEST') {
            if (isExtensionContextValid()) {
                try {
                    chrome.runtime.sendMessage({ action: 'RELOAD_EXTENSION' }, () => {});
                } catch (e) {}
            }
            return;
        }

        if (event.data.type !== 'AUTOCVAT_PROXY_REQUEST') {
            return;
        }

        const { reqId, url, options } = event.data;

        // Nếu context đã chết -> báo ngay về cho widget và tự hủy bridge
        if (!isExtensionContextValid()) {
            cleanUpBridge();
            window.postMessage({
                type: 'AUTOCVAT_PROXY_RESPONSE',
                reqId: reqId,
                response: {
                    ok: false,
                    status: 499,
                    error: 'EXTENSION_CONTEXT_INVALIDATED',
                    message: 'Extension vừa được nạp lại hoặc cập nhật. Vui lòng F5 trang CVAT để kết nối lại.'
                }
            }, '*');
            return;
        }

        try {
            chrome.runtime.sendMessage({
                action: 'PROXY_FETCH',
                url: url,
                options: options
            }, (response) => {
                const lastErr = (typeof chrome !== 'undefined' && chrome.runtime) ? chrome.runtime.lastError : null;
                window.postMessage({
                    type: 'AUTOCVAT_PROXY_RESPONSE',
                    reqId: reqId,
                    response: response || { ok: false, error: lastErr ? lastErr.message : 'Extension background error' }
                }, '*');
            });
        } catch (err) {
            cleanUpBridge();
            window.postMessage({
                type: 'AUTOCVAT_PROXY_RESPONSE',
                reqId: reqId,
                response: {
                    ok: false,
                    status: 499,
                    error: 'EXTENSION_CONTEXT_INVALIDATED',
                    message: 'Extension context invalidated. Vui lòng F5 trang CVAT.'
                }
            }, '*');
        }
    }

    window.addEventListener('message', onBridgeMessage);

    if (isExtensionContextValid()) {
        window.postMessage({ type: 'AUTOCVAT_EXTENSION_BRIDGE_READY' }, '*');
    }
})();
