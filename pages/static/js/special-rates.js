(() => {
  'use strict';

  /* ---------- Easy settings ---------- */
  const MIN_SENIOR_AGE = 60;   // senior rate: guests aged 60 and above
  const MIN_PASSWORD = 6;      // shortest password accepted on the Use Points login
  const MAX_FILE_MB = 5;       // biggest ID upload

  /* ---------- Side nav on touch screens: tap to open, tap elsewhere to close ---------- */
  const rail = document.getElementById('side-nav');
  if (rail) {
    rail.addEventListener('click', (e) => {
      if (window.matchMedia('(hover: none)').matches && !rail.classList.contains('is-open')) {
        e.preventDefault();
        rail.classList.add('is-open');
      }
    });
    document.addEventListener('click', (e) => { if (!rail.contains(e.target)) rail.classList.remove('is-open'); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') rail.classList.remove('is-open'); });
  }

  const form = document.getElementById('rateForm');
  if (!form) return;

  const $ = (id) => document.getElementById(id);
  const panelMain = $('panelMain');
  const panelFlow = $('panelFlow');
  const mainError = $('mainError');
  const flowError = $('flowError');
  const flowTitle = $('flowTitle');
  const flowCounter = $('flowCounter');
  const stepsHost = $('stepsHost');
  const flowNext = $('flowNext');
  const flowBack = $('flowBack');
  const corpInput = $('corporateCode');
  const promoInput = $('promotionCode');
  flowTitle.tabIndex = -1;

  /* ================= Validation rules ================= */
  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  const RULES = {
    name:     { ok: (v) => /^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ '’.\-]+$/.test(v), msg: 'Use letters only, at least 2 characters.' },
    email:    { ok: (v) => EMAIL.test(v), msg: 'Enter a valid email, like name@example.com.' },
    phone:    { ok: (v) => /^\+?\d{10,13}$/.test(v.replace(/[\s-]/g, '')), msg: 'Enter a valid phone number, like 0917 123 4567.' },
    code:     { ok: (v) => /^[A-Za-z0-9-]{4,20}$/.test(v), msg: 'Use 4 to 20 letters, numbers or dashes.' },
    login:    { ok: (v) => EMAIL.test(v) || /^[A-Za-z0-9-]{4,20}$/.test(v), msg: 'Enter your member ID or a valid email address.' },
    password: { ok: (v) => v.length >= MIN_PASSWORD, msg: `Use at least ${MIN_PASSWORD} characters.` },
    text:     { ok: (v) => v.length >= 2, msg: 'Enter at least 2 characters.' }
  };
  const INPUT_TYPE = { email: 'email', phone: 'tel', password: 'password' };

  /* ================= Small helpers ================= */
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }
  let uid = 0;

  function setError(box, controls, text) {
    const err = box.querySelector('.field-error');
    err.textContent = text;
    err.hidden = !text;
    controls.forEach((c) => {
      c.classList.toggle('is-invalid', !!text);
      if (c.matches('input')) c.setAttribute('aria-invalid', text ? 'true' : 'false');
    });
  }

  function shake() {
    form.classList.remove('shake');
    void form.offsetWidth;
    form.classList.add('shake');
  }

  const pad = (n) => String(n).padStart(2, '0');
  function latestBirthDate() {
    const d = new Date();
    d.setFullYear(d.getFullYear() - MIN_SENIOR_AGE);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }
  const EYE_PATH = 'M12 4.5C7 4.5 2.73 7.61 1 12c1.73 4.39 6 7.5 11 7.5s9.27-3.11 11-7.5c-1.73-4.39-6-7.5-11-7.5zM12 17c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5zm0-8c-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3-1.34-3-3-3z';
  const EYE = `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" d="${EYE_PATH}"/></svg>`;
  const EYE_OFF = `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" d="${EYE_PATH}"/><path d="M4 3.5l16 17" stroke="#fff" stroke-width="4.4" stroke-linecap="round"/><path d="M4 3.5l16 17" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;

  /* Wraps a password box with a show/hide eye button on its right side */
  function withEyeToggle(input) {
    const wrap = el('div', 'input-wrap');
    const btn = el('button', 'eye-btn');
    btn.type = 'button';
    btn.setAttribute('aria-label', 'Show password');
    btn.setAttribute('aria-pressed', 'false');
    btn.innerHTML = EYE;
    btn.addEventListener('click', () => {
      const reveal = input.type === 'password';
      input.type = reveal ? 'text' : 'password';
      btn.innerHTML = reveal ? EYE_OFF : EYE;
      btn.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
      btn.setAttribute('aria-pressed', String(reveal));
    });
    wrap.append(input, btn);
    return wrap;
  }
  /* ================= Field builders (each returns { node, check, focus }) ================= */
  function textField(spec) {
    const id = `f${++uid}`;
    const v = spec.v || 'text';
    const box = el('div', 'field');
    const input = el('input', 'input');
    input.id = id;
    input.type = INPUT_TYPE[v] || 'text';
    if (!spec.noName) input.name = spec.name;       // fields without a name are not sent to the server
    input.autocomplete = spec.autocomplete || 'off';
    input.spellcheck = false;
    if (spec.value) input.value = spec.value;
    const label = el('label', 'field-label', spec.label);
    label.htmlFor = id;
    const err = el('p', 'field-error');
    err.id = `${id}-err`;
    err.hidden = true;
    input.setAttribute('aria-describedby', err.id);
    box.append(v === 'password' ? withEyeToggle(input) : input, label, err);

    const check = () => {
      const raw = input.value;
      const value = v === 'password' ? raw : raw.trim();
      let msg = '';
      if (!raw.trim()) { if (!spec.optional) msg = 'This field is required.'; }
      else if (!RULES[v].ok(value)) msg = RULES[v].msg;
      setError(box, [input], msg);
      return !msg;
    };
    input.addEventListener('input', () => { if (input.classList.contains('is-invalid')) check(); });
    return { node: box, check, focus: () => input.focus() };
  }

  function choiceField(spec) {
    const box = el('div', 'field');
    const fs = el('fieldset', 'choice');
    fs.append(el('legend', 'visually-hidden', spec.legend));
    spec.options.forEach(([value, text]) => {
      const row = el('label', 'check-row');
      const input = el('input');
      input.type = 'radio';
      input.name = spec.name;
      input.value = value;
      row.append(input, el('span', 'check-label', text));
      fs.append(row);
    });
    const err = el('p', 'field-error');
    err.hidden = true;
    box.append(fs, err);

    const check = () => {
      const ok = !!fs.querySelector('input:checked');
      setError(box, [fs], ok ? '' : 'Choose one option to continue.');
      return ok;
    };
    fs.addEventListener('change', () => { if (fs.classList.contains('is-invalid')) check(); });
    return { node: box, check, focus: () => fs.querySelector('input').focus() };
  }

  function uploadField(spec) {
    const box = el('div', 'field');
    const label = el('label', 'upload');
    const input = el('input');
    input.type = 'file';
    input.name = spec.name;
    input.accept = 'image/*,.pdf';
    const text = el('span', 'upload-text', spec.label);
    label.append(input, text);
    const err = el('p', 'field-error');
    err.hidden = true;
    box.append(label, err);

    const check = () => {
      const file = input.files[0];
      let msg = '';
      if (!file) msg = 'Upload a clear photo or PDF of your ID.';
      else if (!/^(image\/|application\/pdf)/.test(file.type)) msg = 'Upload an image or a PDF file.';
      else if (file.size > MAX_FILE_MB * 1048576) msg = `File is too large. Keep it under ${MAX_FILE_MB} MB.`;
      setError(box, [label], msg);
      return !msg;
    };
    input.addEventListener('change', () => {
      const file = input.files[0];
      text.textContent = file ? file.name : spec.label;
      label.classList.toggle('has-file', !!file);
      if (file || label.classList.contains('is-invalid')) check();
    });
    return { node: box, check, focus: () => input.focus() };
  }

  function dateField(spec) {
    const id = `f${++uid}`;
    const box = el('div', 'field');
    const input = el('input', 'input');
    input.id = id;
    input.type = 'date';
    input.name = spec.name;
    input.min = '1900-01-01';
    input.max = latestBirthDate();
    const label = el('label', 'field-label', spec.label);
    label.htmlFor = id;
    const err = el('p', 'field-error');
    err.hidden = true;
    box.append(input, label, err);

    const check = () => {
      let msg = '';
      if (!input.value) msg = 'Enter your birth date.';
      else if (input.value < input.min) msg = 'Enter a real birth date.';
      else if (input.value > input.max) msg = `The senior rate is for guests aged ${MIN_SENIOR_AGE} and above.`;
      setError(box, [input], msg);
      return !msg;
    };
    input.addEventListener('input', () => { if (input.classList.contains('is-invalid')) check(); });
    return { node: box, check, focus: () => input.focus() };
  }

  function assistBlock() {
    const box = el('div', 'assist');
    box.innerHTML = '<span>We’re here to assist you</span><a href="tel:+630933872990">+63 093 3872 990</a>';
    return { node: box };
  }

  function loginRow() {
    const box = el('div', 'login-row');
    const buttons = el('div', 'button-row');
    const forgot = el('button', 'btn btn-primary btn-small', 'Forgot password');
    forgot.type = 'button';
    const login = el('button', 'btn btn-primary btn-compact', 'Login');
    login.type = 'button';
    const note = el('p', 'hint', 'Password reset is not available yet. Please contact the resort.');
    note.hidden = true;
    forgot.addEventListener('click', () => { note.hidden = !note.hidden; });
    login.addEventListener('click', () => advance());
    buttons.append(forgot, login);
    box.append(buttons, note);
    return { node: box };
  }

 const FIELD = { text: textField, choice: choiceField, upload: uploadField, date: dateField, assist: assistBlock, loginRow: loginRow };

  /* ================= The screens for each rate ================= */
  const T = (name, label, v = 'text', extra = {}) => ({ name, label, v, ...extra });

  const RATES = {
    government: {
      label: 'Government & Military Rate',
      steps: [
        {
          title: 'Government & Military Rate',
          left: [{ kind: 'choice', name: 'gov_purpose', legend: 'Purpose of travel',
                   options: [['leisure', 'Leisure travel'], ['official', 'Official duty'], ['undisclosed', 'Prefer not to say']] }],
          right: [T('gov_branch', 'Military branch'), T('gov_agency', 'Military agency')]
        },
        {
          title: 'Government & Military Rate',
          left: [T('gov_last_name', 'Last name', 'name'), T('gov_first_name', 'First name', 'name'),
                 T('gov_middle_name', 'Middle name', 'name', { optional: true })],
          right: [T('gov_phone', 'Phone number', 'phone'), T('gov_email', 'Email account', 'email')]
        }
      ]
    },
    use_points: {
      label: 'Use Points',
      steps: [
        {
          title: 'Use Points',
          inline: true,
          error: 'Enter your member ID and password to log in.',
          left: [
            T('points_member_id', 'Loyalty member ID / email', 'login', { autocomplete: 'username' }),
            T('points_password', 'Password', 'password', { noName: true, autocomplete: 'current-password' }),
            { kind: 'loginRow' }
          ]
        },
        {
          title: 'Use Points',
          left: [{ kind: 'choice', name: 'points_payment', legend: 'Payment option',
                   options: [['full', 'Full points'], ['cash_points', 'Cash plus points']] }]
        }
      ]
    },
    travel_agents: {
      label: 'Travel Agents',
      steps: [
        {
          title: 'Travel Agents',
          left: [T('travel_accreditation_type', 'Accreditation type'), T('travel_accreditation_number', 'Accreditation number', 'code')],
          right: [T('travel_agency_name', 'Agency name')]
        },
        {
          title: 'Travel Agents',
          left: [{ kind: 'choice', name: 'travel_reservation', legend: 'Reservation type',
                   options: [['client', 'Client reservation'], ['personal', 'Agent personal stay']] }]
        }
      ]
    },
    senior: {
      label: 'Senior Rate',
      steps: [{
        title: 'Senior Rate',
        upload: { kind: 'upload', name: 'senior_id', label: 'Upload valid ID / Senior ID' },
        side: [{ kind: 'date', name: 'senior_birth_date', label: 'Birth date' }, { kind: 'assist' }]
      }]
    },
    aaa: {
      label: 'AAA Rate',
      steps: [{
        title: 'AAA Rate',
        upload: { kind: 'upload', name: 'aaa_card', label: 'Upload membership card / photo ID' },
        side: [T('aaa_membership', 'AAA or CAA membership', 'code')]
      }]
    }
  };

  const corporateStep = (code) => ({
    title: 'Corporate Code',
    upload: { kind: 'upload', name: 'corporate_id', label: 'Upload active corporate ID' },
    side: [T('corporate_account_code', 'Corporate account code', 'code', { value: code }),
           T('corporate_email', 'Corporate email address', 'email')]
  });

  const promotionStep = (code) => ({
    title: 'Promotion Code',
    upload: { kind: 'upload', name: 'promotion_id', label: 'Upload valid ID' },
    side: [T('promotion_code_entry', 'Enter promotion code', 'code', { value: code })]
  });

  /* ================= Building the steps ================= */
  function buildStep(def) {
    const node = el('div', 'step');
    node.hidden = true;
    const fields = [];
    const add = (spec, parent) => {
      const f = FIELD[spec.kind || 'text'](spec);
      parent.append(f.node);
      if (f.check) fields.push(f);
    };

    if (def.upload) {
      const cols = el('div', 'cols cols-upload');
      const left = el('div', 'col');
      const right = el('div', 'col');
      add(def.upload, left);
      def.side.forEach((s) => add(s, right));
      cols.append(left, right);
      node.append(cols);
    } else {
      const cols = el('div', def.right ? 'cols cols-two' : 'cols cols-one');
      const left = el('div', 'col');
      def.left.forEach((s) => add(s, left));
      cols.append(left);
      if (def.right) {
        const right = el('div', 'col');
        def.right.forEach((s) => add(s, right));
        cols.append(right);
      }
      node.append(cols);
    }
    return { node, title: def.title, action: def.action || 'Confirm', error: def.error, inline: def.inline, fields };
  }

  function buildConfirm(labels) {
    const node = el('div', 'step');
    node.hidden = true;
    const list = el('ul', 'confirm-list');
    labels.forEach((l) => list.append(el('li', null, l)));
    const notice = el('p', 'notice',
      'Valid proof of eligibility must be presented upon check-in for verification. ' +
      'Reservations without qualifying credentials at arrival will be adjusted to the standard rate.');
    const row = el('label', 'check-row');
    const agree = el('input');
    agree.type = 'checkbox';
    agree.name = 'confirmed';
    agree.value = 'yes';
    row.append(agree, el('span', 'check-label', 'I understand'));
    node.append(notice, row);
    agree.addEventListener('change', () => { flowNext.disabled = !agree.checked; });
    return { node, title: labels.length === 1 ? labels[0] : 'Confirm Your Rates', action: 'Book now', fields: [], agree };
  }

  /* ================= Flow control ================= */
  let steps = [];
  let index = 0;
  let builtSignature = '';

  const selectedRates = () => [...form.querySelectorAll('input[name="selected_rates"]:checked')].map((i) => i.value);
     /* Only one rate can be chosen at a time (tick it again to clear it) */
  form.querySelectorAll('input[name="selected_rates"]').forEach((box) => {
    box.addEventListener('change', () => {
      if (!box.checked) return;
      form.querySelectorAll('input[name="selected_rates"]').forEach((other) => {
        if (other !== box) other.checked = false;
      });
    });
  });
  function buildFlow() {
    const picked = selectedRates();
    const corp = corpInput.value.trim();
    const promo = promoInput.value.trim();
    const signature = JSON.stringify([picked, corp, promo]);
    if (signature === builtSignature) return;       // nothing changed: keep what the guest already typed
    builtSignature = signature;

    steps = [];
    stepsHost.replaceChildren();
    const labels = [];
    picked.forEach((key) => {
      labels.push(RATES[key].label);
      RATES[key].steps.forEach((d) => steps.push(buildStep(d)));
    });
    if (corp) { labels.push('Corporate code'); steps.push(buildStep(corporateStep(corp))); }
    if (promo) { labels.push('Promotion code'); steps.push(buildStep(promotionStep(promo))); }
    steps.push(buildConfirm(labels));
    steps.forEach((s) => stepsHost.append(s.node));
  }

  function show(i) {
    index = i;
    steps.forEach((s, n) => { s.node.hidden = n !== i; });
    const s = steps[i];
    flowTitle.textContent = s.title;
    flowCounter.textContent = `Step ${i + 1} of ${steps.length}`;
    flowNext.textContent = s.action;
    flowNext.disabled = s.agree ? !s.agree.checked : false;  flowNext.hidden = !!s.inline;  // Book now stays off until "I understand" is ticked
    flowError.hidden = true;
    flowTitle.focus({ preventScroll: true });
  }

  function openPanel(name) {
    panelMain.hidden = name !== 'main';
    panelFlow.hidden = name !== 'flow';
  }

  /* ----- main panel ----- */
  function checkCode(input, errorId) {
    const value = input.value.trim();
    const msg = value && !RULES.code.ok(value) ? RULES.code.msg : '';
    const err = $(errorId);
    err.textContent = msg;
    err.hidden = !msg;
    input.classList.toggle('is-invalid', !!msg);
    return !msg;
  }
  [[corpInput, 'corporateCodeError'], [promoInput, 'promotionCodeError']].forEach(([input, errorId]) => {
    input.addEventListener('input', () => { if (input.classList.contains('is-invalid')) checkCode(input, errorId); });
  });

  $('mainConfirm').addEventListener('click', () => {
    const corpOk = checkCode(corpInput, 'corporateCodeError');
    const promoOk = checkCode(promoInput, 'promotionCodeError');
    let msg = '';
    if (!corpOk || !promoOk) msg = 'Fix the highlighted code to continue.';
    else if (!selectedRates().length && !corpInput.value.trim() && !promoInput.value.trim()) {
      msg = 'Choose at least one rate or enter a code to continue.';
    }
    mainError.textContent = msg;
    mainError.hidden = !msg;
    if (msg) { shake(); return; }

    buildFlow();
    openPanel('flow');
    show(0);
  });

  $('mainBack').addEventListener('click', () => { window.location.href = form.dataset.home || '/'; });
  /* Book now: send the form to the server. The server checks everything again, then the staff look at it. */
  function showSent() {
    const next = form.dataset.next || '/';
    panelFlow.replaceChildren();
    const box = el('div', 'sent');
    const title = el('h1', 'card-title', 'Request sent');
    title.tabIndex = -1;
    box.append(
      title,
      el('p', 'notice',
        'Our staff will check your details and your upload. ' +
        'You still need to present the original, valid proof at check-in, or the standard rate will apply.')
    );
    const go = el('a', 'btn btn-primary', 'Continue');
    go.href = next;
    box.append(go);
    panelFlow.append(box);
    title.focus({ preventScroll: true });
  }

  function bookNow() {
    flowNext.textContent = 'Please wait…';
    flowError.hidden = true;
    const fail = (text) => {
      flowError.textContent = text;
      flowError.hidden = false;
      flowNext.disabled = false;
      flowNext.textContent = 'Book now';
      shake();
    };
    fetch(form.getAttribute('action'), {
      method: 'POST',
      body: new FormData(form),
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    })
      .then((res) => res.json().catch(() => ({})).then((data) => ({ res, data })))
      .then(({ res, data }) => {
        if (res.ok && data.ok) { showSent(); return; }
        if (res.status === 401 && data.login) {
          fail('Please log in first, then send your request again.');
          return;
        }
        const first = data.errors && Object.values(data.errors)[0];
        fail(first || data.error || 'We could not send your request. Please try again.');
      })
      .catch(() => fail('We could not reach the server. Check your connection and try again.'));
  }
  /* ----- steps panel ----- */
    function advance() {
    const s = steps[index];

        if (s.agree) {                                   // last screen: Book now
      if (!s.agree.checked) return;
      flowNext.disabled = true;
      bookNow();
      return;
    }

    let first = null;
    s.fields.forEach((f) => { if (!f.check() && !first) first = f; });
    if (first) {
      flowError.textContent = s.error || 'Please fix the highlighted fields to continue.';
      flowError.hidden = false;
      first.focus();
      shake();
      return;
    }
    show(index + 1);
  }
  flowNext.addEventListener('click', advance);

  flowBack.addEventListener('click', () => {
    if (index > 0) show(index - 1);
    else openPanel('main');
  });

  /* Enter key moves forward, like clicking the main button */
  form.addEventListener('keydown', (e) => {
    const t = e.target;
    if (e.key !== 'Enter' || t.tagName !== 'INPUT' || ['checkbox', 'radio', 'file'].includes(t.type)) return;
    e.preventDefault();
    (panelMain.hidden ? flowNext : $('mainConfirm')).click();
  });
})();