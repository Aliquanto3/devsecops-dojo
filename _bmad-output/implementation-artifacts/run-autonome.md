# Run autonome — plan et état (v0.3)

Fichier d'état de l'orchestrateur, à relire en premier après chaque `/clear`. Lu par `/agent-cost-kit:avancement-run`.
Source des statuts : `sprint-status.yaml` (même dossier). Source des stories : `_bmad-output/planning-artifacts/epics.md` (Epic 10 l. 2348, Epic 11 l. 2480).
Run précédent (v0.1 et v0.2, Epics 1 à 9) : `archive/run-autonome-v0.1-v0.2.md`, dont les « Contrats partagés » restent valables.
Préparé le 2026-12-20, sur la base de main `b4e7aac`.

## Périmètre

| Périmètre | Epics | Note |
|---|---|---|
| Dans le run | Epics 10 à 13 | Station 4 · Livraison, entretien RSSI, release v0.3.0 ; de l'Epic 12, seulement 12.2 (dev) et la partie agent de 12.3 (élargi le 2026-12-20 sur demande d'Anaël) ; Epic 13 (13.1 à 13.3, élargi le 2026-12-21 par Anaël) |
| Hors run | Epics 6, 9 et 12 (en partie) | 6.7 et 9.5 (recettes en attente), 12.1, 12.4 et 12.8 (mixtes, après v0.3.0), 12.5 à 12.7 (humaines), audit manuel de 12.3 : jamais confiés à un agent |

Au plus 3 stories en développement à la fois, chacune dans son worktree.
Plafond global : 5 agents actifs à la fois sous Windows (développement, revue et rebase confondus).

## Préalable C1 (humaine) : UX et architecture de la Station 4

**Livré le 2026-12-20** en session supervisée avec Anaël (commit `304bad7`) :
- UX : `EXPERIENCE.md` > Livraison réécrite, Flow 6 (UJ-5), question ouverte 1 fermée ; `DESIGN.md` > Livraison (onglets, `build-artifact`, `env-card`, `promotion-gate`, confirmation du rollback), jeton `warning-rule`.
- Spine : **AD-21** (artefact, sonde, schéma `deliveries`, migration 1 → 2, tag publié immuable), amendements d'AD-2, AD-5 à AD-9, AD-17 et AD-20 ; Deferred levé.
- `epics.md` : critères de 10.2 à 10.5 précisés (barrières en kebab-case, `success-soft` au lieu d'`accent-soft` pour le gate approuvé, conforme à DESIGN.md).

Décisions de produit d'Anaël (les quatre premières en UX, les trois dernières sur les sujets relevés pendant le run) :
1. « Servir » = **sonde de santé réelle** : après chaque déploiement, promotion ou rollback, la version servie est exécutée (`python -P -m inventory.health`, roue sur `PYTHONPATH`, `INVENTORY_ENV`) ; aucun serveur ni port.
2. **Concordance** de la version du projet (`pyproject.toml`) et du tag : sinon le build est refusé, avec son explication.
3. **Promotion à deux conditions** : approbation de livraison (1, quatre yeux) et sonde de staging qui répond. La version défaillante du scénario rollback passe staging et casse en prod.
4. **Un seul rollback**, puis bouton inactif avec sa raison ; la version quittée est « retirée ».
5. **Tag publié immuable** : `pre-receive` refuse la réécriture (`git push -f`) ou la suppression d'un tag déjà sur `origin`, avec explication (dans 10.2).
6. **Sauvegarde avant migration** : seulement pour `progress.json`, à sa première migration (rien en v0.3) ; `github.json` se reconstruit par « Recommencer ».
7. **Jeton `warning` du thème clair foncé** à `#B45F06` (3,95:1) : il ne sert qu'aux trois bordures ; l'exemption de 12.3 tombe (correctif C3).

Choix techniques (décision de l'orchestrateur de C1, consignés dans AD-21) : artefact = roue `uv build --wheel --offline` (backend `uv_build` intégré à uv, reproductible, rien à télécharger, vérifié le 2026-12-20 avec uv 0.12.23 et un cache vide) ; `[build-system]` ajouté aux deux gabarits sans changer leur `uv.lock` (vérifié), donc empreintes de référence à régénérer sur les trois OS dans 10.2 ; une montée de version d'un scénario réécrit aussi la version d'`inventory` dans `uv.lock`.

## Règles

1. **Type de story** (ligne `**Type :**` d'epics.md)
   - `dev` : fiche courte de la story (≈ 50 lignes, `N-M-<titre>.md` dans ce dossier, écrite par l'orchestrateur d'après epics.md et le spine) → `agent-cost-kit:dev-story` → `agent-cost-kit:second-avis` → `agent-cost-kit:reviewer` (avec la liste du second avis) → intégration.
   - `mixte` (11.5) : l'agent prépare et publie, puis la story reste en `review` avec « attente humaine » au journal (SM-10, SM-7).
   - `humaine` (C1) : jamais confiée à un agent.
2. **Modèle** : `dev-story` sur Sonnet, sauf ★ sur Opus. Reviewer sur Opus. Deux échecs Sonnet : reprise sur Opus. Un échec Opus : `blocked`, notification, on continue.
3. **Pas d'imbrication** : seul l'orchestrateur lance des agents ; appels bloquants et attendus, jamais en arrière-plan.
4. **Tests** : ruff et `uv run pytest -q -m "not slow" -n auto <fichiers>` en local ; la CI de branche sur les trois OS est la seule suite complète et la porte de fusion. Attente : `gh run watch <id> --interval 60`.
5. **Revue** : une passe du reviewer seulement avec l'état de la CI de la branche dans le prompt (`gh run list --branch <branche> --limit 1`). CI rouge : corriger d'abord. Toute CI rouge va au journal, même corrigée dans la foulée. Faire rebaser la branche avant le second avis et la revue.
6. **Intégration** (méthode du run précédent) : piles `integ/pile-N` (merges `--no-ff`), CI de la pile, avance rapide de `main`. `main` n'est pas protégée : push sur `main` autorisé pendant le run. Journaliser `fusion` seulement après avoir vérifié que `main` contient le commit (`git log -1`).
7. **Fichiers d'état** (ce fichier, `sprint-status.yaml`, fiches) : jamais dans une branche de story ; commits `chore: suivi du run autonome` directement sur `main`.
8. **Questions de produit, de méthode ou de publication** : l'orchestrateur ne tranche que le technique. Le reste va dans `decisions-a-confirmer.md` (à créer à côté de ce fichier au premier besoin : story, question, réponse proposée, statut), avec une ligne `attente humaine` au journal ; le run avance sur le reste.
9. **Release** (11.5) : tag et release seulement après une CI verte de `main` sur le commit tagué, et avec l'accord explicite d'Anaël dans la session.
10. **Lignes de coupe v0.3** (epics.md) : élément 1 = historique de l'`env-card` (10.4), élément 2 = export CSV (11.4). Couper demande l'accord d'Anaël, proposé par notification.
11. `git worktree prune` avant chaque lancement ; worktrees supprimés en fin de run seulement. Heure du journal prise par `date`. `uv run python`, jamais `python` nu.

## Sessions autorisées à modifier le périmètre

- (aucune)

## Contrats partagés en cours

Décidés tôt, envoyés aux agents en cours. Ceux du run précédent restent valables (voir l'archive, section « Reprise »).

- `barrier_id` en kebab-case, comme ceux de `content/chain.yaml` et des scénarios (`secret-scan`, `lint`, `tests`, `coverage`, `review`, `protection`, `static-analysis`, `dependencies`) : la Station 4 prend `tag-semver`, `delivery-approval`, `rollback` (epics.md écrit `tag_semver` et `delivery_approval` : décision technique de l'orchestrateur du 2026-12-20, pour garder une seule convention). `content/barriers.yaml` décrit les 11 : les neuf de l'addendum plus `lint` et `tests`, déjà cités.
- `content/barriers.yaml` (11.1) décrit les barrières (risque, preuve, correspondances) ; `content/chain.yaml` reste la seule source « station livrée » et n'y fait que référencer des `barrier_id`. Aucune description en double.
- `element_id` : `tag:<nom>`, `env:<staging|prod>`, `barrier:<id>` (AD-2).
- Ops de setup de livraison (AD-21, révisé par C1) : `tag` et `build_release` créées par 10.2, `deploy_release` et `approve_delivery` par 10.3 ; 10.4 et 11.3 les réutilisent. Type d'étape `delivery_state` créé par 10.3.
- Livraison (AD-21) : intentions `delivery_build`, `delivery_deploy`, `delivery_promote`, `delivery_request_approval`, `delivery_rollback{env}` ; `kind` `delivery_updated` ; `element_id` `artifact:<tag>`, `approval:<tag>:<n>` ; `content/delivery.yaml` (argv du build et de la sonde) ; `github.json` en `schema_version` 2 (clé `deliveries`), migration `_migrate_1_to_2` dans 10.2 ; `artifacts/<tag>/` écrit par `github_sim` seul.
- Étape `rssi_question` (11.2) : `choice_id` dans `answer_submit{slots, step_id}`, case `proof` de désignation ; schéma YAML dans la fiche 11.2, section « Pour 11.3 ».
- Chargeur des barrières (11.1) : `devsecops_dojo.barriers` (`read_barriers` strict, `load_barriers` tolérant, `barrier_ids`). Fiche (11.4) : page `/fiche` (v0.3), `/api/fiche`, `/api/fiche/export?format=html|csv`.
- Migrations (12.2) : `contracts/migrations.py` (`migrate`, `check_registry`), registre `MIGRATIONS` par propriétaire ; lecture et écriture des fichiers d'état par `wsfs.read_bytes_retrying` / `replace_retrying` (C2).

## Brief

- **Tâche du run** : implémenter les Epics 10 et 11 (Station 4 · Livraison, entretien RSSI) jusqu'à la release v0.3.0, sans Anaël sauf pour C1, les décisions de produit et la publication.
- **Intention courante** : V3 close le 2026-12-20 (10.3 fusionnée, `8aa0472`) ; reprise le 2026-12-21 sur V4 (10.4 · 11.3 · 13.1), puis V4bis (cadrage 13.2), V5 (10.5), V7 (11.5), V8 (13.3 après la décision d'Anaël sur 13.2). Fusionnées sur main : 10.1, 11.1, 12.2, 11.2, 11.4, C2, 12.3 (partie agent, audit manuel en attente), C3, 10.2, 10.3.
- **Plan des vagues restantes** : V2 (10.2 · C3) → V3 (10.3) → V4 (10.4 · 11.3) → V5 (10.5) → V7 (11.5, release v0.3.0 avec accord d'Anaël). À la reprise : `git worktree prune`, relire la section « Préalable C1 » (décisions), AD-21 du spine et les reports des fiches 10.1, 11.2 (alias de checks pour 11.3), 12.2 (« Pour l'Epic 10 »). C3 se fait avant l'audit manuel de 12.3 (Anaël y verra les bordures foncées).
- **Artefacts utiles** : spine (`ARCHITECTURE-SPINE.md`, AD-2, AD-4, AD-7, AD-8, AD-14, AD-17, AD-18), `EXPERIENCE.md` (§ Livraison l. 387), `DESIGN.md` (§ Livraison l. 479), `content/chain.yaml`, `content/terminal-allowlist.yaml`, `scripts/update_fingerprints.py`.
- **Pièges rencontrés** : instabilité Windows de `run.json` « illisible » dans `test_stations_pr.py` (lecture pendant un `os.replace`), corrigée par C2 (`wsfs.read_bytes_retrying`, `replace_retrying`) ; à surveiller sur les CI suivantes ; empreintes à régénérer sur les trois OS quand un setup change.

## Reprise après le redémarrage du 2026-12-21 (à lire en premier)

Aucun agent actif à la pause ; tout est poussé. À faire, dans l'ordre :
1. `git worktree prune`, relevé du pool non paginé, `git log -1` sur main.
2. **13.1** (`story/13-1-epinglage-gabarits`, 1b93545, wt-c3) : second avis fait (fiche) ; lire la CI de branche (run 50759644030), puis reviewer Opus.
3. **11.3** (`story/11-3-entretien-rssi`, 837b696, wt-11-2) : second avis fait mais interrompu (fiche, section « Second avis » : 1 medium gitleaks du terminal, 4 low, points non vérifiés) ; lire la CI (run 50761355349), puis reviewer Opus avec cette liste et les points non vérifiés.
4. **10.4** (`story/10-4-rollback`, WIP 0641acb, wt-10-3) : relancer dev-story Sonnet sur la section « Reprise » de la fiche (tests à relancer, commit final), puis second avis et revue.
5. **13.2** (`docs/13-2-cadrage-trivy`, WIP 72ae78c, wt-11-1) : brouillon complet (recommandation B, terminal, Trivy 0.77.0) ; reste les durées macOS (`MACOS_A/B/C`) à lire dans le run 50761345164 (`gh run view 50761345164 --log | grep "Mesures macos-latest" | grep MESURE`), vérifier la page unique, commit final ; puis supprimer `spike/trivy-mesure` (local et distant) ; fusionner la note sur main ; arbitrage dans `decisions-a-confirmer.md`, ligne « attente humaine », notification. Téléchargements (~6,5 Go) dans le scratchpad `trivy-cadrage\` : jetables, rien d'indispensable.

## Sprint 3 — v0.3 (Epics 10 et 11)

★ = story pivot, `dev-story` sur Opus.

| Vague | Stories en parallèle | Après | Fichiers ou écrans touchés |
|---|---|---|---|
| V0 | 10.1 · 11.1 ★ · 12.2 ★ | — | 10.1 `content/terminal-allowlist.yaml`, `terminal/`, `gitio/`, graphe (`web/static/js`), `evidence_seen` ; 11.1 `content/barriers.yaml`, lint de contenu (`scenarios/`) ; 12.2 mécanisme de migration (`engine/runfile.py`, `progress/`, lecture de `github.json`), fixtures v0.1 et v0.2 |
| V1 | 11.2 ★ · 11.4 | 11.2 ← 11.1 ; 11.4 ← 11.1 | 11.2 type d'étape `rssi_question`, `engine/designation.py`, panneau de scénario (`web/static/js`) ; 11.4 `progress/` (exports Jinja2), page Fiche, lien d'en-tête (`web/shell.py`) |
| V1 (correctif) | C2 | — | lecture et écriture des fichiers d'état robustes sous Windows (`wsfs`, `engine/runfile.py`, `github_sim/`, `progress/`) |
| V2 | 10.2 ★ · C3 | 10.2 ← C1, 10.1 ; C3 ← C1 | 10.2 `contracts/github.py` (v2), `github_sim/` (`deliveries`, migration), `ci/` et `toolrun/` (build), `hooks/` (tag publié), gabarits (`[build-system]`), `content/delivery.yaml`, empreintes, onglet Livraison de la vue Distant + PR ; C3 `web/static/css/tokens.css` (`--color-warning` clair à `#B45F06`, deux endroits) et retrait de l'exemption des bordures warning dans le contrôle d'accessibilité de 12.3 |
| V3 | 10.3 | 10.3 ← 10.2 | `github_sim/` (environnements, approbation), `env-card`, `promotion-gate`, instantanés (AD-6), op `approve_delivery` |
| V4 | 10.4 · 11.3 | 10.4 ← 10.3 ; 11.3 ← 11.2, 10.3 | 10.4 rollback (`env-card`, `button-danger`), scénario « version défaillante » ; 11.3 scénario « Entretien RSSI », section « Savoir en parler » du catalogue, ops `tag` / `approve_delivery` réutilisées |
| V5 | 10.5 | 10.5 ← 10.4, 11.3 | scénarios Station 4 dans les deux parcours, `content/chain.yaml`, bandeau, carte, catalogue, empreintes |
| V6 | 12.3 (mixte) | 12.3 ← 11.2, 11.4 | contrôle automatique d'accessibilité en CI, corrections du front (CSS, ARIA) ; audit manuel par Anaël |
| V7 | 11.5 (mixte) | Epics 10 à 11 ; 11.5 ← 12.2, 12.3 | `pyproject.toml` (0.3.0), `CURRENT_MILESTONE`, README, `docs/releases/v0.3.0.md` ; 13.1 y entre si elle est fusionnée avant, 13.2 et 13.3 ne retiennent pas la release |

## Sprint 4 — Epic 13 (durcir la chaîne d'approvisionnement), ajouté le 2026-12-21

| Vague | Stories en parallèle | Après | Fichiers ou écrans touchés |
|---|---|---|---|
| V4 | 13.1 | — | gabarits d'exercice (`content/exercise/{llm,no_ai}/.github/workflows/ci.yml` et `.gitlab-ci.yml`), `docs/fiches/trivy-litellm.md`, `tests/test_template_pinning.py` (nouveau), `content/fingerprints.json` (seul fichier partagé avec 10.4 et 11.3 : régénéré après rebase par `uv run python scripts/update_fingerprints.py`, jamais fusionné à la main) |
| V4bis | 13.2 (cadrage, Opus) | — | note `_bmad-output/planning-artifacts/cadrage/trivy-hors-ligne.md` seulement, aucun `src/` ; ni second avis ni revue (documentation) ; mesures macOS et Linux par une branche jetable `spike/trivy-mesure`, supprimée après ; téléchargement de Trivy et de sa base permis (maintenance) ; choix A, B, C ou D à Anaël (`decisions-a-confirmer.md`) |
| V8 | 13.3 ★ | 13.3 ← 13.2 (décision d'Anaël) | `tools.toml`, `install.ps1`, `install.sh`, diagnostic, `toolrun`, spine (AD-11 ou nouvel AD, table Stack), `NOTICE`, et selon l'option `content/pipeline.yaml`, les trois écritures des gabarits, les empreintes ; story à risque : fiche relue par `agent-cost-kit:reviewer` avant le code, critères réalignés sur l'option avec la date de la décision ; jamais en parallèle d'une story qui touche ces fichiers |

Notes : V5 (10.5) passe après 13.1 si 13.1 n'est pas fusionnée avant (empreintes). Tests garde-fous de 13.1 : `tests/test_pipeline_files.py`, `tests/test_fingerprints.py`, `tests/test_restart.py`.

Notes de planification :
- 10.1 et 11.2 touchent toutes deux `web/static/js`, mais pas les mêmes fichiers (graphe contre panneau) : elles ne sont pas dans la même vague de toute façon.
- 11.3 attend 10.3 parce que l'approbation de livraison de son setup dépend du schéma `deliveries` (C1). 10.4 et 11.3 ajoutent chacune un scénario et des lignes au registre d'ops de setup : ajout toléré, conflit trivial résolu par l'orchestrateur.
- 10.5 passe en dernier parce qu'elle touche les surfaces communes (catalogue, bandeau, carte, `chain.yaml`).
- 12.2 part en V0 : elle fixe le mécanisme de migration avant que 10.2 change le schéma de `github.json`.
- 12.3 touche tout le front : après les autres stories d'écran. Sans C1, elle peut partir après V1 sur le front actuel (les stories 10.x suivront ses règles).
- Sans C1 : le run livre V0, V1 et 12.3 (6 stories sur 12), puis arrêt propre et notification.

## Hors run, en attente d'Anaël (héritage de v0.1 et v0.2)

- 6.7 `review` : recette SM-1 à SM-4 avec deux collègues, mesure d'installation sur poste réel (`docs/releases/v0.1.0.md`, cases « _à remplir_ »).
- 9.5 `review` : v0.2.0 publiée le 2026-11-03, mais la mesure du pipeline (45 s au plus) et SM-9 ne sont pas consignées (`docs/releases/v0.2.0.md`).
- Pistes de la veille non cadrées (`docs/pistes-veille.md`) : Trivy en miroir figé (l'épinglage par SHA des actions de la CI du dépôt est fait par la PR #4 du 2026-12-20 ; reste celui des gabarits d'exercice). À passer en stories (Epic 12 ou nouvel epic) sur décision d'Anaël.

## Journal

Une ligne par étape : `- AAAA-MM-JJ HH:MM · story · étape · résultat · commit`.

- 2026-12-20 10:01 · — · décision · run v0.3 préparé (Epics 10 et 11) ; ancien fichier archivé dans `archive/run-autonome-v0.1-v0.2.md` ; C1 (UX et spine de la Station 4) à faire par Anaël avant 10.2 · —
- 2026-12-20 10:03 · — · décision · Anaël : « avance sur tout ce que tu peux faire en autonomie » (option A) ; `barrier_id` en kebab-case (`tag-semver`, `delivery-approval`, `rollback`) · —
- 2026-12-20 10:03 · 10.1 · dev · lancé (dev-story Sonnet, worktree) · —
- 2026-12-20 10:03 · 11.1 · dev · lancé (dev-story Opus, worktree) · —
- 2026-12-20 10:04 · 12.2 · dev · lancé (dev-story Opus, worktree) ; périmètre élargi à 12.2 et à la partie agent de 12.3 · —
- 2026-12-20 10:08 · 10.1 · dev · fini (SemVer avec v facultatif, tag léger refusé, preuve au push ; ciblés verts) · 872353b
- 2026-12-20 10:08 · 10.1 · second-avis · lancé (Haiku) · 872353b
- 2026-12-20 10:09 · 11.1 · dev · fini (11 barrières, chargeur devsecops_dojo.barriers, lint croisé ; 86 ciblés verts) · c0e0166
- 2026-12-20 10:09 · 11.1 · second-avis · lancé (Haiku) · c0e0166
- 2026-12-20 10:11 · 11.1 · second-avis · 1 medium (clé YAML dupliquée avalée), 8 low · c0e0166
- 2026-12-20 10:11 · 10.1 · second-avis · 0 medium, 7 low · 872353b
- 2026-12-20 10:20 · 12.2 · dev · fini (contracts/migrations.py, fixtures v0.1.0 et v0.2.0 jouées depuis les tags, aucun changement de schema_version ; 345 rapides et 49 lents ciblés verts), rebasée sur main · 2e42e52
- 2026-12-20 10:22 · 10.1 · CI · verte sur les trois OS (run 50605704085) · 872353b
- 2026-12-20 10:22 · 10.1 · review · lancée (Opus, passe 1, rebase sur main) · 872353b
- 2026-12-20 10:22 · 12.2 · second-avis · 3 medium (catalogue en 500 sur progress.json sans version ou futur, aucune migration réelle jouée), 5 low · 2e42e52
- 2026-12-20 10:27 · 11.1 · CI · verte sur les trois OS (run 50605772462) · c0e0166
- 2026-12-20 10:27 · 11.1 · review · lancée (Opus, passe 1, rebase sur main) · c0e0166
- 2026-12-20 10:27 · 10.1 · review · 0 Important ; low 1 (tag homonyme d'une branche) et 7 (test --tags) corrigés, 2, 5, 6 rejetés, 3 et 4 reportés à l'Epic 10 ; empilée sur integ/pile-4 · 6fcbde0
- 2026-12-20 10:29 · 11.1 · review · passe 1 : 1 medium corrigé (clé YAML en double refusée, read_barriers/parse_barriers stricts), low 3, 4, 5, 6, 9 corrigés, 2, 7, 8 rejetés ; passe 2 lancée sur le correctif · eb48dd9
- 2026-12-20 10:32 · 11.1 · review · passe 2 : 0 Important, 1 low rejeté ; empilée sur integ/pile-4 (10.1 + 11.1), CI de la pile lancée · dc4a2d2
- 2026-12-20 10:38 · 12.2 · CI · verte sur les trois OS (run 50606886611) · 2e42e52
- 2026-12-20 10:38 · 12.2 · review · lancée (Opus, passe 1) · 2e42e52
- 2026-12-20 10:43 · 12.2 · review · passe 1 : 1 medium corrigé (migration réelle prouvée par propriétaire sur les fixtures), 1 et 2 déclassés (erreur déjà au lancement sur main, 500 avec raison en français affichée), 4, 5, 6, 8 rejetés, 7 reporté ; passe 2 lancée (Sonnet, correctif de tests seulement) · f957891
- 2026-12-20 10:44 · 12.2 · review · passe 2 : 0 constat ; empilée sur integ/pile-4 (10.1 + 11.1 + 12.2), CI de la pile relancée sur les trois · 5f2f657
- 2026-12-20 11:04 · 10.1, 11.1, 12.2 · CI · verte sur les trois OS sur la pile 4 (run 50609188211) · c624b7f
- 2026-12-20 11:04 · 10.1, 11.1, 12.2 · fusion · main avancé à c624b7f puis fusionné avec #4 (actions épinglées par SHA, poussée hors run sur main) ; main vérifié · 7111846
- 2026-12-20 11:05 · 11.2 · dev · lancé (dev-story Opus, worktree) · —
- 2026-12-20 11:05 · 11.4 · dev · lancé (dev-story Sonnet, worktree) · —
- 2026-12-20 11:10 · 11.4 · dev · fini (page /fiche masquée en v0.2, exports HTML et CSV, scénario cité par le vocabulaire puis blocked_by ; 158 + 91 ciblés verts) · 0f9dee6
- 2026-12-20 11:10 · 11.4 · second-avis · lancé (Haiku) · 0f9dee6
- 2026-12-20 11:13 · 11.4 · second-avis · 0 medium, 7 low · 0f9dee6
- 2026-12-20 11:16 · 11.2 · dev · fini (type rssi_question, choice_id dans answer_submit, case Preuve par la désignation 5.x ; 20 tests de la story et voisins verts) · 6ede809
- 2026-12-20 11:16 · 11.2 · second-avis · lancé (Haiku) · 6ede809
- 2026-12-20 11:20 · 11.2 · second-avis · 0 medium, 3 low · 6ede809
- 2026-12-20 11:28 · main · CI · rouge (test_stations_pr::test_check_en_echec_bloque_le_merge_puis_se_corrige[llm], RunFileError run.json illisible, windows) ; instabilité connue du run précédent ([no_ai]) ; job relancé · 2ff433f
- 2026-12-20 11:28 · C2 · dev · lancé (dev-story Sonnet) : lecture de run.json sans réessai sous Windows pendant un os.replace concurrent (github.json l'a déjà) · —
- 2026-12-20 11:30 · 11.4 · CI · verte sur les trois OS (run 50611665791) · 0f9dee6
- 2026-12-20 11:30 · 11.4 · review · lancée (Opus, passe 1) ; en-têtes courts du critère décidés par l'orchestrateur · 0f9dee6
- 2026-12-20 11:31 · C2 · dev · fini (wsfs.read_bytes_retrying pour run.json, github.json, progress.json ; cause probable, non reproduite ; 104 ciblés verts) · 89d86b5
- 2026-12-20 11:31 · C2 · second-avis · lancé (Haiku) · 89d86b5
- 2026-12-20 11:33 · C2 · second-avis · 3 medium (wsfs.read_bytes sans réessai pour les fichiers de l'espace, os.replace nu de progress.json, stat avant lecture), 2 low · 89d86b5
- 2026-12-20 11:35 · 11.2 · CI · rouge (test_stations_pr::test_pr_sans_revue_checks_verts_mais_merge_bloque_jusqu_a_la_revue[llm], RunFileError, windows) ; instabilité connue, traitée par C2 · 6ede809
- 2026-12-20 11:35 · 11.2 · review · lancée (Opus, passe 1) · 6ede809
- 2026-12-20 11:35 · 11.4 · review · passe 1 : 0 medium ; low 2, 3, 4, 6, 7, 8 corrigés (en-têtes courts, facts() robuste, scénario cité calculé dans progress, SAST → code-vulnerable), 1 et 5 rejetés ; pas de passe 2 (aucun medium) · 360a7af
- 2026-12-20 11:37 · 11.2 · review · passe 1 : 0 Important ; low 2 (describe robuste) et 3 (test rapide des 4 cas) corrigés, 1 rejeté, reports pour 11.3 consignés · d319a35
- 2026-12-20 11:44 · main · CI · verte sur les trois OS après relance du job Windows (run 50611131884) · 2ff433f
- 2026-12-20 11:45 · C2 · CI · verte sur les trois OS (run 50613760184) · 89d86b5
- 2026-12-20 11:45 · C2 · review · lancée (Opus, passe 1) · 89d86b5
- 2026-12-20 11:45 · 11.2, 11.4 · pile · empilées sur integ/pile-5, en attente de C2 · edc152c
- 2026-12-20 11:52 · C2 · review · passe 1 : 2 medium corrigés (wsfs.read_bytes réessaie, écriture de progress.json par replace_retrying), low 4 et 5 corrigés (READ_ATTEMPTS = 6), 3 rejeté ; passe 2 lancée · 2a1d3b9
- 2026-12-20 11:54 · C2 · review · passe 2 : 0 Important, (a) rejeté ; fiche seule réalignée · 92528a8
- 2026-12-20 12:07 · 11.2, 11.4, C2 · CI · verte sur les trois OS sur la pile 5, Windows compris (run 50615780636) · a98b9f5
- 2026-12-20 12:07 · 11.2, 11.4, C2 · fusion · main avancé à la pile 5 ; main vérifié · d75dcb0
- 2026-12-20 12:07 · 12.3 (mixte) · dev · lancé (dev-story Opus) ; contrôle automatique maison, sans nouvelle dépendance (décision technique de l'orchestrateur) · —
- 2026-12-20 12:18 · main · CI · verte sur les trois OS du premier coup, Windows compris (run 50617165644) · 6294218
- 2026-12-20 12:21 · 12.3 · dev · fini, partie agent (contrôle a11y maison : 13 règles ARIA sur le DOM rendu, contrastes AA sur le CSS réel, 320 px ; accolade manquante de workspace.css depuis 5.5 corrigée, cibles 24 px) · 71c082a
- 2026-12-20 12:21 · 12.3 · second-avis · lancé (Haiku) · 71c082a
- 2026-12-20 12:23 · 12.3 · second-avis · 4 medium (styles restaurés sans contrôle de conflit, contrôles qui passent à vide : bordures, boutons à classe dynamique, largeurs en min()/auto), 4 low · 71c082a
- 2026-12-20 12:32 · 12.3 · CI · verte sur les trois OS (run 50618567138) · 71c082a
- 2026-12-20 12:32 · 12.3 · review · lancée (Opus, passe 1) · 71c082a
- 2026-12-20 12:39 · 12.3 · review · passe 1 : 4 medium corrigés (inventaire des styles réactivés, doublons .sha-preview et .chain-band fusionnés, contrôles stricts avec cas négatifs), low 5, 6, 7 corrigés, 8 reporté à l'audit ; écart réel .merge-reason-link corrigé, bordures warning à 2,45:1 en clair consignées ; passe 2 lancée (Sonnet) · 022f5b9
- 2026-12-20 12:41 · 12.3 · review · passe 2 : 0 Important, 1 low corrigé (limite du test de doublons écrite) · b834503
- 2026-12-20 12:57 · 12.3 · CI · verte sur les trois OS (run 50620424912) · b834503
- 2026-12-20 12:57 · 12.3 (mixte) · fusion · main vérifié ; story en review, attente humaine (audit manuel NVDA et navigateur, section « Audit manuel d'Anaël » de la fiche) · 4f05cea
- 2026-12-20 12:57 · — · arrêt propre · plus rien de faisable sans Anaël ; 10.2 à 10.5, 11.3, 11.5 attendent C1 ; aucun agent actif ; worktrees gardés jusqu'à la fin du run · —
- 2026-12-20 13:13 · main · CI · verte sur les trois OS après la fusion de 12.3 · d0717b1
- 2026-12-20 19:44 · C1 · décision · C1 livré avec Anaël : flow UX de la Station 4 et UJ-5, AD-21 (roue uv build hors ligne, sonde, deliveries, migration 1 → 2), critères de 10.2 à 10.5 ; tranchés : tag publié refusé (10.2), sauvegarde de progress.json seulement, jeton warning clair foncé (correctif C3 ajouté en V2) ; run prêt à reprendre à V2 · 304bad7
- 2026-12-20 19:47 · — · reprise · V2 : worktree prune fait ; fiches 10.2 ★ (`10-2-construire-la-version-taguée.md`, AD-21 prévaut sur la recette « list » de la fiche 12.2) et C3 (`c3-jeton-warning-clair.md`) écrites · —
- 2026-12-20 19:47 · 10.2 · dev · lancé (dev-story Opus, worktree) · —
- 2026-12-20 19:47 · C3 · dev · lancé (dev-story Sonnet, worktree) · —
- 2026-12-20 19:52 · C3 · dev · fini (warning clair #B45F06 : 4,31 sur surface, 4,58 sur surface-raised, 3,95 sur warning-soft ; DECORATIVE_BORDERS retiré ; seul usage : 3 bordures) · 56b82ee
- 2026-12-20 19:53 · C3 · décision · paire on-vivid/warning (4,5) de test_shell_ui.py devenue sans objet (jeton plus jamais en fond), remplacée par 3 paires de bordure à 3:1 (orchestrateur, technique) ; 71 ciblés verts · b92ab72
- 2026-12-20 19:53 · C3 · second-avis · lancé (Haiku) · b92ab72
- 2026-12-20 19:55 · C3 · second-avis · 1 medium (DESIGN.md l. 204 et 529 prescrivent encore texte on-vivid sur fond warning, 3,83:1 ; non implémenté en CSS), 6 low (DESIGN.md l. 312, 442-443 et warning-soft incohérents ; bordures non mesurées sur warning-soft ; fiches) · b92ab72
- 2026-12-20 20:10 · C3 · CI · verte sur les trois OS (run 50665937121) · b92ab72
- 2026-12-20 20:10 · C3 · review · lancée (Opus, passe 1, rebase sur main) · b92ab72
- 2026-12-20 20:21 · 10.2 · dev · fini (schéma v2 et migration, delivery_build hors ligne par uv build, ops tag et build_release, pre-receive tag publié, onglet Livraison et build-artifact ; 31 tests neufs et voisins verts ; empreintes régénérées) · f2bf272
- 2026-12-20 20:22 · 10.2 · second-avis · lancé (Haiku) ; CI de branche en cours (run 50668961175) · f2bf272
- 2026-12-20 20:30 · 10.2 · second-avis · 1 medium (build resté running après une exception imprévue : reconstruction refusée à jamais), 3 low (message de refus en double au terminal, build réel absent de l'étape sans réseau de la CI, tag annoté vers un non-commit mal expliqué) · f2bf272
- 2026-12-20 20:31 · C3 · review · passe 1 : 0 Important ; medium du second avis rejeté (warning de DESIGN distinct de --color-warning, aucun aplat en CSS, garde-fou existant), low 2 et 3 corrigés dans DESIGN.md, 5 et pastilles du diagnostic reportés (écarts antérieurs) ; CI verte (run 50668090891) · dcb44da
- 2026-12-20 20:33 · C3 · pile · empilée sur integ/pile-6, CI de la pile lancée (run 50670131731) ; fiches C3 et 12.3 remplies · 775e1ec
- 2026-12-20 20:43 · 10.2 · CI · rouge sur les trois OS (run 50668961175) : la CI installe uv 0.14.0, hors de uv_build>=0.11,<0.13 d'AD-21, donc uv cherche uv_build sur PyPI et le build hors ligne échoue ; plus test_code_view PermissionError (windows) ; correction renvoyée à dev-story 10.2 · f2bf272
- 2026-12-20 20:49 · 10.2 · décision · uv_build>=0.11 sans borne haute (vérifié hors ligne, cache vide, uv 0.12.23 et 0.14.0) ; test de concordance plage / uv résolu ; test_code_view PermissionError jugé instabilité Windows sans rapport (wsfs : seulement des ajouts) ; AD-21 amendé sur main ; CI relancée (run 50671789691) · fe1b816
- 2026-12-20 20:50 · C3 · CI · verte sur les trois OS sur la pile 6 (run 50670131731) · 775e1ec
- 2026-12-20 20:50 · C3 · fusion · pile 6 fusionnée dans main (merge --no-ff : main avait avancé de commits d'état seulement) ; main vérifié (#B45F06 présent) ; 12.3 prête pour l'audit manuel d'Anaël · 789f4f6
- 2026-12-20 21:07 · 10.2 · CI · verte sur les trois OS après le correctif uv_build (run 50671789691) · fe1b816
- 2026-12-20 21:07 · 10.2 · review · lancée (Opus, passe 1, rebase sur main avec C3) · fe1b816
- 2026-12-20 21:42 · 10.2 · review · passe 1 : 1 medium corrigé (version jamais bloquée en running : error sur OSError ou exception, abandon_builds à l'ouverture), low 3 (build sous unshare -n) et 4 (tag de tag) corrigés, 2 rejeté, « En cours » du front reporté ; CI verte (run 50675856657) · 17f9dab
- 2026-12-20 21:43 · 10.2 · review · passe 2 lancée (Opus, correctif de la passe 1 seul) · 17f9dab
- 2026-12-20 21:47 · 10.2 · review · passe 2 : 0 Important ; 1 low reporté (pas de delivery_updated sur error après exception), 1 rejeté ; tests prouvés non vides · 17f9dab
- 2026-12-20 21:46 · 10.2 · pile · empilée sur integ/pile-7 (base main avec la PR #7 « CI allégée », ci.yml fusionné sans conflit), CI de la pile lancée (run 50677773164) · bb07dc9
- 2026-12-20 22:04 · 10.2 · CI · verte sur les trois OS sur la pile 7 (run 50677773164) · bb07dc9
- 2026-12-20 22:04 · 10.2 · fusion · pile 7 fusionnée dans main ; main vérifié (story dans origin/main, delivery.yaml et uv_build>=0.11 présents) ; V2 close · 57874fc
- 2026-12-20 22:18 · — · reprise · V3 : worktree prune fait ; fiche 10.3 écrite (`10-3-promouvoir-une-version-vers-la-prod-simulée-après-approbatio.md` ; décisions techniques : réglage `delivery_probe_timeout_s`, preuve delivery-approval à l'entrée au journal ou à la première promotion, historique écrit en 10.3 et affiché en 10.4) · —
- 2026-12-20 22:18 · 10.3 · dev · lancé (dev-story Sonnet, worktree) · —
- 2026-12-20 22:40 · 10.3 · dev · fini (sonde réelle par toolrun.spawn_python, deploy/promote/approbation dans github_sim, promotion calculée comme mergeable, réaction delivery_approval_requested et persona responsable de livraison, ops deploy_release et approve_delivery, étape delivery_state, env-card, promotion-gate, review-log ; 38 tests neufs + 4 DOM ; 95 + 412 ciblés verts) · 161d875
- 2026-12-20 22:40 · 10.3 · second-avis · lancé (Haiku ; base à jour au code près, main n'a avancé que de fichiers d'état) ; CI de branche en cours (run 50683517771) · 161d875
- 2026-12-20 22:45 · 10.3 · second-avis · 2 medium (réaction de livraison dédoublonnée sur le seul commit : un second tag du même commit n'obtient jamais d'approbation ; sync_environment de la sonde hors du délai delivery_probe_timeout_s, jusqu'à 600 s), 3 low (opération en échec alors que la prod sert le tag si sa sonde échoue ; refus du gate côté front seulement ; Firing.number détourné) · 161d875
- 2026-12-20 22:54 · 10.3 · CI · verte sur les trois OS du premier coup, unshare -n compris (run 50683517771) · 161d875
- 2026-12-20 22:54 · 10.3 · review · lancée (Opus, passe 1, avec la liste du second avis) · 161d875
- 2026-12-20 23:18 · main · décision · PR #8 (« CI allégée : chemins accentués », ci.yml) arrivée sur main hors run pendant 10.3 ; commit d'état rebasé dessus, branche 10.3 rebasée par le reviewer sans conflit · a2bc4b4
- 2026-12-20 23:18 · 10.3 · review · passe 1 : 1 high propre corrigé (_react jouait la réaction de livraison sur toute PR aux checks verts : approbation du responsable de livraison publiée sur une PR) ; les 2 medium et 3 low du second avis rejetés (deux versions construites ne peuvent partager un commit, sync_environment est la préparation commune au pipeline et interruptible, code 1 = verdict de la sonde comme delivery_build, 409 testé côté serveur) ; écarts déclarés acceptés ; CI verte sur les trois OS (run 50685476573) ; passe 2 lancée (Sonnet, correctif seul) · 0fa9588
- 2026-12-20 23:19 · 10.3 · review · passe 2 : 0 constat (correctif complet : pending_request filtre review_requested, request_approval ne lit que delivery_approval_requested ; test prouvé non vide) · 0fa9588
- 2026-12-20 23:19 · 10.3 · pile · empilée sur integ/pile-8 (base main avec la PR #8), CI de la pile lancée (run 50687733229) ; fiche 10.3 remplie · 8aa0472
- 2026-12-20 23:30 · 10.3 · CI · verte sur les trois OS sur la pile 8 (run 50687733229) · 8aa0472
- 2026-12-20 23:30 · 10.3 · fusion · pile 8 en avance rapide sur main ; main vérifié (0fa9588 dans origin/main, delivery_probe_timeout_s présent) ; V3 close · 8aa0472
- 2026-12-21 09:16 · — · décision · périmètre élargi par Anaël : Epic 13 (13.1 à 13.3) dans le run, en plus des Epics 10 à 12 (V4 10.4 · 11.3, V5 10.5, V7 11.5) ; hors run, jamais confiés à un agent : 6.7 et 9.5 (recettes en attente), 12.1, 12.4 et 12.8 (mixtes, après v0.3.0), 12.5 à 12.7 (humaines), audit manuel de 12.3 ; vagues V4 (10.4 · 11.3 · 13.1), V4bis (13.2), V5 (10.5), V7 (11.5), V8 (13.3) · e487e53
- 2026-12-21 09:19 · — · reprise · V4 : worktree prune fait, pool non paginé 2,60 Go, 10,4 Go libres ; fiches 10.4, 11.3 et 13.1 écrites ; worktrees réutilisés (wt-10-3 → 10.4, wt-11-2 → 11.3, wt-c3 → 13.1) · —
- 2026-12-21 09:20 · 10.4 · dev · lancé (dev-story Sonnet, wt-10-3) · —
- 2026-12-21 09:20 · 11.3 · dev · lancé (dev-story Sonnet, wt-11-2) · —
- 2026-12-21 09:20 · 13.1 · dev · lancé (dev-story Sonnet, wt-c3) · —
- 2026-12-21 09:20 · 13.2 · dev · lancé (cadrage, agent Opus, wt-11-1, branche docs/13-2-cadrage-trivy) · —
- 2026-12-21 09:24 · 13.1 · dev · fini (actions par SHA comme la CI du dépôt, uv 0.13.1 des deux côtés, image python:3.14@sha256:bc8edbf3… = 3.14.11 relevée le 2026-12-21, test_template_pinning 14 tests, fiche trivy-litellm réalignée, 20 empreintes régénérées ; ciblés verts) · 1b93545
- 2026-12-21 09:24 · 13.1 · second-avis · lancé (Haiku) · 1b93545
- 2026-12-21 09:32 · 13.1 · second-avis · 1 medium (relevé du digest non consigné dans la fiche : fiche d'état, remplie par l'orchestrateur), 3 low (commentaire de l'image non testé, table Stack non comparée, formes pip3 et mapping non couvertes) ; empreinte indépendante du venv vérifiée · 1b93545
- 2026-12-21 09:35 · 11.3 · dev · fini (scénario entretien-rssi : setup tag v1.0.0 + build + approbation, préparation push/PR/gitleaks au terminal, 7 rssi_question sur 7 barrières distinctes, « Ouvrir la fiche » ; alias dynamiques @check:, @check-output:, @output: ; étape tool_run ; gitleaks au terminal ; section « Savoir en parler » en v0.3 ; 31 rapides + 3 slow verts) · 837b696
- 2026-12-21 09:35 · 11.3 · second-avis · lancé (Haiku) · 837b696
- 2026-12-21 09:39 · — · pause · Anaël redémarre le PC (poste saturé) : agents priés de commiter et pousser leur travail en cours ; CI de branche de 13.1 (run 50759644030) et 11.3 (run 50761355349) laissées tourner sur GitHub · —
- 2026-12-21 09:40 · 11.3 · second-avis · 1 medium (gitleaks du terminal sans --config ni --ignore-gitleaks-allow, preuve divergente du check), 4 low ; interrompu par la pause (E2E slow non relus) · 837b696
- 2026-12-21 09:40 · 10.4 · dev · en pause, presque fini (commit WIP poussé, tests à relancer après les dernières retouches ; reste listé dans la fiche, section « Reprise ») · 0641acb
- 2026-12-21 09:41 · 13.2 · dev · en pause (brouillon complet poussé : Trivy 0.77.0 vérifié par sommes et Sigstore, base 157 Mo / 2,02 Go, réseau coupé prouvé avec --disable-telemetry ; recommandation B au terminal ; durées macOS à reprendre du run 50761345164 ; branche spike/trivy-mesure gardée jusque-là) · 72ae78c
- 2026-12-21 09:41 · — · pause · aucun agent ni tâche de fond actifs ; état de reprise consigné (section « Reprise après le redémarrage ») ; PC prêt à redémarrer · —
- 2026-12-21 09:46 · — · reprise · après redémarrage : pool non paginé 0,89 Go, 22,2 Go libres, worktree prune fait, main 9eab258 vérifié · —
- 2026-12-21 09:46 · 13.1 · CI · verte sur les trois OS (run 50759644030) · 1b93545
- 2026-12-21 09:46 · 13.1 · review · lancée (Opus, passe 1, rebase sur main) · 1b93545
- 2026-12-21 09:46 · 10.4 · dev · relancé (dev-story Sonnet, reprise du WIP) · 0641acb
- 2026-12-21 09:47 · 13.2 · fusion · note de cadrage finie (durées macOS du run 50761345164) et fusionnée dans main ; branche spike/trivy-mesure supprimée (locale et distante) · 2aa9e90
- 2026-12-21 09:47 · 13.2 · attente humaine · option A/B/C/D, place et version de Trivy à trancher par Anaël (decisions-a-confirmer.md ; proposé : B, terminal, 0.77.0) ; 13.3 attend · —
- 2026-12-21 09:47 · 13.2 · décision · Anaël : « 1 B ; 2 a ; 3 ok » : Trivy en analyse de configuration seule (règles embarquées, sans base), outil du terminal dans un nouveau scénario de la station 3, version 0.77.0 ; 13.2 close ; 13.3 à réaligner, fiche relue avant le code, après la fusion de V4 (11.3 touche aussi l'allowlist du terminal) · 2aa9e90
- 2026-12-21 09:48 · 13.3 · décision · critères réalignés sur l'option B dans epics.md (paragraphe « Option retenue » daté du 2026-12-21) ; fiche écrite (AD-22, tools.toml avec les sommes, installeurs, terminal, scénario station 3 et barrière, update_trivy.py) ; relecture de la fiche par reviewer lancée · —
- 2026-12-21 09:51 · 11.3 · CI · rouge sur ubuntu seulement (run 50761355349) : test_empreinte_de_reference[llm|no_ai/entretien-rssi.A] sous unshare -n, build_release de v1.0.0 en échec au calcul d'empreinte (cache uv non partagé) ; même cause que celle que 10.4 traite par share_uv_cache (engine/fingerprint.py) : 11.3 sera empilée après 10.4 et vérifiée sur la pile, sans second correctif parallèle · 837b696
- 2026-12-21 09:51 · 11.3 · review · lancée (Opus, passe 1, avec la liste du second avis et cette cause) · 837b696
- 2026-12-21 09:56 · 13.3 · review · fiche relue avant le code (Opus) : 3 high (lecteurs de tools.toml des installeurs, test réseau coupé sans preuve, options modifiables par le bac à sable), 9 medium, 4 low ; tous corrigés dans la fiche sauf 1 low rejeté ; découpage recommandé en deux lots (a : provisionnement, b : scénario) ; 1 question de produit (échec du téléchargement de Trivy : arrêt de l'installation ou scénario indisponible) · —
- 2026-12-21 09:56 · 13.3 · décision · orchestrateur (technique) : une story, deux lots développés l'un après l'autre (13.3 lot a, puis lot b après 10.5), chacun avec second avis et revue · —
- 2026-12-21 09:58 · 13.3 · décision · Anaël : échec du téléchargement de Trivy → installation terminée sans Trivy, avertissement, scénario indisponible avec sa raison (gitleaks garde son arrêt) · —
- 2026-12-21 09:58 · 13.3 · dev · lancé, lot 1 seul (provisionnement ; dev-story Opus, wt-11-4, branche story/13-3-trivy) · —
- 2026-12-21 10:06 · 13.1 · review · passe 1 : 0 Important ; low 2 et 4 corrigés (commentaire de l'image exigé, formes pip3/mapping détectées), medium 1 et low 3 rejetés ; CI verte sur les trois OS (run 50763393436) · 0fd3669
- 2026-12-21 10:07 · 13.1 · pile · empilée sur integ/pile-9 (base main ad8f804), CI de la pile lancée (run 50766389447) · 5817a7e
- 2026-12-21 10:07 · 10.4 · dev · fini (code du WIP inchangé, commit renommé ; 414 ciblés verts, 7 sautés faute de gitleaks ou de liens symboliques sous Windows ; share_uv_cache : jonctions sous Windows, liens symboliques sous Linux et macOS, non vérifiés hors CI) · 21740e7
- 2026-12-21 10:07 · 10.4 · second-avis · lancé (Haiku) · 21740e7
- 2026-12-21 10:07 · 10.4 · CI · rouge sur les trois OS sur le WIP (run 50762175156, même code que 21740e7) : test_catalogue_stations (version-defaillante hors de l'ordre conseillé) ×2, test_architecture (share_uv_cache écrit hors de wsfs) ; renvoyé à dev-story 10.4 · 0641acb
- 2026-12-21 10:09 · 10.4 · dev · correctif : version-defaillante dans STATION_ORDER, wsfs.link_dir (jonction ou lien symbolique) utilisé par share_uv_cache ; ciblés verts ; le catalogue v0.2 montre déjà le scénario sous « 4 » (station non livrée) : transitoire jusqu'à 10.5, à juger en revue · 6d3d7de
- 2026-12-21 10:13 · 11.3 · review · passe 1 : 1 medium corrigé (gitleaks du terminal avec la config et --ignore-gitleaks-allow du check), 1 low corrigé (lint tool_run), 3 low rejetés, reports acceptés ; CI de be1e17b verte sauf les 2 empreintes sous unshare -n (cause 10.4) ; passe 2 lancée (Sonnet, correctif seul) · be1e17b
- 2026-12-21 10:13 · 10.4 · second-avis · sur 21740e7 : 1 high et 1 medium déjà traités par 6d3d7de (STATION_ORDER, état non commité), 1 medium (share_uv_cache lie le vrai cache uv de l'utilisateur : la régénération des empreintes y écrit), 3 low (re-promotion de la version retirée possible, preuve seulement si la sonde réussit, bouton « Rollback » sans cible après retour) · 21740e7
- 2026-12-21 10:14 · 11.3 · review · passe 2 : 0 constat ; prête à empiler après 10.4 (empreintes sous unshare -n à confirmer sur la pile) · be1e17b
- 2026-12-21 10:14 · 13.3 · dev · lot 1 fini (Trivy 0.77.0 provisionné par les deux installeurs, sommes dans tools.toml, échec non bloquant, diagnostic avec la date des règles, update_trivy.py vérifié par Sigstore, CI qui pose Trivy ; 335 + 132 + 34 ciblés verts ; install.sh non lancé localement) · a4aed47
- 2026-12-21 10:14 · 13.3 · second-avis · lancé sur le lot 1 (Haiku) · a4aed47
- 2026-12-21 10:18 · 13.3 · second-avis · lot 1 : 0 high, 1 medium (câblage réel de la somme fausse non testé, seule la fonction isolée l'est), 5 low (binaire déjà présent exécuté avant la somme, ancien binaire laissé après un échec de mise à jour, download qui arrête install.sh, tar BSD non exercé, FileNotFoundError sans uv) · a4aed47
- 2026-12-21 10:19 · 10.5 · décision · fiche écrite (scénario promotion-sans-approbation, station 4 livrée dans chain.yaml, onglet Livraison par défaut, traçabilité vers tag et approbation) ; lancement après la fusion de V4 (catalogue et empreintes) · —
- 2026-12-21 10:29 · 13.3 · CI · rouge (run 50767511197) : étape « Chaîne hors ligne » des trois installeurs réels (AssertionError), test_install_sh sous macOS (nom d'archive Linux attendu) ; renvoyé à dev-story 13.3 · a4aed47
- 2026-12-21 10:29 · 13.1 · CI · verte sur les trois OS sur la pile 9 (run 50766389447) · 5817a7e
- 2026-12-21 10:29 · 13.1 · fusion · pile 9 fusionnée dans main (merge --no-ff, main n'avait avancé que de fichiers d'état) ; main vérifié (story dans origin/main, digest présent dans les gabarits) ; 13.1 entre dans v0.3.0 · 29795f8
- 2026-12-21 10:29 · 10.4 · CI · rouge (run 50766885244) : test_link_dir sous Linux et macOS, empreintes version-defaillante sans DEVSECOPS_DOJO_EXERCISE_DATA dans l'étape autocrlf sous Windows ; renvoyé à dev-story 10.4 · 6d3d7de
- 2026-12-21 10:30 · 10.4 · dev · correctif CI : test de link_dir qui supprimait le lien par remove_tree (rmtree) et a détruit le contenu de la cible, remplacé par remove_entry ; variables d'exercice ajoutées à l'étape autocrlf ; risque à juger en revue : un nettoyage de l'espace d'empreinte par rmtree peut-il effacer le vrai cache uv lié ? · ffbc4fb
- 2026-12-21 10:30 · 13.3 · dev · correctif CI lot 1 : assertion de verifier_hors_ligne.py sur « Règles embarquées » (casse), architecture simulée fixée à x86_64 dans le test d'échec sous macOS ; CI relancée (run 50770474290) · 6c7dd56
- 2026-12-21 10:47 · 10.4 · CI · tests verts sur les trois OS (run 50770426645) ; job install.sh réel macOS annulé côté GitHub, relancé seul · ffbc4fb
- 2026-12-21 10:47 · 10.4 · review · lancée (Opus, passe 1, avec le second avis et le risque rmtree sur le cache uv lié) · ffbc4fb
- 2026-12-21 10:47 · 13.3 · CI · lot 1 vert sur les trois OS et les trois installeurs réels (run 50770474290) · 6c7dd56
- 2026-12-21 10:47 · 13.3 · review · lancée sur le lot 1 (Opus, passe 1) · 6c7dd56
- 2026-12-21 11:01 · 10.5 · décision · orchestrateur (technique, contrainte de temps : Anaël part à 15 h) : 10.5 lancée tout de suite sur une base provisoire main + 10.4 + 11.3 (branches en revue), rebasée sur main après leur fusion · —
- 2026-12-21 11:01 · 10.5 · dev · lancé (dev-story Sonnet, wt-12-2, branche story/10-5-station-4) · —
- 2026-12-21 11:02 · 11.5 · décision · Anaël, dans la session : « Je t'autorise aussi la publication en anticipé » : tag v0.3.0 et release GitHub autorisés sans nouvel accord, à la condition de la règle 9 (CI de main verte sur les trois OS sur le commit tagué) · —
- 2026-12-21 11:03 · 11.5 · dev · lancé en préparation parallèle (dev-story Sonnet, wt-12-3, branche story/11-5-release-v0-3-0, base provisoire main + 10.4 + 11.3 ; rebase en dernier) · —
- 2026-12-21 11:04 · 13.3 · review · lot 1, passe 1 : 0 Important ; medium 1 déclassé et couvert par des tests hors simulation (somme fausse sur vraie archive), low 5 et 6 corrigés, 2 et 4 rejetés, 3 reporté ; CI verte (run 50774027116) · 63403f4
- 2026-12-21 11:04 · 13.3 · pile · lot 1 empilé sur integ/pile-10 (base main e94d5a8), CI de la pile lancée (run 50776187414) · ad6278f
- 2026-12-21 11:13 · 13.3 · décision · Anaël, dans la session : « Oui, en parallèle » : la règle « 13.3 jamais en parallèle d'une story qui touche ses fichiers » est levée pour le lot 2, lancé en parallèle de 10.5 (conflits attendus dans chain.yaml, STATION_ORDER, glossaire et empreintes, résolus à l'empilement) ; la release v0.3.0 ne l'attend pas · —
- 2026-12-21 11:13 · 13.3 · dev · lot 2 lancé (dev-story Opus, wt-11-1, branche story/13-3b-trivy-scenario, base provisoire main + 13.3 lot 1 + 10.4 + 11.3) · —
- 2026-12-21 11:14 · 11.5 · dev · préparation finie (base provisoire 10.4 + 11.3, empreintes régénérées ; 0.3.0 dans pyproject et uv.lock (ligne de version seule, à la main : uv lock hors ligne impossible), CURRENT_MILESTONE v0.3 et tests réalignés, README, docs/releases/v0.3.0.md ; 291 ciblés verts) ; notes à compléter avec 10.5 et 13.3 · b930cf1
- 2026-12-21 11:16 · 10.4 · review · passe 1 : 1 high corrigé (remove_tree sur un lien retirait les droits du vrai cache uv par chmod à travers le lien), medium 3 et low rejetés ; CI verte sur les trois OS (run 50774440255) ; passe 2 lancée (Sonnet, correctif seul) et pile 11 (10.4 + 11.3) construite en parallèle · 59e985c
- 2026-12-21 11:17 · 10.4 · review · passe 2 (Sonnet) : 0 Important, correctif confirmé ; report préexistant remove_path (chmod à travers un lien de fichier) · 59e985c
- 2026-12-21 11:21 · 10.4 + 11.3 · pile · integ/pile-11 construite (main da8e291 + 10.4 59e985c + 11.3 ; seul conflit fingerprints.json, régénéré : 2 empreintes entretien-rssi ajoutées, 48 inchangées ; 231 tests ciblés verts), CI de la pile lancée (run 50779350156) · 3447feb
- 2026-12-21 11:22 · 10.5 · dev · fini (scénario promotion-sans-approbation en 5 étapes, station 4 livrée, onglet Livraison par défaut, traçabilité vers tag et approbation, 2 empreintes ; 434 garde-fous + 11 du fichier de story, E2E slow compris) · 0909fff
- 2026-12-21 11:22 · 10.5 · second-avis · lancé (Haiku, commit 0909fff seul) · 0909fff
- 2026-12-21 11:26 · 13.3 · fusion · pile 10 (lot 1) fusionnée dans main après CI verte (run 50776187414) ; arbre de main = pile hors _bmad-output · 590f74a
- 2026-12-21 11:26 · 10.4 + 11.3 · pile · main (lot 1 de 13.3) fusionné dans integ/pile-11 sans conflit (ci.yml fusionné seul), 143 tests ciblés verts ; ancienne CI annulée, nouvelle lancée (run 50779993976) · e32f279
- 2026-12-21 11:26 · 10.5 · second-avis · 3 medium (étape du tag jugée sans push ; refus « 0 sur 1 » jugé par aucune étape ; jugement du tag non couvert en E2E), 4 low ; revue Opus lancée, rebase sur integ/pile-11 · 0909fff
- 2026-12-21 11:30 · 13.3 · dev · lot 2 fini (scénario conteneur-en-root, argv imposé et environnement nettoyé, allowlist avec refus, barrière container-config, AD-22 et AD-4, terme iac ; 875 ciblés + 30 de test_trivy_offline dont vrai Trivy : 0 connexion, témoin télémétrie, {DS-0002}) ; écart : prepare_environment ne lance plus uv sync pour gitleaks et trivy · 69d4c8b
- 2026-12-21 11:30 · 13.3 · second-avis · lot 2 lancé (Haiku, commit 69d4c8b seul) · 69d4c8b
- 2026-12-21 11:33 · 13.3 · second-avis · lot 2 : 0 high, 0 medium, 5 low + 1 signalement (hors ligne sous Windows garanti par drapeaux et env seulement) ; liste blanche sans contournement trouvé ; revue Opus lancée, rebase sur integ/pile-11 · 69d4c8b
- 2026-12-21 11:44 · 10.4 + 11.3 · CI · pile 11 verte sur les trois OS et les trois installeurs réels (run 50779993976), empreintes entretien-rssi comprises sous unshare -n · e32f279
- 2026-12-21 11:44 · 10.4 + 11.3 · fusion · pile 11 fusionnée dans main ; arbre de main = pile hors _bmad-output · —
- 2026-12-21 11:52 · 10.5 · review · passe 1 : 2 Important (medium) corrigés (push du tag jugé par l'étape du build ; verdict du tag en E2E), medium 2 rejeté et consigné en Décisions ; rebasée sur integ/pile-11 ; CI en cours (run 50781223848) ; passe 2 lancée (Sonnet, correctif seul) · 186acb4
- 2026-12-21 11:52 · 11.5 · dev · reprise lancée : rebase des commits de story sur 10.5, notes de version complétées · —
- 2026-12-21 11:53 · 10.5 · review · passe 2 (Sonnet) : 0 constat · 186acb4
- 2026-12-21 11:54 · 11.5 · dev · rebasée sur 10.5 sans conflit, test_catalogue_stations réaligné (section savoir-en-parler par défaut en v0.3), notes de version complétées (scénarios de la station 4, Trivy provisionné, cases SM-10) ; 207 ciblés verts · 503a083
- 2026-12-21 11:54 · 11.5 · second-avis · lancé (Haiku, commits de story seuls) · 503a083
- 2026-12-21 11:58 · 11.5 · second-avis · 1 medium (installeurs et diagnostic citent un scénario Trivy de la station 3 qui n'existe pas encore ; préexistant sur main depuis le lot 1 de 13.3), 4 low (notes, CHANGELOG, README) ; correctif lancé (Sonnet), sans revue Opus (textes seuls, aucun Important de code) · 503a083
- 2026-12-21 11:59 · 13.3 · review · lot 2, passe 1 : 0 Important ; low 1, 2, 5 corrigés ; CI verte sur les trois OS, Trivy réel sous unshare -n sans saut (run 50782202137) ; constat CI préexistant : un run peut être vert sans pytest après un force-push de rebase (filtre « Fichiers touchés ») ⇒ règle du run : vérifier que les jobs ruff + pytest ont réussi avant toute fusion · 89b161d
- 2026-12-21 11:59 · 13.3 · décision · orchestrateur : avance de 3 h sur l'échéance (il est midi) ⇒ lot 2 inclus dans v0.3.0 (le brief permet à 13.3 d'y entrer si elle est prête) ; pile 12 = main + 10.5 + lot 2 + 11.5, notes de version complétées ; repli si la pile rougit : release sans le lot 2 · —
- 2026-12-21 12:00 · 11.5 · dev · correctifs du second avis (texte Trivy des installeurs et du diagnostic rendu vrai sans scénario, CHANGELOG 0.3.0, README en v0.3.0, notes précisées ; tests d'installeurs réalignés) · 9837e2a
- 2026-12-21 12:00 · 10.5 + 13.3 lot 2 + 11.5 · pile · construction de integ/pile-12 lancée (Sonnet) · —
- 2026-12-21 12:05 · 10.5 + 13.3 lot 2 + 11.5 · pile · integ/pile-12 construite (un seul conflit, STATION_ORDER ; empreintes inchangées, 54 ; notes de version : Trivy au terminal, 12 barrières ; 412 ciblés verts), CI lancée (run 50786554020) · bccf8e0
- 2026-12-21 12:26 · 10.5 + 13.3 lot 2 + 11.5 · CI · pile 12 verte sur les trois OS et les trois installeurs réels (run 50786554020 ; Ubuntu 2350 passés, 504 sous unshare -n sans saut, Trivy réel compris) · bccf8e0
- 2026-12-21 12:26 · 10.5 + 13.3 lot 2 + 11.5 · fusion · pile 12 fusionnée dans main (arbre identique à la pile) ; CI de main lancée sur le commit à taguer (run 50790237187), journal gardé local jusqu'au tag · 655f62b
- 2026-12-21 12:38 · 11.5 · CI · CI de main sur 655f62b : Ubuntu et macOS verts (2350 passés, 504 sous unshare -n), Windows annulé en cours de pytest par la fusion de la PR #9 (chore(claude), CLAUDE.md seul, fusionnée hors run à 11:37 UTC) ; job Windows relancé sur 655f62b, le tag visera 655f62b (arbre de code identique à main) · 655f62b
- 2026-12-21 12:54 · 11.5 · CI · job Windows relancé vert sur 655f62b (2339 passés, empreintes autocrlf 72) ⇒ CI de main verte sur les trois OS sur le commit tagué (run 50790237187) · 655f62b
- 2026-12-21 12:54 · 11.5 · fusion · tag annoté v0.3.0 posé sur 655f62b et poussé ; release GitHub publiée (notes = docs/releases/v0.3.0.md), en vertu de l'accord anticipé d'Anaël · v0.3.0
- 2026-12-21 12:54 · 11.5 · attente humaine · SM-10 (station 4 finie sans indice, réseau coupé) et SM-7 (entretien RSSI ≥ 80 %) à remplir par Anaël dans docs/releases/v0.3.0.md · —
- 2026-12-21 12:54 · 12.2 · dev · fixtures de migration v0.3.0 lancées (report 12.2 après le tag ; Sonnet, branche chore/fixtures-migration-v0-3-0) · —
- 2026-12-21 12:54 · — · décision · téléchargements jetables du cadrage Trivy (scratchpad trivy-cadrage, 6,4 Go) supprimés · —
- 2026-12-21 13:00 · 12.2 · second-avis · fixtures v0.3.0 : 0 high ou medium, 3 low acceptés sans correctif · 5c1befa
- 2026-12-21 13:16 · 12.2 · CI · rouge, sans lien avec les fixtures : macOS, téléchargement de gitleaks en 504 (infrastructure) ; Ubuntu, test_pipeline::test_un_nouveau_sha_annule_le_run_et_rejette_ses_resultats (le processus annulé n'est pas mort dans le délai de wait_dead : test temporisé, vert sur main ce matin) ; jobs relancés · 5c1befa
- 2026-12-21 13:32 · 12.2 · CI · relance verte sur les trois OS (le test de pipeline temporisé repasse : instable sous charge, à surveiller) · 5c1befa
- 2026-12-21 13:32 · 12.2 · fusion · fixtures v0.3.0 dans main par avance rapide · 5c1befa
- 2026-12-21 13:32 · — · décision · fin du run : toutes les stories du périmètre sont faites ; restent hors run ou à Anaël : SM-10 et SM-7 (11.5), audit manuel de 12.3, 6.7 et 9.5 (recettes), 12.1, 12.4 et 12.8 (mixtes), 12.5 à 12.7 (humaines) · —
