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
- `web/barrier_sheet.py` : `GET /api/fiche` (JSON) et `GET /api/fiche/export?format=html|csv` (`fiche-devsecops-dojo.html|csv`). `web` ne fait que servir ; il lit `read_barriers`, le catalogue et le vocabulaire (chargeurs de `web`, interdits à `progress` par AD-1) et passe les liens à `progress.barrier_sheet.proving_scenarios`, qui applique la règle du scénario cité (AD-14).
- Front : `js/fiche.js` + `css/fiche.css`, page `/fiche` (surface « Fiche » déjà déclarée à `v0.3` dans `web/shell.py`) : tableau Barrière | Risque | Preuve | quatre référentiels, « explicite » en trait plein, « interprétation » en tirets (étiquette écrite aussi), boutons d'export HTML et CSV avec « Réessayer ».
- URL stable pour « Ouvrir la fiche » du bilan (11.3) : `/fiche`.

## Décisions

- Fichier des barrières absent ou invalide : `available: false` et `error_text` en français (« introuvable » / « invalide », détail au journal) ; la page, le HTML et le CSV le disent, jamais un 500 muet. `progress.json` illisible : 500 avec la cause (comme le rapport 6.5).
- Règle du scénario cité (« Preuve pas encore vue : scénario <nom> ») : premier scénario du vocabulaire (`glossary.yaml`, `barrier_id` + `scenario_id`) présent au catalogue ; à défaut, `scenario_id` d'un `blocked_by` d'un scénario du catalogue. Rien : « Preuve pas encore vue : aucun scénario livré ne la prouve encore » (`tag-semver`, `delivery-approval`, `rollback`).
- `static-analysis` : le terme SAST du vocabulaire cite `code-vulnerable` (revue), la fiche dit « scénario Bloquer une PR sur du code vulnérable ».
- Jalon : `CURRENT_MILESTONE` reste `v0.2` ; le lien et la page `/fiche` n'existent qu'à partir de `v0.3` (comme 9.4), les routes `/api/fiche*` existent sous les deux jalons.
- En-têtes de colonnes de référentiel (décision de l'orchestrateur, revue) : noms courts du critère (`ISO 27001`, `NIS2`, `DORA`, `CRA`) ; libellé long du catalogue en infobulle (`title`) et en légende « Référentiels : … » sous le tableau (page et HTML). Le CSV garde les noms courts seuls, pour rester un tableau d'une ligne par barrière.
- Cellule sans correspondance : un seul texte, « Aucune correspondance » (`none_text` du JSON), en page, en HTML et en CSV.
- Barrière avec preuve vue : la colonne Preuve affiche la preuve attendue (`evidence_text`).

## Reports

- À vérifier dans un navigateur : page `/fiche` (v0.3), impression PDF de l'export HTML (fond blanc), ouverture du CSV dans Excel (accents, une ligne de cellule par correspondance), lecture NVDA du tableau.
- Lien « Fiche » visible seulement après passage de `CURRENT_MILESTONE` à `v0.3`.

## Tests

`tests/test_barrier_sheet.py` : lignes et ordre, preuve vue / non vue / sans scénario, HTML autonome (aucune URL externe, feuille d'impression), CSV (BOM, `;`, guillemets, formule), fichier absent ou invalide, routes, en-tête sous `v0.2` et `v0.3`, page sous Node.

## Revue

### Passe 1 (2026-12-20, SHA revu 0f9dee6, CI verte)

Revue Opus, branche à jour de `main` (2ff433f), CI de branche verte sur les trois OS (run 50611665791).

- Nit · low · second avis 1 · rejeté : `/api/fiche*` servis en v0.2 alors que `/fiche` est masquée. C'est la règle de 9.4 : `/api/glossary` était servi en v0.1 avec la page Vocabulaire masquée (`install_glossary_routes` sans condition de jalon). Seules les surfaces (pages et lien d'en-tête) suivent le jalon ; le test qui le verrouille est conservé.
- Nit · low · second avis 2 / décision de l'orchestrateur · corrigé : en-têtes de référentiel courts (`ISO 27001`, `NIS2`, `DORA`, `CRA`, champ `name`), libellé long du catalogue en `title` et en légende « Référentiels : … » (page et HTML) ; tests sur les noms exacts (HTML, CSV, page sous Node).
- Nit · low · second avis 3 · corrigé : `facts` non liste ou entrée non objet faisait lever `AttributeError` (500 générique) dans la fiche, le rapport, l'accueil (`all_progress`) et `derive`. Corrigé à la source, `ProgressStore.facts()` ne rend que des `dict` (même tolérance que `last_opened`) ; test `test_facts_mal_formes_ignores_sans_erreur` (fiche et rapport). `submit` sur un tel fichier reste fragile (pré-existant, hors story).
- Nit · low · second avis 4 · corrigé : « — » en page contre « Aucune correspondance » à l'export ; un seul texte, `none_text` du JSON, testé en page.
- Nit · low · second avis 5 · rejeté : pas de lien « Ouvrir la fiche » au bilan, c'est la story 11.3 ; la fiche le dit (URL stable `/fiche`).
- Nit · low · second avis 6 · corrigé en partie : test DOM renforcé (nombre exact d'étiquettes « explicite » et « interprétation », infobulles, cellule vide) ; neutralisation de formule testée dans une cellule de correspondance et dans un en-tête ; échappement de l'infobulle testé. L'impression reste testée sur la feuille CSS (rendu PDF : vérification navigateur déjà en report).
- Nit · low · second avis 7 · corrigé : la règle du scénario cité passe dans `progress.barrier_sheet.proving_scenarios(titles, links)` (AD-14) ; `web` ne fait que lire le catalogue et le vocabulaire, dont les chargeurs sont dans `web` et donc interdits à `progress` (AD-1, `dependency_violations`). Une lecture du catalogue au lieu de deux.
- Important · low · orchestrateur · corrigé : `content/glossary.yaml`, terme SAST : `scenario_id: code-vulnerable` (id vérifié, scénario au catalogue) ; `test_glossary` réaligné (SAST renvoie au scénario), `test_scenario_cite_deduit_du_contenu` vérifie le titre cité pour `static-analysis`.
- Critères : (1) colonnes, étiquettes pleine et tirets, « Preuve pas encore vue : scénario <nom> » couverts ; lien « Fiche » sous v0.3 seulement (`CURRENT_MILESTONE` reste v0.2) ; (2) HTML sans ressource externe, `@media print` fond blanc sans ombre ni image ; (3) CSV BOM, `;`, une ligne par barrière, une colonne par référentiel.
- Complexité : 0 constat (un passage sur les faits par requête, neuf lignes).
