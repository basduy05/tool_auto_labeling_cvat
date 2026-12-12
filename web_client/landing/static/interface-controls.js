(function () {
  'use strict';
  const rail = document.getElementById('presence-rail');
  if (!rail) return;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'presence-toggle';
  button.setAttribute('aria-controls', 'presence-list');
  rail.querySelector('.presence-head').append(button);
  let pinned = false;
  function setOpen(open) {
    rail.classList.toggle('is-compact', !open);
    rail.classList.toggle('is-pinned', pinned && open);
    button.setAttribute('aria-expanded', String(open));
    button.title = open ? 'Thu gọn Member' : 'Hiển thị toàn bộ Member';
    button.setAttribute('aria-label', button.title);
  }
  setOpen(false);
  rail.addEventListener('pointerover', event => {
    if (event.pointerType === 'mouse' && event.target !== button && rail.classList.contains('is-compact')) setOpen(true);
  });
  rail.addEventListener('focusin', event => {
    if (event.target !== button) setOpen(true);
  });
  button.addEventListener('click', () => {
    if (rail.classList.contains('is-compact')) {
      pinned = true;
      setOpen(true);
    } else {
      pinned = false;
      setOpen(false);
    }
  });
  document.addEventListener('click', event => {
    if (!pinned && !rail.contains(event.target)) setOpen(false);
  });
})();
