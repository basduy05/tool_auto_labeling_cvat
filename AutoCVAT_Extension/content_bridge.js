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
    if (globalThis.__autocvatSettingsBridgeInstalled) return;
    globalThis.__autocvatSettingsBridgeInstalled = true;

    let isTerminated = false;
    let navTimerId = null;
    let widgetEnabled = false;
    const visibilityStyleId = 'autocvat-extension-widget-visibility';
    const hiddenDialogs = new Set();

    function applyWidgetEnabled(enabled) {
        widgetEnabled = enabled;
        let style = document.getElementById(visibilityStyleId);
        if (enabled) {
            style?.remove();
            for (const dialog of hiddenDialogs) {
                if (dialog.isConnected && !dialog.open) dialog.showModal();
            }
            hiddenDialogs.clear();
            injectBundleScript();
        } else {
            if (!style) {
                style = document.createElement('style');
                style.id = visibilityStyleId;
                style.textContent = '#autocvat-widget-root, #autocvat-widget-root *, #autocvat-preview-modal, #autocvat-ab-modal, #autocvat-global-popover, #autocvat-canvas-overlay, #autocvat-road-guide-dialog, [id^="autocvat-camera-layer-"], [id^="autocvat-lidar-range-layer-"] { display: none !important; }';
                (document.head || document.documentElement).appendChild(style);
            }
            for (const dialog of document.querySelectorAll('dialog[id^="autocvat-"][open]')) {
                hiddenDialogs.add(dialog);
                dialog.addEventListener('close', event => event.stopImmediatePropagation(), { capture: true, once: true });
                dialog.close();
            }
        }
    }

    chrome.storage.local.get({ autocvat_widget_enabled: true }, settings => {
        if (chrome.runtime.lastError) return;
        applyWidgetEnabled(settings.autocvat_widget_enabled !== false);
    });
    function onWidgetSettingChanged(changes, area) {
        if (!isExtensionContextValid()) { cleanUpBridge(); return; }
        if (area === 'local' && changes.autocvat_widget_enabled) {
            applyWidgetEnabled(changes.autocvat_widget_enabled.newValue !== false);
        }
    }
    chrome.storage.onChanged.addListener(onWidgetSettingChanged);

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
        chrome.storage.onChanged.removeListener(onWidgetSettingChanged);
        globalThis.__autocvatSettingsBridgeInstalled = false;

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
               pathname.includes('/projects/') ||
               href.includes('cvat') ||
               href.includes('edufun.ai') ||
               href.includes('localhost:8080') ||
               href.includes('127.0.0.1:8080') ||
               document.getElementById('cvat-app') ||
               document.querySelector('.cvat-app') ||
               document.querySelector('.cvat-canvas-container') ||
               document.querySelector('.cvat-objects-sidebar') ||
               (document.title && document.title.toLowerCase().includes('cvat'));
    }

    function injectBundleScript() {
        if (!widgetEnabled) return;
        if (!checkIsCvatPage()) return;
        if (document.getElementById('autocvat-injected-bundle') || document.getElementById('autocvat-widget-root')) return;

        if (!isExtensionContextValid()) {
            cleanUpBridge();
            return;
        }

        try {
            // CVAT CSP cho phép 'chrome-extension://<id>/' và 'http://127.0.0.1:*' nhưng CHẶN inline script!
            // Do đó BẮT BUỘC dùng script.src trỏ thẳng tới chrome.runtime.getURL('bundle.js')
            // Tuyệt đối KHÔNG gán script.textContent và KHÔNG thêm query string ?v=...
            const bundleUrl = chrome.runtime.getURL('bundle.js');
            const script = document.createElement('script');
            script.id = 'autocvat-injected-bundle';
            script.src = bundleUrl;
            script.onload = () => {
                console.log('[AutoCVAT Extension v2.8] Đã nạp thành công AutoCVAT Assistant vào CVAT!');
            };
            script.onerror = (err) => {
                console.warn('[AutoCVAT Extension] Lỗi nạp bundle.js từ extension, fallback sang 127.0.0.1:5000/widget.js:', err);
                if (document.getElementById('autocvat-widget-root')) return;
                const fbScript = document.createElement('script');
                fbScript.id = 'autocvat-injected-bundle-fallback';
                fbScript.src = 'http://127.0.0.1:5000/widget.js';
                (document.head || document.documentElement || document.body).appendChild(fbScript);
            };
            (document.head || document.documentElement || document.body).appendChild(script);
        } catch (e) {
            cleanUpBridge();
        }
    }

    // Lắng nghe lệnh từ Extension Action Popup (nút "Mở/Hiện AutoCVAT")
    if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.onMessage) {
        chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
            if (msg?.action === 'SET_WIDGET_ENABLED') {
                applyWidgetEnabled(msg.enabled !== false);
                sendResponse({ ok: true, enabled: widgetEnabled });
                return;
            }
            if (msg && msg.action === 'SHOW_OR_TOGGLE_WIDGET') {
                if (!widgetEnabled) {
                    sendResponse({ ok: false, disabled: true });
                    return;
                }
                if (!document.getElementById('autocvat-widget-root')) {
                    injectBundleScript();
                } else {
                    window.postMessage({ type: 'AUTOCVAT_SHOW_OR_TOGGLE' }, '*');
                }
                sendResponse({ ok: true });
                return true;
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(injectBundleScript, 50));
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
            if (checkIsCvatPage() && !document.getElementById('autocvat-injected-bundle') && !document.getElementById('autocvat-widget-root')) {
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
                    chrome.runtime.sendMessage({ action: 'RELOAD_EXTENSION' }, response => {
                        const ok = !chrome.runtime.lastError && response?.ok === true;
                        if (event.data.requestId) window.postMessage({
                            type: 'AUTOCVAT_RELOAD_EXTENSION_RESULT',
                            requestId: event.data.requestId,
                            ok
                        }, '*');
                    });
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
