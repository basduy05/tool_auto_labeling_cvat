/**
 * Detect CVAT in the isolated extension context, where runtime APIs exist.
 * The background worker injects the packaged widget into the page context.
 */

(function () {
    'use strict';

    if (window.__AUTOCVAT_EXTENSION_LOADED__) return;
    window.__AUTOCVAT_EXTENSION_LOADED__ = true;
    let loading = false;
    let loadedUrl = null;
    let lastError = null;

    function checkIsCvatPage() {
        return window.location.pathname.includes('/jobs/') ||
               window.location.pathname.includes('/tasks/') ||
               window.location.href.includes('cvat') ||
               document.getElementById('cvat-app') ||
               document.querySelector('.cvat-app') ||
               document.querySelector('.cvat-canvas-container') ||
               document.querySelector('.cvat-objects-sidebar') ||
               /cvat/i.test(document.title || '');
    }

    function loadAutoCvatWidget() {
        if (loading || !checkIsCvatPage()) return;
        if (document.getElementById('autocvat-widget-root')) {
            loadedUrl = window.location.href;
            return;
        }
        // Respect the close button until the user navigates to another page.
        if (loadedUrl === window.location.href) return;
        loading = true;
        chrome.runtime.sendMessage({ action: 'INJECT_WIDGET' }, (response) => {
            loading = false;
            const runtimeError = chrome.runtime.lastError;
            const error = runtimeError ? runtimeError.message :
                (!response || !response.ok ? (response && response.error) || 'Không nạp được widget.' : null);
            if (error) {
                if (error !== lastError) console.error('[AutoCVAT Extension] Lỗi nạp widget:', error);
                lastError = error;
                return;
            }
            loadedUrl = window.location.href;
            lastError = null;
            console.log('[AutoCVAT Extension] Đã nạp widget vào trang CVAT.');
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', loadAutoCvatWidget, { once: true });
    } else {
        loadAutoCvatWidget();
    }

    // Also detect delayed CVAT rendering without a URL change.
    setInterval(loadAutoCvatWidget, 1500);
})();
