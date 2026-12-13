# reservations/models.py
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from rooms.models import Room
from rooms.pricing import base_rates, charges, stay_quote


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        CHECKED_IN = "checked_in", "Checked in"
        CHECKED_OUT = "checked_out", "Checked out"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"   # online booking whose payment was not verified before the hold ran out

    code = models.CharField(max_length=12, unique=True, null=True, blank=True, editable=False)
    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="reservations",
    )
    # copied onto the reservation so walk-ins (no account) and old bookings still read fine
    guest_name = models.CharField(max_length=150)
    guest_email = models.EmailField(blank=True)
    guest_phone = models.CharField(max_length=30, blank=True)

    suite = models.CharField(max_length=20, choices=Room.Suite.choices)
    room = models.ForeignKey(Room, null=True, blank=True, on_delete=models.SET_NULL, related_name="reservations")
    check_in = models.DateField()
    check_out = models.DateField()
    guests = models.PositiveSmallIntegerField(default=1)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    special_requests = models.TextField(blank=True)
    staff_note = models.CharField(max_length=255, blank=True)  # reason for reject / cancel

    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    # Price locked in when the booking is made, so later rule / rate changes never alter it.
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, editable=False)
    base_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, editable=False)

    # What the guest typed in the online booking form that has no column of its own
    # (address, arrival / departure times, breakfast and dinner, payment details). Used by the receipt.
    booking_details = models.JSONField(default=dict, blank=True, editable=False)

    # Online bookings start as "pending" and keep their room only until this moment. If staff have not
    # verified the payment by then, reservations.holds turns the booking into "expired" and the room goes
    # back on sale. Empty = no time limit (walk-ins, older bookings, anything staff already confirmed).
    hold_expires_at = models.DateTimeField(null=True, blank=True, editable=False, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        # Lock the price in once, when the booking is created. Older bookings (no snapshot)
        # and later saves (confirm, check-in...) never get re-priced.
        if self._state.adding and self.total_amount is None and self.suite and self.check_in and self.check_out:
            quote = stay_quote(self.suite, self.check_in, self.check_out)
            self.total_amount = quote["total"]
            self.base_amount = quote["base_total"]
        super().save(*args, **kwargs)
        if not self.code:
            self.code = f"OV-{self.pk:05d}"
            super().save(update_fields=["code"])

    # ---- money --------------------------------------------------------------------
    @property
    def nights(self):
        return max((self.check_out - self.check_in).days, 1)

    @property
    def rate(self):
        """Average price per night (nights inside a peak season / holiday cost more)."""
        if self.total_amount is not None:
            return (self.total_amount / self.nights).quantize(Decimal("0.01"))
        return base_rates()[self.suite]

    @property
    def room_charge(self):
        """The rooms only: every night of the stay added up, before service charge and VAT."""
        if self.total_amount is not None:
            return self.total_amount
        return base_rates()[self.suite] * self.nights

    @property
    def has_tax(self):
        """Bookings made after the receipt change carry a service charge and VAT; older ones are room-only."""
        return self.total_amount is not None

    @property
    def charges(self):
        return charges(self.room_charge)

    @property
    def total(self):
        """Total amount due: room charge + service charge + VAT (just the room charge for older bookings)."""
        return self.charges["total"] if self.has_tax else self.room_charge

    @property
    def dynamic_extra(self):
        """How much of the total comes from peak-season / holiday pricing."""
        if self.total_amount is None or self.base_amount is None:
            return Decimal("0")
        return max(self.total_amount - self.base_amount, Decimal("0"))

    @property
    def amount_paid(self):
        # .all() uses the prefetch cache when the view prefetched "payments"
        return sum(
            (p.amount for p in self.payments.all() if p.status == Payment.Status.VERIFIED),
            Decimal("0"),
        )

    @property
    def amount_pending(self):
        return sum(
            (p.amount for p in self.payments.all() if p.status == Payment.Status.PENDING),
            Decimal("0"),
        )

    @property
    def balance(self):
        return max(self.total - self.amount_paid, Decimal("0"))

    @property
    def payment_label(self):
        paid = self.amount_paid
        if paid >= self.total:
            return "Paid"
        if paid > 0:
            return "Partial"
        return "Unpaid"

    @property
    def payment_tone(self):
        return {"Paid": "ok", "Partial": "warn", "Unpaid": "bad"}[self.payment_label]

    # ---- payment hold ---------------------------------------------------------------
    @property
    def hold_expired(self):
        """A pending booking whose hold has run out (the sweep may not have flipped it to 'expired' yet)."""
        return (
            self.status == self.Status.PENDING
            and self.hold_expires_at is not None
            and self.hold_expires_at <= timezone.now()
        )

    @property
    def on_hold(self):
        """A pending booking that is still holding its room while it waits for payment verification."""
        return (
            self.status == self.Status.PENDING
            and self.hold_expires_at is not None
            and self.hold_expires_at > timezone.now()
        )

    @property
    def hold_minutes_left(self):
        if not self.on_hold:
            return 0
        return max(int((self.hold_expires_at - timezone.now()).total_seconds() // 60), 0)

    # ---- what staff may do ----------------------------------------------------------
    @property
    def can_confirm(self):
        return self.status == self.Status.PENDING

    @property
    def can_reject(self):
        return self.status == self.Status.PENDING

    @property
    def can_cancel(self):
        return self.status in (self.Status.PENDING, self.Status.CONFIRMED)

    @property
    def can_check_in(self):
        return self.status == self.Status.CONFIRMED

    @property
    def can_check_out(self):
        return self.status == self.Status.CHECKED_IN

    @property
    def tone(self):
        return {
            self.Status.PENDING: "warn",
            self.Status.CONFIRMED: "info",
            self.Status.CHECKED_IN: "ok",
            self.Status.CHECKED_OUT: "muted",
            self.Status.REJECTED: "bad",
            self.Status.CANCELLED: "bad",
            self.Status.EXPIRED: "muted",
        }.get(self.status, "muted")

    def __str__(self):
        return f"{self.code} - {self.guest_name}"


class Payment(models.Model):
    class Method(models.TextChoices):
        GCASH = "gcash", "GCash"
        MAYA = "maya", "Maya"
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        BANK = "bank", "Bank transfer"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    EWALLETS = (Method.GCASH, Method.MAYA)

    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=10, choices=Method.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reference = models.CharField(max_length=60, blank=True)  # GCash / Maya reference number
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    note = models.CharField(max_length=255, blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_ewallet(self):
        return self.method in self.EWALLETS

    @property
    def tone(self):
        return {
            self.Status.PENDING: "warn",
            self.Status.VERIFIED: "ok",
            self.Status.REJECTED: "bad",
        }.get(self.status, "muted")

    def __str__(self):
        return f"{self.reservation.code} - {self.get_method_display()} {self.amount}"
