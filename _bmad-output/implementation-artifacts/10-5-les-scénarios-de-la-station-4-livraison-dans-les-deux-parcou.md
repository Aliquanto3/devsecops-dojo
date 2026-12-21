---
story: "10.5"
key: 10-5-les-scénarios-de-la-station-4-livraison-dans-les-deux-parcou
title: Les scénarios de la Station 4 · Livraison dans les deux parcours
status: ready-for-dev
branch: story/10-5-station-4
ad: [AD-2, AD-7, AD-18, AD-21]
---

# Story 10.5 : Les scénarios de la Station 4 · Livraison dans les deux parcours

Source : `epics.md` « Story 10.5 » (l. 2491, critères mot pour mot) ; EXPERIENCE.md Flow 6 (l. 553-566 : étapes 1 à 7 = « Promotion sans approbation », 8 à 10 = « Version défaillante ») et Livraison (l. 392-440 ; l. 398 : un scénario de la Station 4 ouvre la vue Distant + PR sur l'onglet Livraison) ; spine AD-21 l. 370 (`delivery_tab` vrai pour un scénario de la Station 4 ou l'entretien RSSI). Base : main après la pile V4 (10.4, 11.3, 13.1). dev-story sur Sonnet.

Déjà livré, à réutiliser sans le refaire : ops `tag`, `build_release`, `deploy_release{tag, env, action, expect}`, `approve_delivery` ; réaction `delivery_approval_requested` (persona « Alix Morel ») ; étape `delivery_state` ; intentions `delivery_build`, `delivery_deploy`, `delivery_promote`, `delivery_request_approval`, `delivery_rollback` ; scénario `version-defaillante.A.yaml` (10.4, déjà dans `STATION_ORDER`) ; `share_uv_cache` pour les empreintes des setups qui construisent.

## Périmètre (et rien d'autre)

1. **Scénario « Promotion sans approbation »** `content/scenarios/promotion-sans-approbation.A.yaml` (`section: stations`, `station: 4`, `tracks: [llm, no_ai]`) suivant le Flow 6, étapes 1 à 7 : setup (v1.1.0 taguée, construite, déployée et promue avec approbation : staging et prod servent v1.1.0, sondes ✓ ; dernier commit de `main` « Version 1.2.0 » qui passe `pyproject.toml` à 1.2.0) ; étapes : tag annoté `v1.2.0` poussé, build, déploiement en staging, promotion refusée (« Approbation de livraison : 0 sur 1. », explication de la frontière CI | CD), « Demander l'approbation » (réaction `delivery_approval_requested` qui approuve), promotion réussie. Bilan : « Scénario suivant : Version défaillante en prod simulée ». Mêmes deux parcours, mêmes empreintes de setup par parcours que les autres scénarios.
2. **Station 4 livrée** : `content/chain.yaml` station 4 `delivered: true`, outils (`git tag`, build uv, sonde) et barrières `tag-semver`, `delivery-approval`, `rollback` (déjà dans `content/barriers.yaml`), avec checks, hooks et termes liés comme les autres stations ; bandeau (pilule « Vous êtes ici », après la frontière « CI | CD »), carte (nœuds), catalogue (section Stations, station 4, ordre : promotion-sans-approbation puis version-defaillante dans `STATION_ORDER`) : plus de « Bientôt » pour la station 4.
3. **Onglet Livraison ouvert par défaut** dans un scénario de la Station 4 (report de 10.2) ; `delivery_tab` vrai pour la Station 4 et l'entretien RSSI (vérifier ce que 10.2 et 11.3 font déjà).
4. **Traçabilité** : le terme `traceability` de `content/glossary.yaml` mène aussi au tag SemVer et à l'approbation de livraison (`trace_text` et liens : la mécanique actuelle mène aux PR et aux checks ; l'étendre aux éléments `tag:` et `approval:` d'un espace ouvert, ou au scénario de la Station 4).
5. **Empreintes** : `uv run python scripts/update_fingerprints.py` (avec le cache uv comme dans la CI), committé.

## Contrats à ne pas casser

- Ne pas toucher `tokens.css`, ni la logique de livraison de `github_sim` (10.2 à 10.4), ni les scénarios des autres stations. Noms exacts des « Contrats partagés en cours » de `run-autonome.md`.
- Encart « Ce qui l'aurait bloqué » (5.9) et glossaire : `delivered` reste la seule source de livraison des stations.
- Contrôle d'accessibilité 12.3 vert. 13.3 (lot 2, plus tard) ajoutera un scénario à la station 3 et une barrière : ne pas anticiper.

## Tests attendus

Un critère = au moins un test : lint et empreintes des deux nouveaux scénarios dans les deux parcours ; test de bout en bout réel (`slow`, build et sondes réels, comme `tests/test_delivery_promote.py`) qui suit le Flow 6 de « Promotion sans approbation » ; catalogue, bandeau et carte avec la Station 4 sans « Bientôt » ; traçabilité qui mène au tag et à l'approbation ; onglet Livraison ouvert par défaut. Ajouter les nouveaux fichiers de test qui lancent des sondes à l'étape `unshare -n` de `.github/workflows/ci.yml`.
Garde-fous : `tests/test_catalogue_stations.py`, `tests/test_catalogue*.py`, `tests/test_chain*.py`, `tests/test_glossary*.py`, `tests/test_blockers.py` (encart 5.9), `tests/test_fingerprints.py`, `tests/test_architecture.py`, `tests/test_accessibilite.py`, lint de contenu. Chercher (grep) dans `tests/` et `scripts/` `delivered`, `Bientôt`, `station 4`, `"4"`, `traceability`, `STATION_ORDER` avant de conclure.
Local : `uv run ruff check .` et `uv run pytest -q -m "not slow" -n auto <fichiers ciblés>` ; pas de suite complète (la CI de branche la joue).

## Livré

## Décisions

## Reports

## Revue

## Décisions

- Le refus de promotion sans approbation (Flow 6, étape 5) est une leçon montrée, pas une compétence à prouver : aucune étape ne l'exige. Le gate affiche « Approbation de livraison : 0 sur 1. » dès que staging sert v1.2.0, et l'instruction de `deployer_en_staging` invite à tenter la promotion. L'exiger demanderait une trace de refus nouvelle (intention ou `kind`), hors périmètre.
- Le push du tag (Flow 6, étape 2) est validé par l'étape du build, pas par celle du tag : `repo_state` ne lit que les refs locales, et le build exige le tag sur origin.

## Revue

### Passe 1 (2026-12-21, SHA revu a785e9a = 0909fff rebasé sur integ/pile-11 ; Opus)

CI de 186acb4 (run 50781223848) : verte sous Ubuntu (unshare -n compris) et Windows, installeurs verts, macOS en file au rendu. Empreintes inchangées.

- **Important, medium** (second avis 1), corrigé (186acb4) : l'étape `tagger_la_version` demandait aussi le push sans le juger. L'étape 1 ne demande plus que le tag annoté ; le push passe dans `construire_la_version`, qui ne réussit qu'avec le tag sur origin.
- **Important, medium** (second avis 3), corrigé (186acb4) : l'E2E réel vérifie le verdict de `tagger_la_version` sur le vrai `read_repo_state` (non passé avant le tag, passé après), dans les deux parcours.
- Second avis 2 rejeté (voir Décisions) ; low 4 rejeté (onglet par défaut à l'ouverture de la page, voulu) ; low 5 corrigé (test de cohérence de `DELIVERY_STATION` entre Python et JS) ; low 6 rejeté (`delivered` seule source, rendu DOM couvert) ; low 7 rejeté (outils de chain.yaml = outils du poste sondés par tools.toml ; la sonde est un lien de la barrière `rollback`).

### Passe 2 (2026-12-21, SHA revu 186acb4 ; Sonnet)

- Relecture limitée au correctif (a785e9a..186acb4) : aucun constat. Chaque étape demande ce qu'elle juge ; l'oubli du push est expliqué par le refus du build (« pas encore sur origin », « Poussez d'abord le tag ») et par les indices ; test de cohérence de `DELIVERY_STATION` effectif.
