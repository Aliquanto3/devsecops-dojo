---
story: "11.2"
key: 11-2-répondre-à-une-question-du-rssi-avec-une-réponse-et-une-preu
title: Répondre à une question du RSSI avec une réponse et une preuve
status: review
branch: story/11-2-question-rssi
ad: [AD-2, AD-7, AD-14, AD-17]
---

# Story 11.2 : Répondre à une question du RSSI avec une réponse et une preuve

Source : `epics.md`, section « Story 11.2 » ; FR-34, UX-DR26, UX-DR27 ; réemploie la désignation de l'Epic 5 (5.2 à 5.5) et les barrières de 11.1.

## Livré

- Type d'étape `rssi_question` (`scenarios/steps/rssi_question.py`, AD-7) : `barrier_id` (kebab-case), `question_text`, `choices` (au moins deux, une seule `correct`), `accept` (parmi `output`, `outline`, `check`, `review`, `sbom`, `tag`, `commit` ; tout autre type est refusé par le lint), `proof` (`answers` non vide, `@alias` ou `element_id` littéraux, `primary` dans `answers`, chaque littéral d'un type accepté). La case « Preuve » est exposée comme une case de désignation (`slots`, `slot_id: proof`) : la correction de 5.2 sert telle quelle.
- Lint (AD-7) : `sheet_barriers` (identifiants de `barriers.yaml`) rejoint `Scenario.semantic_errors`, `parse_scenario` et `load_scenario` ; un `barrier_id` d'étape inconnu donne « barrière inconnue de barriers.yaml : « x » ». Le lint croisé de `tests/test_barriers.py` voit aussi ces clés (inchangé).
- Correction côté serveur (AD-2, AD-17) : `answer_submit{slots, choice_id, step_id}` ; `choice_id` est obligatoire pour une question du RSSI (refus 409 « Il manque la réponse… », ou proposition inconnue) et refusé pour une désignation seule. `correct_rssi` corrige la preuve avec `correct` puis la réponse : `correct` n'est vrai que si les deux le sont. L'événement `answer_corrected` porte un champ facultatif `choice` (`ChoiceMark` : choix, attendu, textes) ; `run.json.answers` garde aussi `choice_id`.
- Un seul essai et premier essai (AD-14) : même chemin que la désignation (l'étape se ferme à la première réponse, `quiz_first_attempt` part avec `step_validated`) ; `rssi_question` rejoint `FIRST_ATTEMPT_STEP_TYPES` (score du premier coup) et `DESIGNATION_TYPES` (marques `designable`, correction relue dans le panneau).
- `describe` nomme les preuves : « le check gitleaks de la PR 2 », « l'entrée 2 du journal de revue de la PR 1 », « la sortie du check bandit de la PR 1 », « la ligne 3 de … ».
- Panneau : `designate` (question, types, case « Preuve ») et `rssi` (`answer_label_text`, propositions sans le drapeau `correct`) ; ni l'ensemble des preuves, ni la barrière visée ne partent au front.
- Front : `designation.js` garde la case « Réponse » (`choices`, `choose`, `missing()`), dessine les propositions en boutons radio natifs (`fieldset` « Réponse », créés une fois par étape) ; « Valider ma réponse » reste inactif avec « Il manque la preuve. Désignez-la dans les vues. », « Il manque la réponse. Choisissez-la parmi les propositions. » ou les deux. `correction.js` ajoute la case « Réponse · validée » (✓/✗ Votre choix, « ✓ Attendu » sur la proposition attendue). Les vues Distant + PR (checks, sortie de check, SBOM, revue) et Terminal (blocs `tool-output`) s'ouvrent à la désignation selon les types de l'étape (`flagByKind`) et portent les marques de correction ; la liste « Choisir dans la liste » couvre la sortie et les lignes SBOM des checks (`output_designable`, posé par `mark_views`, champ ajouté au contrat `CheckRow`).
- Tests : `tests/test_rssi_question.py` (lint : barrière inconnue, ensemble vide ou incohérent, type non désignable, une seule bonne réponse ; correction 2 × 2, bon outil pour la mauvaise barrière, équivalent, refus sans consommer l'essai, choix refusé sur une désignation seule, un seul essai, premier essai ; lint des scénarios du dépôt contre la fiche), `tests/test_rssi_question_dom.py` (ordre libre des cases, textes du bouton inactif, corps envoyé, correction « ✓ Attendu » dans le panneau et les vues, liste et `flagByKind`).

## Décisions

- `choice_id` à côté de `slots` dans `answer_submit` plutôt qu'un faux `element_id` : la réponse n'est pas un élément du dépôt (AD-2). Champ facultatif, rétrocompatible.
- Le résumé dit pourquoi la question est échouée (réponse, preuve, ou les deux) ; la phrase de la case « Preuve » reprend celle de 5.2 (« … n'est pas l'élément en cause ; l'attendu est … »).
- Pas de scénario dans `content/` : le scénario de test vit dans `tests/` ; aucune surface visible nouvelle hors d'un scénario qui déclare le type.

## Pour 11.3

Déclarer une étape dans un scénario (`content/scenarios/<id>.<mode>.yaml`) :

```yaml
  - step_id: cle_api_bloquee
    type: rssi_question
    barrier_id: secret-scan            # identifiant de content/barriers.yaml
    title_text: Clé d'API
    instruction_text: Choisissez votre réponse, puis désignez sa preuve dans les vues.
    explanation_text: Le check gitleaks de la PR a échoué sur la clé : la barrière a joué.
    question_text: Qu'est-ce qui empêche une clé d'API d'arriver sur `main` ?
    choices:
      - choice_id: gitleaks
        answer_text: Le hook pre-commit gitleaks, puis le check gitleaks de la PR
        correct: true
      - choice_id: revue
        answer_text: La relecture du collègue suffit à la repérer
      - choice_id: gitignore
        answer_text: Le fichier .gitignore du dépôt
    accept: [output, check]            # parmi output, outline, check, review, sbom, tag, commit
    proof:
      answers: ["@check-gitleaks", "@sortie-gitleaks"]
      primary: "@check-gitleaks"
```

- Les SHA des checks et les `op_id` des sorties ne sont pas connus de l'auteur : il faudra des ops de setup qui posent un alias sur un check ou sa sortie (`as:`), ou des littéraux stables (`review:1:1`, `sbom:pyyaml@5.3`, `tag:v1.0.0`). Aucune op actuelle n'aliase un check : à prévoir dans 11.3.
- Lint : passer `sheet_barriers=barrier_ids(settings)` à `load_scenario` (le test `test_lint_du_contenu_chaque_etape_cite_une_barriere_de_la_fiche` le fait déjà pour tout `content/scenarios/`).
- Le bilan « 7 sur 8 du premier coup » se calcule déjà : chaque `rssi_question` compte dans `FIRST_ATTEMPT_STEP_TYPES`.

## Reports

- À vérifier dans un navigateur : radios de la case « Réponse » (focus, Tab, flèches, lecteur d'écran), texte du bouton inactif selon l'ordre de remplissage, désignation en mode armé d'un check, d'une sortie de check dépliée, d'une ligne SBOM, d'une entrée de revue et d'un bloc `tool-output` du terminal, marques « ✓ Attendu » sur ces éléments.
- Lignes de sortie (`outline:`) : acceptées par le type et par le serveur, mais aucune vue ne pose encore de `data-element-id` `outline:` ; à ajouter si 11.3 en fait une preuve.
- Les blocs `tool-output` du terminal n'apparaissent pas dans « Choisir dans la liste » (ils ne sont pas dans les vues projetées) ; ils se désignent dans le terminal en mode armé.
