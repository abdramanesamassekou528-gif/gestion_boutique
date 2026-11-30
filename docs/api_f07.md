# API F07 - Sessions de caisse (à fusionner dans docs/api.md)

Authentification par session Django (CSRF actif sur les écritures). Les droits sont contrôlés côté serveur ; l'identité vient de la session, jamais du corps JSON.

## Convention d'erreurs
| Code HTTP | `code` | Quand |
|---|---|---|
| 422 | `VALIDATION_ERROR` | champ invalide, écart sans explication, refus sans motif |
| 403 | `FORBIDDEN` | rôle insuffisant, session d'un collègue |
| 404 | `NOT_FOUND` | objet inexistant **ou d'une autre boutique** |
| 409 | `BUSINESS_CONFLICT` | session déjà ouverte/clôturée, décision déjà prise, clé d'idempotence réutilisée avec un autre contenu |

Corps d'erreur : `{"code": "...", "message": "...", "request_id": "req-xxxxxxxx"}` (`X-Request-ID` repris s'il est fourni).

## Routes
| Route | Acteur | Succès | Erreurs |
|---|---|---|---|
| `GET /api/cash-sessions` | caissier (les siennes), gérant (boutique) | 200 | |
| `POST /api/cash-sessions` `{"register": 1, "opening_float": 20000}` | caissier, gérant | 201 | 409, 422, 403, 404 |
| `GET /api/cash-sessions/{id}` | gérant, caissier de la session | 200 (avec `summary`) | 403, 404 |
| `POST /api/cash-sessions/{id}/movements` `{"kind":"in","method":"cash","amount":5000}` + en-tête `Idempotency-Key` | caissier de la session | 201 (200 si rejeu) | 409, 422, 403 |
| `POST /api/cash-sessions/{id}/close` `{"counted_amount": 64000, "explanation": "..."}` | caissier de la session | 200 | 409, 422, 403 |
| `POST /api/cash-sessions/{id}/discrepancy/approve` `{"note": ""}` | gérant (≠ caissier) | 200 | 403, 409 |
| `POST /api/cash-sessions/{id}/discrepancy/reject` `{"note": "motif"}` | gérant (≠ caissier) | 200 | 422, 403, 409 |
| `POST /api/cash-sessions/{id}/corrections` `{"corrects": 12, "kind":"out","method":"cash","amount":2000,"reason":"..."}` | caissier de la session, gérant | 201 | 409 (session ouverte), 422 |
| `POST /api/cash-corrections/{id}/approve` / `.../reject` `{"note": ""}` | gérant (≠ demandeur) | 200 | 403, 409, 422 |

## Exemple de réponse `GET /api/cash-sessions/{id}`
```json
{"id": 3, "status": "closed", "summary": {
  "opening_float": 20000, "cash_in": 50000, "cash_out": 5000,
  "theoretical_amount": 65000, "counted_amount": 64000, "gap": -1000,
  "discrepancy_status": "pending", "corrections_cash_net": 0, "adjusted_theoretical": 65000}}
```
