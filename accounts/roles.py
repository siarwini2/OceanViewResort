# accounts/roles.py
from django.contrib.auth.models import Group, Permission

# Group name -> permissions it grants. The admin is a superuser, so has everything.
ROLE_GROUPS = {
    "Staff": ["access_staff_dashboard"],
    "Guest": ["access_user_dashboard"],
    "Admin": ["access_admin_dashboard"]
}


def ensure_role_groups():
    for name, codenames in ROLE_GROUPS.items():
        group, _ = Group.objects.get_or_create(name=name)
        perms = Permission.objects.filter(
            content_type__app_label="accounts", codename__in=codenames
        )
        group.permissions.set(perms)
