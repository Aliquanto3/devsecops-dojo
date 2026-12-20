---
story: "11.4"
key: 11-4-exporter-la-fiche-barrière-risque-preuve
title: Exporter la fiche barrière → risque → preuve
status: review
branch: story/11-4-fiche-barrieres
ad: [AD-14, AD-13, AD-1, AD-2]
---

# Story 11.4 : Exporter la fiche barrière → risque → preuve

Source : `epics.md`, section « Story 11.4 » ; FR-35, UX-DR31 (`barrier-sheet`), UX-DR4 (lien « Fiche ») ; s'appuie sur 11.1 (`devsecops_dojo.barriers`) et suit le modèle de 6.5 (export du rapport).

## Livré

- `progress/barrier_sheet.py` (AD-14, AD-1) : `build_sheet` (une ligne par barrière de l'addendum, `BarrierCatalogue.sheet()`, preuve « vue » lue dans les faits `evidence_seen` de `progress.json`, n'importe quel scénario), `render_html` (Jinja2, polices en data URI, feuille `@media print` sur fond blanc, sans ombre ni image de fond) et `render_csv` (UTF-8 avec BOM, `;`, une ligne par barrière, une colonne par référentiel, une correspondance par ligne de cellule avec sa mention ; cellules neutralisées contre les formules).
- `web/barrier_sheet.py` : `GET /api/fiche` (JSON) et `GET /api/fiche/export?format=html|csv` (`fiche-devsecops-dojo.html|csv`). `web` ne fait que servir ; il lit `read_barriers` et résout le scénario cité.
- Front : `js/fiche.js` + `css/fiche.css`, page `/fiche` (surface « Fiche » déjà déclarée à `v0.3` dans `web/shell.py`) : tableau Barrière | Risque | Preuve | quatre référentiels, « explicite » en trait plein, « interprétation » en tirets (étiquette écrite aussi), boutons d'export HTML et CSV avec « Réessayer ».
- URL stable pour « Ouvrir la fiche » du bilan (11.3) : `/fiche`.

## Décisions

- Fichier des barrières absent ou invalide : `available: false` et `error_text` en français (« introuvable » / « invalide », détail au journal) ; la page, le HTML et le CSV le disent, jamais un 500 muet. `progress.json` illisible : 500 avec la cause (comme le rapport 6.5).
- Règle du scénario cité (« Preuve pas encore vue : scénario <nom> ») : premier scénario du vocabulaire (`glossary.yaml`, `barrier_id` + `scenario_id`) présent au catalogue ; à défaut, `scenario_id` d'un `blocked_by` d'un scénario du catalogue. Rien : « Preuve pas encore vue : aucun scénario livré ne la prouve encore » (`tag-semver`, `delivery-approval`, `rollback`).
- `static-analysis` : le vocabulaire (SAST) ne cite aucun scénario ; `code-vulnerable` la prouve réellement mais n'est lié par aucun contenu. Il sort donc en « aucun scénario livré » (voir reports).
- Jalon : `CURRENT_MILESTONE` reste `v0.2` ; le lien et la page `/fiche` n'existent qu'à partir de `v0.3` (comme 9.4), les routes `/api/fiche*` existent sous les deux jalons.
- En-têtes de colonnes de référentiel : libellés du catalogue (« ISO 27001:2022, annexe A », « NIS2, art. 21§2 et IR 2024/2690 », …), source unique, plutôt que les noms courts de l'AC.
- Barrière avec preuve vue : la colonne Preuve affiche la preuve attendue (`evidence_text`).

## Reports

- `static-analysis` : ajouter `scenario_id: code-vulnerable` au terme SAST du vocabulaire (contenu, hors périmètre) pour qu'elle cite son scénario.
- À vérifier dans un navigateur : page `/fiche` (v0.3), impression PDF de l'export HTML (fond blanc), ouverture du CSV dans Excel (accents, une ligne de cellule par correspondance), lecture NVDA du tableau.
- Lien « Fiche » visible seulement après passage de `CURRENT_MILESTONE` à `v0.3`.

## Tests

`tests/test_barrier_sheet.py` : lignes et ordre, preuve vue / non vue / sans scénario, HTML autonome (aucune URL externe, feuille d'impression), CSV (BOM, `;`, guillemets, formule), fichier absent ou invalide, routes, en-tête sous `v0.2` et `v0.3`, page sous Node.
