---
story: "10.2"
key: 10-2-construire-la-version-taguée
title: Construire la version taguée
status: in-progress
branch: story/10-2-build-version
ad: [AD-1, AD-8, AD-9, AD-12, AD-20, AD-21]
---

# Story 10.2 ★ : Construire la version taguée

Source : `epics.md` « Story 10.2 » (l. 2382, critères à suivre mot pour mot) ; spine **AD-21** (règle complète, schéma `deliveries`) ; EXPERIENCE.md > Livraison, points « Onglet Livraison », 1 et 2 (l. 390) ; DESIGN.md > Livraison (l. 486, `build-artifact` l. 257 et 491) ; décisions d'Anaël de la section « Préalable C1 » de `run-autonome.md`. Base : `main` `53cff1d`. dev-story sur Opus (story pivot : elle fixe les contrats de 10.3 à 10.5 et 11.3).

## Périmètre (et rien d'autre)

1. **Schéma v2** : `contracts/github.py` en `schema_version` 2 avec `deliveries` (forme exacte d'AD-21 : `approvals_required`, `releases[]`, `environments.{staging,prod}` avec `serving`, `history`, `probe`). La fiche 12.2 (« Pour l'Epic 10 », recette à suivre) écrivait `deliveries: list[...]` : **AD-21 prévaut** (dict par défaut, deux environnements vides). Les champs d'environnement, d'approbation et de sonde sont posés dans le schéma mais restent inertes (10.3).
2. **Migration 1 → 2** : `github_sim` `MIGRATIONS = {1: _migrate_1_to_2}` (ajout seul) ; `canonical_digest` ignore `schema_version`, un `deliveries` égal au défaut, les sorties de build et de sonde, `duration_ms`, `at` et `artifact.sha256`. Fixtures v0.1.0 et v0.2.0 de 12.2 : `deliveries` par défaut, empreinte canonique inchangée.
3. **Gabarits** `content/exercise/{llm,no_ai}/pyproject.toml` : `[build-system]` (`requires = ["uv_build>=0.11,<0.13"]`, `build-backend = "uv_build"`), `tool.uv.package = false` gardé, `uv.lock` inchangé (à vérifier par diff) ; `src/inventory/health.py` présent dans les deux (sonde de 10.3 : code de sortie 0, message court ; créez-le s'il manque, sans le brancher). Empreintes : `uv run python scripts/update_fingerprints.py`, committées ; la CI les compare sur les trois OS.
4. **`content/delivery.yaml`** : argv du build (`uv build --wheel --offline --no-python-downloads` + dossier de sortie) et, déjà déclaré pour 10.3, argv de la sonde. Chargé et validé (pydantic, refus d'une clé inconnue).
5. **Intention `delivery_build{tag}`** (AD-17, opération de la file, état `command`) : acceptée seulement pour un tag annoté SemVer présent sur `origin`, sinon 409 « Poussez d'abord le tag : `git push origin v1.3.0`. ». `ci` clone `origin.git` en `--shared` dans `ci/build-<tag>/` au commit du tag ; concordance `project.version` == tag sans `v` vérifiée **avant** le build, sinon 409 avec le texte exact d'EXPERIENCE.md, sans artefact. Build par `toolrun` (uv résolu par AD-16, environnement hermétique d'AD-12, hors ligne). Réussite : `github_sim` seul copie la roue dans `artifacts/<tag>/` avec son sha256 et écrit `releases[]` ; échec ou erreur : sortie verbatim gardée, `artifact: null`. Pas de reconstruction d'une version construite, sauf après `error`. `kind` `delivery_updated` émis.
6. **Ops de setup** `tag` et `build_release` (registre `scenarios/ops/`, modèles pydantic). `build_release` est le seul appel à `ci` permis au setup (pas le pipeline).
7. **Tag publié immuable** : `hooks.pre_receive` refuse mise à jour ou suppression d'une `refs/tags/*` déjà dans `origin.git`, en français sur stderr : « Refusé par le GitHub simulé : la version `v1.2.0` est déjà publiée. Une version publiée ne se réécrit pas : publiez `v1.2.1`. » (version suivante = correctif + 1). Créer un tag reste libre. Couvre le report « second avis 4 » de la fiche 10.1.
8. **Front** : onglets « PR » / « Livraison » de la vue Distant + PR (`remote.js`, clavier comme `pipeline-tabs`, « · nouveau » sur l'onglet caché qui change) ; projection `delivery_tab` (vrai si `origin` porte un tag annoté ; les scénarios Station 4 viendront en 10.5) ; lignes de version (récent d'abord, « pas encore sur origin » + bouton inactif avec raison), `build-artifact` (états ✓ / ✗ / ⚠ / « En cours » + chronomètre, nom de roue, tag, commit, sha256 abrégé, « Voir la sortie » en `tool-output`, « Relancer le build » sur erreur), onglet vide avec le texte d'EXPERIENCE.md, annonce `aria-live`. `element_id` `artifact:<tag>` déclaré au registre des volets. Pas encore d'`env-card` ni de `promotion-gate` (10.3) : pas de bouton « Déployer en staging » actif.

## Contrats à ne pas casser

- AD-1 : seul `github_sim` écrit `github.json` et `artifacts/` ; seul `procs` crée des processus (via `toolrun`). AD-13 : rien en réseau, `--offline`. Identifiants en anglais, textes en français (vouvoiement).
- Barrières en kebab-case (`tag-semver`, `delivery-approval`, `rollback`) ; noms d'intentions, `kind`, `element_id` et ops exactement ceux de la section « Contrats partagés en cours » de `run-autonome.md`.
- Instantanés (AD-6) : `artifacts/` copié s'il existe, hors empreinte. `ci/build-<tag>/` jetable.
- Contrôle d'accessibilité de 12.3 (`tests/test_accessibilite.py`) : le nouveau CSS et les nouvelles vues doivent le passer (contrastes, ARIA, cibles 24 px, 320 px). C3 change en parallèle `tokens.css` et ce test : ne touchez à aucun des deux.

## Tests attendus

`tests/test_delivery_build.py` (nouveau) : build réussi hors ligne (roue `inventory-1.2.0-py3-none-any.whl`, sha256), deux builds même empreinte, tag local seulement → 409, commit sans tag → 409, version discordante → 409 sans artefact, build en échec (sortie verbatim, pas d'artefact), pas de reconstruction ; `pre-receive` refuse `push -f` et suppression d'un tag publié, accepte un nouveau tag ; migration des fixtures v0.1.0 et v0.2.0 (`deliveries` par défaut, empreinte canonique inchangée, `test_chaque_proprietaire_a_un_registre_complet` vert) ; ops `tag` et `build_release`. Test du DOM de l'onglet Livraison sur le modèle des tests existants de `remote.js`. Marquer `slow` les builds réels si besoin.
Local : `uv run ruff check .` et `uv run pytest -q -m "not slow" -n auto <fichiers ciblés>` ; pas de suite complète (la CI de branche la joue).

## Livré

_(à remplir par dev-story)_

## Décisions

_(à remplir)_

## Reports

_(à remplir)_
