# rooms/pricing.py
#
# The one place that decides what a night costs.
#
#   price of a night = base rate of the suite  +  the biggest active rule that covers that night
#
# * Base rates are edited by the admin on the Pricing page (SuiteRate). Until one is saved,
#   the defaults in rooms.models.SUITE_RATES are used.
# * Rules (PricingRule) are peak-season / holiday increases. Only rules that are switched on
#   ("Dynamic active") count. If two rules cover the same night, the larger one wins - they
#   are NOT added together, so a holiday inside a peak season can never double-charge a guest.
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from .models import SUITE_RATES, PricingRule, Room, SuiteRate

PESO = Decimal("1")  # nightly prices are whole pesos
CENT = Decimal("0.01")

# Charges added on top of the room charge. They are shown on the booking receipt:
#   room charge + service charge (10% of the room charge) = subtotal
#   subtotal + VAT (12% of the subtotal)                  = total amount due
# Set a percent to 0 to switch that line off.
SERVICE_CHARGE_PERCENT = Decimal("10")
VAT_PERCENT = Decimal("12")


def charges(room_charge):
    """Break a room charge into the lines printed on the receipt."""
    room = Decimal(room_charge).quantize(CENT, rounding=ROUND_HALF_UP)
    service = (room * SERVICE_CHARGE_PERCENT / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    subtotal = room + service
    vat = (subtotal * VAT_PERCENT / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    return {
        "room": room, "service": service, "subtotal": subtotal, "vat": vat, "total": subtotal + vat,
        "service_percent": SERVICE_CHARGE_PERCENT, "vat_percent": VAT_PERCENT,
    }


def base_rates():
    """{suite: Decimal} - saved base rates, falling back to the defaults."""
    rates = dict(SUITE_RATES)
    for suite, rate in SuiteRate.objects.values_list("suite", "base_rate"):
        if suite in rates:
            rates[suite] = rate
    return rates


def active_rules():
    return list(PricingRule.objects.filter(is_active=True))


def best_rule(day, rules):
    """The active rule with the biggest increase that covers `day`, or None."""
    hits = [rule for rule in rules if rule.covers(day)]
    return max(hits, key=lambda rule: rule.percent) if hits else None


def apply_percent(base, percent):
    return (Decimal(base) * (Decimal(100) + Decimal(percent)) / Decimal(100)).quantize(PESO, rounding=ROUND_HALF_UP)


def nightly_rate(suite, day=None, rates=None, rules=None):
    """Price of one night in `suite` on `day` (today by default)."""
    day = day or timezone.localdate()
    rates = rates if rates is not None else base_rates()
    rules = rules if rules is not None else active_rules()
    rule = best_rule(day, rules)
    base = rates[suite]
    return apply_percent(base, rule.percent) if rule else Decimal(base).quantize(PESO, rounding=ROUND_HALF_UP)


def todays_rates(day=None):
    """{suite: nightly price today} for every suite, using only two queries."""
    rates, rules = base_rates(), active_rules()
    return {suite: nightly_rate(suite, day, rates, rules) for suite in rates}


def stay_quote(suite, check_in, check_out):
    """
    Price a whole stay, night by night.
    Returns {"nights", "total", "base_total", "extra", "average"}.
    Check-out day is not a night. A same-day or reversed stay counts as one night,
    the same way Reservation.nights does.
    """
    nights = max((check_out - check_in).days, 1)
    rates, rules = base_rates(), active_rules()
    base = Decimal(rates[suite]).quantize(PESO, rounding=ROUND_HALF_UP)
    total = Decimal("0")
    for n in range(nights):
        total += nightly_rate(suite, check_in + timedelta(days=n), rates, rules)
    base_total = base * nights
    return {
        "nights": nights,
        "total": total,
        "base_total": base_total,
        "extra": total - base_total,
        "average": (total / nights).quantize(Decimal("0.01")),
    }


def client_payload():
    """
    What the booking form in the browser needs to price a stay exactly like the server does.
    Rendered with {{ pricing|json_script:"ov-pricing" }}; rooms.js reads it.
    """
    rates = base_rates()
    names = dict(Room.Suite.choices)
    return {
        "today": timezone.localdate().isoformat(),
        "service_percent": float(SERVICE_CHARGE_PERCENT),
        "vat_percent": float(VAT_PERCENT),
        "base": {names[suite]: float(rate) for suite, rate in rates.items()},
        "rules": [
            {
                "start": rule.start_date.isoformat(),
                "end": rule.end_date.isoformat(),
                "percent": float(rule.percent),
                "yearly": rule.repeat_yearly,
                "name": rule.name,
            }
            for rule in active_rules()
        ],
    }


# ---------------------------------------------------------------------------
# numbers for the admin Pricing page
# ---------------------------------------------------------------------------
def yield_lift():
    """
    Extra money dynamic pricing has added to bookings.
    Counts every reservation that was priced with a snapshot (not rejected / cancelled):
    lift = what the guest is charged - what the same stay costs at base rates.
    """
    from reservations.models import Reservation  # imported here: reservations imports rooms

    rows = Reservation.objects.exclude(
        status__in=(Reservation.Status.REJECTED, Reservation.Status.CANCELLED)
    ).exclude(total_amount__isnull=True).exclude(base_amount__isnull=True)

    lift = Decimal("0")
    base_sum = Decimal("0")
    count = 0
    for total, base in rows.values_list("total_amount", "base_amount"):
        base_sum += base
        if total > base:
            lift += total - base
            count += 1
    pct = (lift * 100 / base_sum).quantize(Decimal("0.1")) if base_sum else Decimal("0")
    return {"amount": lift, "percent": pct, "bookings": count}


def calendar_marks(year, month):
    """{day_number: "holiday" | "peak"} for one month, using every rule (on or off) so staff can see what is planned.
    Active rules win over inactive ones and holidays are drawn over peak seasons, as in the design."""
    rules = list(PricingRule.objects.all())
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    marks = {}
    for n in range((nxt - first).days):
        day = first + timedelta(days=n)
        hits = [r for r in rules if r.covers(day)]
        if not hits:
            continue
        hits.sort(key=lambda r: (not r.is_active, r.kind != PricingRule.Kind.HOLIDAY))
        top = hits[0]
        marks[day.day] = {"kind": top.kind, "active": top.is_active, "title": top.name}
    return marks
