"""Aides de test pour l'export : un scénario riche et la lecture d'une archive."""
import csv
import io
import json
import zipfile
from types import SimpleNamespace

from tests.factories_retours import (
    BON,
    ENDOMMAGE,
    ajouter_produit,
    approuver,
    boutique,
    demander,
    encaisser,
    vente_comptant,
    vente_credit,
)

__all__ = ["boutique", "scenario_riche", "lire_csv", "lire_json", "noms_de_l_archive"]


def scenario_riche(b):
    """
    Ventes à crédit et au comptant, un règlement, un retour en bon état (approuvé), un retour
    endommagé (approuvé), un retour en attente : de quoi exercer toutes les tables de l'export.
    """
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    credit = vente_credit(b, b.awa, 3)                                  # 30 000 à crédit
    encaisser(b, b.caissier, 12_000, vente=credit)
    retour_bon = demander(b, b.vendeur, credit, [(b.jean, 1, BON)], motif="Taille inadaptée")
    approuver(b, b.gerant, retour_bon)
    comptant = vente_comptant(b, [(b.jean, 2), (chemise, 1)])
    retour_abime = demander(b, b.vendeur, comptant, [(chemise, 1, ENDOMMAGE)],
                            motif="Couture défaite")
    approuver(b, b.gerant, retour_abime)
    en_attente = demander(b, b.vendeur, comptant, [(b.jean, 1, BON)], motif="Changement d'avis")
    return SimpleNamespace(chemise=chemise, credit=credit, comptant=comptant,
                           retour_bon=retour_bon, retour_abime=retour_abime, en_attente=en_attente)


def noms_de_l_archive(contenu):
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        return archive.namelist()


def lire_csv(contenu, table):
    """Lignes (dictionnaires de texte) d'une table d'une archive CSV."""
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        texte = archive.read(f"{table}.csv").decode("utf-8")
    return list(csv.DictReader(io.StringIO(texte, newline="")))


def lire_json(contenu):
    return json.loads(contenu.decode("utf-8"))
