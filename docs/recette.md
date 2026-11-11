# Recette

Chaque scénario est exécuté par **une autre personne que l'auteur**. Renseigner le résultat observé,
la date, le testeur et la version testée.

## F00 : accès et droits

Données de départ : boutiques « bko-centre » et « sgo-marche » ; un utilisateur par rôle dans bko-centre
(vendeur, caissier, magasinier, gerant) ; un compte sans boutique (orphelin).
Création : `python manage.py create_member --shop bko-centre --shop-name "Boutique Centre" --username <nom> --role <ROLE>`.

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F00-01 | Vendeur | Ouvrir `/`, saisir le bon identifiant et mot de passe | Accueil avec « Boutique Centre », le rôle « Vendeur » et seulement les modules Ventes, Clients, Catalogue, Stock, Retours | | |
| R-F00-02 | Inconnu | Saisir un mauvais mot de passe, puis un identifiant inexistant | Même message : « Identifiant ou mot de passe incorrect. » | | |
| R-F00-03 | Vendeur | Se tromper 5 fois, puis saisir le bon mot de passe | « Trop de tentatives échouées. Réessayez dans 15 minute(s). » ; après l'attente, connexion possible | | |
| R-F00-04 | Caissier | Ouvrir `/api/me` | Rôle CAISSIER ; actions incluant `payment.record`, excluant `sale.validate` | | |
| R-F00-05 | Gérant (puis administrateur) | Se connecter ; l'administrateur désactive le profil dans `/admin/` ; recharger `/` sans se reconnecter | Écran « Accès refusé » immédiat, session encore ouverte | | |
| R-F00-06 | Orphelin | Se connecter avec le compte sans boutique | Écran d'accueil refusé avec « Votre compte n'est rattaché à aucune boutique active » | | |
| R-F00-07 | Tout utilisateur | Cliquer « Quitter » ; puis ouvrir `/deconnexion/` dans la barre d'adresse | Session fermée ; l'ouverture directe de `/deconnexion/` est refusée (405) | | |
| R-F00-08 | Tout utilisateur | Couper le réseau (mode avion) sur une page ouverte | Bandeau rouge « Connexion interrompue… » ; rétabli, le bandeau disparaît | | |
| R-F00-09 | Téléphone 360 px | Parcourir connexion et accueil | Aucun défilement horizontal ; libellés visibles ; boutons faciles à toucher | | |
