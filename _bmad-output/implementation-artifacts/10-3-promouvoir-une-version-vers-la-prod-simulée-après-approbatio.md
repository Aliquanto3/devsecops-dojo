---
story: "10.3"
key: 10-3-promouvoir-une-version-vers-la-prod-simulée-après-approbatio
title: Promouvoir une version vers la prod simulée, après approbation
status: done
branch: story/10-3-promotion
ad: [AD-1, AD-2, AD-6, AD-8, AD-14, AD-17, AD-21]
---

# Story 10.3 : Promouvoir une version vers la prod simulée, après approbation

Source : `epics.md` « Story 10.3 » (l. 2421, critères à suivre mot pour mot) ; spine **AD-21** (sonde, déploiement, promotion, approbation, schéma `deliveries` déjà posé par 10.2) ; EXPERIENCE.md > Livraison, points 3 et 4 (l. 390, textes exacts) ; DESIGN.md > Livraison (l. 487, `env-card` l. 492, disposition l. 493, `promotion-gate` l. 494, `review-log` l. 481). Base : `main` `ab4d876`. dev-story sur Sonnet. Déjà livré par 10.2 (ne pas refaire) : schéma v2 et migration, `content/delivery.yaml` (argv de sonde déclaré), `src/inventory/health.py` des deux gabarits, `ci/delivery.py`, `engine/delivery_intents.py`, onglet Livraison et `build-artifact`.

## Périmètre (et rien d'autre)

1. **Sonde** (`ci/delivery.py`) : argv de `content/delivery.yaml` lancé par `toolrun` (seul `procs` crée des processus) avec le Python de `cache/venv/`, `PYTHONPATH` = la roue servie (`artifacts/<tag>/<roue>`, import depuis le zip), `INVENTORY_ENV=<staging|prod>`, environnement d'AD-12, délai d'un nouveau réglage `Settings.delivery_probe_timeout_s` (défaut 30, `gt=0` ; `probe_timeout_s` existant sert aux sondes d'outils, ne pas le réutiliser). Code 0 → `success`, non nul → `failure`, outil absent, délai ou interruption → `error`. Sortie verbatim et `duration_ms` dans `environments.<env>.probe`. Aucun processus ni port restant.
2. **`github_sim`** (seul écrivain de `github.json`) : déployer (staging sert le tag, entrée `history` `deploy`), promouvoir (prod sert le tag de staging, entrée `promote`), enregistrer une sonde, écrire une revue de livraison ; **calcul de la promotion** comme `mergeable` (AD-8) : raisons `{text, element_id}` dans cet ordre, une par condition manquante : « Staging ne sert aucune version : déployez d'abord un artefact. » (`env:staging`) ; « Approbation de livraison : 0 sur 1. » (`artifact:<tag>`, compteur réel / `approvals_required`) ; « La sonde de staging est en échec pour v1.2.0. » (`env:staging`). L'historique est écrit ici mais **affiché en 10.4** (ligne de coupe 1) ; pas de rollback.
3. **Intentions** (AD-17, opérations de la file, 409 + `reason_text` en français si refusées) : `delivery_deploy{tag}` (artefact construit avec succès exigé), `delivery_promote{tag}` (tag = celui que staging sert ; refus = « Promotion refusée par le GitHub simulé : approbation de livraison 0 sur 1. », ou la raison en cause), `delivery_request_approval{tag}` (écrit une entrée `requested`, puis joue la réaction du scénario). `delivery_updated` émis à chaque changement. **Aucune intention n'approuve.**
4. **Approbation par réaction** : trigger `delivery_approval_requested` ajouté à `ReactionTrigger` (AD-21, « comme AD-8 »), déclarable par l'op `colleague_reaction` (auteur « responsable de livraison » : persona existante ou nouvelle, à votre choix) ; elle publie `approved` ou `changes_requested` + commentaire, une fois par tag. Stockage du déclenchement libre, mais les fixtures v0.1.0 et v0.2.0 de 12.2 doivent garder leur empreinte canonique et `test_chaque_proprietaire_a_un_registre_complet` rester vert. Une approbation vaut pour un tag : une nouvelle version en demande une nouvelle.
5. **Preuve** `evidence_seen{barrier_id: delivery-approval}` (AD-14) : soumise par l'opération qui fait entrer l'approbation dans le journal ; si l'approbation vient du setup, à la première promotion réussie de cette version.
6. **Ops de setup** `deploy_release{tag, env, action}` (`action` : `deploy` ou `promote` ; lance la sonde, seul autre appel à `ci` permis au setup avec `build_release`) et `approve_delivery{tag, author}` (registre `scenarios/ops/`, modèles pydantic, sur le modèle de `build_release.py` et `tag.py`).
7. **Type d'étape `delivery_state`** (`scenarios/steps/`, sur le modèle de `pr_state.py`) : ne vérifie que les champs fournis parmi version construite (`tag`, `built`), environnement qui sert tel tag (`env`, `serving`), état de sa sonde (`probe`), approbation (`approved`). Validé au chargement du scénario.
8. **Projection** `remote.delivery` : deux environnements (version servie, sonde avec état, durée, sortie), `promotion_gate` (tag de staging, `mergeable`, raisons, compteur), `review_log` de la livraison du tag de staging, `announce_text` ; le front n'invente aucune règle.
9. **Front** (`remote.js`, `views.js`, `remote.css`) : sous les lignes de version, `env-card` Staging, `promotion-gate` + `review-log` avec « Demander l'approbation » (`button-secondary`), `env-card` Prod simulée ; côte à côte à 560 px et plus, sinon en pile, flèche « → » `ink-soft`. `env-card` : bordure `discipline-harness` 2 px, titre + version en code, « Aucune version servie », ligne de sonde à la forme de `pr-check` (« Sonde ✓ Répond » / « Sonde ✗ En échec » / erreur comme un check, durée, « Voir la sortie » en `tool-output`). « Déployer en staging » sur un `build-artifact` réussi. Gate bloqué : présentation de `merge-blocked`, bouton focalisable (`aria-disabled`, pas `disabled`), raisons en liens vers l'élément ; clic = refus annoncé en `role="alert"`. Gate ouvert : fond `success-soft`, « ✓ Approuvée · sonde de staging : répond », `button-primary`. Annonces `aria-live` : « Staging sert v1.2.0. Sonde : répond. » (ou « en échec. »), « La prod simulée sert v1.2.0. Sonde : répond. ». Pas d'historique, pas de bouton Rollback (10.4). `element_id` `env:staging`, `env:prod`, `approval:<tag>:<n>` déclarés au registre des volets.

## Contrats à ne pas casser

- AD-1 : seul `github_sim` écrit `github.json` et `artifacts/` ; seul `procs` crée des processus. AD-13 : rien en réseau. Textes en français (vouvoiement), identifiants en anglais.
- Noms exacts de la section « Contrats partagés en cours » de `run-autonome.md` (intentions, `kind`, `element_id`, ops, barrière `delivery-approval` en kebab-case). Signatures publiques de 10.2 (`ci.delivery.build_release`, `run_setup(..., settings)`, `SetupContext.settings`) gardées : 10.4 et 11.3 s'en servent.
- `canonical_digest` ignore déjà sorties, `duration_ms`, `at`, `artifact.sha256` : ne pas l'élargir sans nécessité. Instantanés (AD-6) : la restauration rend aussi les environnements et `artifacts/` (test à ajouter).
- Contrôle d'accessibilité de 12.3 (`tests/test_accessibilite.py`) vert sur le nouveau CSS et les nouvelles vues (contrastes, ARIA, cibles 24 px, 320 px). Ne pas toucher `tokens.css`.
- Aucun gabarit ni setup de scénario ne change : pas d'empreinte à régénérer (sinon `uv run python scripts/update_fingerprints.py`, committé).

## Tests attendus

`tests/test_delivery_promote.py` (nouveau) : un critère d'epics.md = au moins un test ; déploiement + sonde réelle (succès, et échec par une roue dont `health` rend 1 avec `INVENTORY_ENV=prod` seulement), aucun processus restant ; promotion refusée sans approbation (texte, `element_id`), refusée sonde en échec, refusée sans version en staging ; réaction `approved` puis `changes_requested` ; promotion réussie (prod sert le tag, sonde prod) ; `evidence_seen` soumis une fois ; aucune intention d'approbation (route absente) ; ops `deploy_release` et `approve_delivery` ; étape `delivery_state` ; instantané restauré. DOM : étendre `tests/test_delivery_dom.py` (env-cards, gate bloqué focalisable + alerte, gate ouvert, annonces). Sondes et builds réels : comme 10.2 (interpréteurs de `DEVSECOPS_DOJO_EXERCISE_DATA`, `slow` si besoin), et ajouter le nouveau fichier à l'étape `unshare -n` de `.github/workflows/ci.yml` (l. 121).
Local : `uv run ruff check .` et `uv run pytest -q -m "not slow" -n auto <fichiers ciblés>` ; pas de suite complète (la CI de branche la joue).

## Livré

Commits f812679 (story, 161d875 avant rebase) et 0fa9588 (correctif de revue) ; pile 8.

- Sonde (`ci/delivery.py` : `run_probe`, `serve_release`) par `toolrun.spawn_python` (ajouté), Python de `cache/venv/` (créé par `sync_environment` s'il manque, comme `llmrun`), roue sur `PYTHONPATH`, `INVENTORY_ENV` ; réglage `Settings.delivery_probe_timeout_s` (30 s). Code 0 `success`, non nul `failure`, outil absent, délai ou exception `error`.
- `github_sim` : `deploy`, `promote`, `record_probe`, `request_approval`, `approve`, `promotion()` calculée comme `mergeable`, raisons `{text, element_id}` et `refusal_text`.
- Intentions `delivery_deploy`, `delivery_promote`, `delivery_request_approval` (409 avant la file, `delivery_updated`) ; aucune intention n'approuve.
- Réaction `delivery_approval_requested` (`ReactionTrigger`), déclarable par `colleague_reaction` ; persona « Alix Morel » (`release_manager`) ; `commented`, `head`, `when_files`, `otherwise` refusés pour ce déclencheur ; déclenchement dans `Firing` (commit du tag), sans changement de schéma.
- Preuve `delivery-approval` : à l'approbation par réaction, ou à la première promotion réussie si l'approbation vient du setup.
- Ops `deploy_release{tag, env, action, expect}` et `approve_delivery{tag, author, body}` (apprenant exclu) ; étape `delivery_state` (`built`, `serving`, `probe`, `approved`).
- Projection `remote.delivery` (`staging`, `prod`, `promotion_gate`, `review_log`, `can_deploy`) ; annonces par l'`announce_text` global ; `approval:<tag>:<n>` dans `ELEMENT_FORMS` et `views.js`.
- Front : `env-card`, `promotion-gate` (bloqué `aria-disabled` focalisable, raisons en liens), `review-log`, « Demander l'approbation », « Déployer en staging » ; côte à côte à 560 px par `@container`, flèche « → ».
- Tests : `test_delivery_promote.py` (38, dont un `slow` de bout en bout réel), 4 DOM dans `test_delivery_dom.py`, `test_element_id.py` réaligné ; nouveau fichier dans l'étape `unshare -n` de la CI.

Écarts déclarés (acceptés en revue) : refus du gate bloqué annoncé côté front par `refusal_text` du serveur (le 409 de l'intention reste testé) ; refus combiné « … ; … » quand deux raisons ; deux raisons ajoutées (sonde absente ou en erreur, « La prod simulée sert déjà … ») ; redéploiement refusé quand staging sert déjà le tag avec un verdict ; `colleague_reaction.author` par défaut `None`, résolu dans `apply`.

## Décisions

- Orchestrateur (technique) : nouveau réglage `delivery_probe_timeout_s` ; preuve `delivery-approval` à l'entrée de l'approbation au journal, ou à la première promotion si elle vient du setup ; historique écrit en 10.3, affiché en 10.4.

## Reports

- 10.4 : affichage de l'historique de l'`env-card` (ligne de coupe 1), rollback et version défaillante.
- 10.5 : scénarios de la Station 4 qui utilisent `deploy_release`, `approve_delivery`, la réaction `delivery_approval_requested` et `delivery_state`.
- Chemin `sync_environment` de la sonde (venv absent) exercé seulement en CI.

## Revue

### Passe 1 (2026-12-20, SHA revu f812679, CI verte)

- Important · high · revue · corrigé (0fa9588) · `_react` traitait tout déclencheur hors `pr_opened` et `review_requested` comme `checks_green` : une réaction `delivery_approval_requested` publiait l'approbation du responsable de livraison sur toute PR aux checks verts ; `_react` ne joue plus que `PR_TRIGGERS`, test qui échouait avant.
- medium · second avis 1 · rejeté · deux tags sur un commit : impossible pour deux versions construites (concordance `project.version` == tag), et une seule demande d'approbation par tag.
- medium · second avis 2 · rejeté · `sync_environment` hors du délai de sonde : préparation de l'environnement, commune au pipeline, à `llmrun` et au terminal, interruptible ; le délai vise la sonde.
- low · second avis 3 · rejeté · opération en code 1 quand la sonde prod échoue après promotion : verdict de l'outil comme `delivery_build` ; texte et projection disent « promue, sonde en échec ».
- low · second avis 4 · rejeté · refus du gate côté front : texte du serveur, 409 de `delivery_promote` testé.
- Nit · second avis 5 · rejeté · `Firing.number` : seules les réactions de PR le lisent.
- Écarts déclarés : tous acceptés. Complexité : 0 constat.

### Passe 2 (2026-12-20, SHA revu 0fa9588, CI verte, Sonnet)

- 0 constat : `pending_request` filtre `review_requested`, `request_approval` ne lit que `delivery_approval_requested` ; test prouvé non vide ; 50 ciblés verts. CI verte sur les trois OS (run 50685476573).
