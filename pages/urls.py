from django.urls import path
from . import views

app_name = "pages"

urlpatterns = [
    path("", views.start, name="start"),
    path("home/", views.home, name="home"),
    path("welcome/", views.welcome, name="welcome"),
    path("amenities/", views.amenities, name="amenities"),
    path("special-rates/", views.special_rates, name="special_rates"),
    path("location/", views.location, name="location"),
    path("gallery/", views.gallery, name="gallery"),
]
