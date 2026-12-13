/* ===== Dynamic prices (set by the admin on the Pricing page) =====
   rooms.html prints {{ pricing|json_script:"ov-pricing" }}: the base rate of every suite plus the peak-season /
   holiday rules that are switched on. Price of a night = base rate + the biggest rule that covers that night
   (same maths as rooms/pricing.py). The server prices the saved reservation again, so this is only the preview. */
(() => {
  'use strict';
  let data = null;
  try { data = JSON.parse(document.getElementById('ov-pricing').textContent); } catch (e) { /* use the defaults below */ }
  const base = Object.assign({ 'Deluxe Suite': 6000, 'Executive Suite': 8500, 'Premium Ocean Suite': 14475, 'Presidential Suite': 20475 }, data && data.base);
  const rules = (data && data.rules) || [];
  const SERVICE = (data && data.service_percent) || 0, VAT = (data && data.vat_percent) || 0;
  const NAME = { deluxe: 'Deluxe Suite', executive: 'Executive Suite', premium: 'Premium Ocean Suite', presidential: 'Presidential Suite' };
  const iso = (ms) => new Date(ms).toISOString().slice(0, 10);

  function covers(r, day) {                       // day = 'YYYY-MM-DD'
    if (!r.yearly) return r.start <= day && day <= r.end;
    const span = Date.parse(r.end) - Date.parse(r.start), y = +day.slice(0, 4), t = Date.parse(day);
    const m = +r.start.slice(5, 7) - 1, d = +r.start.slice(8, 10);
    return [y, y - 1].some((yy) => {
      let s = Date.UTC(yy, m, d);
      if (new Date(s).getUTCMonth() !== m) s = Date.UTC(yy, 1, 28);   // Feb 29 in a normal year
      return t >= s && t <= s + span;
    });
  }

  /* price of ONE night of `name` ('Deluxe Suite'...) on `day` ('YYYY-MM-DD') */
  function nightRate(name, day) {
    const b = base[name] || 0;
    const hits = rules.filter((r) => covers(r, day)).map((r) => r.percent);
    return hits.length ? Math.round(b * (100 + Math.max(...hits)) / 100) : Math.round(b);
  }

  /* room charge -> the lines on the receipt (service charge on the room, VAT on room + service) */
  const cents = (n) => Math.round(n * 100) / 100;
  function charges(room) {
    const service = cents(room * SERVICE / 100), subtotal = cents(room + service), vat = cents(subtotal * VAT / 100);
    return { room: cents(room), service, subtotal, vat, total: cents(subtotal + vat), servicePct: SERVICE, vatPct: VAT };
  }

  window.OVPricing = {
    base, nightRate, iso, charges,
    todayRate: (id) => (NAME[id] ? nightRate(NAME[id], (data && data.today) || iso(Date.now())) : 0),
  };
})();

/* ===== Booking form (opens when a guest clicks "Book now") =====
   Runs first so it can catch the click before the room-page code below.
   Self-contained: does nothing if the booking form is not on the page.

   Flow:  name -> address -> check-in / check-out dates
          -> breakfast buffet (pick venue + form)  [can be skipped]
          -> dinner buffet    (pick venue + form)  [can be skipped]
          -> guest request -> payment method
          -> payment details (QR for GCash / Maya / Apple Pay, card form for Visa / Mastercard, bank details for Bank Transfer)
          -> receipt (itemised, and emailed when data-submit-url is connected to a Django view)                                                   */
(() => {
  'use strict';

  const section = document.getElementById('booking');
  const view = document.getElementById('view');
  if (!section || !view) return;               // not the rooms page: do nothing

  const IMG = view.dataset.imgBase || '';

  /* ---------- Easy settings ---------- */
  const HOUR_STEP = 2;   // check-in / check-out times: 2 = every even hour on the hour (12 AM, 2 AM, 4 AM ...). Use 1 for every hour.
  const MAX_TABLE = 10;  // "max. 10 per table"
  /* "Days of stay" lists ONE date per day of the stay, starting on check-in.
     false: check-in Dec 11, check-out Dec 15 = 4 days -> Dec 11, 12, 13, 14
     true:  also lists the check-out date            -> Dec 11, 12, 13, 14, 15 */
  const INCLUDE_CHECKOUT_DAY = false;

  /* Price of each suite: the admin's base rates + peak-season / holiday rules (see the top of this file).
     Total = the price of every night of the stay added up. */
  const PRICE = window.OVPricing;
  const RATES = PRICE.base;

  /* Payment screens.
     QR methods: put the resort's OWN merchant QR image in static/img/qr/ with these file names.
     Bank transfer: replace these lines with the resort's real account. */
  const QR_METHODS = {
    'GCash':     { qr: 'qr/qr-gcash.png',    how: 'Open GCash, tap Scan QR, then scan this code.' },
    'Maya':      { qr: 'qr/qr-maya.png',     how: 'Open Maya, tap Scan to Pay, then scan this code.' },
    'Apple Pay': { qr: 'qr/qr-applepay.png', how: 'Scan this code with your iPhone camera to pay with Apple Pay.' }
  };
  const CARD_METHODS = ['Visa', 'Mastercard'];
  const BANK = [['Bank', 'BDO Unibank'], ['Account name', 'Ocean View Resort'], ['Account no.', '0000 0000 0000']];

  /* In-stay dining. Photos live in static/img/ (missing photo = plain blue tile).
     times: hours (24h) offered as "preferred seating time". */
  const DINING = [
    { key: 'breakfast', meal: 'Breakfast buffet', times: [6, 7, 8, 9, 10],
      venues: [{ name: 'Alba Terrace', photo: 'dining-alba-terrace.jpg' }, { name: 'Coconut Grove', photo: 'dining-coconut-grove.jpg' }],
      seats: ['Oceanfront Glass Rail', 'Coconut Palm Terrace', 'Warm Wood Booth', 'Fireside Sand Lounge'] },
    { key: 'dinner', meal: 'Dinner buffet', times: [17, 18, 19, 20, 21],
      venues: [{ name: 'Swell & Stone', photo: 'dining-swell-stone.jpg' }, { name: 'Ember & Cove', photo: 'dining-ember-cove.jpg' }],
      seats: ['Pergola Lantern Deck', 'Oceanfront Glass Rail', 'Stone & Timber Alcove', 'Shoreline Firepit Lounge'] }
  ];

  const GROUP_ERRORS = {
    adults:  'Choose how many adults are staying.',
    payment: 'Choose a payment method.'
  };
  DINING.forEach((m) => {
    GROUP_ERRORS[`${m.key}_venue`] = 'Choose a venue, or skip dining.';
    GROUP_ERRORS[`${m.key}_guests`] = 'Choose how many guests.';
    GROUP_ERRORS[`${m.key}_seating`] = 'Choose a seating preference.';
  });

  const form = document.getElementById('bookingForm');
  const title = document.getElementById('bkTitle');
  const stepName = document.getElementById('bkStepName');
  const suiteInput = document.getElementById('bkSuiteInput');
  const next = document.getElementById('bkNext');
  const skip = document.getElementById('bkSkip');
  const back = document.getElementById('bkBack');
  const home = document.getElementById('bkHome');
  const $ = (id) => document.getElementById(id);
  const errorBox = document.getElementById('bkError');
  const summary = document.getElementById('bkSummary');
  const checkIn = document.getElementById('bkCheckIn');
  const checkOut = document.getElementById('bkCheckOut');
  let index = 0;
  let suite = '';
  let reference = '';                            // booking reference, made when the payment details screen opens
  let booked = null;                             // what the server answered once the booking was saved: { code, room, ... }
  let pushed = 0;                                // history entries added by this form (so the browser Back button steps back inside it)
  const trail = [];                              // screens already visited, so Back retraces them

  /* ---------- formatting ---------- */
  const pad = (n) => String(n).padStart(2, '0');
  const fmtDate = (v) => new Date(`${v}T00:00`).toLocaleDateString('en-PH', { year: 'numeric', month: 'long', day: 'numeric' });
  const fmtTime = (v) => { const [h, m] = v.split(':'); const d = new Date(); d.setHours(+h, +m, 0, 0); return d.toLocaleTimeString('en-PH', { hour: 'numeric', minute: '2-digit' }); };
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
  const peso = (n) => `\u20B1 ${Number(n).toLocaleString('en-PH')}`;
  const peso2 = (n) => `\u20B1 ${Number(n).toLocaleString('en-PH', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const makeRef = () => {
    const d = new Date();
    const r = Array.from(crypto.getRandomValues(new Uint8Array(3)), (b) => b.toString(16).padStart(2, '0')).join('').toUpperCase();
    return `OV-${String(d.getFullYear()).slice(2)}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${r}`;
  };
  const luhn = (d) => { let sum = 0; for (let i = 0; i < d.length; i++) { let n = +d[d.length - 1 - i]; if (i % 2) { n *= 2; if (n > 9) n -= 9; } sum += n; } return sum % 10 === 0; };
  const cardBrand = (d) => (/^4/.test(d) ? 'Visa' : /^(5[1-5]\d\d|222[1-9]|22[3-9]\d|2[3-6]\d\d|27[01]\d|2720)/.test(d) ? 'Mastercard' : '');
  const payType = (method) => (CARD_METHODS.includes(method) ? 'card' : method === 'Bank Transfer' ? 'bank' : 'qr');

  /* ---------- dining screens (built here, inserted right before the guest request) ---------- */
  const tile = (name, n) => `<label class="bk-tile"><input type="radio" name="${name}" value="${n}"><span>${n}</span></label>`;

  function pickHTML(m) {
    const cards = m.venues.map((v) => `<label class="bk-venue"><input type="radio" name="${m.key}_venue" value="${esc(v.name)}">
        <span class="bk-venue-card"><span class="bk-venue-photo" style="background-image:url('${esc(IMG + v.photo)}')"></span><span class="bk-venue-name">${esc(v.name)}</span></span></label>`).join('');
    return `<div class="bk-step bk-dine-pick" data-step="${m.key}-pick" data-name="${esc(m.meal)}" data-title="In-stay dining buffet &amp; culinary experiences" hidden>
      <p class="bk-dine-tag">${esc(m.meal)}</p>
      <div class="bk-field">
        <div class="bk-venues bk-group" role="radiogroup" aria-label="${esc(m.meal)} venue">${cards}</div>
        <small class="bk-err" hidden></small>
      </div></div>`;
  }

  function formHTML(m) {
    const times = m.times.map((h) => `<option value="${pad(h)}:00">${fmtTime(`${pad(h)}:00`)}</option>`).join('');
    const more = Array.from({ length: MAX_TABLE - 4 }, (_, i) => `<option value="${i + 5}">${i + 5}</option>`).join('');
    const seats = m.seats.map((s) => `<label class="bk-seat"><input type="radio" name="${m.key}_seating" value="${esc(s)}"><span>${esc(s)}</span></label>`).join('');
    return `<div class="bk-step bk-dine-form" data-step="${m.key}-form" data-name="${esc(m.meal)}" hidden>
      <div class="bk-dine-grid">
        <div class="bk-col">
          <label class="bk-field"><select class="bk-input" name="${m.key}_date" data-v="pick"><option value="">Select date</option></select>
            <span class="bk-label">Days of stay</span><small class="bk-err" hidden></small></label>
          <label class="bk-field"><select class="bk-input" name="${m.key}_time" data-v="pick"><option value="">Select time</option>${times}</select>
            <span class="bk-label">Preferred seating time</span><small class="bk-err" hidden></small></label>
          <label class="bk-field"><textarea class="bk-input bk-textarea" name="${m.key}_notes" data-v="note" data-optional maxlength="300"></textarea>
            <span class="bk-label">Dietary preferences or occasion notes</span><small class="bk-err" hidden></small></label>
        </div>
        <div class="bk-col">
          <div class="bk-field">
            <div class="bk-adults bk-group" role="radiogroup" aria-label="Number of guests" data-guests="${m.key}">
              ${[1, 2, 3, 4].map((n) => tile(`${m.key}_guests`, n)).join('')}
              <select class="bk-more" aria-label="More than 4 guests"><option value="">No.</option>${more}</select>
            </div>
            <input type="hidden" name="${m.key}_guests_total">
            <span class="bk-label">Number of guests <em>(max. ${MAX_TABLE} per table)</em></span><small class="bk-err" hidden></small>
          </div>
          <div class="bk-field">
            <div class="bk-seats bk-group" role="radiogroup" aria-label="Architectural seating preference">${seats}</div>
            <span class="bk-label">Architectural seating preference</span><small class="bk-err" hidden></small>
          </div>
        </div>
      </div></div>`;
  }

  form.querySelector('[data-step="request"]').insertAdjacentHTML('beforebegin', DINING.map((m) => pickHTML(m) + formHTML(m)).join(''));

  const steps = [...form.querySelectorAll('.bk-step')];
  const DONE = steps.findIndex((s) => s.dataset.step === 'done');
  const mealOf = (el) => DINING.find((m) => el.dataset.step.startsWith(`${m.key}-`));

  /* nights, nightly rate and total for the dates the guest entered */
  function stay() {
    const nights = checkIn.value && checkOut.value ? Math.round((new Date(`${checkOut.value}T00:00`) - new Date(`${checkIn.value}T00:00`)) / 864e5) : 0;
    let total = 0;
    for (let n = 0; n < nights; n++) total += PRICE.nightRate(suite, PRICE.iso(Date.parse(checkIn.value) + n * 864e5));
    const base = Math.round(RATES[suite] || 0);
    const rate = nights > 0 ? Math.round(total / nights) : base;      // average per night when the stay has peak / holiday nights
    const bill = PRICE.charges(total);                  // total = the rooms only; due = rooms + service charge + VAT
    return { nights, rate, total, due: bill.total, bill, dynamic: nights > 0 && total !== base * nights };
  }

  /* ---------- which suite is this? ---------- */
  function suiteName() {
    const fromTitle = document.title.split('|')[0].trim();          // e.g. "Deluxe Suite"
    if (/suite|suit/i.test(fromTitle)) return fromTitle;
    const slug = ((location.hash.match(/#\/([^/]+)/) || [])[1] || '').toLowerCase();
    const known = { deluxe: 'Deluxe Suite', executive: 'Executive Suite', premium: 'Premium Ocean Suite', presidential: 'Presidential Suite' };
    for (const key in known) if (slug.includes(key)) return known[key];
    return 'Room & Suites';
  }

  /* ---------- time dropdowns: only on the hour, only every HOUR_STEP hours ---------- */
  form.querySelectorAll('select[data-v="time"]').forEach((sel) => {
    for (let h = 0; h < 24; h += HOUR_STEP) {
      const o = document.createElement('option');
      o.value = `${pad(h)}:00`;
      o.textContent = fmtTime(o.value);
      sel.append(o);
    }
  });

  /* "Days of stay": only the days of this guest's stay (check-in date onward, as many days as they booked) */
  function fillDays(m) {
    const sel = form.elements[`${m.key}_date`];
    const keep = sel.value;
    sel.length = 1;
    if (checkIn.value && checkOut.value) {
      const d = new Date(`${checkIn.value}T00:00`);
      const end = new Date(`${checkOut.value}T00:00`);
      if (!INCLUDE_CHECKOUT_DAY) end.setDate(end.getDate() - 1);
      for (let n = 0; d <= end && n < 60; d.setDate(d.getDate() + 1), n++) {
        const iso = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
        sel.add(new Option(fmtDate(iso), iso));
      }
    }
    if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
  }

  /* ---------- validation ---------- */
  const now = new Date();
  const todayISO = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  checkIn.min = todayISO;
  checkOut.min = todayISO;

  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  const RULES = {
    name:       (v) => /^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ '’.\-]+$/.test(v) || 'Use letters only, at least 2 characters.',
    phone:      (v) => /^\+?\d{10,13}$/.test(v.replace(/[\s-]/g, '')) || 'Enter a valid phone number, like 0917 123 4567.',
    email:      (v) => EMAIL.test(v) || 'Enter a valid email, like name@example.com.',
    house:      (v) => /^[A-Za-z0-9][A-Za-z0-9 #\/.\-]*$/.test(v) || 'Enter a valid house number, like 12 or 12-B.',
    text:       (v) => v.length >= 2 || 'Enter at least 2 characters.',
    zip:        (v) => /^\d{4}$/.test(v) || 'Enter a 4-digit zip code.',
    time:       (v) => (/^\d{2}:00$/.test(v) && +v.slice(0, 2) % HOUR_STEP === 0) || 'Choose a time from the list.',
    pick:       () => true,                       // dining dropdowns: just has to be chosen
    card:       (v) => {
      const d = v.replace(/\s/g, '');
      if (!/^\d{13,19}$/.test(d) || !luhn(d)) return 'Enter a valid card number.';
      const method = form.elements.payment.value, brand = cardBrand(d);
      return !brand || brand === method || `That is a ${brand} card. Go back and choose ${brand}, or enter a ${method} card.`;
    },
    expiry:     (v) => {
      if (!/^(0[1-9]|1[0-2])\/\d{2}$/.test(v)) return 'Use MM/YY, like 08/28.';
      return new Date(2000 + +v.slice(3), +v.slice(0, 2), 1) > new Date() || 'This card has expired.';
    },
    cvv:        (v) => /^\d{3}$/.test(v) || 'Enter the 3-digit security code.',
    ref:        (v) => /^[A-Za-z0-9\-]{6,30}$/.test(v) || 'Enter the reference number from your bank receipt.',
    note:       () => true,
    'date-in':  (v) => v >= todayISO || 'Choose today or a later date.',
    'date-out': (v) => (!checkIn.value || v > checkIn.value) || 'Check-out must be after check-in.'
  };

  function setError(input, text) {
    const err = input.closest('.bk-field').querySelector('.bk-err');
    err.textContent = text;
    err.hidden = !text;
    input.classList.toggle('is-invalid', !!text);
    input.setAttribute('aria-invalid', text ? 'true' : 'false');
  }

  function checkInput(input) {
    const value = input.value.trim();
    let msg = '';
    if (!value) { if (!input.hasAttribute('data-optional')) msg = 'This field is required.'; }
    else { const r = RULES[input.dataset.v](value); if (r !== true) msg = r; }
    setError(input, msg);
    return !msg;
  }

  /* radio groups: adults, payment, dining venue / guests / seating */
  function checkGroup(group) {
    const more = group.querySelector('select');                     // "No." box for 5-10 guests
    const ok = !!group.querySelector('input:checked') || !!(more && more.value);
    const name = group.querySelector('input').name;
    const err = group.closest('.bk-field').querySelector('.bk-err');
    err.textContent = ok ? '' : GROUP_ERRORS[name];
    err.hidden = ok;
    group.classList.toggle('is-invalid', !ok);
    return ok;
  }

  function validate(stepEl) {
    let first = null;
    stepEl.querySelectorAll('.bk-input').forEach((input) => {
      if (input.closest('[hidden]')) return;                       // a payment panel that is not in use
      if (!checkInput(input) && !first) first = input;
    });
    stepEl.querySelectorAll('.bk-group').forEach((group) => {
      if (group.closest('[hidden]')) return;
      if (!checkGroup(group) && !first) first = group.querySelector('input');
    });
    if (first) { first.focus(); shake(); }
    return !first;
  }

  function clearErrors() {
    form.querySelectorAll('.bk-err').forEach((e) => { e.textContent = ''; e.hidden = true; });
    form.querySelectorAll('.is-invalid').forEach((e) => e.classList.remove('is-invalid'));
    form.querySelectorAll('[aria-invalid]').forEach((e) => e.setAttribute('aria-invalid', 'false'));
    form.querySelectorAll('.bk-more').forEach((e) => e.classList.remove('is-set'));
    checkOut.min = todayISO;
  }

  function shake() {
    form.classList.remove('bk-shake');
    void form.offsetWidth;
    form.classList.add('bk-shake');
  }

  /* errors clear as soon as the guest fixes them */
  form.addEventListener('input', (e) => {
    const t = e.target;
    if (t.id === 'bkCardNo') t.value = t.value.replace(/\D/g, '').slice(0, 19).replace(/(\d{4})(?=\d)/g, '$1 ');
    if (t.id === 'bkCardExp') { const d = t.value.replace(/\D/g, '').slice(0, 4); t.value = d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d; }
    if (t.id === 'bkCardCvv') t.value = t.value.replace(/\D/g, '').slice(0, 3);
    if (t.classList.contains('bk-input') && t.classList.contains('is-invalid')) checkInput(t);
    if (t === checkIn) {
      checkOut.min = checkIn.value || todayISO;
      if (checkOut.classList.contains('is-invalid')) checkInput(checkOut);
    }
  });
  form.addEventListener('change', (e) => {
    const t = e.target;
    if (t === checkIn || t === checkOut) checkAvailability();   // tell the guest right away if the suite is full on those dates
    const guests = t.closest('[data-guests]');
    if (guests) {                                                   // guests: tiles 1-4 OR the "No." box (5-10)
      const more = guests.querySelector('.bk-more');
      if (t === more) guests.querySelectorAll('input[type="radio"]').forEach((r) => { r.checked = false; });
      else more.value = '';
      more.classList.toggle('is-set', !!more.value);
      const picked = guests.querySelector('input:checked');
      form.elements[`${guests.dataset.guests}_guests_total`].value = picked ? picked.value : more.value;
      checkGroup(guests);
    } else if (t.type === 'radio') checkGroup(t.closest('.bk-group'));
    else if (t.classList.contains('bk-input') && t.classList.contains('is-invalid')) checkInput(t);
  });

  /* ---------- payment details screen: QR / card / bank, depending on the method chosen ---------- */
  function renderPay() {
    const method = form.elements.payment.value;
    const type = payType(method);
    const t = stay();
    if (!reference) reference = makeRef();
    const amount = t.total ? `Amount to pay: ${peso2(t.due)}` : 'Amount: to be confirmed by the resort';
    form.querySelectorAll('.bk-panel').forEach((p) => { p.hidden = p.dataset.panel !== type; });
    $('bkQrAmount').textContent = $('bkCardAmount').textContent = $('bkBankAmount').textContent = amount;
    $('bkQrRef').textContent = $('bkBankRef').textContent = reference;
    if (type === 'qr') {
      const img = $('bkQrImg'), miss = $('bkQrMissing');
      img.hidden = true; miss.hidden = true;
      img.onload = () => { img.hidden = false; miss.hidden = true; };
      img.onerror = () => { img.hidden = true; miss.hidden = false; };
      img.alt = `${method} QR code`;
      img.src = IMG + QR_METHODS[method].qr;
      $('bkQrHow').textContent = QR_METHODS[method].how;
    }
    if (type === 'bank') {
      const dl = $('bkBankDetails');
      dl.replaceChildren();
      BANK.forEach(([k, v]) => {
        const dt = document.createElement('dt'); dt.textContent = k;
        const dd = document.createElement('dd'); dd.textContent = v;
        dl.append(dt, dd);
      });
    }
    return type;
  }

  /* ---------- screens ---------- */
  function show(i) {
    index = i;
    const el = steps[i];
    const key = el.dataset.step;
    const meal = mealOf(el) || null;
    const isPick = !!meal && key.endsWith('-pick');
    const isDineForm = !!meal && key.endsWith('-form');
    steps.forEach((s, n) => { s.hidden = n !== i; });
    form.classList.toggle('bk-dining', !!meal);                     // dark glass look for the dining screens
    if (isDineForm) fillDays(meal);

    let heading = isDineForm ? (form.elements[`${meal.key}_venue`].value || meal.meal) : (el.dataset.title || suite);
    let button = 'Confirm';
    if (key === 'payment') {
      const t = stay(), box = $('bkTotal');
      box.hidden = !t.total;
      const extras = [t.bill.servicePct ? `${t.bill.servicePct}% service charge` : '', t.bill.vatPct ? `${t.bill.vatPct}% VAT` : ''].filter(Boolean).join(' and ');
      box.textContent = t.total ? `Total to pay: ${peso2(t.due)}  (${t.nights} night${t.nights === 1 ? '' : 's'}${t.dynamic ? ', includes peak season / holiday rates' : ` \u00D7 ${peso(t.rate)}`}${extras ? `, plus ${extras}` : ''})` : '';
    }
    if (key === 'paydetails') {
      const method = form.elements.payment.value, type = renderPay();
      heading = type === 'card' ? `${method} payment` : type === 'bank' ? 'Bank transfer' : `Pay with ${method}`;
      button = type === 'qr' ? 'I\u2019ve paid' : type === 'card' ? 'Pay now' : 'Submit transfer';
    }
    if (i === DONE) button = 'Back to first page';

    title.textContent = heading;
    stepName.textContent = el.dataset.name;
    next.textContent = button;
    skip.hidden = !isPick;
    home.hidden = i !== DONE;
    errorBox.hidden = true;
    back.hidden = i === DONE;                   // the booking is finished: no going back into the payment
  }

  /* every screen the guest moves to is also a browser-history entry, so the browser's Back button steps back inside the form */
  function go(i) {
    trail.push(index);
    show(i);
    try { history.pushState({ bk: 1 }, ''); pushed++; } catch (e) { /* history not available: Back button still works */ }
    title.focus({ preventScroll: true });
  }

  /* Browsing suites and prices is public; booking needs an account. The server refuses anonymous bookings too,
     so this is only the friendly route: send the guest to log in, and bring them back to this page afterwards. */
  const loggedIn = form.dataset.loggedIn === '1';

  function open() {
    if (!loggedIn) { window.location.href = form.dataset.loginUrl || '/accounts/login/'; return; }
    suite = suiteName();
    if (index === DONE) {                       // start fresh after a finished booking
      form.reset();
      clearErrors();
      trail.length = 0;
      reference = '';
      booked = null;
      show(0);
    } else {
      show(index);
    }
    suiteInput.value = suite;                   // set AFTER reset so it is not wiped
    if (section.hidden) { try { history.pushState({ bk: 1 }, ''); pushed++; } catch (e) { /* ignore */ } }
    section.hidden = false;
    document.body.classList.add('is-booking');
    title.focus({ preventScroll: true });
  }

  function hide() { section.hidden = true; document.body.classList.remove('is-booking'); }

  function close() {                            // close the form and undo the history entries it added
    const n = pushed; pushed = 0;
    hide();
    if (n > 0) history.go(-n);
  }

  function leave(hash) {                        // finished: close, then show another page of the site
    const n = pushed; pushed = 0;
    hide();
    const nav = () => { if (hash && location.hash !== hash) location.hash = hash; };
    if (n > 0) { window.addEventListener('popstate', nav, { once: true }); history.go(-n); } else nav();
  }

  /* ---------- receipt + sending ---------- */
  function fmtHold(iso) {                       // the server sends the hold deadline as an ISO time; show it in the guest's own time zone
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? '' : d.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
  }

  function fillSummary() {
    const d = new FormData(form);
    const g = (k) => String(d.get(k) || '').trim();
    const t = stay();
    const method = g('payment');
    const type = payType(method);
    const detail = type === 'card' ? `${g('card_brand') || method} \u2022\u2022\u2022\u2022 ${g('card_last4')}`
                 : type === 'bank' ? `Sender: ${g('bank_sender')} \u2013 ref. ${g('bank_ref')}`
                 : `${method} QR \u2013 ref. ${reference}`;
    const pending = !booked || booked.status === 'pending';
    const holdUntil = booked && booked.holdUntil ? fmtHold(booked.holdUntil) : '';
    const mailTo = (booked && booked.sent_to) || g('email');   // always the email of the guest's account
    const rows = [
      ['Reference no.', (booked && booked.code) || reference],
      ['Status', pending ? 'On hold \u2013 awaiting payment verification' : 'Booking confirmed'],
      ...(pending && holdUntil ? [['Room held until', holdUntil]] : []),
      ['Suite', g('suite')],
      ...(booked && booked.room ? [['Room', `Room ${booked.room}`]] : []),
      ['Guest', [g('first_name'), g('middle_name'), g('last_name')].filter(Boolean).join(' ')],
      ['Phone', g('phone')],
      ['Email', mailTo],
      ['Address', [g('house_number'), g('street_name'), g('city'), g('zip')].filter(Boolean).join(', ')],
      ['Adults', g('adults')],
      ['Check in', `${fmtDate(g('check_in_date'))}, ${fmtTime(g('check_in_time'))}`],
      ['Check out', `${fmtDate(g('check_out_date'))}, ${fmtTime(g('check_out_time'))}`],
      ['Guest request', g('guest_request') || 'None']
    ];
    DINING.forEach((m) => {
      const venue = g(`${m.key}_venue`);
      if (!venue) { rows.push([m.meal, 'Not requested']); return; }
      const n = g(`${m.key}_guests_total`);
      rows.push([m.meal, `${venue} \u2013 ${fmtDate(g(`${m.key}_date`))}, ${fmtTime(g(`${m.key}_time`))}, ${n} guest${n === '1' ? '' : 's'}, ${g(`${m.key}_seating`)}`]);
      if (g(`${m.key}_notes`)) rows.push([`${m.meal} notes`, g(`${m.key}_notes`)]);
    });
    if (t.total) {
      const b = (booked && booked.charges) || t.bill;      // the server's figures when it answered, else the preview
      rows.push([t.dynamic ? 'Average room rate' : 'Room rate', `${peso(t.rate)} per night`], ['Nights', String(t.nights)], ['Room charge', peso2(b.room)]);
      if (b.servicePct) rows.push([`Service charge (${b.servicePct}%)`, peso2(b.service)]);
      if (b.vatPct) rows.push(['Subtotal before VAT', peso2(b.subtotal)], [`VAT (${b.vatPct}%)`, peso2(b.vat)]);
      rows.push(['Total amount due', peso2(b.total)]);
    }
    rows.push(['Payment method', method], ['Payment details', detail]);
    summary.replaceChildren();
    rows.forEach(([label, value]) => {
      const dt = document.createElement('dt'); dt.textContent = label;
      const dd = document.createElement('dd'); dd.textContent = value;
      if (label === 'Total amount due') { dt.className = dd.className = 'is-total'; }
      summary.append(dt, dd);
    });
    $('bkDoneText').textContent = `Thank you, ${g('first_name')}! We received your booking and are holding your room${holdUntil ? ` until ${holdUntil}` : ' for a short time'}. It is confirmed as soon as our staff verify your payment; if the payment is not verified in time, the room is released. ${booked && booked.emailed ? `We emailed the details to ${mailTo}, and your confirmed receipt will be sent there once the payment is verified.` : `We could not email you just now, so please keep the reference number above.`}`;
  }

  /* ---------- is a room free? (asked live, and again by the server when the booking is saved) ---------- */
  function showError(message) { errorBox.textContent = message; errorBox.hidden = false; }

  async function checkAvailability() {
    const url = form.dataset.availabilityUrl;
    if (!url || !suite || !checkIn.value || !checkOut.value || checkOut.value <= checkIn.value) return true;
    try {
      const q = new URLSearchParams({ suite, check_in: checkIn.value, check_out: checkOut.value });
      const res = await fetch(`${url}?${q}`, { credentials: 'same-origin' });
      const data = await res.json();
      if (data.ok && !data.available) { showError(data.message); return false; }
      if (data.ok) errorBox.hidden = true;
    } catch (err) { /* offline: the server checks again when the booking is sent */ }
    return true;
  }

  /* the booking is saved on the server: it gives the guest a free room and records the reservation for the staff */
  async function send() {
    const url = form.dataset.submitUrl;
    if (!url) return { ok: true };
    try {
      const res = await fetch(url, { method: 'POST', body: new FormData(form), credentials: 'same-origin', headers: { Accept: 'application/json' } });
      if (res.redirected) return { ok: false, goto: res.url };                 // the email-code page took over: go there
      let data = {};
      try { data = await res.json(); } catch (e) { /* not JSON */ }
      const goto = data.code === 'login_required' ? data.loginUrl : data.code === 'otp_required' ? data.verifyUrl : '';
      return res.ok ? { ok: true, data } : { ok: false, code: data.code, error: data.error, goto };
    } catch (err) { return { ok: false }; }
  }

  /* payment confirmed: send the booking, then show the receipt */
  async function finish() {
    const t = stay();
    const method = form.elements.payment.value;
    $('bkRefInput').value = reference;
    $('bkNightsInput').value = t.nights;
    $('bkTotalInput').value = t.total;
    if (payType(method) === 'card') {           // only the card type and last 4 digits are kept - never the full number or CVV
      const digits = $('bkCardNo').value.replace(/\D/g, '');
      $('bkBrandInput').value = cardBrand(digits) || method;
      $('bkLast4Input').value = digits.slice(-4);
    }
    next.disabled = skip.disabled = true;
    const sent = await send();
    next.disabled = skip.disabled = false;
    if (!sent.ok) {
      if (sent.goto) {                          // session ended or the email code is missing: log in / enter the code, then book again
        showError('Please log in and enter your verification code to finish your booking.');
        window.location.href = sent.goto;
        return;
      }
      if (sent.code === 'sold_out') {           // the last room went while the guest was filling the form: back to the dates
        go(steps.findIndex((s) => s.dataset.step === 'dates'));
        showError(sent.error);
      } else {
        showError(sent.error || 'We could not send your booking. Please try again.');
      }
      return;
    }
    booked = sent.data || null;
    fillSummary();
    ['bkCardName', 'bkCardNo', 'bkCardExp', 'bkCardCvv'].forEach((id) => { $(id).value = ''; });
    go(DONE);
  }

  /* ---------- buttons ---------- */
  next.addEventListener('click', async () => {
    if (index === DONE) { leave('#/landing'); return; }
    if (!validate(steps[index])) return;
    if (steps[index].dataset.step === 'dates') {   // no free room of this suite for these dates: stay here and tell the guest
      next.disabled = true;
      const free = await checkAvailability();
      next.disabled = false;
      if (!free) return;
    }
    if (index + 1 < DONE) go(index + 1);        // ... dates -> breakfast -> dinner -> guest request -> payment
    else finish();
  });

  skip.addEventListener('click', () => {        // "Skip dining" on a venue-pick screen: forget the venue, jump past its form
    const m = mealOf(steps[index]);
    form.querySelectorAll(`input[name="${m.key}_venue"]`).forEach((r) => { r.checked = false; });
    clearErrors();
    go(index + 2);                              // next meal, or the guest request after dinner
  });

  back.addEventListener('click', () => {
    if (index < DONE && trail.length) { if (pushed > 0) history.back(); else show(trail.pop()); }   // one screen back
    else close();                               // first screen: back to the room page
  });

  /* Enter moves forward (not inside the guest request box), Escape closes */
  form.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.tagName === 'INPUT' && e.target.type !== 'radio') {
      e.preventDefault();
      next.click();
    }
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !section.hidden) close(); });

  /* browser Back button: one screen back inside the form; from the first screen it closes the form */
  window.addEventListener('popstate', () => {
    if (section.hidden) return;
    if (pushed > 0) pushed--;
    if (index < DONE && trail.length) show(trail.pop());
    else close();
  });
  /* the page itself moved to another #/ address (menu link etc.): just hide the form */
  window.addEventListener('hashchange', () => { pushed = 0; hide(); });

  /* ---------- catch the Book now button (runs before the room-page code) ---------- */
  document.addEventListener('click', (e) => {
    const el = e.target.closest('a, button');
    if (!el || !view.contains(el)) return;
    if (el.textContent.trim().toLowerCase() !== 'book now') return;
    e.preventDefault();
    e.stopImmediatePropagation();
    open();
  }, true);
})();

/* ===== Room & Suites page (original code, unchanged) ===== */
(() => {
  'use strict';

  /* ==========================================================
     EDIT HERE – suite details, photo names and prices
     Photos live in static/img/. Missing photos fall back to room1.jpg / room2.jpg
     ========================================================== */
  const PHONE_SHOW = '+63 093 3872 990', PHONE_LINK = '+630933872990';
  const EMAIL = 'oceanviewrsrt@gmail.com';

  const SUITES = [
    { id: 'deluxe', name: ['Deluxe', 'Suite'], price: '₱ 6,000', fallback: 'room1.jpg',
      photos: ['deluxe-1.jpg', 'deluxe-2.jpg', 'deluxe-3.jpg', 'deluxe-4.jpg'],
      text: 'Relax in our Deluxe Room, where comfort meets simplicity in a cozy seaside setting. Enjoy a peaceful ambiance with all the essential amenities for a pleasant stay. Perfect for guests seeking a refreshing and budget-friendly escape.',
      details: [['Guests', '2'], ['Views', 'Upper beach view'], ['Room', 'Cozy space with resting area'], ['Kitchen & dining', 'Area, refrigerator'], ['Room feature', 'Air condition, flat-screen TV, comfortable bed'], ['Bathroom', 'Private bathroom, hot & cold shower']] },
    { id: 'executive', name: ['Executive', 'Suite'], price: '₱ 8,500', fallback: 'room2.jpg',
      photos: ['executive-1.jpg', 'executive-2.jpg', 'executive-3.jpg', 'executive-4.jpg'],
      text: 'Experience comfort and luxury at our Executive Suite, where every stay comes with a breathtaking view of the sea. Enjoy the soothing sound of waves and a refreshing ocean breeze right from your private space. Perfect for a relaxing escape, our suite blends elegance, comfort, and a true seaside experience.',
      details: [['Guests', '4'], ['Views', 'Upper beach view'], ['Room', 'Cozy space with resting area'], ['Kitchen & dining', 'Area, refrigerator, mini bar'], ['Room feature', 'Air condition, flat-screen TV, comfortable bed'], ['Bathroom', 'Dual vanity basin, shower, rainfall']] },
    { id: 'premium', name: ['Premium', 'Ocean Suite'], price: '₱ 14,475', fallback: 'room1.jpg',
      photos: ['premium-1.jpg', 'premium-2.jpg', 'premium-3.jpg', 'premium-4.jpg'],
      text: 'Indulge in elevated luxury at our Premium Ocean Suite, offering stunning oceanfront views and refined interiors. Wake up to panoramic seascapes and unwind in a space designed for relaxation and style. Ideal for guests who want a more exclusive and scenic getaway.',
      details: [['Guests', '4'], ['Views', 'Lower beach view'], ['Room', 'Queen size bed, sofa, terrace with chairs'], ['Kitchen & dining', 'Refrigerator, minibar, dining table'], ['Room feature', 'Air condition, flat-screen TV, satellite, joint closet'], ['Bathroom', 'Dual vanity basin, shower, bathtub, walk-in closet']] },
    { id: 'presidential', name: ['Presidential', 'Suite'], price: '₱ 20,475', fallback: 'room2.jpg',
      photos: ['presidential-1.jpg', 'presidential-2.jpg', 'presidential-3.jpg', 'presidential-4.jpg'],
      text: 'Discover ultimate luxury in our Presidential Suite, the finest accommodation in the resort, featuring expansive space, premium amenities, and unmatched ocean views. Every detail is designed for indulgence, perfect for those seeking a truly exceptional and unforgettable stay.',
      details: [['Guests', '6'], ['Views', 'Ocean beach view'], ['Room', 'King size bed, sofa, terrace with chairs'], ['Kitchen & dining', 'Refrigerator, minibar, dining table'], ['Room feature', 'Air condition, flat-screen TV, satellite, joint closet'], ['Bathroom', 'Dual vanity basin, shower, bathtub, walk-in closet']] },
  ];
  const PAGES = [[0, 1], [2, 3]];   // two suites per page on the first screen

  /* "Starts from" = tonight's price from the admin Pricing page (base rate + any active peak / holiday rule).
     The prices written above are only used if the pricing data is missing. */
  SUITES.forEach((s) => {
    const now = window.OVPricing && window.OVPricing.todayRate(s.id);
    if (now) s.price = '\u20B1 ' + now.toLocaleString('en-US');
  });

  /* ---------- helpers ---------- */
  const host = document.getElementById('view');
  const USER = (host.dataset.user || '').trim() || 'Ocean View Guest';
  const IMG = host.dataset.imgBase, RATES = host.dataset.ratesUrl, HOME = host.dataset.homeUrl;
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const find = (id) => SUITES.find((s) => s.id === id);
  const title = (s) => s.name.join(' ');
  const src = (s, i) => IMG + s.photos[i];

  // a missing photo falls back to the suite's default picture
  function photo(s, i, cls = '') {
    return `<div class="photo ${cls}"><img class="zoomable" src="${src(s, i)}" alt="${esc(title(s))} photo ${i + 1}" data-suite="${s.id}" data-i="${i}" data-solo="${cls.includes('solo') ? 1 : 0}" loading="lazy"
      onerror="this.onerror=null;this.src='${IMG + s.fallback}'" /></div>`;
  }
  const icon = {
    phone: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a1 1 0 0 1-1 1A15 15 0 0 1 4 5a1 1 0 0 1 1-1Z"/></svg>',
    mail: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/></svg>',
  };

  /* ---------- reviews (saved on the server; written only after check-out) ---------- */
  const REVIEWS_URL = (id) => host.dataset.reviewsUrl.replace('__suite__', encodeURIComponent(id));
  const csrf = () => {
    const f = document.querySelector('input[name=csrfmiddlewaretoken]');
    return f ? f.value : ((document.cookie.match(/(?:^|; )csrftoken=([^;]*)/) || [])[1] || '');
  };
  const stars = (n) => '★'.repeat(n) + '☆'.repeat(5 - n);

  /* ---------- screens ---------- */
  const views = {
    landing() {
      const a = SUITES[0], b = SUITES[1];
      return `<section class="glass panel landing">
        <h1 class="title">Room &amp; Suites</h1>
        <div class="landing-body">
          <div class="landing-photos">${photo(a, 0, 'solo')}${photo(b, 0, 'solo')}</div>
          <div>
            <p class="copy">From breathtaking views to premium amenities, our rooms are designed to elevate your stay.</p>
            <div class="actions"><a class="btn blue" href="#/list/1">Book a room</a></div>
          </div>
        </div>
      </section>`;
    },

    list(page = 1) {
      const p = Math.min(Math.max(+page || 1, 1), PAGES.length);
      const cards = PAGES[p - 1].map((i) => {
        const s = SUITES[i];
        return `<article class="glass suite-card">
          <h2 class="title">${s.name.join('<br>')}</h2>
          ${photo(s, 0)}
          <a class="btn" href="#/${s.id}">Explore now</a>
        </article>`;
      }).join('');
      return `<div class="list-head"><h1 class="title">Room &amp; Suites</h1></div>
        <div class="suite-row">${cards}</div>
        <div class="pager">
          <a class="btn small" ${p > 1 ? `href="#/list/${p - 1}"` : 'disabled aria-disabled="true"'}>&larr; Prev</a>
          <span class="count">${p} / ${PAGES.length}</span>
          <a class="btn small" ${p < PAGES.length ? `href="#/list/${p + 1}"` : 'disabled aria-disabled="true"'}>Next &rarr;</a>
        </div>`;
    },

    intro(s) {
      return `<section class="glass panel intro">
        <div>
          <h1 class="title">${s.name.join('<br>')}</h1>
          <p class="copy">${esc(s.text)}</p>
          <div class="actions">
            <a class="btn" href="#/${s.id}/more">See more</a>
            <a class="btn" href="#/${s.id}/reviews">Reviews</a>
          </div>
        </div>
        ${photo(s, 0)}
      </section>`;
    },

    more(s) {
      const d = s.details.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('');
      return `<section class="glass panel more">
        <div class="more-photos">${[0, 1, 2, 3].map((i) => photo(s, i)).join('')}</div>
        <div>
          <dl class="details">${d}</dl>
          <div class="actions">
            <a class="btn" href="#/${s.id}/explore">Explore</a>
            <a class="btn" href="#/${s.id}/reviews">Reviews</a>
          </div>
        </div>
      </section>`;
    },

    explore(s) {
      return `<section class="glass panel more">
        <div class="more-photos">${[0, 1, 2, 3].map((i) => photo(s, i)).join('')}</div>
        <div class="stack">
          <a class="btn wide" href="#/${s.id}/call">Call us to book</a>
          <a class="btn wide" href="#/${s.id}/email">Email us to book</a>
          <a class="btn wide" href="${RATES}">Select rates</a>
          <div class="price">Starts from <b>${esc(s.price)}</b></div>
          <a class="btn wide blue" href="${RATES}">Book now</a>
          <a class="btn wide small" href="#/${s.id}/reviews">Guest reviews</a>
        </div>
      </section>`;
    },

    call(s) {
      return `<section class="glass panel contact">
        <span class="tag">Call us to book</span>
        <div class="contact-line">${icon.phone}<a href="tel:${PHONE_LINK}">${PHONE_SHOW}</a></div>
        <p class="copy">Our support team is committed to providing prompt and helpful assistance to every guest. Average call waiting time is approximately 30 seconds. Allowing you to reserve rooms, make inquiries and receive support for your reservation quickly and with minimal delay.</p>
        <div class="actions"><a class="btn" href="tel:${PHONE_LINK}">Call now</a><a class="btn" href="#/${s.id}/explore">Explore</a></div>
      </section>`;
    },

    email(s) {
      const subj = encodeURIComponent(`Booking inquiry – ${title(s)}`);
      return `<section class="glass panel contact">
        <span class="tag">Email us to book</span>
        <div class="contact-line">${icon.mail}<a href="mailto:${EMAIL}?subject=${subj}">${EMAIL}</a></div>
        <p class="copy">Send us your preferred dates, number of guests and the suite you would like to reserve. Our team replies to every email as quickly as possible with availability, rates and booking steps.</p>
        <div class="actions"><a class="btn" href="mailto:${EMAIL}?subject=${subj}">Send email</a><a class="btn" href="#/${s.id}/explore">Explore</a></div>
      </section>`;
    },

    reviews(s) {
      // Filled in by loadReviews() once the server answers.
      return `<section class="glass panel reviews" data-suite="${s.id}">
        <div>
          <h2>${esc(title(s))} reviews</h2>
          <div class="summary" id="reviewSummary"><span>Loading reviews&hellip;</span></div>
          <div class="review-list" id="reviewList"></div>
        </div>
        <div id="reviewSide"></div>
      </section>`;
    },
  };

  /* ---------- router (#/suite/screen) ---------- */
  function parent(r) {
    if (r.suite === 'landing') return null;
    if (r.suite === 'list') return '#/landing';
    return ({ intro: '#/list/1', more: `#/${r.suite}`, explore: `#/${r.suite}/more`, call: `#/${r.suite}/explore`, email: `#/${r.suite}/explore`, reviews: `#/${r.suite}` })[r.screen];
  }
  function parse() {
    const [a = 'landing', b = ''] = location.hash.replace(/^#\/?/, '').split('/');
    if (a === 'list') return { suite: 'list', screen: 'list', arg: b };
    if (!find(a)) return { suite: 'landing', screen: 'landing' };
    return { suite: a, screen: views[b] && b !== 'list' ? b : 'intro' };
  }
  const backBtn = document.getElementById('backBtn');

  function render() {
    const r = parse();
    const s = find(r.suite);
    host.innerHTML = `<div class="view" tabindex="-1">${r.suite === 'list' ? views.list(r.arg) : r.suite === 'landing' ? views.landing() : views[r.screen](s)}</div>`;
    const up = parent(r);
    backBtn.href = up || HOME;
    document.title = (s ? title(s) + ' | ' : '') + 'Room & Suites | Ocean View';
    if (r.screen === 'reviews') loadReviews(s);
    window.scrollTo(0, 0);
  }
  window.addEventListener('hashchange', render);

  /* The reviews screen is still the one on show (the guest may have clicked away while we waited) */
  const stillHere = (s) => { const el = host.querySelector('.reviews'); return el && el.dataset.suite === s.id; };

  function drawReviews(s, data) {
    const list = data.reviews || [];
    document.getElementById('reviewSummary').innerHTML = list.length
      ? `<span class="big">${data.average.toFixed(1)}</span><span><span class="stars">${stars(Math.round(data.average))}</span><br>${list.length} review${list.length > 1 ? 's' : ''}</span>`
      : '<span>No ratings yet</span>';
    document.getElementById('reviewList').innerHTML = list.map((r) => `<article class="review">
        <header><span>${esc(r.name)}</span><span class="stars" aria-label="${r.rating} out of 5">${stars(r.rating)}</span></header>
        <time>${esc(new Date(r.date).toLocaleDateString('en-PH', { year: 'numeric', month: 'short', day: 'numeric' }))}</time>
        <p>${esc(r.text)}</p></article>`).join('')
      || '<div class="empty">No reviews for this room yet.<br>Guests can share their experience after they check out.</div>';

    const side = document.getElementById('reviewSide');
    if (data.canReview) {
      side.innerHTML = `<form class="form" id="reviewForm" novalidate>
          <h2>Leave feedback</h2>
          <p class="as-user">Posting as <b>${esc(USER)}</b></p>
          <div><span style="font-size:.76rem;letter-spacing:.18em;text-transform:uppercase;font-weight:600">Rating</span>
            <div class="rate" role="radiogroup" aria-label="Rating">
              ${[5, 4, 3, 2, 1].map((n) => `<input type="radio" name="rating" id="r${n}" value="${n}" /><label for="r${n}" title="${n} star${n > 1 ? 's' : ''}">★</label>`).join('')}
            </div></div>
          <label>Comment<textarea name="text" maxlength="600" placeholder="How was your stay in this room?" required></textarea></label>
          <p class="note" id="formNote" role="status"></p>
          <button class="btn blue wide" type="submit">Submit feedback</button>
        </form>`;
      bindForm(s);
    } else {
      side.innerHTML = `<div class="form review-locked">
          <h2>Leave feedback</h2>
          <p class="copy">${data.loggedIn
            ? 'Feedback opens after you check out from this suite. Once your stay is checked out, you can share how it went here.'
            : 'Only guests who have stayed with us can leave feedback, and only after check-out. Log in to see if you can review this suite.'}</p>
          ${data.loggedIn ? '' : `<a class="btn blue wide" href="${esc(data.loginUrl)}">Log in</a>`}
        </div>`;
    }
  }

  async function loadReviews(s) {
    try {
      const res = await fetch(REVIEWS_URL(s.id), { credentials: 'same-origin', headers: { Accept: 'application/json' } });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'failed');
      if (stillHere(s)) drawReviews(s, data);
    } catch {
      if (!stillHere(s)) return;
      document.getElementById('reviewSummary').innerHTML = '<span>Reviews could not be loaded.</span>';
      document.getElementById('reviewList').innerHTML = '<div class="empty">Please check your connection and try again.</div>';
    }
  }

  function bindForm(s) {
    const f = document.getElementById('reviewForm'), note = document.getElementById('formNote'), btn = f.querySelector('button[type=submit]');
    f.addEventListener('submit', async (e) => {
      e.preventDefault();
      const d = new FormData(f);
      const text = (d.get('text') || '').trim(), rating = +d.get('rating');
      note.className = 'note err';
      if (!rating) return (note.textContent = 'Please choose a star rating.');
      if (text.length < 5) return (note.textContent = 'Please write a short comment.');
      btn.disabled = true;
      try {
        const res = await fetch(REVIEWS_URL(s.id), {
          method: 'POST', credentials: 'same-origin',
          headers: { 'X-CSRFToken': csrf(), Accept: 'application/json' },
          body: new URLSearchParams({ rating, text }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) { note.textContent = data.error || 'Could not save your feedback.'; btn.disabled = false; return; }
        if (!stillHere(s)) return;
        drawReviews(s, data);
        const n = document.getElementById('reviewSide').querySelector('.review-locked');
        if (n) n.insertAdjacentHTML('beforeend', '<p class="note ok">Thank you! Your feedback was added.</p>');
      } catch {
        note.textContent = 'Could not reach the server. Please try again.';
        btn.disabled = false;
      }
    });
  }

  /* Back: one step up inside the Rooms pages; from the first page it goes to Welcome (set in render) */

  /* ---------- side rail: tap to open on touch screens ---------- */
  const rail = document.getElementById('side-nav');
  rail.addEventListener('click', (e) => {
    if (window.matchMedia('(hover: none)').matches && !rail.classList.contains('is-open')) { e.preventDefault(); rail.classList.add('is-open'); }
  });
  document.addEventListener('click', (e) => { if (!rail.contains(e.target)) rail.classList.remove('is-open'); });

  /* ---------- photo viewer: any photo opens large, arrows move through the suite ---------- */
  const viewer = document.getElementById('viewer'), vImg = document.getElementById('viewerImg'), vCap = document.getElementById('viewerCap');
  let cur = null;   // { suite, i, solo }
  function show() {
    const s = find(cur.suite), img = new Image();
    vImg.src = src(s, cur.i);
    vImg.onerror = () => { vImg.onerror = null; vImg.src = IMG + s.fallback; };
    vImg.alt = `${title(s)} photo ${cur.i + 1}`;
    vCap.textContent = cur.solo ? title(s) : `${title(s)} · ${cur.i + 1} / ${s.photos.length}`;
  }
  function step(d) { const n = find(cur.suite).photos.length; cur.i = (cur.i + d + n) % n; show(); }
  function open(suite, i, solo) { cur = { suite, i, solo }; document.getElementById('viewerPrev').hidden = document.getElementById('viewerNext').hidden = !!solo; show(); viewer.hidden = false; document.body.style.overflow = 'hidden'; document.getElementById('viewerClose').focus(); }
  function close() { viewer.hidden = true; vImg.removeAttribute('src'); document.body.style.overflow = ''; }

  host.addEventListener('click', (e) => {
    const img = e.target.closest('img.zoomable');
    if (img) open(img.dataset.suite, +img.dataset.i, img.dataset.solo === '1');
  });
  document.getElementById('viewerClose').addEventListener('click', close);
  document.getElementById('viewerPrev').addEventListener('click', () => step(-1));
  document.getElementById('viewerNext').addEventListener('click', () => step(1));
  viewer.addEventListener('click', (e) => { if (e.target === viewer) close(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { close(); rail.classList.remove('is-open'); }
    if (!viewer.hidden && e.key === 'ArrowLeft') step(-1);
    if (!viewer.hidden && e.key === 'ArrowRight') step(1);
  });

  render();
})();