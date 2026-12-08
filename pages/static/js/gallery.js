(() => {
  'use strict';

  /* ---- side rail: tap to open on touch screens ---- */
  const rail = document.getElementById('side-nav');
  rail.addEventListener('click', (e) => {
    if (window.matchMedia('(hover: none)').matches && !rail.classList.contains('is-open')) {
      e.preventDefault();
      rail.classList.add('is-open');
    }
  });
  document.addEventListener('click', (e) => { if (!rail.contains(e.target)) rail.classList.remove('is-open'); });

  /* Back always goes to the Welcome (home) page – the link in the HTML does it */

  /* ---- endless loop: copy each column's photos once, the CSS slides by exactly half ---- */
  document.querySelectorAll('.track').forEach((track) => {
    [...track.children].forEach((photo) => {
      const copy = photo.cloneNode(true);
      copy.setAttribute('aria-hidden', 'true');
      copy.tabIndex = -1;
      track.append(copy);
    });
  });

  /* ---- click a photo to see it large ---- */
  const viewer = document.getElementById('viewer');
  const viewerImg = document.getElementById('viewerImg');

  function openViewer(src) {
    viewerImg.src = src;
    viewer.hidden = false;
    document.body.style.overflow = 'hidden';
    document.getElementById('viewerClose').focus();
  }
  function closeViewer() {
    viewer.hidden = true;
    viewerImg.removeAttribute('src');
    document.body.style.overflow = '';
  }

  document.querySelector('.columns').addEventListener('click', (e) => {
    const btn = e.target.closest('.photo');
    if (btn) openViewer(btn.querySelector('img').src);   // shows the same photo that was clicked
  });
  viewer.addEventListener('click', (e) => { if (e.target !== viewerImg) closeViewer(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeViewer(); rail.classList.remove('is-open'); } });
})();