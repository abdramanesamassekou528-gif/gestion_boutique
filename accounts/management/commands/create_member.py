"""
Crée (ou met à jour) un utilisateur et son rôle dans une boutique.

Exemple :
    python manage.py create_member --shop bko-centre --shop-name "Boutique Centre" \
        --username fanta --role GERANT --first-name Fanta --last-name Dembélé

Le mot de passe est demandé en saisie masquée. L'option --password existe pour les scripts
de test, mais elle laisse le mot de passe dans l'historique du terminal : évitez-la.
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Membership, Role, Shop


class Command(BaseCommand):
    help = "Crée ou met à jour un utilisateur et son rôle dans une boutique."

    def add_arguments(self, parser):
        parser.add_argument("--shop", required=True, help="Code de la boutique (ex. bko-centre)")
        parser.add_argument(
            "--shop-name", help="Nom de la boutique, pour la créer si elle n'existe pas"
        )
        parser.add_argument("--username", required=True)
        parser.add_argument("--role", required=True, choices=Role.values)
        parser.add_argument("--first-name", default="")
        parser.add_argument("--last-name", default="")
        parser.add_argument("--password", help="Déconseillé : sera visible dans l'historique")

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        shop = self._get_or_create_shop(options)
        user = User.objects.filter(username=options["username"]).first()

        if user is None:
            password = options["password"] or self._ask_password()
            self._validate(password, options)
            user = User.objects.create_user(
                username=options["username"],
                password=password,
                first_name=options["first_name"],
                last_name=options["last_name"],
            )
            self.stdout.write(f"Utilisateur créé : {user.username}")
        else:
            self.stdout.write(f"Utilisateur existant conservé : {user.username}")

        autre_profil = (
            Membership.objects.filter(user=user, active=True)
            .exclude(shop=shop)
            .select_related("shop")
            .first()
        )
        if autre_profil is not None:
            raise CommandError(
                f"{user.username} a déjà un profil actif dans la boutique "
                f"« {autre_profil.shop.code} ». Désactivez-le d'abord."
            )

        membership, created = Membership.objects.update_or_create(
            user=user, shop=shop, defaults={"role": options["role"], "active": True}
        )
        action = "créé" if created else "mis à jour"
        self.stdout.write(self.style.SUCCESS(f"Profil {action} : {membership}"))

    def _get_or_create_shop(self, options):
        shop = Shop.objects.filter(code=options["shop"]).first()
        if shop is not None:
            return shop
        if not options["shop_name"]:
            raise CommandError(
                f"La boutique « {options['shop']} » n'existe pas. "
                "Ajoutez --shop-name pour la créer."
            )
        shop = Shop.objects.create(code=options["shop"], name=options["shop_name"])
        self.stdout.write(f"Boutique créée : {shop.name}")
        return shop

    def _ask_password(self):
        first = getpass("Mot de passe : ")
        if first != getpass("Confirmer le mot de passe : "):
            raise CommandError("Les deux mots de passe sont différents.")
        return first

    def _validate(self, password, options):
        User = get_user_model()
        candidate = User(
            username=options["username"],
            first_name=options["first_name"],
            last_name=options["last_name"],
        )
        try:
            validate_password(password, candidate)
        except ValidationError as error:
            raise CommandError("Mot de passe refusé : " + " ".join(error.messages)) from error
