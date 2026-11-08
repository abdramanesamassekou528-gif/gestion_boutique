# Cadrage du Projet : Système de Gestion des Stocks et des Ventes à Crédit pour Boutique


 ---
 
## 1. Contexte et Objectifs du Projet
### 1.1 Contexte 
La gestion quotidienne d'une boutique physique implique le suivi précis des stocks, des entrées/sorties d'articles, ainsi que la gestion de la relation client, notamment la possibilité d'accorder des facilités de paiement (achats à crédit payables sur plusieurs mois). Actuellement, ce suivi souffre d'un manque de centralisation, ce qui expose l'activité à des risques de rupture de stock, d'erreurs de caisse et de difficultés dans le suivi des échéanciers de crédit. 

### 1.2 Objectifs Principaux 
- **Optimisation de la gestion des stocks :** Suivi en temps réel des niveaux de stock, alertes de réapprovisionnement et traçabilité des mouvements (entrées, sorties, retours, inventaires). 
- **Gestion intégrée des ventes et du crédit :** Permettre l'enregistrement des ventes au comptant et la mise en place de plans de financement/crédit client personnalisés (échelonnement sur plusieurs mois, suivi des paiements, relances). 
- **Professionnalisation du pilotage :** Disposer d'un tableau de bord clair pour suivre le chiffre d'affaires, les encours de crédit et la rentabilité. 

--- 

## 2. Périmètre du Système (Scope) 
### 2.1 Fonctionnalités Incluses (In-Scope) 
- **Catalogue \& Stocks :** Gestion des articles, catégories, prix d'achat/vente, seuils d'alerte, mouvements de stock. 
- **Caisse & Ventes :** Interface de vente, encaissement (espèces, mobile money, carte, etc.), édition de reçus/factures. 
- **Gestion du Crédit Client :**
  - Ouverture et validation d'un dossier de crédit client. 
  - Configuration des échéances (nombre de mois, mensualités). 
  - Suivi des remboursements et solde des comptes clients. 
  - Gestion des impayés et alertes de retard. 
- **Rôles & Utilisateurs :** Gestion des habilitations (Vendeur, Gestionnaire de stock, Référent Métier, Administrateur). 

### 2.2 Hors Périmètre (Out-of-Scope pour cette version initiale) 
- Vente en ligne e-commerce multiplateforme (boutique physique prioritaire). 
- Comptabilité générale avancée (export comptable simple uniquement). 
- Gestion multi-magasins complexe (limité à une ou un nombre restreint d'unités pour l'instant).

--- 

## 3. Parties Prenantes et Gouvernance 
- **Référent Métier (Rôle Clé) :**
  - Clarification des règles de gestion (règles de crédit, seuils, remises). 
  - Définition et priorisation du Backlog produit. 
  - Préparation et validation des recettes fonctionnelles (UAT).
- **Équipe Technique / Développement :** Conception technique, développement, tests unitaires et déploiement. 
- **Utilisateurs Finaux (Vendeurs / Gérants) :** Utilisation quotidienne au comptoir et remontée des retours terrain. 

--- 

## 4. Jalons et Planification Prévisionnelle 
1. **Phase de Cadrage et Spécifications :** Validation des règles métiers et du cahier des charges. 
2. **Phase de Conception \& MVP (Minimum Viable Product) :** Développement des fonctionnalités socles (stocks + ventes de base). 
3. **Phase Crédit \& Avancés :** Intégration du module de crédit échelonné et des tableaux de bord. 
4. **Recette \& Déploiement :** Validation par le Référent Métier et mise en production. 

