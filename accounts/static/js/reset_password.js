(() => {
  const form = document.getElementById('rp-form');
  const pw = document.getElementById('rp-password');
  const cf = document.getElementById('rp-confirm');
  const pwMsg = document.getElementById('rp-password-msg');
  const cfMsg = document.getElementById('rp-confirm-msg');

  document.querySelectorAll('.rp-eye').forEach((eye) => {
    eye.addEventListener('click', () => {
      const input = document.getElementById(eye.dataset.target);
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      eye.classList.toggle('is-shown', show);
      eye.setAttribute('aria-pressed', String(show));
      eye.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    });
  });

  const strong = (v) => v.length >= 8 && /[A-Za-z]/.test(v) && /\d/.test(v);
  function mark(input, msg, ok, text) {
    input.classList.toggle('is-valid', ok);
    input.classList.toggle('is-invalid', !ok);
    msg.classList.toggle('is-ok', ok);
    msg.classList.toggle('is-bad', !ok);
    if (text) msg.textContent = text;
  }
  const checkPw = () => { const ok = strong(pw.value); mark(pw, pwMsg, ok, ok ? 'Looks good.' : 'Use at least 8 characters with a letter and a number.'); return ok; };
  const checkCf = () => { const ok = cf.value !== '' && cf.value === pw.value; mark(cf, cfMsg, ok, ok ? 'Passwords match.' : 'Passwords do not match.'); return ok; };

  pw.addEventListener('input', () => { checkPw(); if (cf.value) checkCf(); });
  cf.addEventListener('input', checkCf);
  form.addEventListener('submit', (e) => { if (!(checkPw() & checkCf())) e.preventDefault(); });
})();
