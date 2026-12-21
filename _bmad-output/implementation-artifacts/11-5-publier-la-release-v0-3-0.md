---
story: "11.5"
key: 11-5-publier-la-release-v0-3-0
title: Publier la release v0.3.0
status: review
branch: story/11-5-release-v0-3-0
ad: [AD-18]
---

# Story 11.5 (mixte) : Publier la release v0.3.0

Source : `epics.md` « Story 11.5 » (l. 2625). Type mixte : l'agent prépare, l'orchestrateur publie ; SM-10 et SM-7 restent à Anaël (attente humaine). Accord anticipé d'Anaël pour la publication (2026-12-21, `decisions-a-confirmer.md`) : tag et release seulement après une CI de `main` verte sur les trois OS sur le commit tagué. Préparée en parallèle de 10.5 et de 13.3 pour tenir 15 h : la branche est rebasée en dernier, sur le main qui contient 10.4, 11.3, 10.5 (et 13.3 lot 1 s'il est fusionné).

## Périmètre (et rien d'autre)

1. `pyproject.toml` : `version = "0.3.0"` (et `uv.lock` si la version du projet y figure ; `uv lock --offline`, sans changer aucune dépendance).
2. `src/devsecops_dojo/web/shell.py` : `CURRENT_MILESTONE = "v0.3"`. Conséquences à vérifier et réaligner : page Fiche (`/fiche`, lien d'en-tête), section « Savoir en parler » du catalogue (11.3), surfaces v0.3 ; tests qui fixent `v0.2` (au moins `tests/test_barrier_sheet.py`, `test_blockers.py`, `test_catalogue.py`, `test_delivery_build.py`, `test_diagnostic.py`, `test_migrations.py`, `test_quality_gate.py`, `test_shell_ui.py` : chercher `v0.2` et `CURRENT_MILESTONE` dans `tests/`) : un test qui vérifie le comportement « avant v0.3 » garde `milestone="v0.2"` explicite ; un test qui vérifie le jalon courant passe à v0.3.
3. `README.md` : ce que fait la v0.3 (Station 4 · Livraison, entretien RSSI, fiche barrière → risque → preuve, gabarits épinglés), sans promesse au-delà.
4. `docs/releases/v0.3.0.md` sur le modèle de `docs/releases/v0.2.0.md` : contenu de la v0.3 (Epics 10 et 11, 12.2 et partie agent de 12.3, C2, C3, 13.1 ; 13.3 seulement si fusionnée avant le tag), limites connues, et section « Validation humaine (à remplir par Anaël) » : SM-10 (Station 4 finie sans indice, réseau coupé) et score de l'entretien RSSI (80 % ou plus, SM-7), cases « _à remplir_ », « non validé par un tiers » s'il est seul.
5. Fixtures de migration v0.3.0 (recette de la fiche 12.2, « Pour l'Epic 10 » point 5) : **après** le tag seulement, donc hors de cette branche ; report.

## Contrats à ne pas casser

Aucun changement de comportement hors du jalon ; aucune dépendance changée ; textes en français. Garde-fous : `tests/test_stack_versions.py`, `tests/test_migrations.py`, tests du shell et du catalogue, `tests/test_accessibilite.py`.

## Livré

- `pyproject.toml` et `uv.lock` en 0.3.0 (ligne de version du projet seule) ; `CURRENT_MILESTONE = "v0.3"` et tests réalignés ; README, CHANGELOG 0.3.0 et `docs/releases/v0.3.0.md` (station 4, entretien RSSI et fiche, mise à jour sans perte, accessibilité, gabarits épinglés, Trivy provisionné et scénario `conteneur-en-root`, 12 barrières, validation humaine SM-10 et SM-7).
- Textes des installeurs et du diagnostic sans Trivy rendus vrais quel que soit le contenu (« les scénarios qui l'utilisent resteront indisponibles »).
- Pile 12 (10.5 + 13.3 lot 2 + 11.5) verte sur les trois OS (run 50786554020), fusionnée dans main 655f62b ; CI de main verte sur 655f62b (run 50790237187, job Windows relancé après l'annulation causée par la PR #9).
- **Tag annoté `v0.3.0` sur 655f62b et release GitHub publiée le 2026-12-21** (accord anticipé d'Anaël, `decisions-a-confirmer.md`).

## Décisions

## Reports

- Fixtures `tests/fixtures/migrations/v0.3.0/` après le tag (12.2).
- SM-10 et SM-7 : attente humaine (Anaël).

## Revue

- Second avis (Haiku, 503a083) : 1 medium (texte Trivy des installeurs et du diagnostic citant un scénario absent ; préexistant depuis le lot 1 de 13.3) et 4 low (notes, CHANGELOG, README), tous corrigés (9837e2a). Pas de revue Opus : textes et version seuls, aucun Important de code.
