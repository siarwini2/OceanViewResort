# accounts/models.py
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q


class User(AbstractUser):
    class Role(models.TextChoices):
        GUEST = "guest", "Guest"
        STAFF = "staff", "Staff"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.GUEST)
    phone = models.CharField(max_length=20, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    middle_name = models.CharField(max_length=150, blank=True)
    points = models.PositiveIntegerField(default=0)
    photo = models.TextField(blank=True)  # small JPEG stored as a data URL (no media settings needed)

    # (minimum points, tier name) - highest first. Adjust to your real loyalty rules.
    MEMBERSHIP_TIERS = ((5000, "Platinum"), (2000, "Gold"), (500, "Silver"), (0, "Standard"))

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["role"],
                condition=Q(role="admin"),
                name="only_one_admin",
            )
        ]
        # custom permissions; the role groups (see roles.py) receive them
        permissions = [
            ("access_staff_dashboard", "Can access the staff dashboard"),
            ("access_user_dashboard", "Can access the user dashboard"),
        ]

    @property
    def is_hotel_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_hotel_staff(self):
        return self.role in (self.Role.STAFF, self.Role.ADMIN)

    @property
    def membership(self):
        return next(name for floor, name in self.MEMBERSHIP_TIERS if self.points >= floor)

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    def save(self, *args, **kwargs):
        # role is the source of truth; only the admin gets Django's admin flags
        if self.role == self.Role.ADMIN:
            self.is_staff = True
            self.is_superuser = True
        else:
            self.is_staff = False
            self.is_superuser = False
        super().save(*args, **kwargs)
        self._mark_email_verified()
        self._sync_role_group()

    def _mark_email_verified(self):
        # staff/admin are created by the admin, so their email is trusted
        if not (self.is_hotel_staff and self.email):
            return
        from allauth.account.models import EmailAddress

        EmailAddress.objects.filter(user=self).exclude(email__iexact=self.email).update(primary=False)
        EmailAddress.objects.update_or_create(
            user=self, email=self.email,
            defaults={"verified": True, "primary": True},
        )

    def _sync_role_group(self):
        # keep Django's Group membership in line with the role
        from django.contrib.auth.models import Group
        from .roles import ROLE_GROUPS

        group_name = {self.Role.STAFF: "Staff", self.Role.GUEST: "Guest"}.get(self.role)
        self.groups.remove(*Group.objects.filter(name__in=ROLE_GROUPS.keys()))
        if group_name:
            group, _ = Group.objects.get_or_create(name=group_name)
            self.groups.add(group)

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"
