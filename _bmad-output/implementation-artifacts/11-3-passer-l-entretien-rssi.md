---
story: "11.3"
key: 11-3-passer-l-entretien-rssi
title: Passer l'entretien RSSI
status: in-progress
branch: story/11-3-entretien-rssi
ad: [AD-2, AD-6, AD-7, AD-10, AD-14, AD-18, AD-21]
---

# Story 11.3 : Passer l'entretien RSSI

Source : `epics.md` « Story 11.3 » (l. 2570, critères à suivre mot pour mot) ; fiche 11.2 section « Pour 11.3 » (`11-2-répondre-à-une-question-du-rssi-avec-une-réponse-et-une-preu.md` l. 31-60 : schéma YAML de l'étape `rssi_question`, alias, lint) ; EXPERIENCE.md l. 52 (sections du catalogue), l. 328 (deux cases), Flow 5 l. 539-550 ; spine AD-7 (l. 182 : le setup ne lance jamais le pipeline ; seuls `build_release` et `deploy_release` appellent `ci`), AD-10, AD-14, AD-18, AD-21 (l. 370, `delivery_tab` vrai pour l'entretien). Base : `main` `e487e53`. dev-story sur Sonnet. Déjà livré : type d'étape `rssi_question` (11.2), `content/barriers.yaml` et `devsecops_dojo.barriers` (11.1), page `/fiche` (11.4, masquée avant v0.3), ops `tag`, `build_release`, `deploy_release`, `approve_delivery` (10.2, 10.3).

## Périmètre (et rien d'autre)

1. **Scénario** `content/scenarios/entretien-rssi.A.yaml` (`tracks: [llm, no_ai]`, section « Savoir en parler », `pipeline: true`) :
   - **Setup** (ops existantes, identité et dates fixes) : dépôt où les barrières ont joué ou vont jouer : protection de `main` (checks requis, 1 approbation), hooks installés, une branche préparée par le setup (commit à identité fixe) que l'apprenant pousse, de quoi produire un constat réel de gitleaks, de pip-audit (ligne de SBOM) et une revue ; tag `v1.0.0` annoté poussé (`tag`), construit (`build_release`) et approuvé (`approve_delivery`). Pas de `ci` lancé par le setup.
   - **Préparation** (étapes de l'apprenant) : pousser la branche, ouvrir la PR (le pipeline tourne pour de vrai), lancer `gitleaks` dans le terminal. **Aucune sortie d'outil fabriquée.**
   - **Questions** : 6 à 8 étapes `rssi_question`, chacune avec un `barrier_id` distinct de `content/barriers.yaml` (dont `secret-scan` : « Qu'est-ce qui empêche une clé d'API d'arriver sur `main` ? »), des mauvaises réponses réalistes, et une preuve désignable dans l'état réel (check, sortie terminal, entrée de revue, ligne SBOM, `tag:v1.0.0`, approbation de livraison).
   - **Bilan** : « n sur m du premier coup » (déjà calculé, `FIRST_ATTEMPT_STEP_TYPES`) et action « Ouvrir la fiche » (lien vers `/fiche`).
2. **Alias de preuves produites pendant le scénario** (report de 11.2) : les SHA des checks et les `op_id` des sorties ne sont pas connus de l'auteur. Ajouter un moyen de résoudre à la correction une preuve née pendant le scénario (par exemple un alias dynamique `@check:<job_id>` → check de ce job sur la tête actuelle de la PR ouverte, `@output:gitleaks` → dernière sortie terminal de cet outil), dans `engine/designation.py` ou l'endroit qui résout `aliases` (l. 181) ; choix technique libre, consigné dans « Décisions ». Le lint de contenu doit refuser une forme inconnue.
3. **Catalogue** : section « Savoir en parler » (après « Stations », `scenarios/order.py` et le rendu du catalogue) avec l'entretien ; visible seulement au jalon v0.3 (`CURRENT_MILESTONE` reste `v0.2` : c'est 11.5 qui le passe ; tests avec `milestone="v0.3"`). Si « Vocabulaire » et « Fiche » existent déjà ailleurs, les y relier sans les déplacer ; sinon, seulement l'entretien.
4. **Ops** : `tag` et `approve_delivery` existent (10.2, 10.3) ; si un argument manque pour ce setup, l'ajouter sans casser les appels existants.
5. **Empreinte** : `uv run python scripts/update_fingerprints.py` (entrées `llm/` et `no_ai/entretien-rssi.A`), committé.

## Contrats à ne pas casser

- Schéma YAML de `rssi_question` (fiche 11.2), `answer_submit{slots, step_id, choice_id}`, `barrier_id` en kebab-case. Lint : `sheet_barriers=barrier_ids(settings)` (test `test_lint_du_contenu_chaque_etape_cite_une_barriere_de_la_fiche`).
- AD-7 : le setup ne lance jamais le pipeline. AD-13 : rien en réseau. Seul `github_sim` écrit `github.json`.
- 10.4 tourne en parallèle (rollback, `github_sim`, `remote.js`) : ne pas toucher `remote.js`, `remote.css` ni la logique de livraison de `github_sim`. Fichier partagé : `content/fingerprints.json` (régénéré, jamais fusionné à la main). 10.5 fera plus tard bandeau, carte et `chain.yaml` : ne pas y toucher.
- Contrôle d'accessibilité 12.3 (`tests/test_accessibilite.py`) vert.

## Tests attendus

`tests/test_entretien_rssi.py` (nouveau) : un critère = au moins un test ; setup sans run du pipeline, tag et approbation présents ; préparation jouée (push, PR, pipeline réel, gitleaks au terminal) puis chaque question réussie avec sa preuve résolue par alias (`slow` si besoin) ; une mauvaise preuve échoue ; bilan « n sur m » et lien « Ouvrir la fiche » ; section « Savoir en parler » visible en v0.3, absente en v0.2 ; chaque question cite une barrière distincte de la fiche. Alias : tests unitaires de résolution (forme connue, absente, inconnue refusée au lint).
Garde-fous du dépôt : `tests/test_fingerprints.py`, `tests/test_rssi_question*.py` (11.2), lint de contenu (`tests/test_scenarios*.py`), `tests/test_catalogue*.py`, `tests/test_accessibilite.py`. Chercher (grep) dans `tests/` et `scripts/` les textes et fichiers modifiés avant de conclure.
Local : `uv run ruff check .` et `uv run pytest -q -m "not slow" -n auto <fichiers ciblés>` ; pas de suite complète (la CI de branche la joue).

## Livré

Commit 837b696 (branche `story/11-3-entretien-rssi`), d'après le compte rendu de dev-story : setup tag `v1.0.0` + `build_release` + `approve_delivery` (`release_manager`) + protection de `main`, branche `test-quantite` ; préparation push, PR (pipeline réel, 7 checks), `gitleaks dir .` au terminal ; 7 `rssi_question` (`secret-scan`, `lint`, `tests`, `static-analysis`, `dependencies`, `coverage`, `tag-semver`) ; bilan + « Ouvrir la fiche » (`sheet_link`, `summary.sheet`, `summary.js`) ; section « Savoir en parler » à partir de v0.3 (Vocabulaire et Fiche reliés) ; +2 empreintes.

## Décisions

- Alias dynamiques (dev-story) : un `@alias` avec `:` est résolu à la correction par `designation.dynamic_resolver` : `@check:<job>` (check de la tête de la dernière PR ouverte), `@check-output:<job>`, `@output:<outil>` (dernière sortie terminal, `run.json["terminal_outputs"]`, clé ajoutée sans migration) ; forme inconnue refusée au lint.
- Nouveau type d'étape `tool_run` ; gitleaks ajouté à `content/terminal-allowlist.yaml` (`dir`, `--no-banner`, `--redact`).

## Second avis (2026-12-21, Haiku, interrompu par la pause, E2E slow non lancés)

1. medium : `content/terminal-allowlist.yaml:144-147` lance `gitleaks dir .` sans `--config` ni `--ignore-gitleaks-allow`, contrairement au job du pipeline (`content/pipeline.yaml:88-93`) : la sortie du terminal, acceptée comme preuve de `secret-scan`, peut différer du check.
2. low : `scenarios/steps/tool_run.py:21-25` ne vérifie pas au lint que `tool` est dans l'allowlist.
3. low : `run.json` hors des instantanés : `terminal_outputs` périmé après une restauration (Recommencer le remet à zéro).
4. low : plusieurs PR ouvertes non testé pour `dynamic_resolver`.
5. low : assertion faible sur les liens de la section dans `tests/test_entretien_rssi.py`.
Non vérifié : E2E slow, `contracts/migrations.py`/`check_registry`, import `engine` → `github_sim` (AD-1), support de `gitleaks dir` par la version épinglée, CI.

## Reports

- Pas de question `review`, `protection` ni `delivery-approval` (l'approbation n'est visible qu'après déploiement, `approval` hors `PROOF_KINDS`). À trancher en revue.
- `/api/open` ouvre le scénario avant v0.3 par appel direct ; vérifications navigateur à faire.

## Revue

### Passe 1 (2026-12-21, SHA revu 52e678f après rebase ; Opus)

CI : sur be1e17b (run 50764793704), Windows, macOS et installeurs verts ; Ubuntu rouge à l'étape « unshare -n » sur `test_empreinte_de_reference[llm|no_ai/entretien-rssi.A]` (build de v1.0.0 sans cache uv), cause portée par `share_uv_cache` de 10.4, qui couvre ce setup d'après la lecture du code : à confirmer sur la CI de la pile 10.4 + 11.3.

- **Important**, medium (second avis 1), corrigé dans be1e17b : `gitleaks dir .` au terminal reçoit désormais `--ignore-gitleaks-allow --config {ci_config}/gitleaks.toml` comme le job du pipeline (`terminal/tools.forced_args`) ; test `test_gitleaks_au_terminal_garde_les_regles_du_check`.
- Low (second avis 2), corrigé : le lint exige l'outil d'une étape `tool_run` dans `tools` (`test_tool_run_exige_l_outil_dans_tools`).
- Low 3, 4, 5 rejetés (pas de restauration intermédiaire ; une seule PR dans le scénario ; rendu DOM déjà testé).
- Points non vérifiés du second avis vérifiés sans défaut (faux outils à la frontière externe, clé additive de `run.json`, AD-1, `gitleaks dir`, formats d'`element_id`).
- Reports acceptés : pas de question `review`/`protection`/`delivery-approval` (7 questions sur 7 barrières suffisent) ; `/api/open` ouvert avant v0.3 (local, sans enjeu).


### Passe 2 (2026-12-21, SHA revu be1e17b ; Sonnet, correctif seul)

Aucun constat : arguments forcés de gitleaks identiques au job du pipeline, `--config` de l'apprenant toujours refusé, exécution machine alignée, nouveau lint vert sur les 28 scénarios, tests prouvés non vides ; 322 ciblés verts.
