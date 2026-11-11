"""Administration technique (réservée aux comptes « staff »). Le gérant n'y a pas accès."""
from django.contrib import admin

from .models import LoginAttempt, Membership, Shop


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "active", "created_at")
    list_filter = ("active",)
    search_fields = ("code", "name")


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "shop", "role", "active", "updated_at")
    list_filter = ("shop", "role", "active")
    search_fields = ("user__username", "user__first_name", "user__last_name")
    autocomplete_fields = ("shop",)


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    """Lecture seule : l'historique de connexion ne se modifie pas."""

    list_display = ("created_at", "username", "success", "ip")
    list_filter = ("success",)
    search_fields = ("username",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# Register your models here.
