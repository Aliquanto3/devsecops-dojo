# REVIEW.md — Grille de contre-revue (DevSecOps Dojo)

À lire avant toute analyse, spec ou revue de code. Chaque constat doit être classé `Important`, `Nit` ou `Pre-existing` avec preuve (`chemin:ligne`).

## 1. Frontières d'architecture (AD-1, AD-2)
- `contracts`, `events` et `config` restent des feuilles ; personne n'importe `web` ni `cli` (sauf `cli` → `web`).
- Seul `procs` crée des sous-processus, appelé uniquement par `gitio` et `toolrun`.
- Seul `github_sim` lit/écrit `github.json` et `artifacts/<tag>/` ; seule la file d'opérations publie une explication d'étape (`step_explanation`) ; seul `wsfs` écrit dans le bac à sable.
- Un seul `Settings` dans `config.py`, seul lecteur des variables `DEVSECOPS_DOJO_*` (avec repli `WDS_*` documenté si existant).
- Le serveur calcule les projections, états et textes français (vouvoiement) ; le front ne duplique ni règles métier ni textes de verdict.

## 2. Hors ligne et chaîne d'approvisionnement (AD-12, AD-13, AD-15, AD-22)
- Aucun import réseau dans `src/` hors `llmrun` (et `socket` d'écoute locale de `web`/`cli`) ; aucune URL externe dans `web/static/`.
- Tout outil externe lancé par l'application est confiné hors ligne (`UV_OFFLINE=1`, `GIT_TERMINAL_PROMPT=0`, variables proxy nettoyées, `NO_PROXY=127.0.0.1,localhost`).
- Trivy est toujours invoqué avec `--skip-check-update --skip-version-check --disable-telemetry`, cache local et sous-commande/drapeaux filtrés en liste blanche ; ses sommes SHA-256 viennent de `tools.toml`, jamais d'un fichier de release tiers.
- Les gabarits d'exercice gardent leurs actions GitHub épinglées par SHA, leur image GitLab par digest et `uv` épinglé.

## 3. État, concurrence et pièges Windows (AD-20, AD-21)
- Toute lecture/écriture des fichiers d'état (`run.json`, `github.json`, `progress.json`) passe par `wsfs.read_bytes_retrying` / `replace_retrying` (évite les `PermissionError` sur `os.replace` concurrent sous Windows).
- Ne jamais parcourir ou `chmod` la cible d'un lien symbolique ou d'une jonction Windows (en particulier lors du nettoyage d'un espace lié au cache `uv` partagé : utiliser `wsfs.remove_entry` / `remove_tree` qui respecte les liens).
- Migrations via `contracts/migrations.py` en ajout seulement (`schema_version`) : un fichier d'une version future ou illisible n'est jamais modifié sur disque.
- En livraison (AD-21), un build ou une sonde qui lève une exception ne doit jamais laisser une version bloquée en état `running` ; un tag publié sur `origin` reste immuable (`pre-receive`).

## 4. Contenu, empreintes et versions (AD-14, AD-16)
- `content/barriers.yaml` est la source unique des barrières (`id` en kebab-case, pas de clé YAML dupliquée) ; `content/chain.yaml` est la source unique « station livrée ».
- Cohérence stricte entre `pyproject.toml`, `uv.lock`, `tools.toml` et la table Stack du spine (`tests/test_stack_versions.py`).
- Tout changement dans un scénario ou gabarit d'exercice impose de régénérer `content/fingerprints.json` (`uv run python scripts/update_fingerprints.py`) et doit rester invariant sous `core.autocrlf=true`.

## 5. Interface, charte v2.1 et accessibilité
- Aucune couleur en dur hors `src/devsecops_dojo/web/static/css/tokens.css`, aucun bouton principal en aplat bleu, contrastes WCAG AA dans les deux thèmes (sombre d'abord, clair système/forcé).
- Feuilles CSS équilibrées, pas de règles imbriquées hors `@media`, pas de sélecteur complet dupliqué, cibles interactives ≥ 24 px, repli propre à 320 px CSS.
- Tout contrôle interactif porte un nom accessible, est utilisable au clavier (Tab, F6, Échap) et annonce ses verdicts sans reposer sur la couleur seule.

## 6. Hygiène des tests et de la CI
- Pas de mocks de modules internes quand le vrai composant tourne en local ; pas d'oracle qui recalcule la formule testée ; tout garde-fou doit comporter un cas négatif prouvant qu'il échoue pour la bonne raison.
- Les tests coûteux (vrai git en boucle, vrais outils, serveur complet) portent `@pytest.mark.slow`.
- Avant de conclure une revue sur une branche : vérifier que `uv run python .claude/cost-kit/controle_rapide.py` passe et que la CI GitHub Actions a réellement exécuté `ruff + pytest` sur Windows, macOS et Ubuntu (attention au filtre `sans-code` de `.github/workflows/ci.yml`).
