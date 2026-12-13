(() => {
  const pages = {
    landing: { path: '/home', title: 'Trang giới thiệu AutoCVAT' },
    studio: { path: '/studio', title: 'AutoCVAT Studio' },
    admin: { path: '/admin', title: 'Quản trị AutoCVAT' },
  };
  const aliases = {
    '/home': 'landing', '/landing': 'landing', '/m31/ace/landing': 'landing',
    '/studio': 'studio', '/m31/ace/app': 'studio',
    '/admin': 'admin', '/m31/ace/admin': 'admin',
  };
  const status = document.getElementById('workspace-status');
  const panes = new Map();
  let current, revision, sequence = 0;
  const readRoute = url => aliases[url.pathname.replace(/\/$/, '')] ||
    Object.keys(pages).find(key => url.pathname === '/home/' + key);

  async function readAccess() {
    const response = await fetch('/home/workspace-access', {cache: 'no-store'});
    if (!response.ok) throw Error('Không kiểm tra được phiên.');
    const data = await response.json();
    return JSON.stringify([data.session, data.admin, data.site_mode]);
  }

  function trackPane(pane) {
    const doc = pane.contentDocument;
    if (!doc) return;
    doc.addEventListener('click', event => {
      window.acvWorkspaceFullscreenInteraction?.(event);
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const anchor = event.target.closest?.('a[href]');
      if (!anchor || anchor.download || (anchor.target && anchor.target !== '_self')) return;
      const url = new URL(anchor.href);
      if (url.origin !== location.origin) return;
      const target = readRoute(url);
      if (!target || url.search || url.hash) return;
      if (target === current && url.pathname === pages[target].path) return;
      event.preventDefault();
      void show(target, true);
    });
  }

  async function show(key, push) {
    if (!key || key === current) return;
    const update = ++sequence;
    let access;
    try { access = await readAccess(); }
    catch {
      if (update !== sequence) return;
      location.assign(pages[key].path);
      return;
    }
    if (update !== sequence) return;
    if (revision !== undefined && access !== revision) {
      for (const pane of panes.values()) pane.remove();
      panes.clear();
    }
    revision = access;
    current = key;
    if (push) history.pushState(null, '', '/home/' + key);
    document.title = pages[key].title;
    let pane = panes.get(key);
    if (!pane) {
      pane = document.createElement('iframe');
      pane.className = 'workspace-pane';
      pane.dataset.workspacePane = key;
      pane.title = pages[key].title;
      pane.src = pages[key].path;
      pane.addEventListener('load', () => {
        trackPane(pane);
        if (current === key) status.hidden = true;
      });
      panes.set(key, pane);
      document.body.append(pane);
      status.textContent = 'Đang mở ' + pages[key].title + '…';
      status.hidden = false;
    } else status.hidden = true;
    for (const [name, frame] of panes) frame.hidden = name !== key;
  }

  window.addEventListener('popstate', () => void show(readRoute(new URL(location.href)), false));
  void show(readRoute(new URL(location.href)), false);
})();
