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

## Décisions

## Reports

## Revue
