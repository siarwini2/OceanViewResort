# accounts/permissions.py  (for views in other apps, e.g. rooms, reservations)
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Staff and admin."""
    def test_func(self):
        return self.request.user.is_hotel_staff


class AdminRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Admin only."""
    def test_func(self):
        return self.request.user.is_hotel_admin
