from django.contrib.auth.views import LogoutView
from django.urls import path

from . import api, views

urlpatterns = [
    path("", views.home, name="home"),
    path("connexion/", views.BoutiqueLoginView.as_view(), name="login"),
    path("deconnexion/", LogoutView.as_view(), name="logout"),
    path("api/me", api.me, name="api-me"),
]