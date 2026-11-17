/**
 * AutoCVAT Extension Content Bridge (Manifest V3 - v2.8.0)
 * Chạy trong world: "ISOLATED" trên mọi trang web.
 * 
 * Làm cầu nối 2 chiều giữa Webpage (world: "MAIN") và background.js:
 * 1. Lắng nghe window.postMessage từ Webpage (AUTOCVAT_PROXY_REQUEST).
 * 2. Chuyển tiếp tới chrome.runtime.sendMessage (background.js).
 * 3. Trả kết quả ngược lại qua window.postMessage (AUTOCVAT_PROXY_RESPONSE).
 */

(function () {
    'use strict';

    window.addEventListener('message', (event) => {
        // Chỉ xử lý message từ cùng cửa sổ và có cờ yêu cầu AutoCVAT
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

    // Báo hiệu cho Webpage biết Extension Proxy đã sẵn sàng hoạt động
    window.postMessage({ type: 'AUTOCVAT_EXTENSION_BRIDGE_READY' }, '*');
})();
