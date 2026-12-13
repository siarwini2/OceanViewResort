# rooms/booking.py
#
# Online booking: find a free room of the suite the guest chose, lock it to the stay, and record
# the reservation so it shows up in the staff portal straight away.
#
#   * "Free" is judged by DATES, not by a room's colour today: a room is free for a stay when no
#     pending / confirmed / checked-in reservation holds it on any night of that stay.
#   * Rooms in maintenance are never given out.
#   * If no room is free the booking is refused (SuiteFull) and nothing is saved.
#   * Only a signed-in guest who has passed the email-code (OTP) check can book. The view enforces
#     that; create_booking() refuses anyone who is not signed in as a second line of defence.
#   * A new online booking is PENDING, not confirmed: it holds its room for a short time (see
#     reservations/holds.py). Staff verifying the payment confirms it; if that does not happen in
#     time the booking expires and the room goes back on sale.
#   * The receipt goes to the email of the guest's account - never to an address typed in the form.
#   * Everything runs inside one transaction with the suite's rooms locked, so two guests who
#     click at the same moment can never get the same room.
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from accounts.contact_rules import is_valid_name, is_valid_phone
from reservations import holds
from reservations.models import Payment, Reservation

from . import pricing
from .models import Room

ACTIVE = (Reservation.Status.PENDING, Reservation.Status.CONFIRMED, Reservation.Status.CHECKED_IN)
DAY = timedelta(days=1)

# booking-form payment name -> Payment.Method
PAYMENT_METHODS = {
    "gcash": Payment.Method.GCASH,
    "maya": Payment.Method.MAYA,
    "visa": Payment.Method.CARD,
    "mastercard": Payment.Method.CARD,
    "apple pay": Payment.Method.CARD,
    "bank transfer": Payment.Method.BANK,
}


class BookingError(Exception):
    """Something the guest can fix. `code` tells the browser what happened."""

    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.message, self.code = message, code


class SuiteFull(BookingError):
    def __init__(self, suite_label):
        super().__init__(
            f"Sorry, the {suite_label} is fully booked for those dates. "
            "Please choose other dates or another suite.",
            code="sold_out",
        )


def suite_key(value):
    """'Premium Ocean Suite' or 'premium' -> 'premium' (None if unknown)."""
    value = (value or "").strip()
    if value in Room.Suite.values:
        return value
    return next((key for key, label in Room.Suite.choices if label.lower() == value.lower()), None)


def _stay(check_in, check_out):
    """First night and the day after the last night (a same-day stay counts as one night)."""
    return check_in, max(check_out, check_in + DAY)


def free_rooms(suite, check_in, check_out, rooms=None):
    """
    (rooms that can be given out, how many bookings can still be taken) for these dates.
    Bookings that have no room yet (older / walk-in ones) use up capacity too.
    """
    start, end = _stay(check_in, check_out)
    today = timezone.localdate()
    if rooms is None:
        rooms = Room.objects.filter(suite=suite)
    rooms = [r for r in rooms if r.status != Room.Status.MAINTENANCE]

    held, unassigned = set(), 0
    for res in Reservation.objects.filter(suite=suite, status__in=ACTIVE):
        if res.hold_expired:   # pending and its payment hold has run out: that room is on sale again
            continue
        res_start, res_end = _stay(res.check_in, res.check_out)
        if res.status == Reservation.Status.CHECKED_IN:   # still in the room even if they overstay
            res_end = max(res_end, today + DAY)
        if res_start < end and res_end > start:
            if res.room_id:
                held.add(res.room_id)
            else:
                unassigned += 1

    free = [r for r in rooms if r.pk not in held]
    # rooms that are ready right now first, then by number (so 300 before 301)
    free.sort(key=lambda r: (r.status != Room.Status.AVAILABLE, r.number))
    return free, max(len(free) - unassigned, 0)


def availability(suite, check_in, check_out):
    """For the browser: can this suite be booked for these dates, and how many rooms are left?"""
    rooms_total = Room.objects.filter(suite=suite).exclude(status=Room.Status.MAINTENANCE).count()
    _, left = free_rooms(suite, check_in, check_out)
    return {"available": left > 0, "left": left, "rooms": rooms_total}


def _clean_date(value, label):
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise BookingError(f"Please choose a valid {label} date.")


def _address(post):
    """'134 Evangelista St., Pasig City, 1610'"""
    g = lambda k: (post.get(k) or "").strip()  # noqa: E731
    street = " ".join(x for x in (g("house_number"), g("street_name")) if x)
    return ", ".join(x for x in (street, g("city"), g("zip")) if x)


def _requests_text(post):
    """Everything the Reservation has no column for, kept as readable lines in 'special requests'."""
    g = lambda k: (post.get(k) or "").strip()  # noqa: E731
    lines = []
    if g("guest_request"):
        lines.append(g("guest_request"))
    if g("check_in_time") or g("check_out_time"):
        lines.append(f"Arrival time: {g('check_in_time') or '-'} | Departure time: {g('check_out_time') or '-'}")
    address = _address(post)
    if address:
        lines.append(f"Address: {address}")
    for key, label in (("breakfast", "Breakfast buffet"), ("dinner", "Dinner buffet")):
        if g(f"{key}_venue"):
            lines.append(
                f"{label}: {g(key + '_venue')} on {g(key + '_date')} at {g(key + '_time')}, "
                f"{g(key + '_guests_total') or '?'} guest(s), {g(key + '_seating')}"
                + (f" ({g(key + '_notes')})" if g(f"{key}_notes") else "")
            )
    return "\n".join(lines)[:2000]


def _booking_details(post):
    """What the receipt needs that the Reservation has no column for (kept as plain text / numbers)."""
    g = lambda k: (post.get(k) or "").strip()  # noqa: E731

    def meal(key):
        if not g(f"{key}_venue"):
            return None
        return {
            "venue": g(f"{key}_venue"), "date": g(f"{key}_date"), "time": g(f"{key}_time"),
            "guests": g(f"{key}_guests_total"), "seating": g(f"{key}_seating"), "notes": g(f"{key}_notes")[:300],
        }

    method = g("payment")
    if g("card_last4"):
        detail = f"{g('card_brand') or method} \u2022\u2022\u2022\u2022 {g('card_last4')[-4:]}"
    elif method.lower() == "bank transfer":
        detail = f"Sender: {g('bank_sender')} \u00b7 Ref. {g('bank_ref')}"
    else:
        detail = f"{method} QR \u00b7 Ref. {g('reference')}"
    return {
        "address": _address(post),
        "check_in_time": g("check_in_time"),
        "check_out_time": g("check_out_time"),
        "guest_request": g("guest_request")[:500],
        "breakfast": meal("breakfast"),
        "dinner": meal("dinner"),
        "payment_method": method,
        "payment_detail": detail[:200],
    }


def _fill_profile_gaps(user, middle, phone):
    """A detail the guest had to type because their profile lacked it is saved to the profile, so next time it is prefilled."""
    changed = []
    if middle and not user.middle_name.strip():
        user.middle_name = middle[:150]
        changed.append("middle_name")
    if phone and not user.phone.strip():
        user.phone = phone[:20]
        changed.append("phone")
    if changed:
        user.save(update_fields=changed)


def create_booking(post, user):
    """
    Validate the booking form, hold a free room for the guest and save everything. Returns the Reservation.

    The booking is saved as PENDING with a hold deadline; it only becomes confirmed when staff verify
    the payment (reservations.views). `user` must be a signed-in guest.
    """
    g = lambda k: (post.get(k) or "").strip()  # noqa: E731

    if not getattr(user, "is_authenticated", False):
        raise BookingError("Please log in to book a room.", code="login_required")
    if not (user.email or "").strip():
        raise BookingError("Add an email address to your profile first, so we can send your receipt.", code="no_email")

    suite = suite_key(g("suite"))
    if suite is None:
        raise BookingError("Please choose a suite.")
    suite_label = dict(Room.Suite.choices)[suite]

    first, last, middle, phone = g("first_name"), g("last_name"), g("middle_name"), g("phone")
    # The profile is the source of truth: what it has overrides whatever the browser sent.
    if is_valid_name(user.first_name):
        first = user.first_name.strip()
    if is_valid_name(user.last_name):
        last = user.last_name.strip()
    if is_valid_name(user.middle_name):
        middle = user.middle_name.strip()
    if is_valid_phone(user.phone):
        phone = user.phone.strip()
    if not first or not last:
        raise BookingError("Please enter your first and last name.")
    if middle and not is_valid_name(middle):
        raise BookingError("Please enter a valid middle name, or leave it empty.")
    if not is_valid_phone(phone):
        raise BookingError("Please enter a valid phone number, like 0917 123 4567.")
    name = " ".join(x for x in (first, middle, last) if x)[:150]

    check_in = _clean_date(g("check_in_date"), "check-in")
    check_out = _clean_date(g("check_out_date"), "check-out")
    if check_in < timezone.localdate():
        raise BookingError("The check-in date has already passed.")
    if check_out <= check_in:
        raise BookingError("Check-out must be after check-in.")

    try:
        guests = int(g("adults_guests_total") or g("adults") or 1)
    except ValueError:
        guests = 1
    guests = min(max(guests, 1), 20)

    method = PAYMENT_METHODS.get(g("payment").lower())

    # The receipt goes to the email of the guest's ACCOUNT (the one that passed the email-code check).
    # Whatever the browser sent in an "email" field is ignored.
    email = user.email.strip()[:254]

    with transaction.atomic():
        holds.expire_stale_holds()
        # lock the guest's row, so two clicks at once cannot slip past the limit below
        get_user_model().objects.select_for_update().filter(pk=user.pk).first()
        if holds.open_holds_for(user) >= holds.max_open_holds():
            raise BookingError(
                f"You already have {holds.max_open_holds()} bookings waiting for payment verification. "
                "Please wait for the resort to verify them, or for the hold to run out, before booking again.",
                code="too_many_holds",
            )
        # lock this suite's rooms: a second booking for the same suite waits until this one is saved
        rooms = list(Room.objects.select_for_update().filter(suite=suite))
        free, left = free_rooms(suite, check_in, check_out, rooms)
        if left <= 0:
            raise SuiteFull(suite_label)
        room = free[0]

        reservation = Reservation.objects.create(
            guest=user,
            guest_name=name,
            guest_email=email,
            guest_phone=phone[:30],
            suite=suite,
            room=room,
            check_in=check_in,
            check_out=check_out,
            guests=guests,
            status=Reservation.Status.PENDING,          # NOT confirmed until staff verify the payment
            hold_expires_at=holds.new_hold_deadline(),  # ... and the room is only held until then
            special_requests=_requests_text(post),
            booking_details=_booking_details(post),
            staff_note="Booked online - room held until the payment is verified.",
        )  # the room charge is calculated and locked in by Reservation.save()

        _fill_profile_gaps(user, middle, phone)

        if method:
            Payment.objects.create(
                reservation=reservation,
                method=method,
                amount=reservation.total,        # room charge + service charge + VAT
                reference=(g("reference") or g("bank_ref"))[:60],
                status=Payment.Status.PENDING,           # staff verify it in the Payments tab
                note="Paid online - waiting for staff to verify."
                     + (f" Card: {g('card_brand')} ending {g('card_last4')}." if g("card_last4") else ""),
            )
    return reservation
