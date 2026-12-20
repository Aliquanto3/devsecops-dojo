---
story: "10.1"
key: 10-1-poser-un-tag-semver-annoté
title: Poser un tag SemVer annoté
status: review
branch: story/10-1-tag-semver
ad: [AD-2, AD-3, AD-4, AD-14]
---

# Story 10.1 : Poser un tag SemVer annoté

Source : `epics.md`, section « Story 10.1 » ; FR-29, FR-33, UX-DR34 ; EXPERIENCE.md > Livraison.

## Livré

- Garde (AD-4) : `tag` porte `semver_tag: true` dans `content/terminal-allowlist.yaml` (champ de `GitSubcommand`). À la création d'un tag (un positionnel, ni `-l` ni `-d`), `check_git` refuse un nom hors SemVer par `Refused`, donc `terminal-refused` : « Refusé : `v1.2` ne suit pas SemVer (MAJEUR.MINEUR.CORRECTIF). » Les deux textes (`tag_not_semver`, `tag_lightweight`) sont dans le fichier de la liste blanche. `is_semver` (`terminal/parse.py`) suit la grammaire officielle SemVer 2.0 (chiffres ASCII seulement).
- Preuve (AD-14) : après un `git push` réussi, `_pushed_semver_tag` lit les refs d'`origin` (objet de type `tag`, nom SemVer, nom poussé ou `--tags` / `--follow-tags`) ; `ctx.submit_evidence("tag-semver")`. Premier passage seulement (`identity` du fait).
- Graphe (AD-2) : déjà en place (`tag:<nom>`, `graph-tag`) ; aucune modification du front. Le tag annoté sans signature vient de `tag.gpgsign=false` (AD-3, déjà posé par `gitio`).
- Tests : `tests/test_tag_semver.py` (refus des trois noms, tag annoté, graphe `tag:v1.2.0`, absent d'`origin` avant le push, preuve après push, `--tags`, preuve unique, tag léger, `-a` sans message) ; `test_terminal_parse` (noms valides et invalides, quatre ordres d'options, tag léger, lecture et suppression) ; lignes `git tag` existantes réalignées sur des noms SemVer.

## Décisions

- SemVer : préfixe `v` facultatif (`v1.2.0` comme `1.2.0`), pré-release et build SemVer 2.0 admis (`v1.2.0-rc.1+build.5`) ; `V1.2.0`, `v1.2`, `1.2.0-`, zéros de tête (`v01.2.0`) refusés.
- Tag léger (`git tag v1.2.0`, sans `-a` ni `-m`) : refusé avec explication (« serait un tag léger… ajoutez `-a` et `-m "…"` »), car la story porte sur le tag annoté et la preuve ne vaut que pour lui. Un nom hors SemVer reçoit le refus SemVer en priorité. `-m` seul crée un tag annoté dans git : accepté.
- Lecture et suppression (`git tag`, `-l`, `-d`) : le nom n'est pas jugé (un ancien tag non SemVer se supprime).
- Identifiant de barrière `tag-semver` (kebab-case, comme `secret-scan`) ; `epics.md` écrit `tag_semver` (décision de l'orchestrateur). `content/chain.yaml` et `barriers.yaml` ne bougent pas : la barrière rejoindra le catalogue avec la story 11.1.
- Aucune op de setup `tag` créée : les tests passent par le terminal.

## Reports

- Texte de la preuve affiché à l'apprenant (au-delà du fait soumis) : à cadrer avec 11.1 (catalogue des barrières).
- Un `git push origin v1.2.0:refs/tags/autre` avec une cible renommée est lu par son nom cible, non vérifié contre la source.
- À vérifier dans un navigateur : forme du tag dans le graphe (v1.2.0) après `git tag -a v1.2.0 -m "…"`, le refus `v1.2` en `terminal-refused`.
