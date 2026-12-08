# accounts/otp.py
"""
Email verification code (OTP) sent through Google's Gmail SMTP.

Applies to EVERY login - guest, staff and admin - no matter how the user signed in
(username + password, Google, Facebook, or the Django admin login page).

How it works
1. The user logs in normally.
2. OTPMiddleware sees "logged in, but code not entered yet" and sends them to
   /dashboard/verify/ (until the code is verified they can't open anything else).
3. A 6-digit code is emailed to the address on their account.
4. When they enter the right code, the session is marked verified and they go to
   their own dashboard (admin -> Django admin, staff -> staff dashboard, guest -> user dashboard).

Nothing is stored in the database: the (hashed) code lives in the user's session,
so there is NO migration to run.

Optional settings (all have defaults), put in settings.py if you want to change them:
    OTP_REQUIRED       = True    # False turns the whole feature off (handy for tests)
    OTP_LENGTH         = 6       # number of digits
    OTP_EXPIRY_SECONDS = 300     # code lifetime (5 minutes)
    OTP_MAX_ATTEMPTS   = 5       # wrong guesses allowed per code
    OTP_RESEND_SECONDS = 60      # wait time before a new code can be requested
"""
import hmac
import logging
import math
import secrets
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.core.mail import send_mail
from django.shortcuts import redirect, render, resolve_url
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.utils.html import escape
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

# ---- session keys -------------------------------------------------------------------
S_VERIFIED = "otp_verified_user"   # user id that has passed the check in this session
S_HASH = "otp_hash"                # hashed pending code (the code itself is never stored)
S_EXPIRES = "otp_expires"          # unix time the pending code stops working
S_SENT_AT = "otp_sent_at"          # unix time the last code was emailed (resend cooldown)
S_ATTEMPTS = "otp_attempts"        # wrong guesses used on the pending code
S_FOR_USER = "otp_for_user"        # user id the pending code belongs to


# ---- settings helpers (read at call time so override_settings works in tests) -------
def _conf(name, default):
    return getattr(settings, name, default)


def _enabled():
    return _conf("OTP_REQUIRED", True)


# ---- small helpers ------------------------------------------------------------------
def is_verified(request):
    user = request.user
    return user.is_authenticated and request.session.get(S_VERIFIED) == user.pk


def _hash(user_pk, code):
    return salted_hmac("accounts.otp", f"{user_pk}:{code}").hexdigest()


def _mask(email):
    name, _, domain = email.partition("@")
    return f"{name[:2]}{'*' * max(len(name) - 2, 1)}@{domain}"


def _has_pending(request):
    s = request.session
    return bool(
        s.get(S_HASH)
        and s.get(S_FOR_USER) == request.user.pk
        and s.get(S_EXPIRES, 0) > time.time()
    )


def _clear_pending(session):
    for key in (S_HASH, S_EXPIRES, S_ATTEMPTS, S_FOR_USER):
        session.pop(key, None)


def _cooldown_left(request):
    sent = request.session.get(S_SENT_AT)
    if not sent:
        return 0
    return max(0, math.ceil(sent + _conf("OTP_RESEND_SECONDS", 60) - time.time()))


def _otp_paths():
    return {reverse("accounts:verify_otp"), reverse("accounts:resend_otp")}


def _exempt(request):
    """URLs an unverified user may still open: the OTP pages, logout and static files."""
    path = request.path
    static = settings.STATIC_URL or ""
    if static and path.startswith(static):
        return True
    return path in _otp_paths() | {reverse("account_logout"), reverse("admin:logout")}


def _verify_url(next_url=""):
    url = reverse("accounts:verify_otp")
    return f"{url}?{urlencode({REDIRECT_FIELD_NAME: next_url})}" if next_url else url


def _next_url(request):
    """Where to go after a successful check (never off-site, never back to the OTP pages)."""
    nxt = request.POST.get(REDIRECT_FIELD_NAME) or request.GET.get(REDIRECT_FIELD_NAME) or ""
    safe = url_has_allowed_host_and_scheme(
        nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    if nxt and safe and nxt.split("?")[0] not in _otp_paths():
        return nxt
    return resolve_url(settings.LOGIN_REDIRECT_URL)


# ---- sending the code ---------------------------------------------------------------
def send_code(request):
    """Create a new code, email it, remember its hash. Returns True if the email went out."""
    user = request.user
    length = _conf("OTP_LENGTH", 6)
    expiry = _conf("OTP_EXPIRY_SECONDS", 300)
    minutes = max(1, expiry // 60)
    code = "".join(secrets.choice("0123456789") for _ in range(length))
    name = user.get_full_name() or user.username

    text = (
        f"Hello {name},\n\n"
        f"Your Ocean View Resort verification code is:\n\n"
        f"    {code}\n\n"
        f"It expires in {minutes} minute{'s' if minutes != 1 else ''}.\n"
        f"Never share this code with anyone. If you did not try to log in, "
        f"please change your password.\n\n"
        f"- Ocean View Resort and Beach"
    )
    html = f"""
    <div style="font-family:Arial,Helvetica,sans-serif;max-width:480px;margin:auto;color:#222">
      <h2 style="color:#1e9be8;letter-spacing:.08em;text-transform:uppercase;margin-bottom:4px">
        Ocean View</h2>
      <p style="margin-top:0;font-size:12px;letter-spacing:.15em;text-transform:uppercase;color:#5c6670">
        Resort and Beach</p>
      <p>Hello {escape(name)},</p>
      <p>Use this code to finish logging in:</p>
      <p style="font-size:32px;font-weight:bold;letter-spacing:.4em;background:#f2f5f7;
                padding:14px 0;text-align:center;border-radius:6px">{code}</p>
      <p style="font-size:13px;color:#5c6670">
        It expires in {minutes} minute{'s' if minutes != 1 else ''}. Never share this code with anyone.
        If you did not try to log in, please change your password.</p>
    </div>
    """
    try:
        # Uses MAILERS["default"] (Gmail SMTP) and DEFAULT_FROM_EMAIL from settings.py
        send_mail(
            "Your Ocean View Resort verification code",
            text,
            None,
            [user.email],
            html_message=html,
        )
    except Exception:
        logger.exception("Could not send the login code to user id %s", user.pk)
        return False

    s = request.session
    s[S_HASH] = _hash(user.pk, code)
    s[S_FOR_USER] = user.pk
    s[S_EXPIRES] = time.time() + expiry
    s[S_SENT_AT] = time.time()
    s[S_ATTEMPTS] = 0
    return True


# ---- middleware ---------------------------------------------------------------------
class OTPMiddleware:
    """Blocks every page except the OTP pages until the logged-in user has entered their code."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            _enabled()
            and request.user.is_authenticated
            and not is_verified(request)
            and not _exempt(request)
        ):
            next_url = request.get_full_path() if request.method == "GET" else ""
            return redirect(_verify_url(next_url))
        return self.get_response(request)


# ---- views --------------------------------------------------------------------------
@never_cache
def verify_otp(request):
    if not request.user.is_authenticated:
        return redirect(settings.LOGIN_URL)

    next_url = _next_url(request)
    if is_verified(request) or not _enabled():
        return redirect(next_url)

    user = request.user
    ctx = {
        "next": next_url,
        "length": _conf("OTP_LENGTH", 6),
        "expiry_minutes": max(1, _conf("OTP_EXPIRY_SECONDS", 300) // 60),
        "masked_email": _mask(user.email) if user.email else "",
        "no_email": not user.email,
    }

    if ctx["no_email"]:
        messages.error(
            request,
            "Your account has no email address, so a code can't be sent. "
            "Please contact the resort administrator.",
        )
        ctx["wait"] = 0
        return render(request, "accounts/verify_otp.html", ctx)

    if request.method == "POST":
        entered = "".join(ch for ch in request.POST.get("code", "") if ch.isdigit())
        s = request.session

        if not _has_pending(request):
            messages.error(request, "That code has expired. Please request a new one.")
        else:
            attempts = s.get(S_ATTEMPTS, 0) + 1
            s[S_ATTEMPTS] = attempts
            if hmac.compare_digest(_hash(user.pk, entered), s.get(S_HASH, "")):
                _clear_pending(s)
                s.pop(S_SENT_AT, None)
                s[S_VERIFIED] = user.pk
                s.cycle_key()
                return redirect(next_url)

            max_attempts = _conf("OTP_MAX_ATTEMPTS", 5)
            if attempts >= max_attempts:
                _clear_pending(s)
                messages.error(request, "Too many incorrect attempts. Please request a new code.")
            else:
                left = max_attempts - attempts
                messages.error(
                    request,
                    f"Incorrect code. {left} attempt{'s' if left != 1 else ''} left.",
                )

    elif not _has_pending(request) and _cooldown_left(request) == 0:
        # first visit after logging in (or the old code expired): send a code now
        if not send_code(request):
            messages.error(
                request,
                "We couldn't send the email right now. Please try again in a moment.",
            )

    ctx["wait"] = _cooldown_left(request)
    return render(request, "accounts/verify_otp.html", ctx)


@require_POST
@never_cache
def resend_otp(request):
    if not request.user.is_authenticated:
        return redirect(settings.LOGIN_URL)

    next_url = _next_url(request)
    if is_verified(request) or not _enabled():
        return redirect(next_url)

    if not request.user.email:
        return redirect(_verify_url(next_url))

    wait = _cooldown_left(request)
    if wait:
        messages.error(request, f"Please wait {wait} seconds before requesting another code.")
    elif send_code(request):
        messages.success(request, f"A new code was sent to {_mask(request.user.email)}.")
    else:
        messages.error(request, "We couldn't send the email right now. Please try again in a moment.")
    return redirect(_verify_url(next_url))
