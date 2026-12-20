---
story: "12.3"
key: 12-3-auditer-et-corriger-l-accessibilité
title: Auditer et corriger l'accessibilité
status: review
branch: story/12-3-accessibilite
ad: [AD-2, AD-13]
---

# Story 12.3 : Auditer et corriger l'accessibilité

Source : `epics.md`, section « Story 12.3 » ; UX-DR7, UX-DR13, UX-DR14, UX-DR26, UX-DR28, UX-DR36, UX-DR37, UX-DR38 ; relecture d'accessibilité de l'UX (`ux-designs/…/review-accessibilite.md`, A-01 à A-24). Story mixte : l'agent livre le contrôle automatique et les corrections ; l'audit manuel (NVDA, navigateur réel) revient à Anaël, la story reste en `review` jusque-là.

## Livré

- Contrôle ARIA et clavier sans dépendance (`tests/js/a11y.mjs`), décision de l'orchestrateur : ni axe-core ni navigateur sans tête (AD-13, versions épinglées). Règles WAI-ARIA 1.2 vérifiables sans mise en page : rôles et attributs `aria-*` connus, valeurs permises, références `aria-labelledby`/`describedby`/`controls`/`owns`… résolues, `id` uniques, nom accessible (AccName simplifié) pour chaque bouton, lien, champ, onglet, région, `svg` non décoratif ; contexte requis (`tab` dans `tablist`…) ; `tabindex` positif refusé ; aucun élément focalisable sous `aria-hidden` ; aucun clic sans accès clavier. Un test (`test_le_controle_aria_releve_chaque_ecart`) prouve que chaque règle relève son écart.
- Pages réelles (`tests/test_accessibilite_dom.py`) : `main.js` tourne tel quel sur la doublure de DOM, dans la coquille `index.html`, contre le vrai serveur au jalon v0.3 (Fiche comprise) et un espace `pr-merge` ouvert. Catalogue, Diagnostic, Vocabulaire, Fiche, espace de travail (quatre volets, panneau), menu Affichage ouvert, aperçu du rapport ouvert : aucun écart. Ordre de Tab = ordre du DOM : lien d'évitement, marque, surfaces, Volets, Parcours, Affichage, panneau Scénario, vues, saisie du terminal en dernier ; Échap referme le menu Affichage et rend le focus à son bouton. États du panneau et des vues sur les préludes des tests voisins : désignation armée, onglets d'indices, quiz altéré, bilan, correction, question RSSI, confirmation « Recommencer », exécution réseau, carte de la chaîne dépliée : aucun écart. F6, Tab par vue, Échap des volets et de la carte : déjà couverts par `test_workspace_dom` et `test_chain_band_dom`.
- Feuilles de style (`tests/test_accessibilite.py`) :
  - contraste calculé sur l'usage réel, dans les deux thèmes : chaque couleur de texte courant croisée avec chaque fond doux employé (≥ 4,5:1), chaque paire texte/aplat d'une même règle, le terminal sur ses fonds ; tout aplat vif porte sa couleur `on-*` (liste de décors justifiés) ; anneaux et marques (`outline`, `box-shadow`) ≥ 3:1 sur chaque fond ; `muted` jamais en texte. Aucun écart de niveau AA ;
  - syntaxe : accolades et commentaires équilibrés, aucune règle imbriquée hors `@media` ;
  - réflexion à 320 px CSS : aucune largeur imposée au-delà de 296 px hors des remplacements `@media (max-width: 640px)` et de la vue Code (boîte qui défile) ; `nowrap`/`pre` seulement sur une liste justifiée (graphe, diff, éditeur, pipeline, terminal, étiquettes courtes) ; repli sur une colonne à 640 px ;
  - focus visible partout (`:focus-visible`, anneau blanc dans le terminal, aucun `outline: none` sans remplacement) ; animations coupées par `prefers-reduced-motion` et par « Réduire les animations » ;
  - cibles : chaque classe de bouton créée par le front a une hauteur de 24 px au moins, hors boutons en ligne dans une phrase (exception 2.5.8) et bouton de station (hauteur du bandeau).

## Écarts trouvés et corrigés (3)

1. `workspace.css` : accolade fermante oubliée après `.scenario-error-link` (story 5.5). Avec CSS Nesting, toute la fin du fichier devenait des règles imbriquées sous `.scenario-error-link` et ne s'appliquait jamais : contours et marques de verdict (`.has-verdict`, `.verdict-mark`), correction (`.correction-*`), liste de désignation et aperçu du SHA (`.designate-*`, `.sha-preview`), blocages (`.blocker-*`). Changement visible : ces styles s'appliquent de nouveau (contours vert / tirets rouges des verdicts, ✓ ✗ ≡ en pastille, liste filtrable de 240 px). Garde : `test_feuilles_equilibrees`, `test_aucune_regle_imbriquee_hors_media`.
   Inventaire en revue des règles réactivées (l. 1046 à la fin de `workspace.css`) : aucune de leurs classes (`.verdict-mark`, `.has-verdict`, `.correction-*`, `.designate-*`, `.sha-place`, `.sha-preview`, `.blocker-*`, `.is-blockers`, `.answer-slot.is-validated`) n'a d'autre définition dans les feuilles ; les seules règles voisines complètent sans contredire : `.answer-slot` (l. 919, bordure en tirets) et `.answer-slot.is-filled` (l. 929) précèdent `.is-validated` (trait plein, même spécificité, gagne par l'ordre, voulu par 5.5) ; `.step-explanation` (l. 472) reçoit le filet `.is-blockers` (5.9) ; `.graph-* > .verdict-mark` ne fait qu'ajuster la marge dans les étiquettes de `repo.css`. Préséance des marques (5.5 : verdict > sélection > désignable) : `.workspace [data-designable].has-verdict:not(tr)` (0,3,1) égale `.workspace.is-designating [data-designable="true"]:not(tr)` et la suit, donc l'emporte ; elle dépasse aussi `.diff-file-header.is-selected` et `.terminal-link.is-selected` (0,2,0). Seul doublon : `.sha-preview`, défini dans un groupe puis seul (le `padding` du groupe écrasé par `padding: 0`) : fusionné en une définition (marge et retrait nuls, police de code, rendu inchangé). Pré-existant et fusionné aussi : `.chain-band` défini deux fois (9.1 puis 9.2 pour `position: relative`). Garde : `test_une_seule_definition_par_selecteur` (même sélecteur complet deux fois dans un même contexte `@media`) ; un groupe suivi d'un complément reste permis (29 cas, motif courant).
2. Cibles sous 24 px empilées en liste (2.5.8) : `.chain-barrier-btn` (barrières de la carte), `.check-detail-link` (emplacements d'un check), `.element-link` (« Ce que je vois », liens de correction), `.merge-reason-link` (raisons du blocage de fusion, trouvé en revue : sa classe venait d'un gabarit `` `merge-reason-link is-${…}` `` que le contrôle ne lisait pas). Avant : hauteur de ligne seule, 18 à 22 px ; après : `min-height: var(--hit-target-dense)` (24 px). Aucun jeton de couleur modifié : rapport de contraste inchangé.

## Écarts consignés (non corrigés ici)

- Bordures `warning` des encarts « quiz altéré » (`.quiz-banner`, `.quiz-explanation`) et des cartes d'avertissement (`.notice-card.notice-warning`) : 2,45:1 en thème clair. Leur sens est porté par le titre de l'encart (1.4.11 ne vise pas la bordure d'un conteneur non interactif) ; listées dans `DECORATIVE_BORDERS`. **Corrigé par C3** (décision d'Anaël du 2026-12-20) : `--color-warning` clair à `#B45F06`, soit 4,31:1 sur surface, 4,58:1 sur surface-raised et 3,95:1 sur warning-soft ; l'exemption `DECORATIVE_BORDERS` est supprimée.
- `min-height: 24px` sur `.check-detail-link`, `.chain-barrier-btn`, `.element-link`, `.merge-reason-link` : aucun contrôle de mise en page sans navigateur ; vérifier à l'audit que les listes restent alignées.
- Nom accessible des onglets d'indice : « Piste » et « Ouvrir » sont deux `span` d'un bouton en `flex` colonne ; les navigateurs insèrent un espace entre éléments de bloc (« Piste Ouvrir »), le contrôle maison les colle. À confirmer à l'écoute (NVDA), pas de changement de code.
- Carte de PR avec checks et onglets du pipeline : non rendus par le contrôle des pages (l'espace `pr-merge` au repos n'a pas encore de PR) ; leurs rôles et noms restent couverts par `test_remote_dom` et `test_pipeline_tabs_dom`. À l'audit manuel.
- Station 4 (UJ-5) : pas encore livrée ; parcours à auditer avec elle.
- La largeur effective des cartes du catalogue (`minmax(280px, 1fr)`) à 320 px dépend des marges réelles : sous le seuil statique (296 px), à vérifier au navigateur.

## Audit manuel d'Anaël

Navigateur réel (Chrome ou Edge, Firefox), thèmes Clair puis Sombre, puis NVDA. Pour chaque page : Tab de bout en bout, anneau visible à chaque arrêt, aucun piège.

- En-tête (toutes pages) : « Aller au contenu » au premier Tab ; menu Affichage : Échap referme et rend le focus ; « Réduire les animations » coupe le point pulsé « En cours » d'un check.
- Catalogue : zoom 400 % (fenêtre de 1280 px → 320 px CSS) : une colonne, aucun défilement horizontal ; choix du parcours lu « bouton radio, coché » ; « Exporter mon rapport » : aperçu annoncé, focus dessus.
- Espace de travail : F6 parcourt en-tête → panneau → vues ; une commande dans le terminal : résumé lu (« Commande terminée… Vues mises à jour… ») sans relire tout le journal ; refus lu immédiatement ; Échap dans le terminal ne ferme rien d'autre ; à 400 %, le panneau sur une colonne, les vues défilent dans leur boîte.
- Panneau Scénario : segments d'étape lus avec leur état ; onglets d'indice lus « Piste, Ouvrir » (et non « PisteOuvrir ») ; onglet verrouillé lu avec sa condition ; déblocage de la solution annoncé.
- Désignation et correction : armer, parcourir aux flèches, placer à Entrée, retirer, valider, au clavier seul ; contours de verdict (restaurés par la correction 1) visibles et ✓ ✗ ≡ lus dans le nom de l'élément.
- Carte de la chaîne : « Carte ▾ » annonce déplié/replié ; vues dessous inatteignables ; Échap rend le focus au bouton ; barrière choisie lue « enfoncé ».
- Distant + PR (station 2 ou 3) : carte de PR, checks, « Voir dans le pipeline », bloc de sortie d'outil : noms lus, cibles de 24 px.
- Diagnostic : tableau lu avec ses en-têtes ; état ✓ ✗ ⚠ lu en mots ; pastille de l'en-tête lue avec son nombre et son sens.
- Vocabulaire : « Voir la barrière » annonce déplié/replié, le détail suit dans l'ordre de lecture.
- Fiche (jalon v0.3) : tableau défilable au clavier (zone nommée « Tableau de la fiche »), exports HTML/CSV lus.
- Bordures d'avertissement (bandeau « quiz altéré », cartes d'avertissement) : foncées en thème clair depuis C3 (`#B45F06`) ; vérifier qu'elles se distinguent nettement.
- Contraste perçu : textes estompés (`ink-soft`) et liens dans les deux thèmes, focus sur bouton principal (aplat sombre en clair, clair en sombre).

## Tests

- `tests/test_accessibilite.py` (28, statiques, rapides) ; `tests/test_accessibilite_dom.py` (16, Node et vrai git ; sautés sans Node) ; `tests/js/a11y.mjs`.
- Ciblés : `uv run pytest -q -m "not slow" -n auto` sur les deux fichiers et les voisins (`test_charte`, `test_shell_ui`, `test_workspace_ui`, `test_remote_dom`, `test_correction_dom`, `test_hints_dom`, `test_chain_band_dom`, `test_offline_rules`, `test_architecture`) : 177 réussis. Suite complète : CI.

## Revue

### Passe 1 (2026-12-20, SHA revu 71c082a, CI verte)

Revue Opus, branche à jour sur `main` (6294218), avec la liste du second avis (Haiku).

- Important · medium · second avis 1 · corrigé : l'accolade restaurée réactive ~190 lignes mortes depuis 5.5. Inventaire consigné ci-dessus (écart 1) : aucune autre définition des classes réactivées, préséance verdict > sélection > désignable vérifiée par spécificité. `.sha-preview` (groupe puis redéfinition) fusionné en une règle ; `.chain-band` (doublon pré-existant de 9.1/9.2) fusionné. Nouveau garde `test_une_seule_definition_par_selecteur` et son cas négatif (il relève `.chain-band` sur 71c082a) ; un groupe suivi d'un complément reste permis.
- Important · medium · second avis 2 · corrigé : `MARK_PROPS` est employé ; les bordures (`border*`) sont mesurées à 3:1 sur le fond qui les entoure (volets, ou terminal), hors filets `line` et bordures fondues dans leur propre aplat ; trois encarts `warning` à 2,45:1 justifiés (`DECORATIVE_BORDERS`, écart consigné). Cas négatif `test_une_marque_en_bordure_sous_3_pour_1_est_relevee`.
- Important · medium · second avis 3 · corrigé : `_button_class_sets` lit toute l'expression du deuxième argument de `el("button", …)` (littéraux, gabarits, `||`, ternaires), l'option `className: "…"` et `button(libellé, "classe")` de la vue Code ; un bouton passe si l'une de ses classes a sa cible. `btn btn-secondary` désormais lu (assertion). Écart réel trouvé : `.merge-reason-link` sans hauteur, corrigé (`min-height: var(--hit-target-dense)`). Cas négatif `test_le_controle_des_cibles_releve_un_bouton_trop_petit`.
- Important · medium · second avis 4 · corrigé : `_px` réécrit (`_floor_px`) : `min()` borné, `max()`, plancher de `clamp()`/`minmax()`, `repeat()`, `calc()`, pistes d'une grille additionnées (`360px auto` = 360). Les règles sous `@media` sont contrôlées si le média s'applique à 320 px (`max-width: 1279px` compris, avant : ignoré), et un remplacement n'exempte que s'il vient après et tient dans la colonne. Aucun écart réel. Cas négatif `test_le_controle_de_largeur_releve_chaque_ecart` (14 sondes).
- Nit · low · second avis 5 · corrigé : `test_toute_couleur_passe_par_un_jeton` refuse une couleur que les contrôles ne savent pas lire (hexadécimal, `rgb()`/`oklch()`…, repli `var(--color-x, …)`, variable hors `--color-*`, nom de couleur) ; aucune dans les feuilles. Le croisement texte × fond reste par usage (texte courant × tout fond doux employé, ce qui couvre le fond hérité d'un ancêtre). Cas négatif.
- Nit · low · second avis 6 · corrigé : la hauteur est résolue par les jetons et comparée à 24 px (`--badge-height` à 22 px passait avant).
- Nit · low · second avis 7 · corrigé : les trois tests contre le vrai serveur portent `@pytest.mark.slow` (comme `test_catalogue_dom`) ; les états sur doublure restent rapides.
- Nit · low · second avis 8 · reporté à l'audit manuel : effet de `min-height` sur l'alignement des quatre listes, non vérifiable sans navigateur (écarts consignés).
- Complexité : 0 constat (contrôles de test sur des feuilles de taille fixe ; `_too_wide` quadratique sur ~600 règles seulement quand une largeur dépasse).

### Passe 2 (2026-12-20, SHA revu 022f5b9, CI en cours)

- Vérifié, sans écart : (a) fusion de `.sha-preview` (margin 0, padding 0, police du code, `:empty` masqué) et de `.chain-band` (`position: relative` dans la règle principale, aucune autre déclaration `position` ni `@media` sur ce sélecteur) : rendu inchangé ; (b) les cas négatifs comparent des listes exactes de sélecteurs, donc échouent pour la bonne raison ; (c) `DECORATIVE_BORDERS` : trois sélecteurs exacts, conteneurs non interactifs, justifiés dans la fiche ; (d) largeurs : 400px sous `min-width: 1280px` non comptée, 400px sans media ou sous `max-width: 1279px` comptée, surcharge à 640px prise en compte ; (e) hors `slow`, 60 tests en 18 s, ruff propre.
- Nit · low · reviewer · corrigé : le test de doublons ne relève pas la forme `.a, .b` puis `.b` (cas d'origine de `.sha-preview`) alors que son docstring le laissait croire ; limite consignée dans le docstring (la détecter donnerait une vingtaine de faux positifs légitimes).

