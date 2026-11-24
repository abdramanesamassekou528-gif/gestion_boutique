"""
Contrôle de rapprochement des retours : quantités, stock, avoirs et état des ventes.

    python manage.py check_returns                 # toutes les boutiques
    python manage.py check_returns --shop bko-centre

Code de sortie 0 : tout est cohérent. Code de sortie 1 : au moins un écart (à traiter avant toute
reprise d'activité, voir docs/exploitation/guide-exploitation.md).
"""
from django.core.management.base import BaseCommand, CommandError

from accounts.models import Shop
from operations.services.returns import reconcile_returns


class Command(BaseCommand):
    help = "Rapproche les retours, le stock, les avoirs et l'état des ventes."

    def add_arguments(self, parser):
        parser.add_argument("--shop", help="Code d'une boutique (par défaut : toutes)")

    def handle(self, *args, **options):
        shops = Shop.objects.all()
        if options["shop"]:
            shops = shops.filter(code=options["shop"])
            if not shops.exists():
                raise CommandError(f"Boutique inconnue : {options['shop']}")

        total = 0
        for shop in shops:
            issues = reconcile_returns(shop)
            if not issues:
                self.stdout.write(self.style.SUCCESS(f"[{shop.code}] retours cohérents"))
                continue
            total += len(issues)
            for issue in issues:
                self.stdout.write(self.style.ERROR(
                    f"[{shop.code}] {issue.reference} : {issue.reason} "
                    f"(attendu {issue.expected}, constaté {issue.actual})"
                ))
        if total:
            raise CommandError(f"{total} écart(s) de retours détecté(s).")
