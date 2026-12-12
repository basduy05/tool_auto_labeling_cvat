(() => {
  const root = document.documentElement;
  if (!document.fullscreenEnabled || !root.requestFullscreen) return;

  const preferenceKey = 'acv_fullscreen_windowed';
  let windowed = false;
  let wasFullscreen = false;
  let leaving = false;
  let attempting = false;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'acv-fullscreen-toggle';
  const status = document.createElement('span');
  status.className = 'acv-fullscreen-status';
  status.setAttribute('role', 'status');
  document.body.append(button, status);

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
      if (manual) setWindowed(false);
    } catch {
      if (manual) status.textContent = 'Trình duyệt chưa cho phép bật toàn màn hình.';
    } finally {
      attempting = false;
    }
  }

  function autoEnter(event) {
    if (!event.isTrusted || windowed || !navigator.userActivation?.isActive) return;
    if (event.type === 'keydown' &&
        (event.repeat || event.altKey || event.ctrlKey || event.metaKey ||
         !['Enter', ' '].includes(event.key) ||
         event.target.closest?.('button, summary, input, textarea, select, [contenteditable]'))) return;
    if (button.contains(event.target)) return;
    // Keep the activation available to the clicked control first (for example, a file picker).
    // Capture still notices controls that stop the event before it reaches window on bubble.
    setTimeout(() => {
      if (!leaving && !windowed && navigator.userActivation?.isActive) void enterFullscreen();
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

  document.addEventListener('fullscreenchange', () => {
    const fullscreen = document.fullscreenElement === root;
    if (wasFullscreen && !fullscreen && !leaving) setWindowed(true);
    wasFullscreen = fullscreen;
    updateButton();
  });
  window.addEventListener('pagehide', () => { leaving = true; });
  window.addEventListener('pageshow', () => {
    leaving = false;
    readPreference();
    wasFullscreen = document.fullscreenElement === root;
    updateButton();
  });

  readPreference();
  updateButton();
  window.addEventListener('click', autoEnter, true);
  window.addEventListener('keydown', autoEnter, true);
  if (!windowed && navigator.userActivation?.isActive) void enterFullscreen();
})();
