# rooms/admin.py
#
# Rooms are managed by staff in the staff portal, so Room is NOT registered here any more.
# The admin owns pricing: the "Pricing" tab is the changelist of PricingRule below, drawn by
# templates/admin/pricing/dashboard.html (cards, calendar, rules, base rates).
import calendar as pycalendar
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import pricing
from .models import PricingRule, Review, Room, SuiteRate


def _peso(value):
    return f"{Decimal(value):,.0f}"


@admin.register(PricingRule)
class PricingRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "percent", "start_date", "end_date", "repeat_yearly", "is_active")
    list_filter = ("kind", "is_active")
    search_fields = ("name",)
    fields = ("name", "kind", "percent", "start_date", "end_date", "repeat_yearly", "is_active")
    change_list_template = "admin/pricing/dashboard.html"

    # ---- extra urls (wrapped by admin_view, so they need an admin login) ----------------
    def get_urls(self):
        custom = [
            path("<int:pk>/toggle/", self.admin_site.admin_view(require_POST(self.toggle_view)),
                 name="rooms_pricingrule_toggle"),
            path("base-rates/", self.admin_site.admin_view(require_POST(self.base_rates_view)),
                 name="rooms_pricingrule_base_rates"),
        ]
        return custom + super().get_urls()

    def _home(self):
        return HttpResponseRedirect(reverse("admin:rooms_pricingrule_changelist"))

    def toggle_view(self, request, pk):
        if not self.has_change_permission(request):
            raise PermissionDenied
        rule = self.get_object(request, str(pk))
        if rule is None:
            messages.error(request, "That pricing rule no longer exists.")
            return self._home()
        rule.is_active = not rule.is_active
        rule.save(update_fields=["is_active"])
        state = "active - prices now follow it" if rule.is_active else "inactive - prices ignore it"
        messages.success(request, f"{rule.name} is now {state}.")
        return self._home()

    def base_rates_view(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        new = {}
        for suite, label in Room.Suite.choices:
            raw = request.POST.get(f"rate_{suite}", "").replace(",", "").strip()
            try:
                value = Decimal(raw)
            except InvalidOperation:
                value = None
            if value is None or not value.is_finite() or value < 1 or value > Decimal("1000000"):
                messages.error(request, f"Enter a nightly rate between 1 and 1,000,000 for {label}. Nothing was saved.")
                return self._home()
            new[suite] = value.quantize(Decimal("0.01"))
        for suite, value in new.items():
            SuiteRate.objects.update_or_create(suite=suite, defaults={"base_rate": value})
        messages.success(request, "Base room rates saved. The rooms, the booking form and new reservations now use them.")
        return self._home()

    # ---- the Pricing page ----------------------------------------------------------------
    def changelist_view(self, request, extra_context=None):
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied

        today = timezone.localdate()
        year, month = today.year, today.month
        shown = request.GET.get("month", "")
        try:
            y, m = shown.split("-")
            if 1 <= int(m) <= 12 and 2000 <= int(y) <= 2100:
                year, month = int(y), int(m)
        except ValueError:
            pass

        rules = list(PricingRule.objects.all())
        peak = [r for r in rules if r.kind == PricingRule.Kind.PEAK]
        holiday = [r for r in rules if r.kind == PricingRule.Kind.HOLIDAY]
        active_peak = [r.percent for r in peak if r.is_active]

        lift = pricing.yield_lift()
        rates, todays = pricing.base_rates(), pricing.todays_rates()
        rate_rows = [
            {"key": key, "label": label, "base": f"{rates[key]:.0f}", "today": todays[key],
             "uplift": todays[key] > Decimal(rates[key]).quantize(Decimal("1"))}
            for key, label in Room.Suite.choices
        ]

        marks = pricing.calendar_marks(year, month)
        lead = date(year, month, 1).weekday()  # Monday = 0
        lead = (lead + 1) % 7                  # the design starts the week on Sunday
        cells = [None] * lead
        for day in range(1, pycalendar.monthrange(year, month)[1] + 1):
            mark = marks.get(day, {})
            cells.append({
                "day": day, "kind": mark.get("kind", ""), "active": mark.get("active", False),
                "title": mark.get("title", ""), "today": date(year, month, day) == today,
            })
        prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
        next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)

        context = {
            **self.admin_site.each_context(request),
            "title": "Dynamic pricing",
            "opts": self.model._meta,
            "peak_rules": peak,
            "holiday_rules": holiday,
            "rules": rules,
            "any_active": any(r.is_active for r in rules),
            "lift_amount": _peso(lift["amount"]),
            "lift_percent": lift["percent"],
            "lift_bookings": lift["bookings"],
            "top_peak": max(active_peak) if active_peak else None,
            "rate_rows": rate_rows,
            "cal_month": date(year, month, 1).strftime("%B"),
            "cal_year": year,
            "cal_cells": cells,
            "cal_prev": f"{prev_y}-{prev_m:02d}",
            "cal_next": f"{next_y}-{next_m:02d}",
            "can_change": self.has_change_permission(request),
            "can_add": self.has_add_permission(request),
            **(extra_context or {}),
        }
        return TemplateResponse(request, self.change_list_template, context)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """Guests post reviews from the website; the admin can only read or remove them here."""

    list_display = ("suite", "rating", "name", "created_at")
    list_filter = ("suite", "rating")
    readonly_fields = ("reservation", "user", "suite", "name", "rating", "comment", "created_at")

    def has_add_permission(self, request):
        return False
