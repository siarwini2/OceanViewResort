// Shared by every profile page.
document.querySelectorAll('[data-action="logout"]').forEach((btn) =>
  btn.addEventListener('click', () => document.getElementById('logout-form').submit())
);
// "Book a Room" - point this at the booking page once it exists.
document.querySelectorAll('[data-action="book-room"]').forEach((btn) =>
  btn.addEventListener('click', () => { window.location.href = btn.dataset.href || '/'; })
);
