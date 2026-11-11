from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .throttling import lockout_remaining


class ThrottledAuthenticationForm(AuthenticationForm):
    """Formulaire de connexion : message unique pour toute erreur, blocage après trop d'échecs."""

    username = forms.CharField(
        label="Identifiant",
        widget=forms.TextInput(
            attrs={
                "autofocus": True,
                "autocomplete": "username",
                "autocapitalize": "none",
                "class": "form-control form-control-lg",
            }
        ),
    )
    password = forms.CharField(
        label="Mot de passe",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "class": "form-control form-control-lg"}
        ),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        # Même message pour un identifiant inconnu, un mauvais mot de passe ou un compte
        # désactivé : on ne révèle pas quels comptes existent.
        "invalid_login": "Identifiant ou mot de passe incorrect.",
        "inactive": "Identifiant ou mot de passe incorrect.",
        "locked": "Trop de tentatives échouées. Réessayez dans %(minutes)d minute(s).",
    }

    def clean(self):
        username = self.cleaned_data.get("username")
        remaining = lockout_remaining(username)
        if remaining is not None:
            minutes = max(1, int(remaining.total_seconds() // 60) + 1)
            raise forms.ValidationError(
                self.error_messages["locked"], code="locked", params={"minutes": minutes}
            )
        return super().clean()
