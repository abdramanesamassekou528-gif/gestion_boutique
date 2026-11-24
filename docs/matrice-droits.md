# Matrice des droits (rôles x actions)

Source unique : `accounts/permissions.py`. Le tableau ci-dessous est **généré** par
`python manage.py print_permission_matrix` ; un test (`tests/permissions/test_matrice_droits.py`)
échoue si ce fichier n'est plus identique au code.

Les droits sont contrôlés **côté serveur** pour chaque vue, route d'API et service.
Masquer un bouton ne constitue pas un contrôle d'accès.

Hypothèse à confirmer avec le commanditaire : le Gérant détient toutes les actions.

<!-- MATRICE:DEBUT -->
| Action | Code | Vendeur | Caissier | Magasinier | Gérant |
| --- | --- | --- | --- | --- | --- |
| Voir son tableau de bord | `dashboard.view` | oui | oui | oui | oui |
| Consulter le catalogue | `catalog.view` | oui | non | oui | oui |
| Créer, modifier ou désactiver un produit | `catalog.manage` | non | non | non | oui |
| Consulter le stock et son historique | `stock.view` | oui | non | oui | oui |
| Enregistrer une réception fournisseur | `stock.receive` | non | non | oui | oui |
| Saisir un comptage d'inventaire | `stock.count` | non | non | oui | oui |
| Approuver et appliquer un ajustement de stock | `stock.adjust_approve` | non | non | non | oui |
| Consulter et rechercher les clients | `customer.view` | oui | oui | non | oui |
| Créer un client | `customer.create` | oui | non | non | oui |
| Fixer le plafond de crédit d'un client | `customer.set_limit` | non | non | non | oui |
| Fixer le plafond global de crédit de la boutique | `credit.set_global_limit` | non | non | non | oui |
| Accorder une dérogation de plafond (avec motif) | `credit.override` | non | non | non | oui |
| Consulter les ventes | `sale.view` | oui | oui | non | oui |
| Préparer une vente (brouillon) | `sale.create` | oui | non | non | oui |
| Valider une vente | `sale.validate` | oui | non | non | oui |
| Appliquer une remise dans la limite autorisée | `sale.discount_limited` | oui | non | non | oui |
| Autoriser une remise au-delà de la limite | `sale.discount_any` | non | non | non | oui |
| Enregistrer un règlement | `payment.record` | non | oui | non | oui |
| Modifier manuellement l'affectation d'un paiement | `payment.allocate_manual` | non | non | non | oui |
| Consulter le relevé d'un client | `statement.view` | oui | oui | non | oui |
| Enregistrer une demande de retour | `return.request` | oui | non | non | oui |
| Approuver un retour et son avoir | `return.approve` | non | non | non | oui |
| Ouvrir une session de caisse | `cash.open` | non | oui | non | oui |
| Clôturer sa session de caisse | `cash.close` | non | oui | non | oui |
| Valider un écart ou une correction de caisse | `cash.approve_gap` | non | non | non | oui |
| Exporter des données | `export.run` | non | non | non | oui |
| Consulter le journal d'audit | `audit.view` | non | non | non | oui |

<!-- MATRICE:FIN -->

## Objets et périmètre

- Toute donnée métier porte une boutique ; un utilisateur ne lit et n'écrit que dans la boutique de son profil actif.
- Un objet d'une autre boutique répond **404**, comme un objet inexistant.
- La boutique et le rôle viennent du compte connecté, jamais d'un paramètre ou d'un en-tête envoyé par le navigateur.
- Un utilisateur n'a qu'un profil actif à la fois. Désactiver le profil, la boutique ou le compte coupe l'accès immédiatement.
- Les exports et téléchargements appliquent les mêmes contrôles que l'écran correspondant.
