from django.urls import path
from . import views

app_name = "pages"

urlpatterns = [
    path("", views.start, name="start"),
    path("home/", views.home, name="home"),
    path("welcome/", views.welcome, name="welcome"),
    path("amenities/", views.amenities, name="amenities"),
    path("special-rates/", views.special_rates, name="special_rates"),
    path("special-rates/review/", views.rate_review_list, name="rate_review_list"),
    path("special-rates/review/<int:pk>/", views.rate_review_detail, name="rate_review_detail"),
    path("special-rates/review/<int:pk>/decide/", views.rate_review_decide, name="rate_review_decide"),
    path("special-rates/review/proof/<int:pk>/", views.rate_proof, name="rate_proof"),
    path("location/", views.location, name="location"),
    path("gallery/", views.gallery, name="gallery"),
]
