(() => {
  'use strict';

  /* ---------- pages: intro / amenities / policies / one per amenity ---------- */
  const panels = {};
  document.querySelectorAll('[data-panel]').forEach((el) => { panels[el.dataset.panel] = el; });

  const detailNames = [...document.querySelectorAll('.detail')].map((el) => el.dataset.panel);
  const detailNav = document.getElementById('detail-nav');
  const countEl = document.getElementById('detail-count');
  let current = 'intro';

  const fromHash = () => {
    const name = decodeURIComponent(location.hash.replace('#', ''));
    return panels[name] ? name : 'intro';
  };

  function show(name) {
    if (!panels[name]) name = 'intro';
    current = name;

    Object.entries(panels).forEach(([key, el]) => { el.hidden = key !== name; });

    const idx = detailNames.indexOf(name);
    detailNav.hidden = idx === -1;
    if (idx !== -1) countEl.textContent = (idx + 1) + ' / ' + detailNames.length;

    const heading = panels[name].querySelector('h1, h2');
    if (heading) {
      heading.setAttribute('tabindex', '-1');
      heading.focus({ preventScroll: true });
    }
  }

  function go(name) {
    history.pushState(null, '', name === 'intro' ? location.pathname : '#' + name);
    show(name);
  }

  function step(dir) {
    const idx = detailNames.indexOf(current);
    if (idx === -1) return;
    go(detailNames[(idx + dir + detailNames.length) % detailNames.length]);
  }

  document.querySelectorAll('[data-show]').forEach((el) => {
    el.addEventListener('click', () => go(el.dataset.show));
    // tiles are <li role="button">: make Enter / Space work too
    if (el.tagName === 'LI') {
      el.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(el.dataset.show); }
      });
    }
  });

  document.getElementById('detail-prev').addEventListener('click', () => step(-1));
  document.getElementById('detail-next').addEventListener('click', () => step(1));

  document.addEventListener('keydown', (e) => {
    if (detailNames.indexOf(current) === -1) return;
    if (e.key === 'ArrowLeft') step(-1);
    if (e.key === 'ArrowRight') step(1);
  });

  window.addEventListener('popstate', () => show(fromHash()));
  show(fromHash());

  /* ---------- side nav on touch screens: tap to open, tap elsewhere to close ---------- */
  const rail = document.getElementById('side-nav');
  rail.addEventListener('click', (e) => {
    if (window.matchMedia('(hover: none)').matches && !rail.classList.contains('is-open')) {
      e.preventDefault();
      rail.classList.add('is-open');
    }
  });
  document.addEventListener('click', (e) => { if (!rail.contains(e.target)) rail.classList.remove('is-open'); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') rail.classList.remove('is-open'); });
})();