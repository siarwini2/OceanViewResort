# accounts/views.py
from django.contrib.auth.decorators import login_required
from .contact_rules import is_valid_name, is_valid_phone
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import TemplateView, RedirectView


@login_required
def dashboard_redirect(request):
    """After any login (password, Google, Facebook) send the user to THEIR dashboard."""
    user = request.user
    if user.is_hotel_admin:
        return redirect("admin:index")              # Django admin = Admin Dashboard
    if user.role == user.Role.STAFF:
        return redirect("staff:dashboard")
    return redirect("pages:home")


class StaffDashboardView(PermissionRequiredMixin, RedirectView):
    permission_required = "accounts.access_staff_dashboard"
    pattern_name = "staff:dashboard"


class UserDashboardView(PermissionRequiredMixin, TemplateView):
    permission_required = "accounts.access_user_dashboard"
    template_name = "dashboards/user_dashboard.html"


# ---------------------------------------------------------------------------
# Profile pages (guest + staff; every value comes from request.user)
# ---------------------------------------------------------------------------
import base64
import binascii

from django.contrib import messages
from django.contrib.auth import get_user_model, password_validation, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.shortcuts import render
import time

from django.views.decorators.http import require_http_methods

PHOTO_PREFIX = "data:image/jpeg;base64,"
PHOTO_MAX_CHARS = 200_000


def _clean_photo(value):
    """Return the data URL only if it is a small, real JPEG; otherwise None."""
    if not value.startswith(PHOTO_PREFIX) or len(value) > PHOTO_MAX_CHARS:
        return None
    try:
        raw = base64.b64decode(value[len(PHOTO_PREFIX):], validate=True)
    except (binascii.Error, ValueError):
        return None
    return value if raw[:2] == b"\xff\xd8" else None


def _member(user):
    """What the profile templates show - always the logged-in user's own data."""
    return {
        "display_name": user.display_name,
        "membership": user.membership,
        "first_name": user.first_name,
        "middle_name": user.middle_name,
        "last_name": user.last_name,
        "phone": user.phone,
        "email": user.email,
        "points": user.points,
        "photo": user.photo,
    }


@login_required
def profile(request):
    return render(request, "accounts/profile/profile.html", {
        "member": _member(request.user),
        "updated": request.GET.get("updated") == "1",
        "request_alerts": _request_alerts(request.user),
    })


@login_required
@require_http_methods(["GET", "POST"])
def profile_edit(request):
    """The only place a user can change their photo, name, phone number and email (the booking form reads them from here)."""
    user = request.user
    values = {
        "first_name": user.first_name, "middle_name": user.middle_name, "last_name": user.last_name,
        "phone": user.phone, "email": user.email,
    }
    errors = {}

    if request.method == "POST":
        values = {
            "first_name": request.POST.get("first_name", "").strip(),
            "last_name": request.POST.get("last_name", "").strip(),
            "middle_name": request.POST.get("middle_name", "").strip(),
            "phone": request.POST.get("phone", "").strip(),
            "email": request.POST.get("email", "").strip(),
        }
        for field, label in (("first_name", "first name"), ("last_name", "last name")):
            if not values[field]:
                errors[field] = f"Enter your {label}."
            elif len(values[field]) > 150:
                errors[field] = f"Your {label} is too long."

        if values["middle_name"] and not is_valid_name(values["middle_name"]):
            errors["middle_name"] = "Use letters only, or leave your middle name empty."
        if values["phone"] and not is_valid_phone(values["phone"]):
            errors["phone"] = "Enter a valid phone number, like 0917 123 4567."

        try:
            validate_email(values["email"])
        except ValidationError:
            errors["email"] = "Enter a valid email address."
        else:
            taken = get_user_model().objects.filter(email__iexact=values["email"]).exclude(pk=user.pk)
            if taken.exists():
                errors["email"] = "That email is already used by another account."

        photo = user.photo
        if request.POST.get("remove_photo") == "1":
            photo = ""
        elif request.POST.get("photo"):
            photo = _clean_photo(request.POST["photo"])
            if photo is None:
                errors["photo"] = "That photo could not be used. Please choose another image."
                photo = user.photo

        if not errors:
            user.first_name = values["first_name"]
            user.last_name = values["last_name"]
            user.middle_name = values["middle_name"]
            user.phone = values["phone"]
            user.email = values["email"]
            user.photo = photo
            user.save()
            return redirect(reverse("accounts:profile") + "?updated=1")

    return render(request, "accounts/profile/edit_profile.html", {
        "member": _member(user), "values": values, "errors": errors,
    })


def _stay_range(r):
    a, b = r.check_in, r.check_out
    if a.year != b.year:
        return f"{a:%b} {a.day}, {a.year} \u2013 {b:%b} {b.day}, {b.year}"
    return f"{a:%b} {a.day} \u2013 {b:%b} {b.day}, {b.year}"


def _finished_stays(user):
    """The signed-in guest's own reservations that have been checked out (their history)."""
    from reservations.models import Reservation

    return Reservation.objects.filter(guest=user, status=Reservation.Status.CHECKED_OUT).select_related("room")


@login_required
def profile_history(request):
    """History of Stay: a stay appears here as soon as the staff check the guest out."""
    stays = [
        {"id": r.pk, "code": r.code, "suite": r.get_suite_display(), "date": _stay_range(r)}
        for r in _finished_stays(request.user).order_by("-check_out", "-pk")
    ]
    return render(request, "accounts/profile/history.html", {"stays": stays})


@login_required
@require_http_methods(["POST"])
def profile_history_email(request, pk):
    """'Request for Stay Details': email the receipt of one finished stay to the guest."""
    from django.http import JsonResponse
    from django.shortcuts import get_object_or_404

    from reservations.receipt import send_receipt

    stay = get_object_or_404(_finished_stays(request.user), pk=pk)
    key, now = f"receipt_sent_{pk}", time.time()
    if now - request.session.get(key, 0) < 30:            # no mail-bombing: one request per stay every 30 seconds
        return JsonResponse({"ok": False, "error": "A receipt was just sent. Please wait a moment and check your inbox."}, status=429)

    to = request.user.email or stay.guest_email
    if not to:
        return JsonResponse({"ok": False, "error": "Add an email address to your profile first."}, status=400)
    if not send_receipt(stay, to=to):
        return JsonResponse({"ok": False, "error": "We could not send the email right now. Please try again later."}, status=502)
    request.session[key] = now
    return JsonResponse({"ok": True, "sent_to": to})


@login_required
def profile_history_pdf(request, pk):
    """Download the receipt of one finished stay."""
    from django.http import HttpResponse
    from django.shortcuts import get_object_or_404

    from reservations.receipt import receipt_pdf

    stay = get_object_or_404(_finished_stays(request.user), pk=pk)
    response = HttpResponse(receipt_pdf(stay), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="OceanView-Receipt-{stay.code}.pdf"'
    return response


# ---------------------------------------------------------------------------
# My Requests: what happened to the guest's room bookings and Special Rates forms
# ---------------------------------------------------------------------------
RECENT_DAYS = 30            # a rejection counts as "new" on the profile for this long


def _request_items(user):
    """The guest's own bookings and special rate requests, newest first, as plain dicts for the template."""
    from reservations.models import Reservation

    RS = Reservation.Status
    bookings, rates = [], []

    for r in Reservation.objects.filter(guest=user).exclude(status=RS.CHECKED_OUT).select_related("room").order_by("-updated_at")[:50]:
        if r.status in (RS.REJECTED, RS.CANCELLED):
            tone, reason = "bad", r.staff_note or "No reason was given. Please contact the hotel if you have questions."
        elif r.status == RS.EXPIRED:
            tone, reason = "bad", "Your payment was not verified in time, so the room was released."
        elif r.status == RS.PENDING:
            tone, reason = "wait", ""
        else:
            tone, reason = "ok", ""
        bookings.append({
            "title": r.get_suite_display(), "code": r.code, "when": _stay_range(r),
            "status": r.get_status_display(), "tone": tone, "reason": reason,
            "updated": r.updated_at,
        })

    try:
        from pages.models import RateRequest
    except ImportError:                                   # the pages app is not installed
        RateRequest = None
    if RateRequest is not None:
        for q in RateRequest.objects.filter(guest=user).order_by("-created_at")[:50]:
            if q.status == "invalid":
                tone, label = "bad", "Not valid"
                reason = q.staff_note or "The staff could not verify your details or proof."
            elif q.status == "valid":
                tone = "ok"
                label = "Proof verified at check-in" if q.proof_seen_at_checkin else "Approved"
                reason = "" if q.proof_seen_at_checkin else "Please show the original, valid proof when you check in."
            else:
                tone, label, reason = "wait", "Waiting for staff", ""
            rates.append({
                "title": ", ".join(q.rates), "code": f"SR-{q.pk:05d}", "when": f"Sent {q.created_at:%b} {q.created_at.day}, {q.created_at.year}",
                "status": label, "tone": tone, "reason": reason, "updated": q.reviewed_at or q.created_at,
            })
    return bookings, rates


def _request_alerts(user):
    """How many rejected / cancelled / expired / not-valid requests the guest has had recently."""
    from datetime import timedelta
    from django.utils import timezone

    since = timezone.now() - timedelta(days=RECENT_DAYS)
    bookings, rates = _request_items(user)
    return sum(1 for item in bookings + rates if item["tone"] == "bad" and item["updated"] >= since)


@login_required
def profile_requests(request):
    bookings, rates = _request_items(request.user)
    return render(request, "accounts/profile/requests.html", {"bookings": bookings, "rates": rates})


@login_required
@require_http_methods(["GET", "POST"])
def profile_reset_password(request):
    error = ""
    if request.method == "POST":
        pw = request.POST.get("password", "")
        confirm = request.POST.get("confirm", "")
        if pw != confirm:
            error = "Passwords do not match."
        else:
            try:
                password_validation.validate_password(pw, request.user)
            except ValidationError as exc:
                error = " ".join(exc.messages)
        if not error:
            request.user.set_password(pw)
            request.user.save()
            update_session_auth_hash(request, request.user)  # stay logged in (and OTP-verified)
            messages.success(request, "Password updated.")
            return redirect("accounts:profile")
    return render(request, "accounts/profile/reset_password.html", {"error": error})
