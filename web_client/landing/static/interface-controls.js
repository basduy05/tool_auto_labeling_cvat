(function () {
  'use strict';
  const rail = document.getElementById('presence-rail');
  const memberTrigger = document.querySelector('button.profile-presence');
  if (!rail || !memberTrigger) return;
  const head = rail.querySelector('.presence-head');
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'presence-toggle';
  button.setAttribute('aria-controls', 'presence-list');
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'presence-close';
  close.textContent = 'Đóng';
  close.autofocus = true;
  head.append(button, close);
  const dialog = document.createElement('dialog');
  dialog.id = 'presence-dialog';
  dialog.className = 'presence-dialog';
  dialog.setAttribute('aria-label', rail.getAttribute('aria-label'));
  rail.after(dialog);
  const wide = matchMedia('(min-width: 1600px)');
  const profile = document.getElementById('profile-btn');
  const profileMenu = memberTrigger.closest('.profile-dd');
  let openBeforeDialog = false;
  let manualOpen = null;
  let automaticStarted = false;
  function setOpen(open) {
    rail.classList.toggle('is-compact', !open);
    button.setAttribute('aria-expanded', String(open));
    const willCollapse = manualOpen === true;
    button.toggleAttribute('data-collapse', willCollapse);
    button.title = willCollapse ? 'Thu gọn Member' : 'Ghim khung Member mở rộng';
    button.setAttribute('aria-label', button.title);
  }
  setOpen(true);
  rail.addEventListener('pointerover', event => {
    if (!dialog.open && manualOpen === null && event.pointerType === 'mouse' && !button.contains(event.target)
        && rail.classList.contains('is-compact')) setOpen(true);
  });
  rail.addEventListener('focusin', event => {
    if (!dialog.open && manualOpen === null && !button.contains(event.target)) setOpen(true);
  });
  button.addEventListener('click', () => {
    manualOpen = manualOpen !== true;
    rail.classList.toggle('is-manual-compact', !manualOpen);
    setOpen(manualOpen);
  });
  document.addEventListener('click', event => {
    if (!event.isTrusted || rail.hidden || dialog.open || manualOpen !== null || rail.contains(event.target)) return;
    if (!automaticStarted && (window.acvScreenTips?.isTourActive?.() || event.target.closest(
      '.st-menu-wrap, .st-popover, .st-nearby-next, .st-hint-float, #modal-tribute, #modal-first-terms, .acv-page-transition'
    ))) return;
    automaticStarted = true;
    setOpen(false);
  });

  memberTrigger.addEventListener('click', () => {
    if (wide.matches || rail.hidden || dialog.open) return;
    if (!memberTrigger.hasAttribute('data-keep-menu-open')) {
      profileMenu.hidden = true;
      profile.setAttribute('aria-expanded', 'false');
    }
    openBeforeDialog = !rail.classList.contains('is-compact');
    rail.classList.remove('is-compact');
    dialog.append(rail);
    dialog.showModal();
  });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    setOpen(openBeforeDialog);
    dialog.before(rail);
    const focusTarget = profileMenu.hidden || wide.matches ? profile : memberTrigger;
    focusTarget.focus({ preventScroll: true });
  });
  wide.addEventListener('change', event => { if (event.matches && dialog.open) dialog.close(); });
})();
