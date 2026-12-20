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

## Revue

### Passe 1 (2026-12-20, SHA revu 56d73a0, CI verte)

Revue Opus, une passe, branche rebasée sur `main` (0fe52a7) ; CI verte sur les trois OS (run 50605704085, sur 872353b avant rebase : seul `run-autonome.md` diffère).

- Nit · low · second avis 1 · corrigé : `%(refname:short)` rend `tags/v1.2.0` quand `origin` porte une branche du même nom, et la preuve était manquée (reproduit par un test). `%(refname:strip=2)` ; test `test_tag_homonyme_d_une_branche_d_origin_prouve`.
- Nit · low · second avis 2 · rejeté : le bac à sable n'a qu'un distant, `origin` ; la preuve se lit là où la barrière la demande (AD-2).
- Nit · low · second avis 3 · reporté : `--tags` sans rien envoyer prouve si `origin` porte déjà un tag annoté SemVer. Non atteignable aujourd'hui (aucun scénario ne pose de tag sur `origin`, et un tag poussé au terminal a déjà soumis la preuve, unique par identité). À revoir si un scénario pose un tag annoté SemVer sur `origin` au setup.
- Nit · low · second avis 4 · reporté : `git tag -f -a v1.2.0 -m …` puis `git push -f origin v1.2.0` réécrit une version publiée sans refus. Hors critères de 10.1 ; refuser `-f` sur un tag déjà sur `origin` (avec explication « une version publiée ne se réécrit pas ») relève du contenu pédagogique de l'epic 10 : à cadrer avec la story de release.
- Nit · low · second avis 5 · rejeté : la forme à encoche est rendue par `.graph-tag` et déjà couverte par `test_repo_dom.py` (libellés, icône, contraste) ; 10.1 ne touche pas le front, le test vérifie la vue `tag:v1.2.0` qui alimente ce rendu. Contrôle visuel reporté au navigateur (section Reports).
- Nit · low · second avis 6 · rejeté : `slow` marque les vrais outils, serveurs et scénarios complets ; les tests du fichier durent 1 à 1,5 s comme les tests non marqués de `test_terminal_tools.py`.
- Nit · low · second avis 7 · corrigé : `test_tags_sans_tag_annote_semver_sur_origin_ne_prouve_rien` (tag léger SemVer et tag annoté hors SemVer sur `origin`, `git push origin --tags` sans preuve).
- Complexité : 0 constat (une lecture des refs de tags d'`origin` par `push` réussi).

Tests : ruff ; `test_tag_semver`, `test_terminal`, `test_terminal_parse`, `test_terminal_tools`, `test_repo_dom` (slow compris), `test_hints`, `test_quiz`, `test_restart`, `test_scenario_b_stash_rebase` : 373 passés, 5 ignorés (locale, environnement verrouillé).
