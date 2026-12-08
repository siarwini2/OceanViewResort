from django.urls import path
from . import otp

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.dashboard_redirect, name="dashboard"),
    path("staff/", views.StaffDashboardView.as_view(), name="staff_dashboard"),
    path("user/", views.UserDashboardView.as_view(), name="user_dashboard"),
    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("profile/history/", views.profile_history, name="profile_history"),
    path("profile/reset-password/", views.profile_reset_password, name="profile_reset_password"),
    path("verify/", otp.verify_otp, name="verify_otp"),
    path("verify/resend/", otp.resend_otp, name="resend_otp"),
]
