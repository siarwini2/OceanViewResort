# rooms/urls.py
from django.urls import path

from . import views

# No app_name on purpose: rooms.html links to this page with {% url 'rooms' %}.
urlpatterns = [
    path("", views.rooms, name="rooms"),
    path("availability/", views.room_availability, name="room_availability"),
    path("book/", views.book_room, name="book_room"),
    path("reviews/<str:suite>/", views.suite_reviews, name="suite_reviews"),
]
