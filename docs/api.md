# Contrat de l'API

Authentification : session Django (cookie). Les écritures exigent le jeton CSRF (`X-CSRFToken`).
Toute réponse porte l'en-tête `X-Request-ID` ; un `X-Request-ID` valide envoyé par le client est repris.
Montants : entiers XOF. Quantités et coûts : textes décimaux (jamais de float). Dates : ISO 8601, stockées en UTC.

## Format d'erreur (toutes les routes)

```json
{"code": "BUSINESS_CONFLICT", "message": "Stock insuffisant pour « Riz » : 2 disponible(s), 5 demandé(s).", "request_id": "req-demo-17"}
```

Un `details` (champ → messages) s'ajoute pour `VALIDATION_ERROR` issu du contrôle de format.

| Statut | `code` | Quand |
|---|---|---|
| 400 | `VALIDATION_ERROR` | JSON illisible |
| 422 | `VALIDATION_ERROR` | Contenu invalide (format, quantité, unité, produit inconnu, coût négatif...) |
| 403 | `UNAUTHENTICATED` | Aucune session valide |
| 403 | `FORBIDDEN` | Connecté, mais rôle insuffisant ou compte sans boutique active |
| 404 | `NOT_FOUND` | Objet inexistant **ou hors de la boutique de l'utilisateur** |
| 405 | `METHOD_NOT_ALLOWED` | Méthode HTTP non prévue |
| 409 | `BUSINESS_CONFLICT` | Conflit métier (stock, plafond, état, doublon) |
| 409 | `IDEMPOTENCY_KEY_REUSED` | Même `Idempotency-Key`, contenu différent |
| 409 | `INSUFFICIENT_STOCK` | Stock insuffisant pour une ligne de vente |
| 409 | `CREDIT_LIMIT_EXCEEDED` | Plafond du client ou de la boutique dépassé (voir `details`) |
| 409 | `CREDIT_NOT_AUTHORIZED` | Le client n'est pas autorisé à acheter à crédit |
| 409 | `DISCOUNT_NOT_AUTHORIZED` | Remise supérieure à la limite, sans accord du gérant |
| 409 | `ALREADY_VALIDATED` | La vente est déjà validée |

**Convention retenue :** 400 = la requête n'est pas lisible ; 422 = elle est lisible mais son contenu est refusé.

## Idempotence

Les écritures sensibles exigent l'en-tête `Idempotency-Key` (8 à 128 caractères : lettres, chiffres,
`.`, `_`, `:`, `-`). La clé désigne **une opération logique**.

- même clé, même contenu : le résultat enregistré est rejoué (même statut, même corps),
  l'en-tête `Idempotent-Replayed: true` l'indique, aucun nouvel effet n'est produit ;
- même clé, contenu différent : 409 `IDEMPOTENCY_KEY_REUSED`, aucun effet ;
- une demande refusée n'enregistre pas sa clé : elle peut être refaite après correction ;
- la clé est propre à la boutique.

## GET /api/me

Identité, boutique et actions autorisées. Le périmètre vient du compte : aucun paramètre,
en-tête ou cookie envoyé par le navigateur ne peut le modifier. Droit requis : `dashboard.view`.

Réponse 200 :

```json
{
  "username": "fanta", "full_name": "Fanta Dembélé", "role": "GERANT", "role_label": "Gérant",
  "shop": {"code": "bko-centre", "name": "Boutique Centre"},
  "actions": ["audit.view", "cash.approve_gap", "..."]
}
```

## POST /api/receipts

Enregistre une réception fournisseur : ligne(s), mouvements de stock, nouvelle quantité et
nouveau coût moyen pondéré, **dans une seule transaction** (tout réussit ou rien n'est écrit).

Droit requis : `stock.receive` (magasinier, gérant). En-tête obligatoire : `Idempotency-Key`.

Corps :

```json
{
  "supplier_id": 3,
  "supplier_reference": "BL-1045",
  "received_at": "2026-11-12T08:30:00Z",
  "note": "Livraison du matin",
  "lines": [
    {"product_id": 12, "unit_id": 4, "quantity": "2", "unit_cost": "24000"}
  ]
}
```

| Champ | Règle |
|---|---|
| `supplier_id` | Fournisseur actif de la boutique |
| `supplier_reference` | Facultatif, 60 caractères au plus |
| `received_at` | Facultatif (défaut : maintenant) ; pas dans le futur |
| `lines` | 1 à 200 lignes ; un même produit peut figurer plusieurs fois |
| `lines[].product_id` | Produit **actif** de la boutique |
| `lines[].unit_id` | Unité de base du produit, ou unité ayant une conversion définie |
| `lines[].quantity` | > 0, 3 décimales au plus ; entier si l'unité n'accepte pas les décimales |
| `lines[].unit_cost` | ≥ 0 (0 = marchandise offerte), 4 décimales au plus ; **par unité saisie** |

Le coût par unité de base est `unit_cost / facteur`, arrondi à 4 décimales (voir `docs/regles-de-calcul.md`).

Réponse 201 (rejouée : 201 aussi, avec `Idempotent-Replayed: true`) :

```json
{
  "id": 41, "number": "REC-000041",
  "supplier": {"id": 3, "name": "Grossiste Bamako"},
  "supplier_reference": "BL-1045", "received_at": "2026-11-12T08:30:00+00:00", "note": "Livraison du matin",
  "total_cost": 48000,
  "lines": [{
    "product_id": 12, "reference": "TEE-001", "name": "T-shirt", "unit": "Carton",
    "quantity": "2", "conversion_factor": "24", "base_quantity": "48",
    "unit_cost": "24000", "base_unit_cost": "1000", "line_total": 48000, "stock_after": "48"
  }]
}
```

Erreurs : 403 `UNAUTHENTICATED` / `FORBIDDEN`, 422 `VALIDATION_ERROR` (le message cite la ligne :
« Ligne 2 : ... »), 409 `IDEMPOTENCY_KEY_REUSED`, 400, 405.

## POST /api/sales/{id}/validate

Valide un brouillon de vente. **Une seule transaction** : le serveur recalcule tout (le client n'envoie ni
prix, ni total, ni remise : ils sont ignorés s'ils figurent dans le corps), contrôle droits, remises, plafonds
et stock, sort le stock, FIGE prix, remise, coût et libellés, puis passe la vente à « validée ».
Si une règle échoue, **rien n'est écrit** : ni vente validée, ni sortie de stock.

Droit requis : `sale.validate`. En-tête obligatoire : `Idempotency-Key`.
Ordre de verrouillage : crédit de la boutique → client → vente → balances de stock (par id de produit).

Corps (facultatif) :

```json
{"override_reason": "Client fidèle depuis dix ans"}
```

`override_reason` (5 à 255 caractères) demande une **dérogation de plafond** : réservée au rôle ayant le droit
`credit.override` (gérant). Envoyé par un autre rôle, il est **refusé en 403**, jamais ignoré en silence.
Il n'a d'effet que si un plafond est réellement dépassé.

Réponse 200 (rejouée : 200 aussi, avec `Idempotent-Replayed: true`) :

```json
{
  "id": 41, "number": "VTE-000041", "status": "VALIDEE", "mode": "CREDIT",
  "customer": {"id": 7, "label": "Awa Traoré (CLI-000007)"}, "due_date": "2026-12-14",
  "total": 17500, "validated_at": "2026-11-14T09:12:00+00:00",
  "lines": [{"product_id": 12, "label": "T-shirt (TEE-001)", "unit": "Pièce", "quantity": "3",
             "unit_price": 5000, "discount_percent": "10", "line_total": 13500}]
}
```

| Statut | `code` | Cas |
|---|---|---|
| 200 | | Vente validée (ou résultat rejoué) |
| 403 | `FORBIDDEN` | Rôle sans `sale.validate`, ou `override_reason` sans le droit de dérogation |
| 404 | `NOT_FOUND` | Vente inexistante ou d'une autre boutique |
| 409 | `INSUFFICIENT_STOCK` | Une ligne dépasse le stock ; aucune sortie n'est faite |
| 409 | `CREDIT_LIMIT_EXCEEDED` | `details` : `sale_total`, `customer_limit`, `customer_outstanding`, `shop_limit`, `shop_outstanding`, `can_override` |
| 409 | `CREDIT_NOT_AUTHORIZED` | Client sans autorisation de crédit |
| 409 | `DISCOUNT_NOT_AUTHORIZED` | Remise hors limite sans accord du gérant |
| 409 | `ALREADY_VALIDATED` | Vente déjà validée (autre clé d'idempotence) |
| 409 | `IDEMPOTENCY_KEY_REUSED` | Même clé, autre vente ou autre motif |
| 422 | `VALIDATION_ERROR` | Vente vide, total nul, client ou échéance manquants, produit désactivé, motif de dérogation trop court |
| 400, 405 | | JSON illisible, méthode non prévue |

*(La route `POST /api/sales/{id}/returns` sera documentée avec F06.)*

## POST /api/payments

Enregistre un règlement et ses affectations aux ventes (F05). Droit : `payment.record` (caissier,
gérant). En-tête `Idempotency-Key` obligatoire.

```
POST /api/payments
Idempotency-Key: 9df2-demo-reglement-0001
{"sale_id": 12, "amount": 5000, "method": "ESPECES", "reference": "DEMO-001"}
```

| Champ | Obligatoire | Détail |
|---|---|---|
| `amount` | oui | XOF entiers, strictement positif |
| `method` | oui | `ESPECES`, `MOBILE` ou `AUTRE` |
| `sale_id` | un des deux | règle cette vente |
| `customer_id` | un des deux | répartit sur les ventes du client, échéances les plus anciennes d'abord |
| `allocations` | non | `[{"sale_id", "amount"}]` : répartition manuelle, droit `payment.allocate_manual` (gérant) et `reason` obligatoires |
| `reason`, `reference`, `note` | non | texte libre (`reason` obligatoire si `allocations`) |

Réponse **201** : `{"id", "receipt_number": "REG-000001", "amount", "method", "customer",
"received_at", "allocations": [{"sale_id", "sale_number", "amount", "balance_after", "manual"}]}`.
`balance_after` est le reste à payer **figé** au moment du règlement (reçu stable). Rejouée avec la
même clé et le même contenu, la requête renvoie le même corps (`Idempotent-Replayed: true`) sans
nouvel effet.

| Statut | `code` | Cas |
|---|---|---|
| 201 | | Règlement créé (ou rejoué) |
| 403 | `FORBIDDEN` | Rôle sans `payment.record` ; `allocations` envoyé sans `payment.allocate_manual` |
| 404 | `NOT_FOUND` | Vente inexistante ou d'une autre boutique |
| 409 | `PAYMENT_EXCEEDS_BALANCE` | Au-dessus de ce qui est dû ; `details` : `amount`, `max_amount` (BOU13) |
| 409 | `NOTHING_TO_PAY` | Rien à régler pour ce client ou cette vente |
| 409 | `ALLOCATION_EXCEEDS_BALANCE` | Affectation manuelle au-dessus du reste à payer d'une vente (BOU07) |
| 409 | `ALLOCATION_EXCEEDS_PAYMENT` | Somme affectée au-dessus du règlement (BOU07) |
| 409 | `UNALLOCATED_REMAINDER` | Affectation manuelle qui n'affecte pas tout le règlement |
| 409 | `SALE_NOT_PAYABLE` | Vente non validée ou entièrement retournée |
| 409 | `IDEMPOTENCY_KEY_REUSED` | Même clé, contenu ou auteur différent |
| 422 | `VALIDATION_ERROR` | Montant nul, négatif ou décimal ; moyen inconnu ; ni client ni vente ; clé absente |

Aucune écriture partielle : en cas de refus, ni règlement ni affectation n'existent.

## GET /api/payments/proposal?amount=…&customer_id=… (ou sale_id=…)

Affectation **proposée avant validation**, sans aucune écriture. Même ordre que l'enregistrement :
échéance la plus ancienne, puis date de validation de la vente, puis identifiant. Réponse 200 :
`{"amount", "max_amount", "unallocated", "allocations": [{"sale_id", "sale_number", "due_date",
"balance", "amount"}]}`.

## GET /api/customers/{id}/statement

Relevé d'un client (droit `statement.view`) : `{"customer", "lines", "balance", "outstanding"}`.
Chaque ligne : `date`, `type` (`SALE`, `PAYMENT`, `CREDIT_NOTE`), `reference`, `label`, `debit`,
`credit`, `balance` (solde courant). 404 si le client n'est pas de la boutique.
