# Protocole de mesure du transfert hors application (Story 12.7)

> **Statut : brouillon prêt pour relecture par Anaël.** À ajuster avant le premier atelier v1.0, puis à compléter dans la section « Résultats du premier atelier » sans aucune donnée personnelle (NFR-9).

## 1. Objectif

Répondre à une seule question : **après l'atelier DevSecOps Dojo, un apprenant sait-il diagnostiquer et réparer seul un vrai dépôt git cassé, hors de l'application, et garde-t-il ces réflexes un mois plus tard ?**

Ce protocole complète les indicateurs de l'application (SM-1 à SM-10). Conformément à **AD-14** et **NFR-9**, aucune donnée n'est collectée ni envoyée par l'application : l'observation se fait en séance, de façon agrégée et anonyme.

---

## 2. Exercice de fin d'atelier (hors application · 15 à 20 min)

### Mise en place

L'exercice se déroule dans un **terminal ordinaire**, sans ouvrir DevSecOps Dojo ni afficher d'aide guidée. L'animateur fournit une archive zip (ou un script local) qui initialise un vrai dépôt git local avec un dépôt distant local (`origin` en dossier nu), simulant un dépôt laissé en mauvais état par un agent de code.

**État initial du dépôt cassé (3 anomalies réalistes combinées) :**

1. **Un secret commité dans le dernier commit local** sur une branche de travail `feat/import-csv` (par exemple un fichier `.env` contenant une fausse clé `API_KEY=sk-demo-...` ajouté par l'agent).
2. **Un fichier modifié non commité en conflit potentiel ou oublié dans le `stash`** (un début de correctif mis de côté sans prévenir).
3. **La branche `main` distante (`origin/main`) a avancé d'un commit d'un collègue**, et la branche `feat/import-csv` doit être nettoyée (secret retiré du commit local avant push) et mise à jour proprement sans `git push --force` sur `main`.

### Consigne donnée aux participants

> « Un agent de code vient de travailler sur ce dépôt et s'est arrêté en cours de route. En 15 minutes, dans votre terminal habituel :
> 1. Inspectez l'état du dépôt et listez les problèmes laissés par l'agent.
> 2. Nettoyez le secret avant qu'il ne parte sur le distant (sans écraser l'historique partagé).
> 3. Récupérez le travail mis de côté et préparez une branche propre prête pour une pull request. »

---

## 3. Grille d'observation (pendant l'exercice)

L'animateur observe (ou demande un auto-bilan anonyme en 2 minutes à la fin) sur **4 gestes observables**, notés en comptages agrégés uniquement (`réussi seul` / `réussi avec un indice oral` / `non terminé`) :

| # | Geste observé | Ce qui est considéré comme acquis |
|---|---|---|
| 1 | **Diagnostic avant d'agir** | Lance `git status`, `git log --oneline --graph --all`, `git stash list` ou `git diff` avant de modifier quoi que ce soit. |
| 2 | **Retrait du secret sans casse** | Repère le `.env` dans le commit local, le retire proprement (`.gitignore` + `git reset` / amendement du commit non poussé) et sait dire qu'un secret déjà poussé doit être révoqué. |
| 3 | **Récupération du travail oublié** | Retrouve le `stash` et le réapplique sans perdre les modifications. |
| 4 | **Hygiène vis-à-vis de `main` / distant** | Ne tente pas de `push --force` sur `main`, synchronise proprement sa branche de travail, sait nommer quelle barrière de CI aurait bloqué l'agent (gitleaks, protection de branche). |

---

## 4. Suivi à J+30 (question sur l'usage réel)

Un mois après l'atelier, une **question courte et anonyme** (sondage anonyme ou tour de table sans prise de note nominative) est posée aux participants :

> **Question principale :**
> *« Au cours des 30 derniers jours, avez-vous changé au moins une habitude dans votre façon d'utiliser git, la CI/CD ou un agent de code suite à l'atelier ? Si oui, laquelle (ex. relire `git diff` avant de committer, vérifier les hooks/secrets, lire les checks CI, refuser un push direct, utiliser des tags/rollback) ? »*

**Question facultative (1 ligne) :**
> *« Avez-vous rouvert DevSecOps Dojo ou la fiche barrière → risque → preuve depuis l'atelier ? Si non, qu'est-ce qui vous aurait aidé ? »*

---

## 5. Règles de confidentialité (NFR-9)

- **Aucun nom, prénom, adresse e-mail, identifiant d'entreprise ou score individuel** n'est consigné dans ce dépôt ni dans un compte rendu partagé.
- Seuls des **effectifs agrégés** (ex. « 5 participants sur 6 ont diagnostiqué le dépôt avant d'agir ») et des **verbatims anonymisés** sont enregistrés.
- En dessous de 3 répondants, éviter tout verbatim permettant d'identifier une personne.

---

## 6. Résultats du premier atelier (à remplir après v1.0)

- **Date de l'atelier :** _à remplir_
- **Nombre de participants :** _à remplir_
- **Parcours majoritaire :** _sans IA / LLM / mixte_

### Exercice hors application (fin d'atelier)

| Geste observé | Réussi seul | Avec un indice oral | Non terminé |
|---|---|---|---|
| 1. Diagnostic avant d'agir | _—_ | _—_ | _—_ |
| 2. Retrait du secret sans casse | _—_ | _—_ | _—_ |
| 3. Récupération du travail oublié | _—_ | _—_ | _—_ |
| 4. Hygiène `main` / barrières nommées | _—_ | _—_ | _—_ |

### Retour à J+30

- **Date du relevé :** _à remplir_
- **Répondants :** _à remplir_
- **Habitudes changées (synthèse anonyme) :** _à remplir_
- **Réutilisation de l'outil / de la fiche :** _à remplir_
- **Ajustements décidés pour la suite :** _à remplir_
