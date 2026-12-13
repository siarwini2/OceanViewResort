from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import RateProof, RateRequest
from .rate_rules import label_for, validate_request


def start(request):
    if request.user.is_authenticated:
        return redirect("pages:home")
    return redirect("account_login")


def home(request):
    return render(request, "home.html")


def welcome(request):
    return render(request, "welcome.html")


def amenities(request):
    return render(request, "amenities.html")


def special_rates(request):
    if request.method != "POST":
        return render(request, "special_rates.html")

    # The guest's form goes to the staff, so it must belong to a real account.
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "login": reverse("account_login"),
                             "error": "Please log in to send your rate request."}, status=401)

    cleaned, errors = validate_request(request.POST, request.FILES)
    if errors:
        return JsonResponse({"ok": False, "errors": errors}, status=400)

    with transaction.atomic():
        rate_request = RateRequest.objects.create(
            guest=request.user, rates=cleaned["rates"], details=cleaned["details"],
        )
        RateProof.objects.bulk_create(RateProof(request=rate_request, **p) for p in cleaned["proofs"])
    return JsonResponse({"ok": True, "id": rate_request.pk})


def location(request):
    return render(request, "location.html")


def gallery(request):
    return render(request, "gallery.html")


# ---------------------------------------------------------------------------
# Staff: check the Special Rates forms (staff and admin only)
# ---------------------------------------------------------------------------
def staff_only(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_hotel_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def _staff_page(request, template, ctx):
    """Render inside the staff portal (header, tabs and counters come from reservations)."""
    from reservations.views import _page

    return _page(request, template, "special_rates", ctx)


@staff_only
def rate_review_list(request):
    status = request.GET.get("status", RateRequest.Status.PENDING)
    if status not in RateRequest.Status.values:
        status = RateRequest.Status.PENDING
    counts = {s: RateRequest.objects.filter(status=s).count() for s in RateRequest.Status.values}
    rows = RateRequest.objects.filter(status=status).select_related("guest")
    tabs = [(value, label, counts[value]) for value, label in RateRequest.Status.choices]
    return _staff_page(request, "staff/rate_review_list.html", {"rows": rows, "status": status, "tabs": tabs})


@staff_only
def rate_review_detail(request, pk):
    item = get_object_or_404(RateRequest.objects.select_related("guest", "reviewed_by"), pk=pk)
    details = [(label_for(name), value) for name, value in item.details.items()]
    return render(request, "staff/rate_review_detail.html", {
        "item": item, "details": details, "proofs": item.proofs.all().only("id", "label", "filename", "content_type"),
        "error": request.GET.get("error", ""),
    })


@staff_only
@require_POST
def rate_review_decide(request, pk):
    item = get_object_or_404(RateRequest, pk=pk)
    action = request.POST.get("action")
    back = reverse("pages:rate_review_detail", args=[pk])

    if action in ("valid", "invalid"):
        note = request.POST.get("staff_note", "").strip()
        if action == "invalid" and len(note) < 3:
            return redirect(back + "?error=Tell the guest what is wrong before marking it not valid.")
        item.status = action
        item.staff_note = note
        item.reviewed_by = request.user
        item.reviewed_at = timezone.now()
        item.proof_seen_at_checkin = False
        item.save()
    elif action == "checkin" and item.status == RateRequest.Status.VALID:
        # Front desk: the guest showed the original proof on arrival.
        item.proof_seen_at_checkin = True
        item.save(update_fields=["proof_seen_at_checkin"])
    else:
        raise PermissionDenied
    return redirect(back)


@staff_only
def rate_proof(request, pk):
    proof = get_object_or_404(RateProof, pk=pk)
    response = HttpResponse(bytes(proof.data), content_type=proof.content_type)
    response["Content-Disposition"] = f'inline; filename="proof-{proof.pk}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
    response["Cache-Control"] = "private, no-store"
    return response
