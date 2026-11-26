"""
Export CSV ou JSON des données d'une boutique, depuis le serveur (archivage, transmission, retrait).

    python manage.py export_data --shop bko-centre                      # archive .zip dans ./exports
    python manage.py export_data --shop bko-centre --format json --anonymize --verify
    python manage.py export_data --verify-file exports/export-bko-centre-20261122-091200.zip

- `--anonymize` : noms, téléphones, notes libres et références de paiement ne sont pas exportés.
- `--verify` : recharge l'export dans une base indépendante et recontrôle clés étrangères et totaux.
- `--verify-file` : contrôle seulement une archive ou un fichier JSON existant.
- Le dossier de sortie doit rester PRIVÉ (jamais dans static/ ni dans un répertoire servi au public).
- Code de sortie 1 en cas d'écart. Cet export suppose un accès au serveur : il n'est pas tracé dans le
  journal d'audit (qui exige un utilisateur) ; l'export en ligne, lui, l'est.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from accounts.models import Shop
from operations.services import export_check, exports


class Command(BaseCommand):
    help = "Exporte les données d'une boutique (CSV en archive .zip, ou JSON) avec dictionnaire."

    def add_arguments(self, parser):
        parser.add_argument("--shop", help="Code d'une boutique (par défaut : toutes)")
        parser.add_argument("--format", choices=exports.FORMATS, default=exports.CSV)
        parser.add_argument("--output", default="exports", help="Dossier de sortie (privé)")
        parser.add_argument("--anonymize", action="store_true",
                            help="N'exporte pas les données personnelles")
        parser.add_argument("--verify", action="store_true",
                            help="Recharge l'export dans une base indépendante et le contrôle")
        parser.add_argument("--verify-file", help="Contrôle un export existant, sans en produire")

    def handle(self, *args, **options):
        if options["verify_file"]:
            return self._verify_file(Path(options["verify_file"]))

        shops = Shop.objects.all().order_by("code")
        if options["shop"]:
            shops = shops.filter(code=options["shop"])
            if not shops.exists():
                raise CommandError(f"Boutique inconnue : {options['shop']}")
        output = Path(options["output"])
        output.mkdir(parents=True, exist_ok=True)

        problems = 0
        for shop in shops:
            result = exports.build_export(shop, fmt=options["format"], anonymize=options["anonymize"])
            path = output / result.filename
            path.write_bytes(result.content)
            self.stdout.write(self.style.SUCCESS(
                f"[{shop.code}] {path} ({result.row_count} lignes, "
                f"{len(result.manifest['datasets'])} jeux de données"
                f"{', anonymisé' if options['anonymize'] else ''})"))
            if options["verify"]:
                problems += self._report(shop.code, export_check.verify(result.content, options["format"]))
        if problems:
            raise CommandError(f"{problems} écart(s) détecté(s) dans l'export.")

    def _verify_file(self, path):
        if not path.is_file():
            raise CommandError(f"Fichier introuvable : {path}")
        fmt = exports.JSON if path.suffix.lower() == ".json" else exports.CSV
        problems = self._report(path.name, export_check.verify(path.read_bytes(), fmt))
        if problems:
            raise CommandError(f"{problems} écart(s) détecté(s) dans l'export.")

    def _report(self, label, issues):
        if not issues:
            self.stdout.write(self.style.SUCCESS(f"[{label}] export réutilisable et cohérent"))
            return 0
        for issue in issues:
            self.stdout.write(self.style.ERROR(
                f"[{label}] {issue.check} : {issue.reference} ({issue.detail})"))
        return len(issues)
