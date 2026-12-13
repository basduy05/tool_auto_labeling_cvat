(() => {
  if (window.frameElement?.hasAttribute('data-workspace-pane')) return;
  const root = document.documentElement;
  const available = document.fullscreenEnabled && typeof root.requestFullscreen === 'function';

  const preferenceKey = 'acv_fullscreen_windowed';
  let windowed = false;
  let enteredThisPage = false;
  let leaving = false;
  let attempting = false;
  let automaticBlocked = false;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'acv-fullscreen-toggle';
  const status = document.createElement('span');
  status.className = 'acv-fullscreen-status';
  status.setAttribute('role', 'status');
  if (available) document.body.appendChild(button);
  document.body.appendChild(status);

  const buttonHint = 'Bấm nút ở góc trên bên phải để bật toàn màn hình.';
  const browserHint = 'Mở menu trình duyệt và chọn Toàn màn hình nếu có.';

  function readPreference() {
    try { windowed = sessionStorage.getItem(preferenceKey) === '1'; }
    catch { /* The in-page preference still works when storage is unavailable. */ }
  }

  function setWindowed(value) {
    windowed = value;
    try {
      if (value) sessionStorage.setItem(preferenceKey, '1');
      else sessionStorage.removeItem(preferenceKey);
    } catch { /* The current page retains the preference. */ }
  }

  function updateButton() {
    const fullscreen = document.fullscreenElement === root;
    const label = fullscreen ? 'Thoát toàn màn hình' : 'Bật toàn màn hình';
    const corners = fullscreen
      ? 'M4 9h5V4m11 5h-5V4M4 15h5v5m11-5h-5v5'
      : 'M9 4H4v5m11-5h5v5M9 20H4v-5m11 5h5v-5';
    button.setAttribute('aria-label', label);
    button.title = label;
    button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${corners}"/></svg>`;
  }

  async function enterFullscreen(manual = false) {
    if (attempting || document.fullscreenElement) return;
    attempting = true;
    status.textContent = '';
    try {
      await root.requestFullscreen({ navigationUI: 'hide' });
      enteredThisPage = true;
      if (manual) setWindowed(false);
    } catch {
      automaticBlocked = true;
      status.textContent = manual ? browserHint : buttonHint;
    } finally {
      attempting = false;
    }
  }

  function autoEnter(event) {
    if (!event.isTrusted || windowed || enteredThisPage || automaticBlocked || navigator.userActivation?.isActive === false) return;
    if (event.type === 'keydown' &&
        (event.repeat || event.altKey || event.ctrlKey || event.metaKey ||
         !['Enter', ' '].includes(event.key) ||
         event.target.closest?.('button, summary, input, textarea, select, [contenteditable]'))) return;
    if (button.contains(event.target)) return;
    // Keep the activation available to the clicked control first (for example, a file picker).
    // Capture still notices controls that stop the event before it reaches window on bubble.
    setTimeout(() => {
      if (!leaving && !windowed && !enteredThisPage && !automaticBlocked &&
          navigator.userActivation?.isActive !== false) void enterFullscreen();
    }, 0);
  }

  button.addEventListener('click', async () => {
    if (attempting) return;
    if (document.fullscreenElement === root) {
      try {
        await document.exitFullscreen();
        setWindowed(true);
      } catch {
        status.textContent = 'Trình duyệt chưa thoát được chế độ toàn màn hình.';
      }
    } else {
      await enterFullscreen(true);
    }
  });

  function syncOpeningHint() {
    updateButton();
    status.textContent = windowed || enteredThisPage || document.fullscreenElement
      ? '' : available ? buttonHint : browserHint;
  }

  document.addEventListener('fullscreenchange', () => {
    if (document.fullscreenElement === root) enteredThisPage = true;
    syncOpeningHint();
  });
  window.addEventListener('pagehide', () => { leaving = true; });
  window.addEventListener('pageshow', event => {
    leaving = false;
    readPreference();
    if (event.persisted) enteredThisPage = document.fullscreenElement === root;
    syncOpeningHint();
  });

  readPreference();
  syncOpeningHint();
  if (!available) return;
  window.addEventListener('click', autoEnter, true);
  if (document.getElementById('workspace-status')) window.acvWorkspaceFullscreenInteraction=autoEnter;
  window.addEventListener('keydown', autoEnter, true);
  if (!windowed && navigator.userActivation?.isActive) void enterFullscreen();
})();
