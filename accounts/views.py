# accounts/views.py
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import TemplateView


@login_required
def dashboard_redirect(request):
    """After any login (password, Google, Facebook) send the user to THEIR dashboard."""
    user = request.user
    if user.is_hotel_admin:
        return redirect("admin:index")              # Django admin = Admin Dashboard
    if user.role == user.Role.STAFF:
        return redirect("accounts:staff_dashboard")
    return redirect("pages:home")


class StaffDashboardView(PermissionRequiredMixin, TemplateView):
    permission_required = "accounts.access_staff_dashboard"
    template_name = "dashboards/staff_dashboard.html"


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
    })


@login_required
@require_http_methods(["GET", "POST"])
def profile_edit(request):
    """The only place a user can change their photo, first name, last name and email."""
    user = request.user
    values = {"first_name": user.first_name, "last_name": user.last_name, "email": user.email}
    errors = {}

    if request.method == "POST":
        values = {
            "first_name": request.POST.get("first_name", "").strip(),
            "last_name": request.POST.get("last_name", "").strip(),
            "email": request.POST.get("email", "").strip(),
        }
        for field, label in (("first_name", "first name"), ("last_name", "last name")):
            if not values[field]:
                errors[field] = f"Enter your {label}."
            elif len(values[field]) > 150:
                errors[field] = f"Your {label} is too long."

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
            user.email = values["email"]
            user.photo = photo
            user.save()
            return redirect(reverse("accounts:profile") + "?updated=1")

    return render(request, "accounts/profile/edit_profile.html", {
        "member": _member(user), "values": values, "errors": errors,
    })


@login_required
def profile_history(request):
    # TODO: replace with the user's reservations once the reservations app exists, e.g.
    # [{"suite": r.room.name, "date": r.check_in} for r in request.user.reservations.all()]
    stays = []
    return render(request, "accounts/profile/history.html", {"stays": stays})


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
