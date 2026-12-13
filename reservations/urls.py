# reservations/urls.py  (the staff portal, mounted at /staff/)
from django.urls import path

from . import views

app_name = "staff"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("live/", views.live, name="live"),

    path("reservations/", views.reservation_list, name="reservations"),
    path("reservations/<int:pk>/", views.reservation_detail, name="reservation_detail"),
    path("reservations/<int:pk>/confirm/", views.reservation_confirm, name="reservation_confirm"),
    path("reservations/<int:pk>/reject/", views.reservation_reject, name="reservation_reject"),
    path("reservations/<int:pk>/cancel/", views.reservation_cancel, name="reservation_cancel"),
    path("reservations/<int:pk>/check-in/", views.reservation_check_in, name="reservation_check_in"),
    path("reservations/<int:pk>/check-out/", views.reservation_check_out, name="reservation_check_out"),

    path("front-desk/", views.front_desk, name="front_desk"),

    path("rooms/", views.room_list, name="rooms"),
    path("rooms/<int:pk>/status/", views.room_status, name="room_status"),

    path("payments/", views.payment_list, name="payments"),
    path("payments/monitor/", views.payment_monitor, name="payment_monitor"),
    path("payments/monitor/export/", views.payment_monitor_export, name="payment_monitor_export"),
    path("payments/record/", views.payment_record, name="payment_record"),
    path("payments/<int:pk>/verify/", views.payment_verify, name="payment_verify"),
    path("payments/<int:pk>/reject/", views.payment_reject, name="payment_reject"),
]
