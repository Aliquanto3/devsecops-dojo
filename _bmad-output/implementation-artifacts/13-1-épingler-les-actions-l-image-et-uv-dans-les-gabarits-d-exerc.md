---
story: "13.1"
key: 13-1-épingler-les-actions-l-image-et-uv-dans-les-gabarits-d-exerc
title: Épingler les actions, l'image et uv dans les gabarits d'exercice
status: in-progress
branch: story/13-1-epinglage-gabarits
ad: [AD-7, AD-10, AD-18]
---

# Story 13.1 : Épingler les actions, l'image et uv dans les gabarits d'exercice

Source : `epics.md` « Story 13.1 » (l. 2817 : contexte, contraintes, tests et critères à suivre mot pour mot). Base : `main` `e487e53`. dev-story sur Sonnet. Petite story bien décrite : l'entrée d'epics fait foi, cette fiche n'ajoute que le cadre du run.

## Périmètre (et rien d'autre)

1. `content/exercise/{llm,no_ai}/.github/workflows/ci.yml` : chaque `uses:` en `@<sha40> # vX.Y.Z`, mêmes SHA que `.github/workflows/ci.yml` du dépôt (checkout `11d5960a…` v4.4.0, setup-uv `d0cc045d…` v6.8.0 : relire les SHA complets dans ce fichier) ; `setup-uv` reçoit `with: version: "<uv>"`, la version de la table Stack du spine (0.13.1 au 2026-12-21 ; la relire).
2. `content/exercise/{llm,no_ai}/.gitlab-ci.yml` : `image: python:3.14@sha256:<digest de l'index multi-architecture>  # Python 3.14.x, relevé le AAAA-MM-JJ` ; chaque installation `pip install uv==<même version>`. Le digest se relève sur le registre (réseau permis pour ce relevé : c'est de la maintenance, pas l'exécution du dojo) ; consigner la commande et la date dans « Décisions ».
3. Balises `dojo:job` / `dojo:end` intactes, gabarits identiques entre parcours (hors code d'exercice), `Jenkinsfile` inchangé.
4. `tests/test_template_pinning.py` (nouveau) : échoue en nommant, en français, le fichier, la ligne et la forme attendue, pour une étiquette (`@v4`), une image sans digest, un `pip install` sans `==` ; vérifie l'égalité des SHA avec la CI du dépôt et de la version d'uv entre les deux écritures ; cas négatifs prouvés (le test échoue sur une copie altérée).
5. `docs/fiches/trivy-litellm.md` : l'exercice éclair cite lui-même les lignes de départ non épinglées ; les éléments de réponse renvoient aux gabarits épinglés comme corrigé (actions, image, uv) ; la réponse à « qui peut encore changer ce qui s'exécute ? » garde le runner et ce que l'action télécharge à l'exécution.
6. Empreintes : `uv run python scripts/update_fingerprints.py`, committé (les gabarits entrent dans le setup : toutes les empreintes peuvent changer).

## Contrats à ne pas casser

- AD-10 : les trois écritures ne sont jamais exécutées ; plages tirées du SHA de tête ; « Voir dans le pipeline » surligne chaque tâche sur ses lignes, sans constat de balise absente (critère 4 d'epics).
- Ni Dependabot ni Renovate sur les gabarits (décision du 2026-12-21).
- 10.4 et 11.3 tournent en parallèle et ajoutent des scénarios : seul fichier partagé, `content/fingerprints.json`, régénéré après rebase, jamais fusionné à la main.

## Tests attendus

Garde-fous à faire passer : `tests/test_pipeline_files.py` (gabarits identiques, balises, plages), `tests/test_fingerprints.py`, `tests/test_restart.py`, plus le nouveau `tests/test_template_pinning.py`. Chercher (grep) `@v4`, `@v6`, `python:3.14`, `pip install uv` dans `tests/`, `content/`, `src/`, `scripts/` et `docs/` avant de conclure (aucune autre occurrence attendue au 2026-12-21).
Local : `uv run ruff check .` et `uv run pytest -q -m "not slow" -n auto <fichiers ciblés>` ; pas de suite complète (la CI de branche la joue).

## Livré

Commit 1b93545 (branche `story/13-1-epinglage-gabarits`).

- Gabarits `llm` et `no_ai` : `actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0`, `astral-sh/setup-uv@d0cc045d04ccac9d8b7881df0226f9e82c39688e # v6.8.0` (mêmes SHA que la CI du dépôt), `version: "0.13.1"` ; GitLab : `image: python:3.14@sha256:bc8edbf3f626229631e7e47125380d510ac0388948aba83a9bfa0da98d4452a8`, `pip install uv==0.13.1`. `Jenkinsfile` inchangé.
- `tests/test_template_pinning.py` (14 tests, messages en français, cas négatifs sur copies altérées, uv égal à `tools.toml`).
- `docs/fiches/trivy-litellm.md` : exercice éclair réaligné (critère 5).
- `content/fingerprints.json` régénéré (20 changements). L'échec « Python ==3.14.* introuvable » du `uv sync` d'exercice pendant la régénération est sans effet : `cache/venv` est exclu de l'empreinte (`engine/fingerprint.py:16`), vérifié au second avis.

## Décisions

- Relevé du digest le 2026-12-21 (dev-story) : jeton anonyme `https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/python:pull`, puis `HEAD https://registry-1.docker.io/v2/library/python/manifests/3.14` ; `Content-Type` `application/vnd.oci.image.index.v1+json` (index multi-architecture), digest lu dans `Docker-Content-Digest` ; l'API de tags de Docker Hub montre que `3.14.11` porte le même digest. À refaire à la main à chaque release (le digest change à chaque patch de Python).
- Commentaire « Python 3.14.11, relevé du 2026-12-21 » sur la ligne au-dessus d'`image:` (dev-story).
- Version d'uv : celle de `tools.toml` et de la table Stack du spine (0.13.1).

## Reports

## Revue

### Passe 1 (2026-12-21, SHA revu 5b5189a, CI verte ; Opus)

- Rejeté, medium (second avis 1) : relevé du digest déjà consigné par l'orchestrateur (section Décisions).
- Corrigé, low (second avis 2) dans 0fd3669 : le commentaire `# Python 3.14.N, relevé du AAAA-MM-JJ` juste avant `image:` est exigé (`test_image_sans_commentaire_de_version_detectee`).
- Rejeté, low (second avis 3) : `tests/test_stack_versions.py` confronte déjà `tools.toml` à la table Stack ; test renommé `test_version_uv_de_tools_toml`.
- Corrigé, low (second avis 4) dans 0fd3669 : `pip3 install uv`, `pip install "uv"`, `python -m pip install 'uv>=…'`, image en mapping et `image:` vide détectés (tests paramétrés).
- Second avis 5 à 9 confirmés ; critères 4 et 5 vérifiés. Aucun constat Important : pas de passe 2. CI de branche verte sur les trois OS (run 50763393436, 0fd3669).

