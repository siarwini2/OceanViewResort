# reservations/views.py  -  the staff portal
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from rooms import pricing
from rooms.models import Room

from . import holds
from .models import Payment, Reservation
from .receipt import receipt_recipient, send_receipt

RS = Reservation.Status
PS = Payment.Status
ACTIVE = (RS.PENDING, RS.CONFIRMED, RS.CHECKED_IN)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def staff_required(view):
    """Logged in AND a staff or admin account. Everyone else gets a 403."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_hotel_staff:
            raise PermissionDenied
        holds.expire_stale_holds()   # unverified online bookings whose hold ran out become "expired"; their rooms go back on sale
        return view(request, *args, **kwargs)

    return wrapper


def _live_state():
    """
    A short fingerprint of everything the staff pages show (bookings, payments, rooms), plus the
    newest booking. The browser asks for it every few seconds; when it changes, the page refreshes.
    """
    res = Reservation.objects.aggregate(n=Count("id"), last=Max("updated_at"), newest=Max("id"))
    pay = Payment.objects.aggregate(n=Count("id"), made=Max("created_at"), done=Max("verified_at"))
    room = Room.objects.aggregate(last=Max("updated_at"))
    token = "|".join(str(v) for v in (res["n"], res["last"], pay["n"], pay["made"], pay["done"], room["last"]))
    newest = None
    if res["newest"]:
        r = Reservation.objects.select_related("room").filter(pk=res["newest"]).first()
        if r:
            newest = {
                "id": r.pk, "code": r.code, "guest": r.guest_name, "suite": r.get_suite_display(),
                "room": r.room.number if r.room_id else "", "status": r.get_status_display(),
            }
    return {
        "token": token,
        "latest": newest,
        "pending_bookings": Reservation.objects.filter(status=RS.PENDING).count(),
        "pending_payments": Payment.objects.filter(status=PS.PENDING).count(),
    }


def _page(request, template, active, ctx=None):
    """render() plus what every staff page needs (today's date + the red counters on the tabs)."""
    live = _live_state()
    context = {
        "active": active,
        "today": timezone.localdate(),
        "live": live,
        "nav": {
            "pending_bookings": live["pending_bookings"],
            "pending_payments": live["pending_payments"],
        },
    }
    context.update(ctx or {})
    return render(request, template, context)


def _back(request, fallback):
    """Go back to the page the action was started from (the 'next' field), else to `fallback`."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(fallback)


def _detail_url(reservation):
    return reverse("staff:reservation_detail", args=[reservation.pk])


def _parse_date(value, default):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def _reason(request):
    return request.POST.get("reason", "").strip()[:255]


def _peso(value):
    text = f"{value:,.2f}"
    return "₱" + (text[:-3] if text.endswith(".00") else text)


def _email_confirmation(request, reservation):
    """The booking is confirmed: email the receipt to the guest's account email and tell the staff how it went."""
    to = receipt_recipient(reservation)
    if send_receipt(reservation):
        messages.info(request, f"Confirmation receipt emailed to {to}.")
    else:
        messages.warning(
            request,
            f"{reservation.code} is confirmed, but the receipt could not be emailed"
            + (f" to {to}." if to else " (no email on the account)."),
        )


def _confirm_if_paid(request, reservation_id):
    """
    A pending online booking whose payment has been verified in full is confirmed here: this is the
    moment the room stops being "held" and becomes the guest's. Returns the reservation if it was just
    confirmed, else None (not pending any more, hold already ran out, or still money to verify).
    """
    with transaction.atomic():
        r = _locked(reservation_id)
        if r.status != RS.PENDING or r.hold_expired:
            return None
        if Reservation.objects.prefetch_related("payments").get(pk=r.pk).balance > 0:
            return None
        r.status = RS.CONFIRMED
        r.hold_expires_at = None
        r.handled_by = request.user
        r.staff_note = ""
        r.save()
        return r


@staff_required
def live(request):
    """Polled by staff.js so new online bookings and payments appear without pressing refresh."""
    response = JsonResponse(_live_state())
    response["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------------------
# 1. Dashboard
# ---------------------------------------------------------------------------
@staff_required
def dashboard(request):
    today = timezone.localdate()

    room_counts = dict(Room.objects.order_by().values_list("status").annotate(n=Count("id")))
    stats = {
        "total": sum(room_counts.values()),
        "available": room_counts.get(Room.Status.AVAILABLE, 0),
        "occupied": room_counts.get(Room.Status.OCCUPIED, 0),
        "maintenance": room_counts.get(Room.Status.MAINTENANCE, 0),
        "cleaning": room_counts.get(Room.Status.CLEANING, 0),
    }

    base = Reservation.objects.select_related("room").prefetch_related("payments")
    arrivals = base.filter(check_in=today, status__in=ACTIVE).order_by("guest_name")
    departures = base.filter(check_out=today, status=RS.CHECKED_IN).order_by("guest_name")
    pending = Reservation.objects.filter(status=RS.PENDING).order_by("created_at")

    suites = {
        key: {"key": key, "label": label, "total": 0, "available": 0, "occupied": 0, "other": 0}
        for key, label in Room.Suite.choices
    }
    for suite, status, n in Room.objects.order_by().values_list("suite", "status").annotate(n=Count("id")):
        row = suites.get(suite)
        if row is None:
            continue
        row["total"] += n
        if status == Room.Status.AVAILABLE:
            row["available"] += n
        elif status == Room.Status.OCCUPIED:
            row["occupied"] += n
        else:
            row["other"] += n
    for row in suites.values():
        row["pct"] = round(row["occupied"] * 100 / row["total"]) if row["total"] else 0

    return _page(request, "staff/dashboard.html", "dashboard", {
        "stats": stats,
        "arrivals": arrivals,
        "departures": departures,
        "pending_count": pending.count(),
        "pending_list": pending[:6],
        "in_house": Reservation.objects.filter(status=RS.CHECKED_IN).count(),
        "suites": list(suites.values()),
    })


# ---------------------------------------------------------------------------
# 2. Reservation management
# ---------------------------------------------------------------------------
STATUS_TABS = [
    ("all", "All"),
    (RS.PENDING, "Pending"),
    (RS.CONFIRMED, "Confirmed"),
    (RS.CHECKED_IN, "Checked in"),
    (RS.CHECKED_OUT, "Checked out"),
    (RS.REJECTED, "Rejected"),
    (RS.CANCELLED, "Cancelled"),
    (RS.EXPIRED, "Expired"),
]


@staff_required
def reservation_list(request):
    status = request.GET.get("status", "all")
    q = request.GET.get("q", "").strip()
    valid = {key for key, _ in STATUS_TABS}
    if status not in valid:
        status = "all"

    qs = Reservation.objects.select_related("room").prefetch_related("payments")
    if status != "all":
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(
            Q(code__icontains=q) | Q(guest_name__icontains=q) | Q(guest_email__icontains=q)
            | Q(guest_phone__icontains=q) | Q(room__number__icontains=q)
        )

    counts = dict(Reservation.objects.order_by().values_list("status").annotate(n=Count("id")))
    tabs = [
        {
            "key": key,
            "label": label,
            "count": sum(counts.values()) if key == "all" else counts.get(key, 0),
            "current": key == status,
        }
        for key, label in STATUS_TABS
    ]
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return _page(request, "staff/reservations.html", "reservations", {
        "page": page,
        "tabs": tabs,
        "status": status,
        "q": q,
        "base_query": urlencode({"status": status, "q": q}),
    })


@staff_required
def reservation_detail(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room", "guest", "handled_by").prefetch_related("payments"),
        pk=pk,
    )
    free_rooms = []
    if reservation.can_check_in:
        free_rooms = sorted(
            Room.objects.filter(suite=reservation.suite, status=Room.Status.AVAILABLE),
            key=lambda room: room.pk != reservation.room_id,
        )
    return _page(request, "staff/reservation_detail.html", "reservations", {
        "r": reservation,
        "payments": reservation.payments.all(),
        "free_rooms": free_rooms,
        "methods": Payment.Method.choices,
    })


def _locked(pk):
    return get_object_or_404(Reservation.objects.select_for_update(), pk=pk)


@staff_required
@require_POST
def reservation_confirm(request, pk):
    confirmed = False
    with transaction.atomic():
        r = _locked(pk)
        if not r.can_confirm:
            messages.error(request, f"{r.code} is {r.get_status_display().lower()}, so it can't be confirmed.")
        else:
            r.status = RS.CONFIRMED
            r.hold_expires_at = None        # confirmed by staff: no time limit any more
            r.handled_by = request.user
            r.staff_note = ""
            r.save()
            messages.success(request, f"{r.code} confirmed for {r.guest_name}.")
            confirmed = True
    if confirmed:
        _email_confirmation(request, r)     # outside the transaction: sending mail can be slow
    return _back(request, _detail_url(r))


@staff_required
@require_POST
def reservation_reject(request, pk):
    with transaction.atomic():
        r = _locked(pk)
        if not r.can_reject:
            messages.error(request, f"{r.code} is {r.get_status_display().lower()}, so it can't be rejected.")
        else:
            r.status = RS.REJECTED
            r.handled_by = request.user
            r.staff_note = _reason(request)
            r.save()
            messages.success(request, f"{r.code} rejected.")
    return _back(request, _detail_url(r))


@staff_required
@require_POST
def reservation_cancel(request, pk):
    with transaction.atomic():
        r = _locked(pk)
        if not r.can_cancel:
            messages.error(request, f"{r.code} is {r.get_status_display().lower()}, so it can't be cancelled.")
        else:
            r.status = RS.CANCELLED
            r.handled_by = request.user
            r.staff_note = _reason(request)
            r.save()
            messages.success(request, f"{r.code} cancelled.")
            paid = Reservation.objects.prefetch_related("payments").get(pk=r.pk).amount_paid
            if paid > 0:
                messages.warning(request, f"{r.guest_name} already paid {_peso(paid)}. Handle the refund separately.")
    return _back(request, _detail_url(r))


# ---------------------------------------------------------------------------
# 3. Check-in / check-out (front desk)
# ---------------------------------------------------------------------------
@staff_required
def front_desk(request):
    today = timezone.localdate()
    base = Reservation.objects.select_related("room").prefetch_related("payments")

    free = {}
    for room in Room.objects.filter(status=Room.Status.AVAILABLE):
        free.setdefault(room.suite, []).append(room)

    arrivals = list(base.filter(status=RS.CONFIRMED, check_in__lte=today).order_by("check_in", "guest_name"))
    for r in arrivals:
        ready = free.get(r.suite, [])
        # the room the guest was given when they booked goes first, so check-in is one click
        r.free_rooms = sorted(ready, key=lambda room: room.pk != r.room_id)
        r.room_ready = bool(r.room_id) and any(room.pk == r.room_id for room in ready)

    return _page(request, "staff/front_desk.html", "front_desk", {
        "arrivals": arrivals,
        "in_house": base.filter(status=RS.CHECKED_IN).order_by("check_out", "guest_name"),
        "cleaning": Room.objects.filter(status=Room.Status.CLEANING),
        "later": base.filter(status=RS.CONFIRMED, check_in__gt=today).count(),
    })


@staff_required
@require_POST
def reservation_check_in(request, pk):
    today = timezone.localdate()
    room_id = request.POST.get("room", "")
    with transaction.atomic():
        r = _locked(pk)
        room = Room.objects.select_for_update().filter(pk=room_id).first() if room_id.isdigit() else None
        if not r.can_check_in:
            messages.error(request, f"{r.code} is {r.get_status_display().lower()}, so it can't be checked in.")
        elif r.check_in > today:
            messages.error(request, f"{r.guest_name} arrives on {r.check_in:%b %d}. Check-in opens that day.")
        elif room is None:
            messages.error(request, "Choose a room first.")
        elif room.suite != r.suite:
            messages.error(request, f"Room {room.number} is not a {r.get_suite_display()}.")
        elif room.status != Room.Status.AVAILABLE:
            messages.error(request, f"Room {room.number} is {room.get_status_display().lower()}. Pick another room.")
        else:
            r.status = RS.CHECKED_IN
            r.room = room
            r.checked_in_at = timezone.now()
            r.handled_by = request.user
            r.save()
            room.status = Room.Status.OCCUPIED
            room.save()
            messages.success(request, f"{r.guest_name} checked in to room {room.number}.")
            if r.balance > 0:
                messages.warning(request, f"Balance of {_peso(r.balance)} is still unpaid.")
    return _back(request, reverse("staff:front_desk"))


@staff_required
@require_POST
def reservation_check_out(request, pk):
    with transaction.atomic():
        r = _locked(pk)
        full = Reservation.objects.prefetch_related("payments").get(pk=r.pk)
        if not r.can_check_out:
            messages.error(request, f"{r.code} is {r.get_status_display().lower()}, so it can't be checked out.")
        elif full.balance > 0:
            messages.error(
                request,
                f"{r.guest_name} still owes {_peso(full.balance)}. Record the payment first, then check out.",
            )
        else:
            r.status = RS.CHECKED_OUT
            r.checked_out_at = timezone.now()
            r.handled_by = request.user
            r.save()
            if r.room_id:
                Room.objects.filter(pk=r.room_id).update(status=Room.Status.CLEANING, updated_at=timezone.now())
            messages.success(
                request,
                f"{r.guest_name} checked out." + (f" Room {r.room.number} is now set to cleaning." if r.room_id else ""),
            )
    return _back(request, reverse("staff:front_desk"))


# ---------------------------------------------------------------------------
# 4. Room management
# ---------------------------------------------------------------------------
def _availability(date_from, date_to):
    """Per suite: rooms in service, bookings that overlap the dates, rooms still free."""
    rows = []
    for suite, label in Room.Suite.choices:
        in_service = Room.objects.filter(suite=suite).exclude(status=Room.Status.MAINTENANCE).count()
        booked = Reservation.objects.filter(
            suite=suite, status__in=(RS.CONFIRMED, RS.CHECKED_IN),
            check_in__lt=date_to, check_out__gt=date_from,
        ).count()
        rows.append({"label": label, "in_service": in_service, "booked": booked,
                     "free": max(in_service - booked, 0)})
    return rows


@staff_required
def room_list(request):
    today = timezone.localdate()
    status = request.GET.get("status", "")
    suite = request.GET.get("suite", "")

    rooms = Room.objects.prefetch_related(
        Prefetch("reservations", queryset=Reservation.objects.filter(status=RS.CHECKED_IN), to_attr="inhouse"),
        Prefetch(
            "reservations",
            queryset=Reservation.objects.filter(status__in=(RS.PENDING, RS.CONFIRMED), check_out__gte=timezone.localdate())
            .order_by("check_in"),
            to_attr="upcoming",
        ),
    )
    if status in Room.Status.values:
        rooms = rooms.filter(status=status)
    else:
        status = ""
    if suite in Room.Suite.values:
        rooms = rooms.filter(suite=suite)
    else:
        suite = ""

    counts = dict(Room.objects.order_by().values_list("status").annotate(n=Count("id")))
    chips = [{"key": "", "label": "All", "count": sum(counts.values()), "current": status == ""}]
    chips += [
        {"key": key, "label": label, "count": counts.get(key, 0), "current": status == key}
        for key, label in Room.Status.choices
    ]

    date_from = _parse_date(request.GET.get("from"), today)
    date_to = _parse_date(request.GET.get("to"), date_from + timedelta(days=1))
    if date_to <= date_from:
        date_to = date_from + timedelta(days=1)

    rooms = list(rooms)
    todays = pricing.todays_rates()  # tonight's price per suite, set on the admin Pricing page
    for room in rooms:
        room.rate_today = todays[room.suite]

    return _page(request, "staff/rooms.html", "rooms", {
        "rooms": rooms,
        "chips": chips,
        "status": status,
        "suite": suite,
        "suite_choices": Room.Suite.choices,
        "status_choices": Room.Status.choices,
        "availability": _availability(date_from, date_to),
        "date_from": date_from,
        "date_to": date_to,
    })


@staff_required
@require_POST
def room_status(request, pk):
    new = request.POST.get("status", "")
    with transaction.atomic():
        room = get_object_or_404(Room.objects.select_for_update(), pk=pk)
        guest = Reservation.objects.filter(room=room, status=RS.CHECKED_IN).first()
        if new not in Room.Status.values:
            messages.error(request, "That is not a valid room status.")
        elif guest and new != Room.Status.OCCUPIED:
            messages.error(request, f"{guest.guest_name} is still checked in to room {room.number}. Check them out first.")
        elif room.status == new:
            messages.info(request, f"Room {room.number} is already {room.get_status_display().lower()}.")
        else:
            room.status = new
            room.save()
            messages.success(request, f"Room {room.number} is now {room.get_status_display().lower()}.")
    return _back(request, reverse("staff:rooms"))


# ---------------------------------------------------------------------------
# 5. Payment management
# ---------------------------------------------------------------------------
@staff_required
def payment_list(request):
    today = timezone.localdate()
    show = request.GET.get("show", "all")
    q = request.GET.get("q", "").strip()
    if show not in ("all", "unpaid", "partial", "paid"):
        show = "all"

    pending = Payment.objects.filter(status=PS.PENDING).select_related("reservation").order_by("created_at")
    verify_queue = list(pending)  # online bookings arrive as pending GCash / Maya / card / bank payments

    open_res = list(
        Reservation.objects.filter(status__in=(RS.PENDING, RS.CONFIRMED, RS.CHECKED_IN, RS.CHECKED_OUT))
        .select_related("room").prefetch_related("payments").order_by("-check_in")
    )
    outstanding = sum((r.balance for r in open_res if r.status != RS.CHECKED_OUT or r.balance > 0), Decimal("0"))
    if q:
        needle = q.lower()
        open_res = [r for r in open_res if needle in r.code.lower() or needle in r.guest_name.lower()]
    table = [r for r in open_res if show == "all" or r.payment_label.lower() == show]

    verified_today = Payment.objects.filter(status=PS.VERIFIED, verified_at__date=today)
    recent = Payment.objects.select_related("reservation").order_by("-created_at")[:10]

    pickable = Reservation.objects.filter(status__in=(RS.PENDING, RS.CONFIRMED, RS.CHECKED_IN)) \
        .order_by("guest_name")

    return _page(request, "staff/payments.html", "payments", {
        "verify_queue": verify_queue,
        "verify_total": sum((p.amount for p in verify_queue), Decimal("0")),
        "table": table[:50],
        "show": show,
        "q": q,
        "outstanding": outstanding,
        "verified_today_total": verified_today.aggregate(t=Sum("amount"))["t"] or Decimal("0"),
        "verified_today_count": verified_today.count(),
        "recent": recent,
        "pickable": pickable,
        "methods": Payment.Method.choices,
        "pick": request.GET.get("reservation", ""),
    })


@staff_required
@require_POST
def payment_record(request):
    back = reverse("staff:payments")
    res_id = request.POST.get("reservation", "")
    method = request.POST.get("method", "")
    reference = request.POST.get("reference", "").strip()[:60]
    note = request.POST.get("note", "").strip()[:255]
    checked = request.POST.get("verified") == "1"

    reservation = None
    if res_id.isdigit():
        reservation = Reservation.objects.prefetch_related("payments").filter(pk=res_id).first()

    try:
        amount = Decimal(request.POST.get("amount", "").replace(",", "").strip())
    except InvalidOperation:
        amount = None

    error = None
    if reservation is None:
        error = "Choose a reservation."
    elif reservation.status in (RS.REJECTED, RS.CANCELLED, RS.EXPIRED):
        error = f"{reservation.code} is {reservation.get_status_display().lower()}. Payments can't be added to it."
    elif method not in Payment.Method.values:
        error = "Choose a payment method."
    elif amount is None or not amount.is_finite() or amount <= 0 or amount > Decimal("9999999"):
        error = "Enter an amount greater than zero."
    elif method in (Payment.Method.GCASH, Payment.Method.MAYA) and len(reference) < 4:
        error = "GCash and Maya payments need the reference number."
    elif reference and Payment.objects.filter(method=method, reference__iexact=reference).exclude(status=PS.REJECTED).exists():
        error = f"The reference number {reference} was already recorded."
    else:
        committed = sum((p.amount for p in reservation.payments.all() if p.status != PS.REJECTED), Decimal("0"))
        remaining = reservation.total - committed
        if amount > remaining:
            error = f"That is more than the remaining {_peso(max(remaining, Decimal('0')))} for {reservation.code}."

    if error:
        messages.error(request, error)
        return _back(request, back)

    amount = amount.quantize(Decimal("0.01"))
    wallet = method in (Payment.Method.GCASH, Payment.Method.MAYA)
    verified_now = (not wallet) or checked
    Payment.objects.create(
        reservation=reservation, method=method, amount=amount, reference=reference, note=note,
        status=PS.VERIFIED if verified_now else PS.PENDING,
        recorded_by=request.user,
        verified_by=request.user if verified_now else None,
        verified_at=timezone.now() if verified_now else None,
    )
    if verified_now:
        messages.success(request, f"Recorded {_peso(amount)} for {reservation.code}.")
    else:
        messages.success(request, f"Recorded {_peso(amount)} for {reservation.code}. Verify it once it shows in the app.")
    if verified_now:
        confirmed = _confirm_if_paid(request, reservation.pk)
        if confirmed:
            messages.success(request, f"{confirmed.code} is paid in full, so it is now confirmed.")
            _email_confirmation(request, confirmed)
    return _back(request, back)


def _decide(request, pk, new_status):
    confirmed = None
    with transaction.atomic():
        payment = get_object_or_404(Payment.objects.select_for_update().select_related("reservation"), pk=pk)
        if payment.status != PS.PENDING:
            messages.error(request, f"That payment is already {payment.get_status_display().lower()}.")
        elif new_status == PS.VERIFIED and payment.reservation.status == RS.EXPIRED:
            # The hold ran out first and the room was released (it may already be sold again).
            messages.error(
                request,
                f"{payment.reservation.code} expired before this payment was verified and its room was released. "
                "Reject the payment and refund the guest, or ask them to book again.",
            )
        else:
            payment.status = new_status
            payment.verified_by = request.user
            payment.verified_at = timezone.now()
            if new_status == PS.REJECTED:
                payment.note = _reason(request) or payment.note
            payment.save()
            label = "verified" if new_status == PS.VERIFIED else "rejected"
            messages.success(request, f"{payment.get_method_display()} payment of {_peso(payment.amount)} {label}.")
            if new_status == PS.VERIFIED:
                # Payment verified in full -> the booking is confirmed (and the guest gets the receipt).
                confirmed = _confirm_if_paid(request, payment.reservation_id)
    if confirmed:
        messages.success(request, f"{confirmed.code} is paid in full, so it is now confirmed.")
        _email_confirmation(request, confirmed)
    return _back(request, reverse("staff:payments"))


@staff_required
@require_POST
def payment_verify(request, pk):
    return _decide(request, pk, PS.VERIFIED)


@staff_required
@require_POST
def payment_reject(request, pk):
    return _decide(request, pk, PS.REJECTED)


# ---------------------------------------------------------------------------
# 6. Payment monitoring
#    Who took which payment, what is stuck, what is still owed. Read-only: nothing here changes a payment.
#    Optional settings.py value:  PAYMENT_PENDING_ALERT_MINUTES = 30
# ---------------------------------------------------------------------------
MONITOR_PERIODS = (("today", "Today"), ("7d", "Last 7 days"), ("30d", "Last 30 days"), ("month", "This month"))
HOLD_WARN_MINUTES = 15
TREND_DAYS = 31


def _pending_alert_minutes():
    return max(int(getattr(settings, "PAYMENT_PENDING_ALERT_MINUTES", 30)), 1)


def _monitor_filters(request):
    """Read the period / method / status / staff / search filters from the query string."""
    today = timezone.localdate()
    period = request.GET.get("period", "7d")
    start = _parse_date(request.GET.get("from"), None)
    end = _parse_date(request.GET.get("to"), None)
    if start or end:
        period = "custom"
        start, end = start or end, end or start
    elif period == "today":
        start = end = today
    elif period == "30d":
        start, end = today - timedelta(days=29), today
    elif period == "month":
        start, end = today.replace(day=1), today
    else:
        period = "7d"
        start, end = today - timedelta(days=6), today
    if start > end:
        start, end = end, start
    if (end - start).days > 365:          # keep the page fast
        start = end - timedelta(days=365)

    method = request.GET.get("method", "")
    status = request.GET.get("status", "")
    staff = request.GET.get("staff", "")
    return {
        "period": period, "start": start, "end": end,
        "method": method if method in Payment.Method.values else "",
        "status": status if status in Payment.Status.values else "",
        "staff": int(staff) if staff.isdigit() else None,
        "q": request.GET.get("q", "").strip()[:60],
    }


def _monitor_ledger(f):
    """Payments created in the period, narrowed by the other filters."""
    qs = (
        Payment.objects.select_related("reservation", "recorded_by", "verified_by")
        .filter(created_at__date__range=(f["start"], f["end"]))
    )
    if f["method"]:
        qs = qs.filter(method=f["method"])
    if f["status"]:
        qs = qs.filter(status=f["status"])
    if f["staff"]:
        qs = qs.filter(Q(recorded_by_id=f["staff"]) | Q(verified_by_id=f["staff"]))
    if f["q"]:
        qs = qs.filter(
            Q(reference__icontains=f["q"]) | Q(reservation__code__icontains=f["q"])
            | Q(reservation__guest_name__icontains=f["q"])
        )
    return qs.order_by("-created_at")


def _monitor_alerts(now):
    """Things staff should look at now. Not tied to the date filter: these are live problems."""
    alerts = []
    stale_cut = now - timedelta(minutes=_pending_alert_minutes())
    soon = now + timedelta(minutes=HOLD_WARN_MINUTES)
    pending = Payment.objects.filter(status=PS.PENDING).select_related("reservation")

    stale = list(pending.filter(created_at__lte=stale_cut).exclude(reservation__status=RS.EXPIRED).order_by("created_at"))
    if stale:
        alerts.append({
            "tone": "warn", "title": f"Waiting more than {_pending_alert_minutes()} minutes",
            "hint": "Check the GCash / Maya / bank app, then verify or reject.",
            "items": [{"p": p, "note": f"waiting {_age(now - p.created_at)}"} for p in stale],
        })

    ending = list(pending.filter(
        reservation__status=RS.PENDING, reservation__hold_expires_at__gt=now, reservation__hold_expires_at__lte=soon,
    ).order_by("reservation__hold_expires_at"))
    if ending:
        alerts.append({
            "tone": "bad", "title": "Room hold about to run out",
            "hint": "Verify before the hold ends or the room goes back on sale.",
            "items": [{"p": p, "note": f"hold ends in {p.reservation.hold_minutes_left} min"} for p in ending],
        })

    expired = list(pending.filter(reservation__status=RS.EXPIRED).order_by("created_at"))
    if expired:
        alerts.append({
            "tone": "bad", "title": "Payment sent for an expired booking",
            "hint": "The room was released. Reject the payment and refund the guest, or ask them to book again.",
            "items": [{"p": p, "note": "booking expired"} for p in expired],
        })

    unpaid = []
    held = (
        Reservation.objects.filter(Q(status=RS.CHECKED_IN, check_out__lte=timezone.localdate()) | Q(status=RS.CHECKED_OUT))
        .select_related("room").prefetch_related("payments").order_by("-check_out")[:200]
    )
    for r in held:
        if r.balance > 0:
            unpaid.append({"r": r, "note": "due out today or earlier" if r.status == RS.CHECKED_IN else "checked out"})
    if unpaid:
        alerts.append({
            "tone": "warn", "title": "Balance still owed", "hint": "Stays that are over (or ending) with money unpaid.",
            "reservations": unpaid[:20], "more": max(len(unpaid) - 20, 0),
        })
    return alerts


def _age(delta):
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    hours, mins = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {mins:02d}m"
    return f"{hours // 24}d {hours % 24}h"


@staff_required
def payment_monitor(request):
    now = timezone.now()
    f = _monitor_filters(request)
    ledger = _monitor_ledger(f)

    rows = list(ledger)
    verified = [p for p in rows if p.status == PS.VERIFIED]
    pending_rows = [p for p in rows if p.status == PS.PENDING]
    rejected = [p for p in rows if p.status == PS.REJECTED]
    total = lambda items: sum((p.amount for p in items), Decimal("0"))

    # collected per method (verified payments only)
    by_method = {}
    for p in verified:
        by_method.setdefault(p.method, [Decimal("0"), 0])
        by_method[p.method][0] += p.amount
        by_method[p.method][1] += 1
    top = max((v[0] for v in by_method.values()), default=Decimal("0"))
    method_rows = [
        {"label": dict(Payment.Method.choices)[m], "amount": v[0], "count": v[1],
         "pct": int(v[0] / top * 100) if top else 0}
        for m, v in sorted(by_method.items(), key=lambda kv: kv[1][0], reverse=True)
    ]

    # per staff member: what they took in, and what they decided
    people = {}

    def person(user):
        key = user.pk if user else 0
        return people.setdefault(key, {
            "name": (user.display_name if user else "Online / system"),
            "recorded": 0, "recorded_amt": Decimal("0"),
            "verified": 0, "verified_amt": Decimal("0"), "rejected": 0,
        })

    for p in rows:
        if p.recorded_by_id or p.method in (Payment.Method.CASH, Payment.Method.CARD):
            who = person(p.recorded_by)
            who["recorded"] += 1
            who["recorded_amt"] += p.amount
        if p.status == PS.VERIFIED:
            who = person(p.verified_by)
            who["verified"] += 1
            who["verified_amt"] += p.amount
        elif p.status == PS.REJECTED:
            person(p.verified_by)["rejected"] += 1
    staff_rows = sorted(people.values(), key=lambda x: x["verified_amt"], reverse=True)

    # collected per day (verified_at), most recent TREND_DAYS days of the period
    trend_start = max(f["start"], f["end"] - timedelta(days=TREND_DAYS - 1))
    per_day = dict(
        Payment.objects.filter(status=PS.VERIFIED, verified_at__date__range=(trend_start, f["end"]))
        .annotate(day=TruncDate("verified_at")).values_list("day").annotate(t=Sum("amount"))
    )
    days = [trend_start + timedelta(days=i) for i in range((f["end"] - trend_start).days + 1)]
    peak = max((per_day.get(d, Decimal("0")) for d in days), default=Decimal("0"))
    trend = [
        {"day": d, "amount": per_day.get(d, Decimal("0")),
         "pct": int(per_day.get(d, Decimal("0")) / peak * 100) if peak else 0}
        for d in days
    ]

    alerts = _monitor_alerts(now)
    oldest = Payment.objects.filter(status=PS.PENDING).order_by("created_at").first()
    staff_users = get_user_model().objects.filter(role__in=("staff", "admin")).order_by("first_name", "username")

    page = Paginator(rows, 20).get_page(request.GET.get("page"))
    query = {k: v for k, v in request.GET.items() if k != "page" and v}
    return _page(request, "staff/payment_monitor.html", "monitor", {
        "f": f,
        "periods": MONITOR_PERIODS,
        "methods": Payment.Method.choices,
        "statuses": Payment.Status.choices,
        "staff_users": staff_users,
        "collected": total(verified), "collected_n": len(verified),
        "pending_total": total(pending_rows), "pending_n": len(pending_rows),
        "rejected_total": total(rejected), "rejected_n": len(rejected),
        "all_pending_n": Payment.objects.filter(status=PS.PENDING).count(),
        "oldest_pending": _age(now - oldest.created_at) if oldest else "",
        "alerts": alerts,
        "alert_count": sum(len(a.get("items", [])) + len(a.get("reservations", [])) + a.get("more", 0) for a in alerts),
        "method_rows": method_rows,
        "staff_rows": staff_rows,
        "trend": trend,
        "page": page,
        "base_query": urlencode(query),
        "export_query": urlencode(query),
        "alert_minutes": _pending_alert_minutes(),
    })


def _csv_safe(value):
    """Stop a spreadsheet from running a cell that starts like a formula (=, +, -, @)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@staff_required
def payment_monitor_export(request):
    f = _monitor_filters(request)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="payments_{f["start"]}_{f["end"]}.csv"'
    response.write("\ufeff")   # so Excel reads the file as UTF-8
    out = csv.writer(response)
    out.writerow(["Date", "Reservation", "Guest", "Method", "Reference", "Amount", "Status",
                  "Recorded by", "Verified / decided by", "Decided at", "Note"])
    local = timezone.get_current_timezone()
    for p in _monitor_ledger(f).iterator():
        out.writerow([
            timezone.localtime(p.created_at, local).strftime("%Y-%m-%d %H:%M"),
            p.reservation.code, _csv_safe(p.reservation.guest_name), p.get_method_display(),
            _csv_safe(p.reference), p.amount, p.get_status_display(),
            _csv_safe(p.recorded_by.display_name if p.recorded_by else ""),
            _csv_safe(p.verified_by.display_name if p.verified_by else ""),
            timezone.localtime(p.verified_at, local).strftime("%Y-%m-%d %H:%M") if p.verified_at else "",
            _csv_safe(p.note),
        ])
    return response
