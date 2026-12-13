# rooms/views.py
from django.conf import settings
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.http import JsonResponse
from django.shortcuts import render, resolve_url
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts import otp
from accounts.contact_rules import is_valid_name, is_valid_phone
from reservations import holds
from reservations.models import Reservation
from reservations.receipt import receipt_recipient, send_receipt

from . import booking, pricing
from .models import Review
from .room_data import CONTACT, SUITES

# room_data uses "premium-ocean" as a slug; the database calls that suite "premium".
_SUITE_KEY = {"premium-ocean": "premium"}


# ---- who may book / review: a signed-in guest who has passed the email-code (OTP) check -------------
def _verified(request):
    """True for a signed-in user who has entered their emailed code in this session."""
    if not request.user.is_authenticated:
        return False
    return (not getattr(settings, "OTP_REQUIRED", True)) or otp.is_verified(request)


def _guard(request):
    """
    None when the guest may go on. Otherwise the JSON answer to send back (the page reads `code`
    and sends the guest to the login / code page). This is the SERVER-side rule: the booking and
    review addresses are closed to everyone else, whatever the page in the browser does.
    """
    if not request.user.is_authenticated:
        login = f"{resolve_url(settings.LOGIN_URL)}?{urlencode({REDIRECT_FIELD_NAME: reverse('rooms')})}"
        return JsonResponse(
            {"ok": False, "code": "login_required", "error": "Please log in to continue.", "loginUrl": login},
            status=401,
        )
    if not _verified(request):
        verify = f"{reverse('accounts:verify_otp')}?{urlencode({REDIRECT_FIELD_NAME: reverse('rooms')})}"
        return JsonResponse(
            {"ok": False, "code": "otp_required", "error": "Please enter the verification code we emailed you.",
             "verifyUrl": verify},
            status=403,
        )
    return None


def _booking_prefill(user):
    """
    What the booking form starts with: the signed-in guest's profile. A value that is on the
    profile (and valid) is locked in the form - the guest changes it in Edit Profile, so the
    profile stays the one place it lives. Anything missing is left open to fill in.
    """
    if not getattr(user, "is_authenticated", False):
        return {}
    fields = (
        ("last_name", user.last_name, is_valid_name),
        ("first_name", user.first_name, is_valid_name),
        ("middle_name", user.middle_name, is_valid_name),
        ("phone", user.phone, is_valid_phone),
    )
    return {key: {"value": value.strip(), "locked": bool(value.strip()) and check(value)} for key, value, check in fields}


def rooms(request):
    # "Starts from" is tonight's price for the suite: the base rate the admin set on the
    # Pricing page, plus any peak-season / holiday increase that is switched on today.
    todays = pricing.todays_rates()
    suites = [
        {**suite, "price": int(todays[_SUITE_KEY.get(suite["slug"], suite["slug"])])}
        for suite in SUITES
    ]
    return render(request, "rooms.html", {
        "prefill": _booking_prefill(request.user),
        "suites": suites,
        "contact": CONTACT,
        "pricing": pricing.client_payload(),  # lets the booking form price a stay like the server
    })


@require_GET
def room_availability(request):
    """?suite=Premium Ocean Suite&check_in=2026-12-24&check_out=2026-12-27 -> is a room free?"""
    suite = booking.suite_key(request.GET.get("suite"))
    try:
        check_in = booking._clean_date(request.GET.get("check_in"), "check-in")
        check_out = booking._clean_date(request.GET.get("check_out"), "check-out")
    except booking.BookingError as exc:
        return JsonResponse({"ok": False, "error": exc.message}, status=400)
    if suite is None:
        return JsonResponse({"ok": False, "error": "Please choose a suite."}, status=400)
    if check_in < timezone.localdate() or check_out <= check_in:
        return JsonResponse({"ok": False, "error": "Please choose valid dates."}, status=400)

    result = booking.availability(suite, check_in, check_out)
    if not result["available"]:
        label = dict(booking.Room.Suite.choices)[suite]
        result["message"] = booking.SuiteFull(label).message
    return JsonResponse({"ok": True, **result})


@require_POST
def book_room(request):
    """
    The booking form posts here. Only a signed-in guest who passed the email-code check gets in.
    A free room is held for a short time and the reservation is saved as PENDING for the staff;
    it becomes confirmed when they verify the payment.
    """
    blocked = _guard(request)
    if blocked is not None:
        return blocked
    try:
        reservation = booking.create_booking(request.POST, request.user)
    except booking.BookingError as exc:
        status = {"sold_out": 409, "too_many_holds": 429, "login_required": 401}.get(exc.code, 400)
        return JsonResponse({"ok": False, "code": exc.code, "error": exc.message}, status=status)
    # The "booking received" email goes to the account's own email. A mail problem never undoes the booking.
    emailed = send_receipt(reservation)
    c = reservation.charges
    return JsonResponse({
        "ok": True,
        "code": reservation.code,
        "status": reservation.status,
        "statusLabel": reservation.get_status_display(),
        "holdUntil": reservation.hold_expires_at.isoformat() if reservation.hold_expires_at else "",
        "holdMinutes": holds.hold_minutes(),
        "room": reservation.room.number if reservation.room_id else "",
        "suite": reservation.get_suite_display(),
        "nights": reservation.nights,
        "total": f"{reservation.total:.2f}",
        "emailed": emailed,
        "sent_to": receipt_recipient(reservation),
        "charges": {
            "room": float(c["room"]), "service": float(c["service"]), "subtotal": float(c["subtotal"]),
            "vat": float(c["vat"]), "total": float(c["total"]),
            "servicePct": float(c["service_percent"]), "vatPct": float(c["vat_percent"]),
        },
    })


# ---- guest reviews: read by everybody, written only after check-out -----------------------
def _reviewable_stay(user, suite):
    """The guest's oldest checked-out stay in this suite that has no review yet (or None)."""
    if not getattr(user, "is_authenticated", False):
        return None
    return (
        Reservation.objects
        .filter(guest=user, suite=suite, status=Reservation.Status.CHECKED_OUT, review__isnull=True)
        .order_by("checked_out_at", "pk")
        .first()
    )


def _reviews_payload(request, suite):
    reviews = list(Review.objects.filter(suite=suite))
    average = sum(r.rating for r in reviews) / len(reviews) if reviews else 0
    verified = _verified(request)
    stay = _reviewable_stay(request.user, suite) if verified else None
    return {
        "ok": True,
        "reviews": [
            {"name": r.name, "rating": r.rating, "text": r.comment, "date": r.created_at.isoformat()}
            for r in reviews
        ],
        "count": len(reviews),
        "average": round(average, 1),
        "loggedIn": verified,
        "canReview": stay is not None,
        "loginUrl": resolve_url(settings.LOGIN_URL),
    }


@require_http_methods(["GET", "POST"])
def suite_reviews(request, suite):
    """GET -> the suite's reviews and whether this guest may write one. POST -> save a review."""
    suite = booking.suite_key(suite)
    if suite is None:
        return JsonResponse({"ok": False, "error": "Unknown suite."}, status=404)
    if request.method == "GET":
        return JsonResponse(_reviews_payload(request, suite))

    blocked = _guard(request)   # signed in AND code-verified, checked on the server
    if blocked is not None:
        return blocked
    stay = _reviewable_stay(request.user, suite)
    if stay is None:
        return JsonResponse(
            {"ok": False, "error": "You can leave feedback after you check out from this suite."}, status=403,
        )
    try:
        rating = int(request.POST.get("rating", ""))
    except ValueError:
        rating = 0
    comment = (request.POST.get("text") or "").strip()
    if not 1 <= rating <= 5:
        return JsonResponse({"ok": False, "error": "Please choose a star rating."}, status=400)
    if len(comment) < 5:
        return JsonResponse({"ok": False, "error": "Please write a short comment."}, status=400)
    if len(comment) > 600:
        return JsonResponse({"ok": False, "error": "Please keep your comment under 600 characters."}, status=400)

    Review.objects.create(
        reservation=stay, user=request.user, suite=suite, rating=rating, comment=comment,
        name=request.user.get_full_name() or request.user.get_username(),
    )
    return JsonResponse(_reviews_payload(request, suite))
