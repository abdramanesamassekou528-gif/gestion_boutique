"""Aides pour les tests de concurrence : vrais threads, vraies connexions PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections

from operations.exceptions import DomainError


def capture(fonction):
    """Exécute la fonction et retourne ('ok', résultat) ou ('refus', exception métier)."""
    try:
        return ("ok", fonction())
    except DomainError as erreur:
        return ("refus", erreur)


def run_parallel(taches):
    """Démarre toutes les tâches au même instant, chacune sur sa propre connexion."""
    barriere = Barrier(len(taches))

    def executer(tache):
        try:
            barriere.wait()
            return capture(tache)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(taches)) as pool:
        futures = [pool.submit(executer, tache) for tache in taches]
        return [f.result(timeout=90) for f in futures]
