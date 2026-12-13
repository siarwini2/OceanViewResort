from django.conf import settings
from django.db import models


class RateRequest(models.Model):
    """A guest's Special Rates form, waiting for the staff to check it."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for staff"
        VALID = "valid", "Looks valid"
        INVALID = "invalid", "Not valid"

    guest = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rate_requests")
    rates = models.JSONField(default=list)        # labels, e.g. ["Senior Rate", "Promotion code"]
    details = models.JSONField(default=dict)      # field name -> what the guest typed (already validated)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    staff_note = models.TextField(blank=True)     # why it was marked not valid
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # The online check does NOT replace the real thing: the original proof is still shown at check-in.
    proof_seen_at_checkin = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.pk} {', '.join(self.rates)} - {self.guest} ({self.get_status_display()})"


class RateProof(models.Model):
    """An ID or card the guest uploaded. Kept in the database so no media settings are needed."""

    request = models.ForeignKey(RateRequest, on_delete=models.CASCADE, related_name="proofs")
    field = models.CharField(max_length=40)
    label = models.CharField(max_length=80)
    filename = models.CharField(max_length=200)
    content_type = models.CharField(max_length=40)
    data = models.BinaryField()

    def __str__(self):
        return f"{self.label} ({self.filename})"
