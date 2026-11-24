from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Comptes et droits"

    def ready(self):
        from . import signals  # noqa: F401  (branche les journaux de connexion)
