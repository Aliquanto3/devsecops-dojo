# Run autonome — plan et état (v0.3)

Fichier d'état de l'orchestrateur, à relire en premier après chaque `/clear`. Lu par `/agent-cost-kit:avancement-run`.
Source des statuts : `sprint-status.yaml` (même dossier). Source des stories : `_bmad-output/planning-artifacts/epics.md` (Epic 10 l. 2348, Epic 11 l. 2480).
Run précédent (v0.1 et v0.2, Epics 1 à 9) : `archive/run-autonome-v0.1-v0.2.md`, dont les « Contrats partagés » restent valables.
Préparé le 2026-12-20, sur la base de main `b4e7aac`.

## Périmètre

| Périmètre | Epics | Note |
|---|---|---|
| Dans le run | Epics 10 à 12 | Station 4 · Livraison, entretien RSSI, release v0.3.0 ; de l'Epic 12, seulement 12.2 (dev) et la partie agent de 12.3 (élargi le 2026-12-20 sur demande d'Anaël) |
| Hors run | — | 12.1, 12.4 et 12.8 (mixtes, après v0.3.0), 12.5 à 12.7 (humaines) |

Au plus 3 stories en développement à la fois, chacune dans son worktree.
Plafond global : 5 agents actifs à la fois sous Windows (développement, revue et rebase confondus).

## Préalable C1 (humaine) : UX et architecture de la Station 4

L'Epic 10 l'exige avant 10.2 à 10.5 (epics.md l. 2352) et rien n'est écrit à ce jour :
- `EXPERIENCE.md` l. 396 et question ouverte 1 : « Le flow de la Station 4 · Livraison reste à écrire » ; parcours UJ-5 absent.
- `ARCHITECTURE-SPINE.md`, section Deferred (l. 449) : forme de l'artefact, mécanisme de « servir » staging et prod simulée, schéma `deliveries` de `github.json`.

C1 se fait en session supervisée avec Anaël (Opus, `bmad-ux` en mise à jour puis `bmad-architecture` en mise à jour), hors du run. Le run démarre sans l'attendre sur les stories qui n'en dépendent pas (V0, V1), puis s'arrête proprement si C1 n'est pas fait. Ligne `décision` au journal quand C1 est livré, avec les commits.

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
- Ops de setup `tag` et `approve_delivery` : créées par la première story qui en a besoin (10.3 pour `approve_delivery`, 10.1 ou 11.3 pour `tag`), réutilisées ensuite.

## Brief

- **Tâche du run** : implémenter les Epics 10 et 11 (Station 4 · Livraison, entretien RSSI) jusqu'à la release v0.3.0, sans Anaël sauf pour C1, les décisions de produit et la publication.
- **Intention courante** : V0 en cours (10.1, 11.1). Ensuite V1 (11.2, 11.4), puis arrêt propre si C1 n'est pas fait.
- **Plan des vagues restantes** : V0 à V1 sans attendre ; V2 et suivantes après C1.
- **Artefacts utiles** : spine (`ARCHITECTURE-SPINE.md`, AD-2, AD-4, AD-7, AD-8, AD-14, AD-17, AD-18), `EXPERIENCE.md` (§ Livraison l. 387), `DESIGN.md` (§ Livraison l. 479), `content/chain.yaml`, `content/terminal-allowlist.yaml`, `scripts/update_fingerprints.py`.
- **Pièges rencontrés** (run précédent) : instabilité Windows de `github.json` illisible dans les tests de pipeline (relancer le job, ne pas masquer) ; empreintes à régénérer sur les trois OS quand un setup change.

## Sprint 3 — v0.3 (Epics 10 et 11)

★ = story pivot, `dev-story` sur Opus.

| Vague | Stories en parallèle | Après | Fichiers ou écrans touchés |
|---|---|---|---|
| V0 | 10.1 · 11.1 ★ · 12.2 ★ | — | 10.1 `content/terminal-allowlist.yaml`, `terminal/`, `gitio/`, graphe (`web/static/js`), `evidence_seen` ; 11.1 `content/barriers.yaml`, lint de contenu (`scenarios/`) ; 12.2 mécanisme de migration (`engine/runfile.py`, `progress/`, lecture de `github.json`), fixtures v0.1 et v0.2 |
| V1 | 11.2 ★ · 11.4 | 11.2 ← 11.1 ; 11.4 ← 11.1 | 11.2 type d'étape `rssi_question`, `engine/designation.py`, panneau de scénario (`web/static/js`) ; 11.4 `progress/` (exports Jinja2), page Fiche, lien d'en-tête (`web/shell.py`) |
| V2 | 10.2 ★ | 10.2 ← C1, 10.1 | `github_sim/` (schéma `deliveries`), `toolrun/` (build), onglet Livraison de la vue Distant + PR |
| V3 | 10.3 | 10.3 ← 10.2 | `github_sim/` (environnements, approbation), `env-card`, `promotion-gate`, instantanés (AD-6), op `approve_delivery` |
| V4 | 10.4 · 11.3 | 10.4 ← 10.3 ; 11.3 ← 11.2, 10.3 | 10.4 rollback (`env-card`, `button-danger`), scénario « version défaillante » ; 11.3 scénario « Entretien RSSI », section « Savoir en parler » du catalogue, ops `tag` / `approve_delivery` réutilisées |
| V5 | 10.5 | 10.5 ← 10.4, 11.3 | scénarios Station 4 dans les deux parcours, `content/chain.yaml`, bandeau, carte, catalogue, empreintes |
| V6 | 12.3 (mixte) | 12.3 ← 11.2, 11.4 | contrôle automatique d'accessibilité en CI, corrections du front (CSS, ARIA) ; audit manuel par Anaël |
| V7 | 11.5 (mixte) | Epics 10 à 11 ; 11.5 ← 12.2, 12.3 | `pyproject.toml` (0.3.0), `CURRENT_MILESTONE`, README, `docs/releases/v0.3.0.md` |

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
- Pistes de la veille non cadrées (`docs/pistes-veille.md`) : épinglage par SHA des actions de CI, Trivy en miroir figé. À passer en stories (Epic 12 ou nouvel epic) sur décision d'Anaël.

## Journal

Une ligne par étape : `- AAAA-MM-JJ HH:MM · story · étape · résultat · commit`.

- 2026-12-20 10:01 · — · décision · run v0.3 préparé (Epics 10 et 11) ; ancien fichier archivé dans `archive/run-autonome-v0.1-v0.2.md` ; C1 (UX et spine de la Station 4) à faire par Anaël avant 10.2 · —
- 2026-12-20 10:03 · — · décision · Anaël : « avance sur tout ce que tu peux faire en autonomie » (option A) ; `barrier_id` en kebab-case (`tag-semver`, `delivery-approval`, `rollback`) · —
- 2026-12-20 10:03 · 10.1 · dev · lancé (dev-story Sonnet, worktree) · —
- 2026-12-20 10:03 · 11.1 · dev · lancé (dev-story Opus, worktree) · —
- 2026-12-20 10:04 · 12.2 · dev · lancé (dev-story Opus, worktree) ; périmètre élargi à 12.2 et à la partie agent de 12.3 · —
