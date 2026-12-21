---
story: "12.2"
key: 12-2-mettre-à-jour-l-application-sans-perdre-sa-progression
title: Mettre à jour l'application sans perdre sa progression
status: done
branch: story/12-2-migrations
ad: [AD-1, AD-8, AD-14, AD-20]
---

# Story 12.2 : Mettre à jour l'application sans perdre sa progression

Source : `epics.md`, section « Story 12.2 » ; FR-18, FR-20, NFR-7. Story pivot : elle fixe le mécanisme de migration que l'Epic 10 utilisera pour le schéma `deliveries` de `github.json`. v0.3 n'existe pas encore : les critères portent sur v0.1.0 et v0.2.0, et le dossier des fixtures accueille v0.3 sans changer le code.

## Livré

- Mécanisme commun, module pur `contracts/migrations.py` (feuille AD-1, sans entrée-sortie) : `migrate(data, current, MIGRATIONS)` rend une copie profonde mise à la version courante, en appliquant `MIGRATIONS[n]` (version `n` vers `n + 1`) dans l'ordre. Erreurs : `SchemaVersionError` (version absente, non entière, booléenne ou < 1), `FutureSchemaVersionError` (version plus récente), `MigrationContractError` (migration manquante, ou qui retire une clé de premier niveau : « en ajout seulement » est vérifié à l'exécution). `check_registry(current, MIGRATIONS)` vérifie que le registre couvre exactement `1 … current - 1`.
- Chaque propriétaire garde son registre et ses textes, et traduit les erreurs en `AppError` en français :
  - `engine/runfile.py` (`run.json`) et `github_sim` (`github.json`, AD-8) : leurs boucles de migration écrites à la main sont remplacées par `migrate` ; le message de version future dit maintenant que le fichier n'a pas été modifié.
  - `progress` (`progress.json`, AD-14) : nouveau registre `MIGRATIONS` et `load_progress(path)`, lecture versionnée et migrée en mémoire. `ensure_progress`, `ProgressStore.facts`, `ProgressStore.last_opened` et `report._base_dates` passent par elle (avant, seul `ensure_progress` contrôlait la version, sans migrer).
  - `install.json` : son propriétaire est l'installeur (`install.ps1`, `install.sh`), qui refuse déjà une version future sans rien modifier et réécrit le fichier en reprenant `installed_at` et `run_count`. Toujours en version 1, aucun code de migration ajouté ; l'application ne lit que `installed_at`.
- Migration au chargement, en mémoire seulement : un fichier lu n'est jamais réécrit par la lecture. Il passe à la version courante à la prochaine écriture de son propriétaire. Un fichier illisible, sans version ou d'une version future n'est jamais modifié.
- Fixtures réelles : `tests/fixtures/migrations/<version>/` avec `progress.json`, `run.json`, `github.json` et `install.json`, pour `v0.1.0` et `v0.2.0`. Les tests découvrent les dossiers eux-mêmes : ajouter `v0.3.0/` suffit à l'inclure.
- Tests :
  - `tests/test_migrations.py` : le mécanisme (ordre, copie, versions invalides, version future, migration manquante, clé retirée, registres) ; chaque fichier de chaque version chargé par son propriétaire, avec les valeurs attendues et le fichier inchangé octet pour octet ; versions future et absente refusées avec le message exact, fichier conservé ; une migration 1 → 2 simulée sur `progress.json`, appliquée à la lecture et écrite à la prochaine écriture.
  - `test_restart.py::test_apres_mise_a_jour_un_contenu_incompatible_garde_le_score_du_premier_coup` (lent, par version) : la progression et le `run.json` d'une version publiée sont placés dans un espace réel, puis le scénario change de façon incompatible. Le panneau propose « Recommencer » (`content_changed`, AC 2), qui ne garde ensuite que les faits du premier passage plus `scenario_reset`, avec un score du premier coup de `(1, 0, 0)`.
  - `test_install_ps1.py::test_mise_a_jour_depuis_une_version_publiee` : l'installeur reprend `install.json` de chaque version et laisse `progress.json` intact.

## Méthode des fixtures

1. `git worktree add --detach <scratch>/dojo-vX.Y.Z vX.Y.Z`, puis `uv sync` dans ce worktree.
2. `run.json` et `progress.json` viennent d'un pilote jetable, copié dans `tests/` du worktree et jamais commité. Il reprend `make_box` de `tests/test_restart.py` de la version et joue le premier passage du scénario de test `reprise` : un mauvais premier choix au quiz, « Rétablir », la bonne réponse, puis `git switch -c feature`. On le lance avec `uv run pytest --basetemp=<dossier>`, puis on prend `data/progress.json` et `data/workspaces/llm/reprise.A/run.json`. Les commits du setup sont déterministes : le `content_hash` et les SHA sont les mêmes que dans la version courante.
3. `github.json` : `uv run pytest --basetemp=<dossier> tests/test_colleague.py tests/test_pr_intents.py`, fichier de `test_approbation_automatique_q0` (une PR, deux checks, deux revues, une protection de branche).
4. `install.json` : `uv run pytest --basetemp=<dossier> tests/test_install_ps1.py` (installeur en simulation), fichier de `test_echec_telechargement_mess0` ; `app_dir` remplacé par un chemin neutre (`C:\Users\apprenant\…`).
5. Anonymat : aucun nom réel. Le relecteur « Sacha Martin » est le collègue simulé du contenu, et les dates sont celles de la génération.

Écarts de schéma constatés : aucun changement de `schema_version` entre v0.1.0 et v0.2.0, pour les quatre fichiers. Le seul écart est `checks[].sbom`, absent en v0.1.0 et ajouté en v0.2.0 avec la valeur par défaut `[]` du modèle pydantic : c'est un ajout compatible, sans migration. `run.json`, `progress.json` et `install.json` sont identiques en structure, et la fixture v0.2.0 est gardée quand même.

## Pour l'Epic 10 : ajouter une migration de `github.json`

1. `contracts/github.py` : passer `GITHUB_SCHEMA_VERSION` à 2 et `schema_version: Literal[1]` à `Literal[2]` sur `GithubState` ; ajouter le champ (`deliveries: list[Delivery] = []`).
2. `github_sim/__init__.py` : écrire `_migrate_1_to_2(data) -> data` qui ajoute la clé (`return {**data, "deliveries": []}`), sans retirer ni renommer aucune clé, puis l'enregistrer dans `MIGRATIONS = {1: _migrate_1_to_2}`. `migrate` pose lui-même `schema_version`. Une migration qui retire une clé lève `MigrationContractError`.
3. Seul `github_sim` lit et écrit `github.json` (AD-8) : la migration s'applique dans `_read_raw`, donc dans `load`, `init` et `canonical_digest`. Avant de modifier l'empreinte, vérifier que `canonical_digest` exclut ou normalise le nouveau champ : un espace migré ne doit pas paraître changé.
4. Tests : `test_chaque_proprietaire_a_un_registre_complet` échoue tant que la migration n'est pas enregistrée. Les fixtures v0.1.0 et v0.2.0 (version 1) doivent passer par la migration : ajouter dans `test_github_json_d_une_version_publiee` `state.deliveries == []`. Les instantanés (`snapshots/<id>/github.json`) se relisent par `load`, ils sont donc migrés aussi.
5. Après la publication de v0.3.0, ajouter `tests/fixtures/migrations/v0.3.0/` par la même méthode.

Même recette pour `run.json` (`engine/runfile.py`, `RUN_SCHEMA_VERSION`) et `progress.json` (`progress/__init__.py`, `SCHEMA_VERSION`).

## Décisions

- Le module commun est dans `contracts`, la seule feuille importable par `engine`, `github_sim` et `progress` sans enfreindre AD-1. Il est pur et ne fait aucune entrée-sortie : chaque propriétaire garde ses fichiers, ses messages et ses classes d'erreur.
- Pas de réécriture du fichier au chargement, ni de copie de sauvegarde : la lecture ne modifie rien, et l'écriture suivante, déjà atomique, met le fichier à jour. Une sauvegarde `.vN` avant la première écriture migrée n'aurait d'intérêt qu'avec une migration réelle. À reconsidérer avec la première, à l'Epic 10.
- « En ajout seulement » est vérifié à l'exécution, sur les clés de premier niveau. Les clés imbriquées relèvent de la revue de chaque migration.
- `progress.json` : les lectures de faits et du rapport refusent désormais une version future, au lieu de la lire telle quelle. Le CLI refusait déjà de démarrer dans ce cas (`ensure_progress`), et `open_station_workspace` (9.6) rattrape `AppError`.
- AC 2 : la fixture est un premier passage terminé, donc `check_resume` rend `finished`, pas `content_changed`. Le catalogue n'offre pas « Reprendre » pour un scénario terminé, et c'est le panneau de l'espace qui propose « Recommencer » (`content_changed`). Le cas d'un scénario en cours au contenu changé est déjà couvert par `test_reprise.py` (`hash` → `content_changed`).

## Reports

- `install.sh` n'a pas de fixture POSIX : les tests `test_install_sh.py` sont sautés sous Windows, et le poste n'a pas de distribution WSL. Les deux installeurs n'ont qu'un `schema_version` 1 : rien à migrer aujourd'hui. Fixture POSIX à produire sous Linux ou macOS à la première version 2 d'`install.json`.
- v0.3.0 : ajouter son dossier de fixtures après le tag (méthode ci-dessus).

## Revue

### Passe 1 (2026-12-20, SHA revu 2e42e52, CI verte)

Revue Opus, branche à jour de `main` (0fe52a7), run 50606886611 vert sur les trois OS.

- Important · medium · second avis 3 · corrigé : la migration n'était jouée que sur `progress`, par monkeypatch. Ajout d'une preuve par propriétaire sur les fixtures réelles de chaque version, avec un registre de test injecté (versions de production inchangées) : `run.json` (`load_run` migre en mémoire, fichier intact, `save_run` écrit la version 2), `github.json` (chemin de lecture unique `_read_raw`, sous `load` et `canonical_digest` ; `GithubState` reste en `Literal[1]`, le test s'arrête avant le modèle) et `progress.json` par les lectures de faits (`facts`, `progress`).
- Nit · medium (second avis) · second avis 1 · rejeté : pas de régression atteignable. Un `progress.json` sans `schema_version` empêchait déjà le lancement sur `main` (`ensure_progress` dans `cli.start_instance`) ; il ne peut apparaître qu'édité à la main pendant la session. La page ne tombe pas : `/api/catalogue` et `/api/report` rendent la cause et l'action en français (`reason_text`), que `main.js` affiche, comme pour un JSON illisible (`test_progression_illisible_dit_la_cause`, déjà en place). Lire des faits d'un fichier sans version serait l'inverse d'AD-20.
- Nit · medium (second avis) · second avis 2 · rejeté, avec preuve ajoutée : même chemin. Une version future bloque déjà le lancement (`test_version_future_non_modifiee_et_message_clair`) ; en cours de session, le catalogue et le rapport affichent « … écrit par une version plus récente de DevSecOps Dojo ; il n'a pas été modifié. Mettez DevSecOps Dojo à jour, puis relancez-le. », et le fichier reste intact. C'est la règle d'AD-20 (erreur claire, fichier non modifié), pas une question de produit : rien dans `decisions-a-confirmer.md`. Test par les routes : `test_report.py::test_progression_d_une_version_future_dit_quoi_faire_sans_rien_modifier`.
- Nit · low · second avis 4 · rejeté : la fixture vient d'un vrai passage (mauvais premier choix) et ne se réécrit pas sans rejouer la version. La conservation est prouvée sans dépendre du score 0 : `quiz_total == 1` après « Recommencer » et les faits du premier passage identiques en tête de liste. `content_changed` en cours de scénario est couvert par `test_reprise.py` (fiche, Décisions).
- Nit · low · second avis 5 · rejeté : `MigrationContractError` signale une erreur de code (registre incomplet), attrapée en CI par `test_chaque_proprietaire_a_un_registre_complet` ; la traduire en message à l'apprenant masquerait le défaut.
- Nit · low · second avis 6 · rejeté : aucune version publiée n'a écrit de `schema_version` 0 ou négatif (fixtures v0.1.0 et v0.2.0 en 1).
- Nit · low · second avis 7 · reporté (déjà dans Reports) : fixture `install.sh` à produire sous Linux ou macOS à la première version 2 d'`install.json`.
- Nit · low · second avis 8 · rejeté : v0.2.1 ne change que le style du rapport (`git diff v0.2.0 v0.2.1` sur `progress`, `engine/runfile.py`, `github_sim`, `contracts`, installeurs) : schémas identiques à v0.2.0.
- Complexité : 0 constat. `migrate` fait une copie profonde par lecture de `progress.json` (deux par requête `/api/catalogue`), en O(n) comme le décodage JSON qui la précède.

Tests : `ruff check .` ; `pytest -n auto` sur `test_migrations`, `test_restart`, `test_install_ps1`, `test_progress_facts`, `test_progress_engine`, `test_report`, `test_catalogue`, `test_catalogue_parcours`, `test_reprise`, `test_local_server`, `test_github_sim`, `test_workspace_manager`, `test_summary`, `test_stations_pr`, `test_quiz`, `test_hints`, `test_designation`, `test_architecture` (lents compris) : 384 réussis.

### Passe 2 (2026-12-20, SHA revu f957891, CI verte sur 2e42e52 ; correctif de la passe 1 non encore poussé)

Relecture de `git diff 2e42e52..f957891` seulement. Aucun constat.

- Injection du registre : `monkeypatch.setattr` sur les attributs de module (`RUN_SCHEMA_VERSION`, `MIGRATIONS`, `GITHUB_SCHEMA_VERSION`, `SCHEMA_VERSION`), restaurés à la fin de chaque test ; chaque worker `-n auto` est un processus distinct, pas de fuite. Les fonctions lisent bien ces globaux à l'appel.
- Les tests échouent sans l'appel à `migrate` : mutation vérifiée (`return data` à la place de `migrate(...)` dans les trois propriétaires), 6 tests rouges, sources restaurées.
- `github.json` : `load` et `canonical_digest` passent par `_read_raw` avant `GithubState.model_validate` ; pas de trou.
- Fixtures copiées dans `tmp_path` (`_place`), jamais modifiées sur disque ; `run.json` et `github.json` comparés octet à octet.
- Version future : le test compare le contenu exact du fichier après les deux routes.
- Complexité : 0 constat.

Tests : `ruff check .` ; `pytest -q -n auto tests/test_migrations.py tests/test_report.py`.

### Fixtures v0.3.0 (2026-12-21, après le tag ; 5c1befa)

- `tests/fixtures/migrations/v0.3.0/` générées par la méthode ci-dessus sur le tag `v0.3.0` : `schema_version` run=1, progress=1, install=1, github=2. Écarts avec v0.2.0 : `github.json` en version 2 avec `deliveries` ; `install.json` avec `versions.trivy` (0.77.0) ; `run.json` et `progress.json` de même forme. `test_une_migration_de_github_json_s_applique_au_chargement` : une fixture déjà en version 2 se relit telle quelle ; la preuve 1 → 2 reste sur v0.1.0 et v0.2.0.
- Second avis (Haiku) : 0 high ou medium. Low acceptés sans correctif : la branche « déjà en version 2 » sortirait sans preuve si une ancienne fixture était régénérée en version 2 (aucune ne l'est) ; `head_sha` de la PR diffère de v0.2.0 (non lu par les tests) ; `run.json` identique octet pour octet à v0.2.0 (code inchangé, cohérent).
