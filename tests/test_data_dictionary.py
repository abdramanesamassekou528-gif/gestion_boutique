import re
from pathlib import Path

from operations.management.commands.print_data_dictionary import build_dictionary


def test_le_dictionnaire_de_donnees_documente_est_a_jour():
    doc = Path(__file__).resolve().parents[1] / "docs" / "modeles" / "dictionnaire-donnees.md"
    contenu = doc.read_text(encoding="utf-8")
    extrait = re.search(
        r"<!-- DICTIONNAIRE:DEBUT -->\n(.*?)\n\n<!-- DICTIONNAIRE:FIN -->", contenu, re.DOTALL
    )
    assert extrait, "marqueurs DICTIONNAIRE:DEBUT / DICTIONNAIRE:FIN introuvables"
    assert extrait.group(1).strip() == build_dictionary().strip(), (
        "docs/modeles/dictionnaire-donnees.md n'est plus à jour : "
        "relancez python manage.py print_data_dictionary"
    )
