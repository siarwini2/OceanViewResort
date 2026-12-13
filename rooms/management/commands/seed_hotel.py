# rooms/management/commands/seed_hotel.py
#
#   python manage.py seed_hotel            -> creates the 20 rooms (safe to run again)
#   python manage.py seed_hotel --demo     -> also adds sample reservations and payments
#                                             (only when there are no reservations yet)
#                                          and the sample pricing rules (only when there are none)
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from reservations.models import Payment, Reservation
from rooms.models import PricingRule, Room

ROOMS = {
    "deluxe": ["100","101", "102", "103", "104", "105", "106", "107", "108"],
    "executive": ["200", "201", "202", "203", "204", "205", "206"],
    "premium": ["300", "301", "302", "303", "304"],
    "presidential": ["400", "401", "402"],
}

R, P = Reservation.Status, Payment


class Command(BaseCommand):
    help = "Create the rooms (and optionally demo reservations) for the staff portal."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="also create sample reservations and payments")

    def handle(self, *args, **options):
        created = 0
        for suite, numbers in ROOMS.items():
            for number in numbers:
                _, new = Room.objects.get_or_create(number=number, defaults={"suite": suite})
                created += new
        self.stdout.write(self.style.SUCCESS(f"Rooms ready ({created} new, {Room.objects.count()} total)."))

        if options["demo"]:
            self._pricing_rules()
            if Reservation.objects.exists():
                self.stdout.write("Reservations already exist - demo data skipped.")
            else:
                self._demo()
                self.stdout.write(self.style.SUCCESS("Demo reservations and payments added."))

    # ------------------------------------------------------------------
    def _pricing_rules(self):
        """Sample rules like the admin Pricing design. Holidays start switched off."""
        if PricingRule.objects.exists():
            return
        year = timezone.localdate().year
        d = lambda m, day: date(year, m, day)  # noqa: E731
        K = PricingRule.Kind
        for name, kind, pct, start, end, active in [
            ("Christmas peak", K.PEAK, "30", d(12, 25), d(12, 25), True),
            ("New Year peak", K.PEAK, "25", d(12, 30), d(12, 31), True),
            ("Immaculate Conception", K.HOLIDAY, "12", d(12, 8), d(12, 8), False),
            ("Christmas Eve", K.HOLIDAY, "16", d(12, 24), d(12, 24), False),
        ]:
            PricingRule.objects.create(name=name, kind=kind, percent=Decimal(pct), start_date=start,
                                       end_date=end, repeat_yearly=True, is_active=active)
        self.stdout.write(self.style.SUCCESS("Sample pricing rules added."))

    def _demo(self):
        today = timezone.localdate()
        d = lambda n: today + timedelta(days=n)  # noqa: E731

        def booking(name, suite, start, end, status, guests=2, room=None, email="", phone="", requests=""):
            r = Reservation.objects.create(
                guest_name=name, guest_email=email or f"{name.split()[0].lower()}@example.com",
                guest_phone=phone or "0917 555 0100", suite=suite, check_in=d(start), check_out=d(end),
                guests=guests, status=status, special_requests=requests,
            )
            if room:
                r.room = Room.objects.get(number=room)
                r.checked_in_at = timezone.now()
                r.save()
            return r

        def pay(res, method, amount, status=P.Status.VERIFIED, ref=""):
            Payment.objects.create(
                reservation=res, method=method, amount=Decimal(amount), reference=ref, status=status,
                verified_at=timezone.now() if status == P.Status.VERIFIED else None,
            )

        # pending bookings
        a = booking("Maria Santos", "deluxe", 0, 2, R.PENDING, 2, requests="Late arrival, around 9 PM.")
        pay(a, P.Method.GCASH, "6000", P.Status.PENDING, "GC-4471829305")
        b = booking("John Reyes", "executive", 3, 6, R.PENDING, 4)
        pay(b, P.Method.MAYA, "8500", P.Status.PENDING, "MY-882013774")
        booking("Angela Cruz", "premium", 7, 9, R.PENDING, 2, requests="Anniversary - flowers if possible.")

        # confirmed, arriving today
        c = booking("Paolo Dizon", "deluxe", 0, 3, R.CONFIRMED, 3)
        pay(c, P.Method.GCASH, c.total, ref="GC-1190284411")   # paid in full
        e = booking("Katrina Lim", "executive", 0, 2, R.CONFIRMED, 2)
        pay(e, P.Method.CASH, "8000")

        # in house
        f = booking("Daniel Garcia", "deluxe", -2, 0, R.CHECKED_IN, 2, room="102")
        pay(f, P.Method.CARD, f.total)   # paid in full
        g = booking("Rhea Villanueva", "premium", -1, 2, R.CHECKED_IN, 3, room="301")
        pay(g, P.Method.MAYA, "20000", ref="MY-554109822")
        h = booking("Samuel Tan", "executive", -3, 1, R.CHECKED_IN, 2, room="203")
        pay(h, P.Method.CASH, "17000")
        Room.objects.filter(number__in=["102", "301", "203"]).update(status=Room.Status.OCCUPIED)

        # past / closed
        i = booking("Bea Navarro", "deluxe", -5, -2, R.CHECKED_OUT, 2, room="103")
        pay(i, P.Method.GCASH, i.total, ref="GC-0098123344")   # paid in full
        booking("Mark Aquino", "executive", 2, 4, R.CANCELLED, 2)
        booking("Liza Ramos", "deluxe", 1, 2, R.REJECTED, 5)

        Room.objects.filter(number="103").update(status=Room.Status.CLEANING)
        Room.objects.filter(number="104").update(status=Room.Status.MAINTENANCE, notes="Aircon repair")
