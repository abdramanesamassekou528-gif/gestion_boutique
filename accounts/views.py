"""Connexion, déconnexion (en POST uniquement) et page d'accueil selon le rôle."""
from django.contrib.auth.views import LoginView
from django.shortcuts import render

from .forms import ThrottledAuthenticationForm
from .navigation import tiles_for
from .permissions import Action, require_action


class BoutiqueLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = ThrottledAuthenticationForm
    redirect_authenticated_user = True


@require_action(Action.DASHBOARD_VIEW)
def home(request):
    return render(request, "accounts/home.html", {"tiles": tiles_for(request.membership)})


# Create your views here.
