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
3. **Gabarits** `content/exercise/{llm,no_ai}/pyproject.toml` : `[build-system]` (`requires = ["uv_build>=0.11"]` (sans borne haute ; AD-21 amendé, voir Journal 20:43), `build-backend = "uv_build"`), `tool.uv.package = false` gardé, `uv.lock` inchangé (à vérifier par diff) ; `src/inventory/health.py` présent dans les deux (sonde de 10.3 : code de sortie 0, message court ; créez-le s'il manque, sans le brancher). Empreintes : `uv run python scripts/update_fingerprints.py`, committées ; la CI les compare sur les trois OS.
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

Commits 5894e08 (serveur), 2860ce2 (front), f2bf272 (terminal, instantanés) ; `uv.lock` des gabarits inchangés.

- Schéma v2 (`contracts/github.py`) : `deliveries` à la forme d'AD-21 ; environnements, approbations et sonde inertes. `element_id` `artifact:<tag>`.
- Migration `_migrate_1_to_2` (ajout seul, copie profonde) ; `canonical_digest` ignore `deliveries` par défaut, sorties, `duration_ms`, `at`, `artifact.sha256` ; fixtures v0.1.0 et v0.2.0 à l'empreinte d'avant.
- Gabarits `llm` et `no_ai` : `[build-system]` `uv_build>=0.11` (sans borne haute, fe1b816), `package = false` gardé ; `src/inventory/health.py` (code 0, non branché) ; 20 empreintes régénérées.
- `content/delivery.yaml` (argv du build `--offline --no-python-downloads --out-dir {out}`, argv de la sonde), lu par `ci.delivery.load_delivery` (pydantic strict).
- Intention `delivery_build{tag}` (`engine/delivery_intents.py`, `ci/delivery.py`) : 409 en français (tag local ou absent, non SemVer, léger, déjà construit, en cours ou en échec, version discordante au texte d'EXPERIENCE.md) ; clone `--shared` dans `ci/build-<tag>/`, build par `toolrun` ; `github_sim` seul copie la roue dans `artifacts/<tag>/` avec son sha256 ; échec ou erreur verbatim, `artifact: null` ; code 0 sans roue = erreur ; seule une version en erreur se relance ; `delivery_updated` à `running` puis au résultat.
- Ops de setup `tag` (annoté, date fixe, `push` facultatif) et `build_release` (`expect`) ; `run_setup` et `SetupContext` portent les `settings`.
- `pre-receive` : refus de déplacer ou supprimer une `refs/tags/*` déjà publiée (texte exact, correctif + 1) ; le terminal ajoute ce message après la sortie de git.
- Instantanés : `artifacts/` copié, retiré à la restauration d'un instantané sans lui, hors empreinte.
- Projection `remote.delivery_tab` et `remote.delivery.rows` (ordre SemVer décroissant, raison du bouton inactif, onglet vide, `announce_text`).
- Front (`remote.js`, `views.js`, `remote.css`) : onglets PR / Livraison (`role=tab`, clavier, « · nouveau »), lignes de version, `build-artifact` (✓ ✗ ⚠ « En cours » + chronomètre, roue, tag, commit, sha256 abrégé, « Voir la sortie », « Relancer le build »).
- Tests : `test_delivery_build.py` (26, builds `uv build` réels hors ligne), `test_delivery_dom.py` (5), voisins réalignés.

## Décisions

- AD-21 prévaut sur la forme `list` de la fiche 12.2. `canonical_digest` fige `schema_version` à 1 au lieu de la retirer : seule façon de garder l'empreinte exacte d'un espace migré.
- `is_semver`, `semver_key`, `next_patch` déplacés dans `contracts.github` (feuille) ; `terminal.parse` réexporte `is_semver`.
- `ci.delivery.build_release` enchaîne (`build_candidate`, `start_build`, build, `record_build`), `github_sim` décide et écrit ; intention et op partagent ce chemin.
- « En cours » : la file ne publie la projection qu'en fin d'opération, donc le front affiche la carte « En cours » dès le clic jusqu'à l'état final ou le retour au repos ; un `running` projeté s'affiche aussi.
- Code non nul de uv = `failure` ; outil absent, délai, interruption, roue manquante = `error`.
- Message du terminal seulement si `pre-receive` est posé et que git a transmis la mise à jour (force, `+refspec`, suppression).
- Builds réels en test par les interpréteurs de `DEVSECOPS_DOJO_EXERCISE_DATA` (jonction sous Windows, lien ailleurs) ; ignorés en local sans elle, en échec en CI.

## Reports

- 10.5 : onglet Livraison ouvert par défaut dans un scénario de la Station 4, `delivery_tab` vrai pour la Station 4 et l'entretien RSSI.
- 10.3 : `env-card`, `promotion-gate`, sonde, « Déployer en staging ».
- ~~uv 0.13 et au-delà~~ : report faux (uv 0.14 cherchait uv_build sur PyPI, CI rouge) ; corrigé par fe1b816, plage sans borne haute et test de concordance.
- Nom de la roue non comparé à `inventory-<version>-py3-none-any.whl` (une seule roue suffit).
- Chronomètre remis à zéro au rechargement en plein build (pas d'heure de début dans `build`).
- `git push -f --tags` : refusé par le hook, expliqué au terminal seulement pour les tags nommés.
- Fixtures v0.3.0 après le tag de release (recette 12.2).
- Audit manuel (320 px, lecteur d'écran) de l'onglet Livraison, avec 12.3.

## Revue

### Passe 1 (2026-12-20, SHA revu d008aa9, CI verte)

- Important · medium · second avis 1 · corrigé (5371c21, renommé 17f9dab au rebase) · une version restée `running` (copie de roue en OSError, exception imprévue, arrêt brutal) bloquait sa reconstruction et désactivait le bouton des autres versions : `record_build` rend `error` sur OSError, `build_release` passe la version en `error` sur toute exception, `github_sim.abandon_builds` à l'ouverture de l'espace (hors restauration en attente) ; 3 tests.
- Nit · low · second avis 2 · rejeté · double message du refus de tag : exigé par le critère (« la sortie de git est suivie de… ») et par le point 7 (texte du hook sur stderr) ; même schéma que la protection de branche (7.5).
- Nit · low · second avis 3 · corrigé · `tests/test_delivery_build.py` ajouté à l'étape `unshare -n` de la CI (build réel sans réseau, vert sous Linux).
- Nit · low · second avis 4 · corrigé en partie · tag de tag pelé jusqu'au commit (`gitio.tags`) ; un tag visant un arbre ou un blob reste ignoré (« n'existe pas sur origin »), cas exotique.
- Nit · low · revue · reporté · front : « En cours » peut rester affiché jusqu'au rechargement si un refus dans la file passe sans que l'état occupé soit vu ; une relance après erreur ne montre pas « En cours ».
- Nit · low · écart déclaré · accepté · `canonical_digest` fige `schema_version` à 1 : même effet sur l'empreinte que l'ignorer.
- Nit · low · écart déclaré · accepté · builds réels ignorés en local sans `DEVSECOPS_DOJO_EXERCISE_DATA`, en échec en CI sans elle ; 5 `slow` joués en local par une jonction vers les interpréteurs de uv, verts.
- Nit · low · écart déclaré · accepté · `settings` ajouté à `run_setup` et `SetupContext` : additif et optionnel, appelants compatibles (contrat pour 10.3, 10.4, 11.3).
- Complexité : 0 constat.

### Passe 2 (2026-12-20, SHA revu 17f9dab, CI verte)

- Nit · low · reviewer · reporté (avec le « En cours » du front, passe 1) · sur une exception imprévue, `build_release` passe la version en `error` sans émettre de `delivery_updated` (seul `running` l'a été) ; le front ne voit `error` qu'au rafraîchissement suivant.
- Nit · low · reviewer · rejeté · pas d'`abandon_builds` quand une restauration est en attente : la reprise réécrit `github.json` depuis l'instantané, qui ne peut pas contenir de build `running` (une seule opération de la file).
- Vérifié, sans constat · AD-1 et concurrence (`abandon_builds` par `load` et `_save`, avant `engine.start()` ou dans l'opération de la file, AD-20 exclut un second processus) ; empreinte (`running` → `error` seulement pour un état anormal, `artifacts/` hors empreinte) ; relance après `OSError` (`remove_tree` puis réécriture, sinon `error` relançable) ; tag de tag (`test_un_tag_de_tag_mene_a_son_commit`).
- Tests : chaque correctif retiré fait échouer son test (aucun ne passe à vide) ; 29 rapides verts ; CI verte sur les trois OS (run 50675856657), `unshare -n` compris.
