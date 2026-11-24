"""
Contrôle les gabarits HTML et, avec --fix, répare ceux qu'un formateur de code a abîmés.

    python manage.py check_templates          # liste les problèmes
    python manage.py check_templates --fix    # les répare
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from operations import templatecheck


class Command(BaseCommand):
    help = "Contrôle (et avec --fix répare) les gabarits abîmés par un formateur de code."

    def add_arguments(self, parser):
        parser.add_argument("--fix", action="store_true", help="Répare les gabarits abîmés.")

    def handle(self, *args, **options):
        base = settings.BASE_DIR
        files = templatecheck.find_templates(base)
        self.stdout.write(f"{len(files)} gabarit(s) contrôlé(s).")

        damaged = {}
        for path in files:
            try:
                found = templatecheck.scan(templatecheck.read(path))
            except UnicodeDecodeError:
                found = [(1, "encodage invalide : enregistrez le fichier en UTF-8")]
            if found:
                damaged[path] = found

        for path, found in damaged.items():
            self.stdout.write(self.style.WARNING(f"\n{path.relative_to(base)}"))
            for line, message in found:
                self.stdout.write(f"  ligne {line} : {message}")

        if damaged and options["fix"]:
            for path in damaged:
                text = templatecheck.read(path)
                path.write_text(templatecheck.repair(text), encoding="utf-8", newline="\n")
            self.stdout.write(self.style.SUCCESS(f"\n{len(damaged)} fichier(s) réparé(s)."))

        remaining = []
        if options["fix"]:
            remaining = [path for path in files if templatecheck.scan(templatecheck.read(path))]
            for path in remaining:
                self.stdout.write(self.style.ERROR(
                    f"\n{path.relative_to(base)} : à corriger à la main (balise non fermée ?)"
                ))
        errors = templatecheck.compile_errors(files)
        for path, message in errors:
            self.stdout.write(self.style.ERROR(f"\n{path.relative_to(base)} : {message}"))

        if errors or remaining or (damaged and not options["fix"]):
            hint = "" if options["fix"] else " Relancez avec --fix."
            raise CommandError(f"Des gabarits sont abîmés.{hint}")
        self.stdout.write(self.style.SUCCESS("Tous les gabarits sont corrects."))
