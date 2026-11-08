# Cahier des Charges Fonctionnel Détaillé : Système de Gestion des Stocks et des Ventes à Crédit (Boutique)


--- 

## 1. Objectif du Document 
Ce cahier des charges détaillé spécifie de manière exhaustive les règles de gestion, les parcours utilisateurs, les écrans clés et les exigences techniques du système de gestion de boutique. Il sert de référence contractuelle et opérationnelle pour les équipes de développement, les tests et le pilotage métier. 

--- 

## 2. Architecture Fonctionnelle et Rôles Utilisateurs 
Le système intègre un système de contrôle d'accès basé sur les rôles (RBAC) stricts : 
1. **Vendeur / Caissier :** Enregistrement des ventes, consultation des stocks, encaissement (comptant/crédit initial), création de fiches clients basiques. 
2. **Gestionnaire de Stock :** Réception des commandes fournisseurs, réalisation des inventaires physiques, ajustements et suivi des alertes de rupture. 
3. **Référent Métier (Rôle Central) :** Paramétrage des règles de crédit (taux, durées max, plafonds d'encours), priorisation du backlog, validation (UAT) des user stories, arbitrage des litiges de stock/crédit. 
4. **Administrateur :** Gestion des comptes utilisateurs, sécurité, configuration des taxes/devises, purges et sauvegardes. 

--- 

## 3. Spécifications Détaillées par Module 

### Module 1 : Gestion des Articles et du Catalogue 
- **Fiche Article Détaillée :**
 - Identifiant unique (SKU auto-généré ou code-barres EAN13 scannable). 
 - Informations descriptives : Nom, catégorie hiérarchisée (ex. : Prêt-à-porter > Homme > Chemises), marque, taille, couleur. 
 - Données financières : Prix d'achat unitaire (HT/TTC), marge brute cible, prix de vente public TTC. 
 - Paramètres de stock : Stock physique actuel, stock réservé (commandes en cours), stock minimum d'alerte, stock maximum. 
 - **Mouvements de Stock et Traçabilité :**
  - *Réception Fournisseur :* Saisie du bon de livraison, scan des articles reçus, mise à jour automatique des stocks et calcul du coût moyen pondéré (CMP) si applicable. 
  - *Ajustements d'inventaire :* Mode inventaire (saisie par zone ou douchette), identification des écarts (casse, vol, erreur de comptage), validation obligatoire par le Référent Métier ou l'Administrateur pour tout écart supérieur à un seuil financier. 
  - *Historique des mouvements :* Journal infalsifiable de chaque entrée/sortie (date, utilisateur, quantité, motif, référence associée).

### Module 2 : Caisse et Processus de Vente au Comptoir 
- **Interface de Vente (POS) :** 
 - Écran optimisé pour le tactile et le clavier/douchette. 
 - Recherche rapide d'articles par code-barres, nom ou catégorie. 
 - Panier dynamique : modification des quantités, application de remises (en montant fixe ou en    pourcentage, limitées par les droits du profil). 
- **Encaissement au Comptant :** 
 - Choix du mode de paiement multiple (ex. : 50% Espèces, 50% Mobile Money ou Carte Bancaire). 
 - Calcul automatique du rendu de monnaie. 
 - Impression ou envoi par e-mail/SMS du ticket de caisse / facture proforma. 
 - Décrémentation instantanée et synchrone du stock. 
### Module 3 : Module Avancé de Vente à Crédit Échelonné 
*C'est le cœur métier spécifique de la boutique. Les règles ci-dessous sont placées sous la responsabilité directe du Référent Métier.* 

- **Dossier Client et Solvabilité :**
 - Fiche client enrichie : Nom, prénoms, pièce d'identité (type, numéro, scan), contacts géographiques et téléphoniques, personne à contacter en cas d'urgence. 
 - Évaluation de l'encours maximal (plafond de crédit autorisé par client en fonction de son historique ou validé manuellement par le Référent Métier). 
- **Simulation et Validation du Plan de Crédit :**
 - Sélection des articles achetés à crédit. 
 - Saisie de l'**Apport Initial** (acompte obligatoire exigé à la commande, exprimé en pourcentage ou montant fixe). 
 - Calcul automatique du **Solde Finançable** (Montant Total - Apport Initial). 
 - Choix de la durée d'échelonnement (ex. : 3 mois, 6 mois, 12 mois). 
 - Génération automatique de l'échéancier linéaire ou personnalisé (répartition égale des mensualités, date de chaque échéance). 
- **Suivi des Remboursements et Recouvrement :**
 - Écran de versement des mensualités : recherche du client, affichage des échéances en cours, validation du paiement de la mensualité N, impression du reçu de paiement de crédit. 
 - Gestion des statuts de crédit : *À jour*, *En retard* (alerte automatique dès le lendemain de la date d'échéance dépassée), *Soldé*. 
 - Tableau de bord des impayés pour relances (SMS / appels). 

### Module 4 : Tableaux de Bord et Reporting 
- **Tableau de Bord Vendeur :** Chiffre d'affaires journalier, nombre de tickets, total des encaissements par mode de paiement. 
- **Tableau de Bord Gestionnaire de Stock :** Liste des articles sous le seuil d'alerte, valeur totale du stock dormant, ruptures constatées. 
- **Tableau de Bord Référent Métier / Direction :**
  - Suivi global des encours de crédit (total dû vs total recouvré). 
  - Taux de recouvrement et volume des impayés à plus de 30/60 jours. 
  - Top 10 des produits les plus vendus et marges réalisées. 
  
---

## 4. Exigences Non Fonctionnelles et Techniques 
- **Disponibilité et Mode Dégradé :** En cas de coupure Internet, la caisse locale doit pouvoir continuer à enregistrer les ventes au comptant et synchroniser les données dès le retour de la connexion (architecture hybride ou locale). 
- **Sécurité et Confidentialité :** Chiffrement des données clients et financières, journalisation des connexions et des actions sensibles (suppression de vente, modification de stock, octroi de crédit hors plafond). 
- **Performance :** Temps de réponse inférieur à une seconde pour la recherche d'articles et la validation de panier sur le poste de caisse. 

--- 

## 5. Processus de Validation (Recette et UAT) 
- Chaque User Story du backlog est testée sur un environnement de recette par le **Référent Métier** selon des cas de test prédéfinis. 
- Aucun passage en production d'une fonctionnalité liée au crédit ou aux mouvements de stock financiers ne peut se faire sans la signature formelle du Référent Métier. 

