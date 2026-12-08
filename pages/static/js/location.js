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
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') rail.classList.remove('is-open'); });

  /* Back always goes to the Welcome (home) page – the link in the HTML does it */

  /* ---- copy buttons ---- */
  const toast = document.getElementById('toast');
  let toastTimer;

  function showToast(msg) {
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('show'), 1800);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {
      // fallback for http / older browsers
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.cssText = 'position:fixed;opacity:0';
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (_) {}
      ta.remove();
      return ok;
    }
  }

  document.querySelectorAll('.copy-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const text = document.querySelector(btn.dataset.copy).textContent.trim();
      const ok = await copyText(text);
      showToast(ok ? 'Copied to clipboard' : 'Could not copy – select the text instead');
      if (ok) {
        btn.classList.add('is-copied');
        setTimeout(() => btn.classList.remove('is-copied'), 1500);
      }
    });
  });
})();