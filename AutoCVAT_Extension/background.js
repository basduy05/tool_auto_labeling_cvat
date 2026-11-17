/**
 * AutoCVAT Extension Background Service Worker (Manifest V3 - v2.8.12)
 * 
 * CHỨC NĂNG CỐT LÕI:
 * Giải quyết triệt để vấn đề Mixed Content khi người dùng gán nhãn trên CVAT Online (HTTPS).
 * Chạy với quyền Extension Origin, không bị ràng buộc bởi chính sách Mixed Content của trình duyệt,
 * cho phép forward fetch mượt mà tới AI Backend Server cục bộ (http://127.0.0.1:5000) hoặc bất kỳ host nào.
 */

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'PROXY_FETCH') {
        const { url, options = {} } = request;

        const controller = new AbortController();
        const timeoutMs = options.timeout || 35000;
        const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

        // Chuẩn bị fetch options
        const fetchOpts = {
            method: options.method || 'GET',
            headers: options.headers || {},
            signal: controller.signal
        };

        // Nếu có body dạng Base64 (đối với FormData / ảnh upload)
        if (options.bodyBase64) {
            try {
                const binaryStr = atob(options.bodyBase64);
                const bytes = new Uint8Array(binaryStr.length);
                for (let i = 0; i < binaryStr.length; i++) {
                    bytes[i] = binaryStr.charCodeAt(i);
                }
                fetchOpts.body = bytes;
            } catch (bErr) {
                console.error('[AutoCVAT Background] Lỗi giải mã bodyBase64:', bErr);
            }
        } else if (options.body) {
            fetchOpts.body = options.body;
        }

        fetch(url, fetchOpts)
            .then(async (resp) => {
                clearTimeout(timeoutId);
                const contentType = resp.headers.get('content-type') || '';
                let data = null;
                if (contentType.includes('application/json')) {
                    try {
                        data = await resp.json();
                    } catch (e) {
                        data = await resp.text();
                    }
                } else {
                    data = await resp.text();
                }

                sendResponse({
                    ok: resp.ok,
                    status: resp.status,
                    statusText: resp.statusText,
                    data: data
                });
            })
            .catch((err) => {
                clearTimeout(timeoutId);
                console.warn('[AutoCVAT Background] Proxy fetch thất bại:', err.message);
                sendResponse({
                    ok: false,
                    status: 0,
                    statusText: err.message || 'Fetch Failed',
                    error: err.message
                });
            });

        // Bắt buộc return true để giữ cổng lắng nghe cho phản hồi bất đồng bộ (async response)
        return true;
    }

    if (request.action === 'CHECK_SERVER_STATUS') {
        const serverUrl = request.serverUrl || 'http://127.0.0.1:5000';
        fetch(`${serverUrl}/health`, { method: 'GET' })
            .then(r => r.json())
            .then(data => sendResponse({ ok: true, data: data }))
            .catch(err => sendResponse({ ok: false, error: err.message }));
        return true;
    }

    if (request.action === 'GET_LIVE_WIDGET_CODE') {
        const serverUrl = request.serverUrl || 'http://127.0.0.1:5000';
        const controller = new AbortController();
        const tId = setTimeout(() => controller.abort(), 3000);
        fetch(`${serverUrl}/widget.js?t=${Date.now()}`, {
            method: 'GET',
            cache: 'no-store',
            signal: controller.signal
        })
            .then(async (r) => {
                clearTimeout(tId);
                if (r.ok) {
                    const code = await r.text();
                    sendResponse({ ok: true, code: code });
                } else {
                    sendResponse({ ok: false, status: r.status });
                }
            })
            .catch(err => {
                clearTimeout(tId);
                sendResponse({ ok: false, error: err.message });
            });
        return true;
    }

    if (request.action === 'RELOAD_EXTENSION') {
        console.log('[AutoCVAT Background] Nhận yêu cầu nạp lại Extension...');
        sendResponse({ ok: true });
        setTimeout(() => {
            try {
                chrome.runtime.reload();
            } catch (e) {
                console.warn('[AutoCVAT Background] Không thể reload extension tự động:', e);
            }
        }, 300);
        return true;
    }
});

console.log('[AutoCVAT Extension v2.8] Background Service Worker đã sẵn sàng!');
