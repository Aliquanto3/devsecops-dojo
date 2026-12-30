# Guide d'atelier — DevSecOps Dojo (Story 12.8)

> **Statut : brouillon prêt pour relecture par Anaël.** Les durées indicatives seront recalées sur vos chronométrages réels de la Story 12.6 (SM-6).

## 1. Principes d'animation

- **Public visé :** personnes qui codent (ou commencent à coder) avec des agents de code (*vibe coding*) et doivent lire, vérifier et maîtriser ce qui part sur leur dépôt et dans leur chaîne CI/CD.
- **Deux parcours au choix :** chaque participant choisit **Parcours LLM** (mini-harnais avec prompt système, outils et garde-fous IA) ou **Parcours sans IA** (application Python minimale), sans changer la logique pédagogique des stations.
- **100 % local et hors ligne :** une fois l'installation terminée, tout tourne sur `127.0.0.1` sans connexion réseau et sans télémétrie. Les participants peuvent travailler Wi-Fi coupé.
- **Ne jamais couper les explications pour tenir l'heure (SM-C3) :** mieux vaut faire un scénario de moins et lire en entier le débrief (« ce qui l'aurait bloqué », le lien avec la barrière, l'équivalent CI) que d'enchaîner des commandes sans comprendre.
- **Confidentialité (NFR-9) :** aucune donnée ne quitte le poste. Les scores servent uniquement à l'apprenant ; personne n'est tenu de partager son rapport de progression.

---

## 2. Préparation avant la première séance (10 à 15 min)

À faire idéalement **la veille** ou en début de séance 1 avec accès réseau :

1. **Installation sans droits administrateur** (commandes dans le [README](../README.md)) :
   - Windows (PowerShell) : `install.ps1` (poser `HTTPS_PROXY` et `NO_PROXY=127.0.0.1,localhost` si proxy d'entreprise).
   - macOS / Linux : `install.sh` (aucun `sudo`).
   - Objectif : moins de 10 minutes par poste (SM-5).
2. **Contrôle avant de couper le réseau :**
   - Lancer `uv run devsecops-dojo` depuis le dossier `app`.
   - Ouvrir la page **Diagnostic** et vérifier que tous les outils requis sont verts (`git`, `uv`, `gitleaks`, `ruff`, `pytest`, `bandit`, `pip-audit`, `trivy` + `trivy-checks`).
   - Si Trivy n'a pas pu être téléchargé derrière un proxy, le reste de la chaîne fonctionne ; seul le scénario `conteneur-en-root` est signalé indisponible.
3. **Choix du parcours** dans le catalogue (`Parcours LLM` ou `Parcours sans IA`).

---

## 3. Découpage conseillé en 4 séances courtes (SM-6)

Chaque séance tient en **1 heure au plus** (la dernière en 45 min), avec un temps de mise en commun à la fin.

### Séance 1 · Socle git : taper, puis relire un agent (≤ 60 min)

**Objectif :** comprendre ce que git fait réellement (index, commits, branches, distant, conflits, reflog) et savoir diagnostiquer les erreurs classiques d'un agent de code.

| Temps | Activité | Scénarios |
|---|---|---|
| 5 min | Prise en main de l'interface (vues synchronisées, terminal confiné, bouton Recommencer, indices). | — |
| 30 min | **Mode A (vous tapez)** : cycle de base puis incidents courants. | `add-commit.A` → `branche.A` → `pr-merge.A` → `conflit.A` → `recuperation.A` *(optionnel si avance : `push-pull.A`, `stash.A`, `rebase.A`)* |
| 15 min | **Mode B (vous relisez un agent)** : désigner dans les vues l'erreur commise par l'agent et lire l'encart « Ce qui l'aurait bloqué ». | `add-commit.B` (`.env` committé) puis `push-pull.B` (`push --force` sur le travail d'un collègue) |
| 10 min | Débrief collectif : pourquoi relire `git status`, le graphe et le diff avant de valider le travail d'un agent. | — |

---

### Séance 2 · Stations 1 et 2 : poste local, PR et CI (≤ 60 min)

**Objectif :** voir comment les premières barrières arrêtent une erreur dès le poste local puis sur la pull request, avant toute fusion sur `main`.

| Temps | Activité | Scénarios |
|---|---|---|
| 5 min | Ouverture du bandeau et de la **Carte de la chaîne** (vue d'ensemble des 4 stations et de la frontière `CI \| CD`). | — |
| 20 min | **Station 1 · Poste local** : hooks `pre-commit` (`ruff`, `gitleaks`) et tests locaux (`pytest`). | `defaut-de-lint.A` → `secret-dans-un-commit.A` → `test-casse.A` |
| 25 min | **Station 2 · PR et CI** : check en échec, revue quatre-yeux, refus d'un push direct sur `main` par hook `pre-receive`. | `check-en-echec.A` → `pr-sans-revue.A` → `push-direct-main.A` |
| 10 min | Lecture dans la vue Code de l'onglet **Pipeline** : comparer le même pipeline en GitHub Actions, Jenkins et GitLab CI, et explorer la page **Vocabulaire**. | — |

---

### Séance 3 · Station 3 : sécurité, qualité et conteneurs (≤ 60 min)

**Objectif :** comprendre ce que détecte (et ce que ne détecte pas) chaque barrière d'analyse automatisée : SAST, dépendances/SBOM, couverture du nouveau code, garde-fous LLM et configuration de conteneur.

| Temps | Activité | Scénarios |
|---|---|---|
| 5 min | Rappel des limites de principe : aucune barrière seule ne suffit (couverture ≠ preuve de qualité, SAST ≠ revue humaine, secret découpé). | — |
| 35 min | **Parcours sans IA :** code vulnérable (`bandit`), dépendance vulnérable (`pip-audit` + SBOM local), couverture du diff sous 80 %. | `code-vulnerable.A` → `dependance-vulnerable.A` → `couverture-sous-le-seuil.A` |
| *(ou 35 min)* | **Parcours LLM :** outil trop puissant donné au modèle, clé API en dur, envoi de données vers le cloud et injection de prompt. | `outil-trop-puissant.A` → `cle-api-en-dur.A` → `donnees-vers-le-cloud.A` |
| 10 min | **Commun aux deux parcours (Trivy hors ligne) :** auditer un `Dockerfile` avec `trivy config`, corriger le conteneur en root (`USER app`). | `conteneur-en-root.A` |
| 10 min | Débrief : chaîne d'approvisionnement (pourquoi un scanner est aussi une dépendance — voir [la fiche Trivy / LiteLLM](fiches/trivy-litellm.md)). | — |

---

### Séance 4 · Station 4 (livraison), entretien RSSI et transfert (45 à 60 min)

**Objectif :** franchir la frontière `CI | CD`, savoir défendre la chaîne devant un RSSI avec des preuves concrètes, puis vérifier le transfert sur un vrai dépôt hors application.

| Temps | Activité | Scénarios |
|---|---|---|
| 20 min | **Station 4 · Livraison** : tag SemVer annoté immuable, `uv build` hors ligne, staging, refus sans approbation, promotion quatre-yeux, puis rollback sur sonde en échec. | `promotion-sans-approbation.A` → `version-defaillante.A` |
| 15 min | **Savoir en parler :** passer l'entretien RSSI (désigner la preuve qui établit chaque réponse), ouvrir `/fiche` et exporter sa **fiche barrière → risque → preuve** (HTML ou CSV). | `entretien-rssi.A` |
| 15 min | **Exercice de transfert hors application** (terminal ordinaire sur un vrai dépôt cassé) : voir le [protocole de transfert](protocole-transfert.md). | Hors application |
| 5 min | Clôture : rappel des limites des correspondances réglementaires (non-avis de conformité, vigilance NIS2 / CRA / seuil de couverture). | — |

---

## 4. Dépannage rapide en séance

- **L'apprenant s'est bloqué dans un dépôt :** bouton **Recommencer** (remet le bac à sable à l'empreinte exacte tout en conservant les scores du premier passage).
- **Une modification externe (éditeur) ne s'affiche pas :** vérifier que le fichier est bien enregistré dans le dossier du bac à sable ; le surveillant de fichiers met les vues à jour automatiquement.
- **Un outil apparaît en rouge dans le Diagnostic :** lire l'action corrective indiquée sur la ligne de l'outil ; en cas d'installation interrompue, relancer la commande d'installation (elle reprend sans perdre `progress.json`).
- **Mettre à jour entre deux séances :** relancer la commande d'installation (ou `git pull` puis `uv sync` dans `app/`) ; les fichiers d'état (`progress.json`, `run.json`, `github.json`) migrent sans perte.
