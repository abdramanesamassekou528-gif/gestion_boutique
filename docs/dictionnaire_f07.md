# F07 - Dictionnaire de données

Montants : entiers XOF. Dates : UTC (affichage Africa/Bamako).

## CashSession
| Champ | Type | Oblig. | Règle de contrôle |
|---|---|---|---|
| shop | FK Shop | oui | isolation par boutique |
| register | FK Register | oui | unique si `status='open'` |
| cashier | FK User | oui | caissier ouvrant la session |
| opening_float | bigint | oui | ≥ 0 |
| status | `open`/`closed` | oui, défaut `open` | transition `open→closed` une seule fois |
| opened_at | datetime UTC | oui | défaut maintenant |
| closed_at | datetime UTC | non | non nul ⇔ `closed` (contrainte) |
| version | int | oui, défaut 1 | +1 à la clôture |

## CashMovement
| Champ | Type | Oblig. | Règle |
|---|---|---|---|
| session, shop | FK | oui | session ouverte (sauf correction approuvée) |
| kind | `in`/`out` | oui | |
| method | `cash`/`mobile`/`card`/`other` | oui | seul `cash` compte au théorique |
| amount | bigint | oui | > 0 |
| reason, source_ref | texte | non | `source_ref` ex. `payment:123` (F05) |
| idempotency_key | texte | non | unique par session si renseignée |
| is_correction / corrects | bool / FK self | oui / si correction | correction ⇒ `corrects` non nul |
| created_by | FK User | oui | |

## CashCount (1 par session, jamais modifié)
counted_amount (≥ 0, saisi), theoretical_amount (figé), counted_by, counted_at. `gap` = compté − théorique.

## CashDiscrepancy (0 ou 1 par session)
amount (signé, ≠ 0), explanation (obligatoire), status (`pending`/`approved`/`rejected`), approved_by, approved_at, decision_note.

## CashCorrection
session, corrects (mouvement d'origine), kind, method, amount > 0, reason (obligatoire), requested_by, status, approved_by, approved_at, decision_note, movement (créé à l'approbation).
