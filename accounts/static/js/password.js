// Ocean View - password helpers for Login and Register
// put in: accounts/static/js/password.js

const EYE =
  '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF =
  '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path d="M4 4l16 16"/></svg>';

document.querySelectorAll('.field input[type="password"]').forEach((input) => {
  const field = input.closest(".field");

  /* ---------- show / hide button ---------- */
  const wrap = document.createElement("div");
  wrap.className = "password-wrap";
  input.before(wrap);
  wrap.append(input);

  const toggle = document.createElement("button");
  toggle.type = "button"; // so it does not submit the form
  toggle.className = "toggle-password";
  toggle.innerHTML = EYE;
  toggle.setAttribute("aria-label", "Show password");
  wrap.append(toggle);

  toggle.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    toggle.innerHTML = show ? EYE_OFF : EYE;
    toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });

  /* ---------- Caps Lock warning ---------- */
  const caps = document.createElement("p");
  caps.className = "caps-warning";
  caps.setAttribute("role", "status");
  caps.textContent = "Caps Lock is on";
  caps.hidden = true;
  field.append(caps);

  const checkCaps = (event) => {
    if (event.getModifierState) {
      caps.hidden = !event.getModifierState("CapsLock");
    }
  };
  input.addEventListener("keydown", checkCaps);
  input.addEventListener("keyup", checkCaps);
  input.addEventListener("mousedown", checkCaps);
  input.addEventListener("blur", () => (caps.hidden = true));
});

/* ---------- strength check (Register page only) ---------- */
const newPassword = document.querySelector('input[name="password1"]');

if (newPassword) {
  const rules = [
    { text: "8+ characters", test: (v) => v.length >= 8 },
    { text: "an uppercase letter", test: (v) => /[A-Z]/.test(v) },
    { text: "a lowercase letter", test: (v) => /[a-z]/.test(v) },
    { text: "a number", test: (v) => /[0-9]/.test(v) },
    { text: "a special character", test: (v) => /[^A-Za-z0-9\s]/.test(v) },
  ];

  const meter = document.createElement("div");
  meter.className = "strength";
  meter.hidden = true;
  meter.innerHTML =
    '<div class="strength-bar"><span></span></div><p aria-live="polite"></p>';
  newPassword.closest(".field").append(meter);
  const message = meter.querySelector("p");

  const getStrength = (value) => {
    const missing = rules.filter((r) => !r.test(value)).map((r) => r.text);
    let level = "weak";
    if (missing.length === 0) level = "strong";
    else if (value.length >= 8 && missing.length <= 2) level = "medium";
    return { level, missing };
  };

  const update = () => {
    const value = newPassword.value;
    const { level, missing } = getStrength(value);
    meter.hidden = value === "";
    meter.dataset.level = level;
    const label = level[0].toUpperCase() + level.slice(1);
    message.textContent = missing.length
      ? `${label} password. Add: ${missing.join(", ")}`
      : "Strong password";
  };

  newPassword.addEventListener("input", update);

  // stop the form if the password is not strong yet
  newPassword.form.addEventListener("submit", (event) => {
    const value = newPassword.value;
    if (value && getStrength(value).level !== "strong") {
      event.preventDefault();
      update();
      newPassword.focus();
    }
  });
}