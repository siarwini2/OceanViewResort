# rooms/models.py
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# DEFAULT nightly rate per suite type (PHP). The real base rates are edited by the admin
# on the Pricing page (SuiteRate below); these numbers are only used until one is saved.
SUITE_RATES = {
    "deluxe": Decimal("6000"),
    "executive": Decimal("8500"),
    "premium": Decimal("14475"),
    "presidential": Decimal("20475"),
}


class Room(models.Model):
    """One physical room. Staff change its status from the staff portal."""

    class Suite(models.TextChoices):
        DELUXE = "deluxe", "Deluxe Suite"
        EXECUTIVE = "executive", "Executive Suite"
        PREMIUM = "premium", "Premium Ocean Suite"
        PRESIDENTIAL = "presidential", "Presidential Suite"

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        OCCUPIED = "occupied", "Occupied"
        MAINTENANCE = "maintenance", "Maintenance"
        CLEANING = "cleaning", "Cleaning"

    number = models.CharField(max_length=10, unique=True)
    suite = models.CharField(max_length=20, choices=Suite.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AVAILABLE)
    notes = models.CharField(max_length=200, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["number"]

    @property
    def base_rate(self):
        """The admin's base nightly rate for this suite (no peak / holiday uplift)."""
        from .pricing import base_rates

        return base_rates()[self.suite]

    @property
    def rate(self):
        """Tonight's rate for this suite, with any active peak-season / holiday rule applied."""
        from .pricing import nightly_rate

        return nightly_rate(self.suite)

    @property
    def tone(self):
        return {
            self.Status.AVAILABLE: "ok",
            self.Status.OCCUPIED: "info",
            self.Status.MAINTENANCE: "bad",
            self.Status.CLEANING: "warn",
        }.get(self.status, "muted")

    def __str__(self):
        return f"Room {self.number} ({self.get_suite_display()})"



class SuiteRate(models.Model):
    """Base nightly rate of a suite type. Edited by the admin on the Pricing page."""

    suite = models.CharField(max_length=20, choices=Room.Suite.choices, unique=True)
    base_rate = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("1"))],
        help_text="Nightly rate in PHP before any peak-season or holiday increase.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["base_rate"]

    def __str__(self):
        return f"{self.get_suite_display()} - {self.base_rate}"


def _in_year(day, year):
    try:
        return day.replace(year=year)
    except ValueError:  # Feb 29 in a non-leap year
        return day.replace(year=year, day=28)


class PricingRule(models.Model):
    """A dynamic-pricing rule: nights inside its dates cost `percent`% more than the base rate."""

    class Kind(models.TextChoices):
        PEAK = "peak", "Peak season"
        HOLIDAY = "holiday", "Holiday"

    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PEAK)
    percent = models.DecimalField(
        "increase (%)", max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("300"))],
        help_text="How much to add to the base rate, e.g. 30 for +30%.",
    )
    start_date = models.DateField()
    end_date = models.DateField(help_text="Last night the rule applies to (same as the start for one day).")
    repeat_yearly = models.BooleanField(
        default=False, help_text="Apply every year on the same dates (good for Christmas, New Year...).",
    )
    is_active = models.BooleanField(
        "dynamic active", default=True,
        help_text="Switch off to keep the rule saved without changing any prices.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_date", "name"]

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date can't be before the start date."})

    def covers(self, day):
        """True if `day` (a date) falls inside this rule, ignoring whether the rule is switched on."""
        if not self.repeat_yearly:
            return self.start_date <= day <= self.end_date
        span = timedelta(days=(self.end_date - self.start_date).days)
        for year in (day.year, day.year - 1):  # the previous year covers ranges that cross New Year
            start = _in_year(self.start_date, year)
            if start <= day <= start + span:
                return True
        return False

    def __str__(self):
        return f"{self.name} (+{self.percent.normalize():f}%)"


class Review(models.Model):
    """
    A guest's feedback on a suite. Only a guest whose stay in that suite has been checked out
    may write one, and each stay can be reviewed once. Everybody can read the reviews.
    """

    reservation = models.OneToOneField(
        "reservations.Reservation", on_delete=models.CASCADE, related_name="review",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="room_reviews",
    )
    suite = models.CharField(max_length=20, choices=Room.Suite.choices, db_index=True)
    name = models.CharField(max_length=150)  # name shown with the review, copied when it is posted
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=600)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_suite_display()} - {self.rating}/5 by {self.name}"
