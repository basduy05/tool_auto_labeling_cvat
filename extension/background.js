/**
 * AutoCVAT Extension Background Service Worker (Manifest V3 - v2.8.0)
 * 
 * CHỨC NĂNG CỐT LÕI:
 * Giải quyết triệt để vấn đề Mixed Content khi người dùng gán nhãn trên CVAT Online (HTTPS).
 * Chạy với quyền Extension Origin, không bị ràng buộc bởi chính sách Mixed Content của trình duyệt,
 * cho phép forward fetch mượt mà tới AI Backend Server cục bộ (http://127.0.0.1:5000) hoặc bất kỳ host nào.
 */

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'INJECT_WIDGET') {
        if (sender.id !== chrome.runtime.id || !sender.tab || !Number.isInteger(sender.tab.id)) {
            sendResponse({ ok: false, error: 'Yêu cầu phải đến từ tab của extension.' });
            return;
        }
        const target = { tabId: sender.tab.id, frameIds: [sender.frameId || 0] };
        chrome.scripting.executeScript({
            target,
            world: 'MAIN',
            files: ['bundle.js']
        }).then(() => chrome.scripting.executeScript({
            target,
            world: 'MAIN',
            func: () => Boolean(document.getElementById('autocvat-widget-root'))
        })).then((results) => {
            const loaded = results.some(result => result.result === true);
            sendResponse({ ok: loaded, error: loaded ? undefined : 'Widget chưa xuất hiện. Kiểm tra Console của trang CVAT.' });
        }).catch((error) => {
            console.error('[AutoCVAT Extension] Lỗi inject widget:', error);
            sendResponse({ ok: false, error: error.message });
        });
        return true;
    }

    if (request.action === 'PROXY_FETCH') {
        const { url, options = {} } = request;

        const controller = new AbortController();
        const timeoutMs = options.timeout || 180000;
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
                const contentType = resp.headers.get('content-type') || '';
                const rawText = await resp.text();
                let data = rawText;
                if (contentType.includes('application/json') && rawText) {
                    try { data = JSON.parse(rawText); } catch (e) { /* Keep the original response. */ }
                }
                clearTimeout(timeoutId);

                sendResponse({
                    ok: resp.ok,
                    status: resp.status,
                    statusText: resp.statusText,
                    data: data
                });
            })
            .catch((err) => {
                clearTimeout(timeoutId);
                const message = err.name === 'AbortError' ?
                    'AI server xử lý quá lâu. Hãy thử giảm kích thước ảnh hoặc chọn model nhẹ hơn.' :
                    err.message || 'Không kết nối được AI server.';
                console.warn('[AutoCVAT Background] Proxy fetch thất bại:', message);
                sendResponse({
                    ok: false,
                    status: 0,
                    statusText: message,
                    error: message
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
});

console.log('[AutoCVAT Extension v2.8] Background Service Worker đã sẵn sàng!');
