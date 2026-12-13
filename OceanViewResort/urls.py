from django.contrib import admin
from django.http import Http404
from django.urls import include, path


def password_change_disabled(request, *args, **kwargs):
    # The admin account is seeded (seed_admin), so the admin's own
    # "Change password" pages are switched off.
    raise Http404


urlpatterns = [
    # These must stay above the admin include so they win over Django's own routes.
    path("manage-oceanview/password_change/", password_change_disabled),
    path("manage-oceanview/password_change/done/", password_change_disabled),
    path("manage-oceanview/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("dashboard/", include("accounts.urls")),
    path("", include("pages.urls")),
    path("rooms/", include("rooms.urls")),
    path("staff/", include("reservations.urls")),
]
