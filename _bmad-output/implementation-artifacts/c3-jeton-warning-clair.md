---
story: "C3"
key: c3-jeton-warning-clair
title: Bordures d'avertissement du thème clair à 3:1 (jeton warning foncé)
status: in-progress
branch: fix/c3-warning-clair
ad: [AD-13]
---

# Correctif C3 : jeton `warning` du thème clair foncé à `#B45F06`

Origine : décision 7 d'Anaël (C1, 2026-12-20, section « Préalable C1 » de `run-autonome.md`) ; DESIGN.md (jeton `warning-rule: '#B45F06'` l. 59, § « Deux jaunes, deux sens » l. 312, table des contrastes l. 347-348). Écart consigné par 12.3 (`12-3-auditer-et-corriger-l-accessibilité.md`, « Écarts consignés ») : bordures `warning` à 2,45:1 en thème clair, exemptées comme décoratives. L'exemption tombe. Base : `main` `53cff1d`. dev-story sur Sonnet.

## Faire

1. `src/devsecops_dojo/web/static/css/tokens.css` : `--color-warning` du **thème clair seulement** passe de `#E8892A` à `#B45F06`, aux deux endroits (bloc `@media (prefers-color-scheme: light)` l. 161 et bloc du thème clair forcé l. 211 ; vérifier le sélecteur de chacun). Thème sombre (`#F0A35E`, l. 23 et 260) et `--color-warning-soft` inchangés. Commentaire d'une ligne : ce jeton est `warning-rule` de DESIGN.md et ne sert qu'aux bordures d'avertissement.
2. Vérifier que `--color-warning` ne sert qu'à ces bordures (`workspace.css` l. 336, 347, 478 aujourd'hui : `.quiz-banner`, `.quiz-explanation`, `.notice-card.notice-warning` à confirmer). S'il sert ailleurs en fond ou en texte, s'arrêter et le consigner dans « Reports » sans changer ce point (question de design).
3. `tests/test_accessibilite.py` : retirer `DECORATIVE_BORDERS` (et sa condition dans `_low_marks`) ; les trois bordures sont désormais mesurées comme les autres et doivent tenir 3:1 sur le fond qui les entoure (`surface`, `surface-raised`) et sur `warning-soft` là où elles le bordent. Garder `DECORATIVE_BORDER_TOKENS = {"line"}`. Ajouter un cas négatif : `#E8892A` en bordure sur `surface-raised` est relevé (< 3:1), et un cas positif : `#B45F06` passe.
4. Fiche 12.3 : dans « Écarts consignés », marquer la ligne des bordures `warning` « corrigé par C3 (`#B45F06`, 4,1:1 sur warning-soft, 4,6:1 sur surface-raised) » ; dans « Audit manuel d'Anaël », rien à changer sinon noter que les bordures sont foncées.

## Ne pas toucher

- Aucun autre jeton, aucun autre fichier CSS que `tokens.css`, aucun JS, aucun gabarit HTML.
- 10.2 travaille en parallèle sur `remote.js`, un CSS de livraison, `contracts/`, `github_sim/`, `hooks/` : n'y touchez pas.
- Ne pas renommer `--color-warning` en `--color-warning-rule` (renommage transverse refusé ici ; DESIGN.md dit déjà que le CSS garde ce nom).

## Critères d'acceptation

- **Étant donné** le thème clair, **quand** le contrôle d'accessibilité mesure les bordures de `.quiz-banner`, `.quiz-explanation` et `.notice-card.notice-warning`, **alors** chacune tient au moins 3:1, sans exemption.
- **Étant donné** le thème sombre, **quand** on compare `tokens.css` avant et après, **alors** rien n'a changé.
- **Étant donné** une bordure `#E8892A` sur `surface-raised` dans les règles de test, **quand** `_low_marks` s'exécute, **alors** elle est relevée.

## Tests

`uv run ruff check .` ; `uv run pytest -q -m "not slow" -n auto tests/test_accessibilite.py` plus les tests de thème ou de jetons existants (`grep -l tokens tests/`). Pas de suite complète locale.

## Livré

Commits 3df744f (jeton et contrôle), b67fc0c (paire de contraste), dcb44da (DESIGN.md, revue) ; empilé sur `integ/pile-6`.

- `--color-warning` du thème clair à `#B45F06` (`tokens.css`, blocs `@media light` et `data-theme="light"`) ; thème sombre inchangé. Seul usage : bordures (`workspace.css` l. 336, 347, 478).
- Contrastes : 4,31:1 sur surface, 4,58:1 sur surface-raised, 3,95:1 sur warning-soft (avant : 2,45, 2,61, 2,25).
- `DECORATIVE_BORDERS` supprimé de `test_accessibilite.py` ; test ancien jeton relevé, nouveau accepté.
- `test_shell_ui.py` : la paire `on-vivid`/`warning` (4,5), sans objet, est remplacée par `warning` sur surface, surface-raised et warning-soft à 3:1 (ajout de l'orchestrateur, deux thèmes).
- DESIGN.md : filets de `notice-card` et `quiz-banner` en `{colors.warning-rule}` (l. 442-443) ; l. 312 précise que `--color-warning` est `warning-rule` (bordures seules) et que `{colors.warning}` n'a pas de variable CSS.

## Reports

- `warning-soft` vaut `#FCF0D4` dans DESIGN.md et `#FDEBDA` dans le CSS (écart antérieur) : la table de DESIGN.md annonce 4,1:1, le CSS donne 3,95:1. Alignement = choix de couleur, hors C3.
- DESIGN.md l. 204 et 529 prévoient des pastilles pleines (warning, state-ok, danger) au diagnostic ; le CSS pose des fonds doux sous `ink`. Écart de conception antérieur, non tranché.

## Revue

### Passe 1 (2026-12-20, SHA revu b67fc0c, CI verte)
- Rejeté · medium · second avis : pastille warning + on-vivid de DESIGN.md l. 204/529 : `{colors.warning}` (#E8A317, 8,09:1) est distinct de `--color-warning` ; le CSS du diagnostic n'a pas d'aplat warning (`.state-warn` = warning-soft sous ink) ; un aplat `--color-warning` sous texte serait refusé par `test_texte_sur_aplat_et_dans_le_terminal` (sonde : 3,83 < 4,5). Correspondance précisée dans DESIGN.md l. 312.
- Nit · low · second avis · corrigé (dcb44da) : DESIGN.md l. 442-443 en `{colors.warning-rule}`.
- Nit · low · second avis · corrigé (dcb44da) : DESIGN.md l. 312, rôle des deux jetons.
- Rejeté · low · second avis : bordures non mesurées sur warning-soft : couvert par `CONTRAST_PAIRS` de `test_shell_ui.py`.
- Pre-existing · low · second avis · reporté : warning-soft DESIGN contre CSS (voir Reports).
- Rejeté · low · second avis : fiches tenues par l'orchestrateur sur main.
- Rejeté · low · second avis : sonde négative passée à danger-soft ; cas warning couvert par `test_bordure_warning_ancien_jeton_relevee_nouveau_jeton_accepte`.
- Pre-existing · low · reviewer · reporté : pastilles pleines du diagnostic (voir Reports).
- Complexité : 0 constat.
