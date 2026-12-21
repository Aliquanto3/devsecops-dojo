---
story: "10.4"
key: 10-4-revenir-à-la-version-précédente-par-un-rollback
title: Revenir à la version précédente par un rollback
status: in-progress
branch: story/10-4-rollback
ad: [AD-1, AD-2, AD-6, AD-8, AD-14, AD-17, AD-21]
---

# Story 10.4 : Revenir à la version précédente par un rollback

Source : `epics.md` « Story 10.4 » (l. 2461, critères à suivre mot pour mot) ; spine **AD-21** (l. 350 : cible du rollback = version servie avant l'actuelle, refus si l'entrée actuelle vient déjà d'un rollback ou sans version précédente, version quittée `retired` ; l. 363 `history` ; l. 370 preuve `rollback`) ; EXPERIENCE.md > Livraison point 5 (l. 433-438, textes exacts), Flow 6 étapes 8 à 10 (l. 563-566) ; DESIGN.md `env-card` (l. 492, historique), `rollback-confirm` (l. 495 et l. 260), `button-danger` (l. 201). Base : `main` `e487e53`. dev-story sur Sonnet. Déjà livré par 10.2 et 10.3 (ne pas refaire) : schéma `deliveries` v2, `history` écrit par `deploy`/`promote`, sonde `ci/delivery.run_probe`/`serve_release`, ops `tag`, `build_release`, `deploy_release{tag, env, action, expect}`, `approve_delivery`, étape `delivery_state`, `env-card`, `promotion-gate`.

## Périmètre (et rien d'autre)

1. **`github_sim`** : `rollback(env)` (prod seulement) : cible = version servie avant l'actuelle d'après `history` ; refus avec raison en français si l'entrée actuelle vient déjà d'un rollback (« La prod simulée vient de revenir à v1.1.0. Pour livrer de nouveau, promouvez une version corrigée depuis staging. ») ou sans version précédente (« Aucune version précédente en prod simulée. ») ; entrée `history` `rollback`, version quittée `retired: true`. Calcul exposé comme la promotion (cible, `can_rollback`, raison) pour que le front n'invente aucune règle.
2. **Intention** `delivery_rollback{env}` (AD-17, opération de la file, 409 + `reason_text` si refusée, `env` ≠ `prod` refusé) : rollback puis sonde réelle de la version rendue (`serve_release`), `delivery_updated`, annonce « La prod simulée sert de nouveau v1.1.0. » ; preuve `evidence_seen{barrier_id: rollback}` soumise une fois, après un rollback réussi (AD-14).
3. **Scénario « Version défaillante en prod simulée »** `content/scenarios/version-defaillante.A.yaml` (`section: stations`, `station: 4`, `tracks: [llm, no_ai]`, `pipeline: false` si possible) : setup par ops existantes seulement (identité et dates fixes) : v1.1.0 taguée, construite, déployée, approuvée, promue ; commit « Version 1.2.0 » qui introduit un défaut lié à `INVENTORY_ENV=prod` (dans `src/inventory/health.py` ou un réglage qu'il lit, à votre choix, en restant réaliste), tag v1.2.0, build, déploiement staging (sonde ✓), approbation, promotion (sonde prod ✗, `expect` de `deploy_release`). Étapes : constater l'échec (au moins une étape `delivery_state`), faire le rollback (`delivery_state` prod sert v1.1.0, sonde `success`), explication finale : la correction partira en v1.2.1, une version publiée ne se réécrit pas. Texte en français, vouvoiement. La section catalogue, le bandeau et `chain.yaml` (`delivered`) restent à 10.5 : ne pas y toucher.
4. **Front** (`remote.js`, `views.js`, `remote.css`) : historique de chaque `env-card` (ligne de coupe 1, à livrer) : filet `ink-soft`, plus récente en haut, version en code, action « déployée »/« promue »/« rollback », heure, « retirée » en `ink-soft` sans barrer ; trois entrées visibles puis « Voir tout l'historique ». Pied de la prod simulée : « Rollback vers v1.1.0 » (`button-danger`, nomme sa cible) ; inactif focalisable (`aria-disabled`) avec sa raison visible et reliée (`aria-describedby`). Clic → `rollback-confirm` en ligne, `role="group"` nommé par sa question, focus dessus : « Revenir à v1.1.0 en prod simulée ? v1.2.0 sera retirée de la prod ; son artefact reste construit. », « Confirmer le rollback » (`button-danger`) et « Annuler » (`button-secondary`) ; Échap ou Annuler rend le focus au bouton. Rollback impossible côté serveur : `role="alert"`. Si `button-danger` n'a pas encore de CSS, l'ajouter selon DESIGN l. 201 avec les jetons existants (ne pas toucher `tokens.css`).
5. **Empreinte** : `uv run python scripts/update_fingerprints.py` (deux entrées `llm/` et `no_ai/version-defaillante.A`), committé.

## Contrats à ne pas casser

- AD-1 : seul `github_sim` écrit `github.json` et `artifacts/` ; seul `procs` crée des processus. AD-13 : rien en réseau. Noms exacts de la section « Contrats partagés en cours » de `run-autonome.md` (`delivery_rollback{env}`, `delivery_updated`, barrière `rollback` en kebab-case, `env:prod`).
- Signatures publiques de 10.2 et 10.3 gardées (11.3 les utilise en parallèle) : `build_release`, `serve_release`, `run_setup(..., settings)`, ops existantes. Aucun changement de schéma de `github.json` sauf nécessité absolue (alors : migration 12.2).
- `canonical_digest` : ne pas l'élargir. Instantanés (AD-6) : la restauration rend l'historique et `retired` (test).
- Contrôle d'accessibilité 12.3 (`tests/test_accessibilite.py`) vert. Fichier partagé avec 11.3 et 13.1 en parallèle : `content/fingerprints.json` (régénéré, jamais fusionné à la main).

## Tests attendus

`tests/test_delivery_rollback.py` (nouveau) : un critère = au moins un test ; rollback réussi (prod sert v1.1.0, sonde réelle, `retired`, preuve une fois, annonce) ; second rollback refusé (texte exact) ; sans version précédente refusé ; `env: staging` refusé ; scénario `version-defaillante` : sonde prod ✗ et staging ✓ à l'ouverture (`slow` si build réel) ; instantané restauré. DOM : étendre `tests/test_delivery_dom.py` (historique trois entrées + « Voir tout », bouton nommant la cible, confirmation focus/Échap, bouton inactif avec raison). Ajouter le nouveau fichier de test à l'étape `unshare -n` de `.github/workflows/ci.yml` s'il lance des sondes réelles.
Garde-fous du dépôt : `tests/test_fingerprints.py`, `tests/test_element_id.py`, `tests/test_accessibilite.py`, lint de contenu des scénarios (`tests/test_scenarios*.py`). Chercher (grep) dans `tests/` et `scripts/` les textes et fichiers modifiés avant de conclure.
Local : `uv run ruff check .` et `uv run pytest -q -m "not slow" -n auto <fichiers ciblés>` ; pas de suite complète (la CI de branche la joue).

## Reprise après la pause du 2026-12-21 (travail en cours, commit WIP 0641acb poussé)

Fait (compte rendu de dev-story) : `github_sim` `rollback_plan`/`rollback_candidate`/`rollback`/`rollback_text`, modèle `Rollback` (`contracts/github.py`), cible `history[-2]` ; `ci/delivery.py` `rollback_release` (`serve_release` inchangé en signature, sonde extraite `_probe_served`) ; intention `delivery_rollback{env}` (`env: Literal["staging","prod"]`, staging refusé « Le rollback ne vise que la prod simulée. ») ; preuve `rollback` seulement si la sonde répond ; projection `EnvCard.history`/`EnvCard.rollback` ; front historique, `btn-danger`, `rollback-confirm` ; scénario `version-defaillante.A.yaml` (`ALERT_THRESHOLDS` dans `health.py`, `uv.lock` mis à jour) et 2 empreintes ; `engine/fingerprint.py` `share_uv_cache` (cache uv lié dossier par dossier sous Windows) ; tests `test_delivery_rollback.py`, 3 DOM, `test_fingerprints.py`, `unshare -n` de la CI. Ciblés verts avant le dernier formatage.

Reste : 1) relancer les tests des fichiers touchés avec `DEVSECOPS_DOJO_EXERCISE_DATA` ; 2) lancer les tests qui énumèrent les scénarios (`ls tests/` pour les vrais noms : catalogue, restart, pipeline_files, setup, llm_scenarios, stations_pr, rssi_question) ; 3) `uv run ruff check .` et `uv run python .claude/cost-kit/controle_rapide.py` ; 4) grep `Rollback`, `env-card`, `history` dans `tests/` et `scripts/` ; 5) empreintes régénérées (`DEVSECOPS_DOJO_DATA_DIR` avec `uv-cache`, ~3 min) ; 6) commit `feat(10.4)` et push. Non vérifié sous Linux et macOS : empreinte du scénario, `share_uv_cache` (liens), qui touche le calcul des empreintes de tous les scénarios : à surveiller par la CI et en revue.

## Livré

## Décisions

## Reports

## Revue

### Passe 1 (2026-12-21, SHA revu ec0ee77 après rebase sur 150186d ; Opus)

CI de 59e985c (run 50774440255) : ruff + pytest verts sur les trois OS (autocrlf et unshare -n compris). Empreintes régénérées au rebase (seules les 2 entrées `version-defaillante.A` changent).

- **Important, high**, corrigé (59e985c) : `wsfs.remove_tree` sur un lien passait par `_clear_readonly`, dont `os.chmod` suivait le lien et retirait les droits de la cible (vrai `uv-cache` en 0o200 sous POSIX : l'incident vu en CI) ; sous Windows, la jonction restait sans erreur. Désormais `wsfs.is_link` ; `remove_tree` et `remove_entry` défont le lien seul, jamais de chmod à travers un lien ; `link_dir` teste par `lexists`. Tests de preuve dans `tests/test_wsfs.py` (témoin en lecture seule intact après chaque nettoyage), rouges sans le correctif, verts sur les trois OS.
- Medium du second avis 3 (uv écrit dans le cache lié) rejeté : cache adressé par contenu, verrouillé par uv ; liens seulement dans `compute_references` et les tests ; aucun résidu constaté.
- Second avis 1 et 2 déjà corrigés (6d3d7de) ; low 4, 5, 6, 7 rejetés (AD-21 n'interdit pas la re-promotion ; preuve « après un rollback réussi » ; plus de cible valide après un retour ; tests réels obligatoires en CI).
- Low du dev (version-defaillante visible sous la station 4 non livrée) reporté à 10.5.


### Passe 2 (2026-12-21, SHA revu 59e985c, CI verte ; Sonnet)

- Relecture limitée au correctif ec0ee77..59e985c : constat de la passe 1 bien corrigé (jonction reconnue par `is_link`, aucun chmod ni suppression à travers un lien, appelants inchangés), aucun nouveau constat Important.
- Nit, low : le test « cible intacte » ne détecte l'ancien défaut que sous POSIX ; la CI Linux et macOS le couvre.
- Préexistant, low, reporté : `remove_path` (`wsfs/__init__.py:571-574`) fait `os.chmod` sur un lien symbolique vers un fichier après un PermissionError (suit le lien) ; cas rare, hors story.
