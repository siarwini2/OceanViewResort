# reservations/holds.py
#
# The payment hold on online bookings.
#
#   * A new online booking is "pending" and keeps its room for BOOKING_HOLD_MINUTES.
#   * Staff verifying the guest's payment confirms the booking (see reservations/views.py).
#   * If nobody has verified the payment when the hold runs out, the booking becomes "expired"
#     and the room is on sale again.
#
# Expiry does not depend on a background job to be CORRECT: rooms/booking.py ignores a pending
# booking whose hold has run out when it counts free rooms. The sweep below only keeps the
# status tidy for the staff portal. It runs on every staff page, on every new online booking,
# and (optionally, for a quiet site) from the command:  python manage.py expire_holds
#
# Optional settings.py values:
#     BOOKING_HOLD_MINUTES    = 45   # how long a pending online booking holds its room
#     BOOKING_MAX_OPEN_HOLDS  = 2    # pending bookings one account may have at the same time
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import Reservation

EXPIRED_NOTE = "Hold expired: the payment was not verified in time. The room was released."


def hold_minutes():
    return max(int(getattr(settings, "BOOKING_HOLD_MINUTES", 45)), 1)


def max_open_holds():
    return max(int(getattr(settings, "BOOKING_MAX_OPEN_HOLDS", 2)), 1)


def new_hold_deadline(now=None):
    return (now or timezone.now()) + timedelta(minutes=hold_minutes())


def expire_stale_holds(now=None):
    """Turn every pending booking whose hold has run out into 'expired'. Returns how many changed."""
    now = now or timezone.now()
    return Reservation.objects.filter(
        status=Reservation.Status.PENDING,
        hold_expires_at__isnull=False,
        hold_expires_at__lte=now,
    ).update(status=Reservation.Status.EXPIRED, staff_note=EXPIRED_NOTE, updated_at=now)


def open_holds_for(user, now=None):
    """How many bookings this account has waiting for payment verification right now."""
    now = now or timezone.now()
    return Reservation.objects.filter(
        guest=user,
        status=Reservation.Status.PENDING,
        hold_expires_at__gt=now,
    ).count()
