# Contrat de l'API

Authentification : session Django (cookie). Les écritures exigent le jeton CSRF.
Toute réponse porte l'en-tête `X-Request-ID` ; un `X-Request-ID` valide envoyé par le client est repris.

## Format d'erreur (toutes les routes)

```json
{"code": "BUSINESS_CONFLICT", "message": "Cette opération ne peut plus être validée.", "request_id": "req-demo-17"}
```

| Statut | `code` | Quand |
|---|---|---|
| 400 ou 422 | `VALIDATION_ERROR` (+ `details`) | Contenu invalide |
| 403 | `UNAUTHENTICATED` | Aucune session valide |
| 403 | `FORBIDDEN` | Connecté, mais rôle insuffisant ou compte sans boutique active |
| 404 | `NOT_FOUND` | Objet inexistant **ou hors de la boutique de l'utilisateur** |
| 405 | `METHOD_NOT_ALLOWED` | Méthode HTTP non prévue |
| 409 | `BUSINESS_CONFLICT` | Conflit métier (stock, plafond, état) |

## GET /api/me

Identité, boutique et actions autorisées de l'utilisateur connecté. Le périmètre vient du compte :
aucun paramètre, en-tête ou cookie envoyé par le navigateur ne peut le modifier.

Droit requis : `dashboard.view`.

Réponse 200 :

```json
{
  "username": "fanta",
  "full_name": "Fanta Dembélé",
  "role": "GERANT",
  "role_label": "Gérant",
  "shop": {"code": "bko-centre", "name": "Boutique Centre"},
  "actions": ["audit.view", "cash.approve_gap", "..."]
}
```

Erreurs : 403 `UNAUTHENTICATED`, 403 `FORBIDDEN`, 405.

*(Les routes `POST /api/receipts`, `POST /api/sales/{id}/validate`, `POST /api/payments`,
`POST /api/sales/{id}/returns` et `GET /api/customers/{id}/statement` seront documentées avec leur fonctionnalité.)*
