# F07 - Recette (à compléter par une personne autre que l'auteur)

Version testée : `__________` (SHA ou tag). Testeur : `__________`. Date : `__________`.
Données de départ communes : boutique A (Caisse 1, Caisse 2), caissier1, caissier2, gérant, vendeur ; boutique B avec gerant_b. Aucune donnée réelle.

| ID | Départ | Acteur | Étapes | Résultat attendu | Observé | OK ? |
|---|---|---|---|---|---|---|
| R01 | Caisse 1 libre | caissier1 | Ouvrir avec fond 20 000 | Session ouverte, théorique 20 000 | | |
| R02 | R01 | caissier1 | Entrées espèces 30 000 + 20 000, sortie espèces 5 000, entrée mobile 10 000 | Théorique 65 000 (mobile exclu) | | |
| R03 | R02 | caissier1 | Clôturer avec compté 64 000 **sans** explication | Refus, écart −1 000 signalé, session toujours ouverte | | |
| R04 | R03 | caissier1 | Clôturer avec explication | Session clôturée, écart −1 000 « en attente », compté 64 000 conservé | | |
| R05 | R04 | caissier1 | Ajouter une opération | Refus 409 « session clôturée » | | |
| R06 | R04 | caissier1 | Valider l'écart | Refus 403 | | |
| R07 | R04 | gérant | Valider l'écart | Écart « approuvé », auteur et date tracés | | |
| R08 | R04 | caissier1 | Ouvrir une nouvelle session sur Caisse 1 | Autorisé | | |
| R09 | Caisse 1 ouverte | caissier2 | Ouvrir une session sur Caisse 1 | Refus 409 | | |
| R10 | Caisse 1 ouverte | caissier2 | Clôturer la session de caissier1 | Refus 403 | | |
| R11 (BOU11) | R04 | caissier1 puis gérant | Demander une correction (motif), puis le gérant l'approuve | Session et comptage inchangés ; mouvement correctif lié ; « théorique ajusté » affiché ; le demandeur ne peut pas approuver | | |
| R12 | Écran 360 px | tous | Parcourir ouverture, saisie, clôture | Libellés visibles, pas de défilement horizontal de la page, usage clavier OK | | |
| R13 | Caisse 1 clôturée | caissier2 sur Caisse 2 | Encaisser pendant que Caisse 1 est clôturée | Autorisé : la boutique n'est pas bloquée | | |
| R14 | gerant_b (boutique B) | gerant_b | Appeler `/api/cash-sessions/{id}` d'une session boutique A | 404 | | |
| R15 | Réseau coupé | caissier1 | Envoyer une clôture | Aucun message de succès ; la session reste ouverte tant que non confirmée | | |

Concurrence (automatisée, PostgreSQL) : `pytest -m concurrency` doit réussir ; joindre le rapport.
