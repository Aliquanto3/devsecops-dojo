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

## Écarts trouvés et corrigés (2)

1. `workspace.css` : accolade fermante oubliée après `.scenario-error-link` (story 5.5). Avec CSS Nesting, toute la fin du fichier devenait des règles imbriquées sous `.scenario-error-link` et ne s'appliquait jamais : contours et marques de verdict (`.has-verdict`, `.verdict-mark`), correction (`.correction-*`), liste de désignation et aperçu du SHA (`.designate-*`, `.sha-preview`), blocages (`.blocker-*`). Changement visible : ces styles s'appliquent de nouveau (contours vert / tirets rouges des verdicts, ✓ ✗ ≡ en pastille, liste filtrable de 240 px). Garde : `test_feuilles_equilibrees`, `test_aucune_regle_imbriquee_hors_media`.
2. Cibles sous 24 px empilées en liste (2.5.8) : `.chain-barrier-btn` (barrières de la carte), `.check-detail-link` (emplacements d'un check), `.element-link` (« Ce que je vois », liens de correction). Avant : hauteur de ligne seule, 18 à 22 px ; après : `min-height: var(--hit-target-dense)` (24 px). Aucun jeton de couleur modifié : rapport de contraste inchangé.

## Écarts consignés (non corrigés ici)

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
- Contraste perçu : textes estompés (`ink-soft`) et liens dans les deux thèmes, focus sur bouton principal (aplat sombre en clair, clair en sombre).

## Tests

- `tests/test_accessibilite.py` (28, statiques, rapides) ; `tests/test_accessibilite_dom.py` (16, Node et vrai git ; sautés sans Node) ; `tests/js/a11y.mjs`.
- Ciblés : `uv run pytest -q -m "not slow" -n auto` sur les deux fichiers et les voisins (`test_charte`, `test_shell_ui`, `test_workspace_ui`, `test_remote_dom`, `test_correction_dom`, `test_hints_dom`, `test_chain_band_dom`, `test_offline_rules`, `test_architecture`) : 177 réussis. Suite complète : CI.
