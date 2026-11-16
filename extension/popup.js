document.addEventListener('DOMContentLoaded', () => {
    const serverDot = document.getElementById('server-dot');
    const serverText = document.getElementById('server-text');
    const btnOpenCvat = document.getElementById('btn-open-cvat');
    const btnCheckServer = document.getElementById('btn-check-server');

    async function checkHealth() {
        serverText.textContent = 'Đang kiểm tra...';
        serverDot.className = 'status-dot';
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

    btnOpenCvat.addEventListener('click', () => {
        chrome.tabs.create({ url: 'http://localhost:8080' });
    });

    btnCheckServer.addEventListener('click', checkHealth);

    checkHealth();
});
