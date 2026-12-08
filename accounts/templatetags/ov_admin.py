# accounts/templatetags/ov_admin.py
# Read-only helpers for the admin design: the numbers on the dashboard cards and
# whether Google / Facebook login is set up. Nothing here changes any data.
from django import template
from django.contrib.auth import get_user_model
from django.utils import timezone

register = template.Library()


@register.simple_tag
def ov_stats():
    """Real account numbers for the dashboard cards."""
    User = get_user_model()
    today = timezone.localdate()
    total = User.objects.count()
    active = User.objects.filter(is_active=True).count()
    return {
        "total": total,
        "active": active,
        "active_pct": round(active * 100 / total) if total else 0,
        "guests": User.objects.filter(role="guest").count(),
        "staff": User.objects.filter(role__in=["staff", "admin"]).count(),
        "today": User.objects.filter(last_login__date=today).count(),
        "today_date": today,
    }


@register.simple_tag
def ov_social_status():
    """True for each provider that has a 'Social application' saved in the admin."""
    status = {"google": False, "facebook": False}
    try:
        from allauth.socialaccount.models import SocialApp

        for provider in SocialApp.objects.values_list("provider", flat=True):
            if provider in status:
                status[provider] = True
    except Exception:  # never let a status badge break an admin page
        pass
    return status
