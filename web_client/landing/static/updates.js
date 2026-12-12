(function () {
  'use strict';
  window.acvSubscribe = function subscribe(scope, onChange) {
    if (!window.EventSource) return () => {};
    let stream = null;

    function close() {
      stream?.close();
      stream = null;
    }

    function syncVisibility() {
      if (document.hidden) return close();
      if (stream) return;
      stream = new EventSource('/api/updates/' + scope);
      stream.addEventListener('ready', () => onChange(null));
      if (scope === 'studio') stream.addEventListener('compute', event =>
        window.dispatchEvent(new CustomEvent('acv:compute', { detail: JSON.parse(event.data) })));
      stream.onmessage = (event) => {
        const changes = new Set(JSON.parse(event.data));
        if (changes.has('session_revoked')) close();
        onChange(changes);
      };
    }

    document.addEventListener('visibilitychange', syncVisibility);
    window.addEventListener('pagehide', close);
    window.addEventListener('pageshow', syncVisibility);
    syncVisibility();
    return () => {
      close();
      document.removeEventListener('visibilitychange', syncVisibility);
      window.removeEventListener('pagehide', close);
      window.removeEventListener('pageshow', syncVisibility);
    };
  };
})();
