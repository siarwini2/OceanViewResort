// reservations/static/js/staff.js
// Tiny helpers for the staff portal. No libraries.
document.addEventListener("submit", function (event) {
  var form = event.target;
  if (!(form instanceof HTMLFormElement)) return;

  // <form data-confirm="Are you sure?"> asks before sending
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
    event.preventDefault();
    return;
  }

  // <form data-prompt="Reason?"> asks for a reason and puts it in the hidden "reason" field
  if (form.dataset.prompt) {
    var reason = window.prompt(form.dataset.prompt, "");
    if (reason === null) {
      event.preventDefault();
      return;
    }
    var field = form.querySelector('input[name="reason"]');
    if (field) field.value = reason;
  }

  // stop double clicks while the page is sending
  var buttons = form.querySelectorAll('button[type="submit"]');
  window.setTimeout(function () {
    buttons.forEach(function (b) { b.disabled = true; });
  }, 0);
});

// coming back with the browser's Back button should not leave buttons disabled
window.addEventListener("pageshow", function (e) {
  if (e.persisted) {
    document.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = false; });
  }
});

// ---- live updates -------------------------------------------------------------------------
// Every few seconds ask the server whether anything changed (a guest booked online, a payment came
// in, a room changed). The red counters update by themselves; the page reloads on its own unless
// the staff member is in the middle of typing or choosing something, then a banner offers a refresh.
(function () {
  var body = document.body;
  var url = body.dataset.liveUrl;
  if (!url || !window.fetch) return;

  var token = body.dataset.liveToken;
  var latest = parseInt(body.dataset.liveLatest, 10) || 0;
  var EVERY = 5000;

  function toast(text, withRefresh) {
    var box = document.getElementById("st-live");
    if (!box) {
      box = document.createElement("div");
      box.id = "st-live";
      box.className = "st-live";
      box.setAttribute("role", "status");
      document.body.appendChild(box);
    }
    box.textContent = text + " ";
    if (withRefresh) {
      var a = document.createElement("button");
      a.type = "button";
      a.textContent = "Refresh";
      a.addEventListener("click", function () { window.location.reload(); });
      box.appendChild(a);
    } else {
      window.setTimeout(function () { if (box.parentNode) box.parentNode.removeChild(box); }, 8000);
    }
  }

  // a toast saved right before an automatic reload
  try {
    var saved = window.sessionStorage.getItem("stLiveToast");
    if (saved) {
      window.sessionStorage.removeItem("stLiveToast");
      toast(saved, false);
    }
  } catch (e) { /* storage not available */ }

  function busy() {
    var el = document.activeElement;
    return !!(el && /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && el.type !== "search" && el.type !== "hidden");
  }

  function counters(data) {
    document.querySelectorAll("[data-live-count]").forEach(function (em) {
      var n = data[em.dataset.liveCount] || 0;
      em.textContent = n;
      em.hidden = !n;
    });
  }

  function message(data) {
    var n = data.latest;
    if (n && n.id > latest) {
      return "New booking " + n.code + ": " + n.guest + ", " + n.suite + (n.room ? ", room " + n.room : "") + ".";
    }
    return "Updated just now.";
  }

  function poll() {
    if (document.hidden) return;
    fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        counters(data);
        if (data.token === token) return;
        var text = message(data);
        token = data.token;
        if (data.latest) latest = Math.max(latest, data.latest.id);
        if (busy()) {
          toast(text, true);                       // do not wipe what staff are typing
        } else {
          try { window.sessionStorage.setItem("stLiveToast", text); } catch (e) { /* ignore */ }
          window.location.reload();
        }
      })
      .catch(function () { /* offline for a moment: try again next time */ });
  }

  window.setInterval(poll, EVERY);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
})();
