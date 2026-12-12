(function () {
  'use strict';
  const rail = document.getElementById('presence-rail');
  if (!rail) return;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'presence-toggle';
  button.setAttribute('aria-controls', 'presence-list');
  rail.querySelector('.presence-head').append(button);
  let manualOpen = null;
  function setOpen(open) {
    rail.classList.toggle('is-compact', !open);
    button.setAttribute('aria-expanded', String(open));
    button.title = open ? 'Thu gọn Member' : 'Hiển thị toàn bộ Member';
    button.setAttribute('aria-label', button.title);
  }
  setOpen(false);
  rail.addEventListener('pointerover', event => {
    if (manualOpen === null && event.pointerType === 'mouse' && !button.contains(event.target)
        && rail.classList.contains('is-compact')) setOpen(true);
  });
  rail.addEventListener('focusin', event => {
    if (manualOpen === null && !button.contains(event.target)) setOpen(true);
  });
  button.addEventListener('click', () => {
    manualOpen = rail.classList.contains('is-compact');
    rail.classList.toggle('is-manual-compact', !manualOpen);
    setOpen(manualOpen);
  });
  document.addEventListener('click', event => {
    if (manualOpen === null && !rail.contains(event.target)) setOpen(false);
  });
})();
