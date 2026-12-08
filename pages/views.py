from django.shortcuts import render, redirect


def start(request):
    if request.user.is_authenticated:
        return redirect("pages:home")
    return redirect("account_login")


def home(request):
    return render(request, "home.html")


def welcome(request):
    return render(request, "welcome.html")


def amenities(request):
    return render(request, "amenities.html")


def special_rates(request):
    return render(request, "special_rates.html")


def location(request):
    return render(request, "location.html")


def gallery(request):
    return render(request, "gallery.html")


