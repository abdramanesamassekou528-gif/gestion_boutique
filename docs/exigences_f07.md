# F07 - Exigences vérifiables (Clôturer une session de caisse)

| ID | Exigence (observable) | Priorité | Source | Preuve |
|---|---|---|---|---|
| EXG-F07-01 | Le montant théorique = fond initial + entrées espèces − sorties espèces. Les autres moyens (mobile, carte) sont exclus du calcul. | Indispensable | Dossier ch. 3, F07 | `test_f07_01_theoretical_and_gap` |
| EXG-F07-02 | Le montant compté saisi est conservé tel quel ; l'écart (compté − théorique) est calculé et affiché. | Indispensable | Dossier ch. 3, F07 | `test_f07_01_...`, `test_close_ok_and_movement_on_closed_409` |
| EXG-F07-03 | Un écart non nul sans explication est refusé, sans aucune écriture partielle. | Indispensable | Dossier ch. 3 / ch. 5 | `test_gap_without_explanation_refused_and_nothing_written` |
| EXG-F07-04 | Un écart non nul doit être validé (ou refusé avec motif) par un gérant autre que le caissier de la session. | Indispensable | Dossier ch. 3, F07 | `test_discrepancy_approval_rules`, `test_role_in_json_body_is_ignored` |
| EXG-F07-05 | Une session clôturée ne reçoit plus d'opération (409). Une nouvelle session peut être ouverte. | Indispensable | Dossier ch. 3, F07 | `test_movement_refused_after_close`, `test_new_session_possible_after_close` |
| EXG-F07-06 | Une correction après clôture est une opération liée à l'erreur, avec motif et approbation d'un gérant ; elle ne modifie ni la session ni le comptage. | Indispensable | Dossier ch. 5, BOU11 | `test_bou11_close_then_correct` |
| EXG-F07-07 | La clôture d'une caisse ne bloque ni la boutique ni les autres caisses. | Indispensable | Dossier ch. 3, F07 | `test_closing_one_register_does_not_block_another` |
| EXG-F07-08 | Un encaissement concurrent d'une clôture est soit compté, soit refusé ; il n'est jamais perdu. | Indispensable | Règle critique, ch. 5 | `test_payment_vs_close_never_leaves_payment_outside_count` (PostgreSQL) |
| EXG-F07-09 | Une caisse n'a qu'une session ouverte à la fois (contrainte en base). | Indispensable | Hypothèse H1 | `test_db_constraint_blocks_two_open_sessions`, `test_two_simultaneous_opens_only_one_wins` |
| EXG-F07-10 | Un utilisateur d'une autre boutique n'obtient ni le détail ni aucune action (404) ; un caissier ne lit/clôture pas la session d'un collègue (403). Contrôle côté serveur. | Indispensable | NFR02 | `test_other_shop_gets_404`, `test_colleague_cashier_gets_403` |
| EXG-F07-11 | Rejouer un encaissement avec la même clé d'idempotence ne crée qu'un mouvement ; même clé avec contenu différent : refus. | Indispensable | Ch. 6 | `test_movement_idempotency_header`, `test_same_idempotency_key_in_parallel_creates_one_movement` |
| EXG-F07-12 | Les écrans fonctionnent à 360 px de large, avec libellés et clavier. | Indispensable | NFR01 | Recette manuelle R12 |

## Hypothèses à faire confirmer par l'enseignant (registre des questions)

| ID | Hypothèse utilisée | Impact si elle change |
|---|---|---|
| H1 | Une seule session ouverte par caisse physique. | Contrainte unique partielle à retirer. |
| H2 | Un caissier peut clôturer uniquement sa propre session. | Ajouter un droit « clôture pour autrui » au gérant. |
| H3 | Le gérant qui valide un écart ou une correction ne peut pas être le caissier/demandeur concerné. | Si le gérant est seul : prévoir une dérogation tracée. |
| H4 | Le montant théorique est figé à la clôture ; les corrections approuvées sont affichées à part (« théorique ajusté »). | Recalcul à la volée possible. |
| H5 | Un écart refusé reste en état `refusé` (litige) ; il ne modifie aucun montant. | Ajouter un circuit de contestation. |
| H6 | Fuseau métier : Africa/Bamako (UTC+0, sans heure d'été). Montants entiers XOF, pas d'arrondi nécessaire. | — |
| H7 | Les paiements non espèces sont enregistrés (`method`) mais n'entrent pas dans le théorique de caisse. | — |
