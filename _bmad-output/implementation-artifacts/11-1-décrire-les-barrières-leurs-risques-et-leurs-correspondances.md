---
story: "11.1"
key: 11-1-décrire-les-barrières-leurs-risques-et-leurs-correspondances
title: Décrire les barrières, leurs risques et leurs correspondances réglementaires
status: review
branch: story/11-1-barrieres
ad: [AD-14, AD-7, AD-2, AD-1]
---

# Story 11.1 : Décrire les barrières, leurs risques et leurs correspondances réglementaires

Source : `epics.md`, section « Story 11.1 » ; FR-35 ; addendum du PRD (« Correspondances réglementaires »). Story pivot : 11.2, 11.3, 11.4 et l'Epic 10 lisent ce contrat.

## Livré

- Contenu (AD-14) : `content/barriers.yaml`, onze barrières. Les neuf de l'addendum (`addendum: true`, dans cet ordre) : `secret-scan` (gitleaks), `static-analysis` (bandit), `dependencies` (pip-audit et SBOM), `coverage` (quality gate), `review`, `protection`, `tag-semver`, `delivery-approval`, `rollback`. S'y ajoutent `lint` et `tests` (`addendum: false`), déjà cités par `chain.yaml`, l'allowlist et le pipeline. Chaque barrière porte `name_text`, `risk_text`, `evidence_text` et `mappings` : les quatre référentiels (`iso27001`, `nis2`, `dora`, `cra`) sont toujours présents, et une liste vide veut dire « aucune correspondance » (CRA pour `delivery-approval`). Chaque correspondance a la forme `{ref, title, mention}`, avec `mention` égale à `explicite` ou `interprétation`. L'en-tête du fichier demande une relecture en story 12.5.
- Chargeur typé : module `devsecops_dojo.barriers`, au premier niveau. Il n'importe que `config` (AD-1), pour que `scenarios`, `progress` et `web` puissent le lire. Il expose :
  - `load_barriers(settings=None) -> BarrierCatalogue | None`, qui journalise et rend `None` si le fichier manque ou est invalide ;
  - `barrier_ids(settings=None) -> frozenset[str]` ;
  - `BarrierCatalogue.ids()`, `.get(id) -> Barrier | None` et `.sheet()` (les neuf barrières de la fiche, dans l'ordre du fichier) ;
  - les types `Barrier`, `Correspondence`, `Framework`, `Mention` et la constante `FRAMEWORKS`.
- Schéma : modèles stricts (`extra="forbid"`). Il vérifie les points suivants :
  - id en kebab-case et sans doublon ;
  - textes non vides et quatre référentiels présents ;
  - contrôle ISO cité par son numéro seul (`^[5-8]\.\d{1,2}$`), avec un intitulé court d'au plus 60 caractères (jamais le texte de la norme) ;
  - au moins une correspondance pour une barrière de la fiche ;
  - `frameworks` dans l'ordre des colonnes.
- Lint croisé (AD-7, `tests/test_barriers.py`) : tout `barrier_id` cité doit exister dans `barriers.yaml`. Le lint lit :
  - dans `content/`, toutes les clés `barrier_id` ou `barrier` (scénarios, vocabulaire, explications, `pipeline.yaml`, outils de l'allowlist), plus les `id` des barrières de `chain.yaml` et `hook_barriers` ;
  - dans `src/`, l'argument littéral ou la constante de module passé à `submit_evidence(...)`, et toute constante `*_BARRIER` (`REVIEW_BARRIER` et `PROTECTION_BARRIER`).

  Deux cas négatifs le prouvent : une barrière inventée dans un scénario et dans `src/`, et une barrière retirée du fichier.

## Décisions

- Les identifiants sont en kebab-case (`tag-semver`, `delivery-approval`) et non `tag_semver` ou `delivery_approval` comme dans `epics.md`. Les identifiants existants ne sont pas renommés.
- Pas de texte en double : `chain.yaml` garde ses libellés d'affichage et la livraison des stations. `barriers.yaml` porte le nom de fiche, le risque, la preuve et les correspondances. Il n'a pas de champ `station`, pour éviter une deuxième source : la station d'une barrière livrée vient de `chain.yaml`.
- Les barrières de la Station 4 sont décrites, mais restent absentes de `chain.yaml` (un test le vérifie).
- Correspondances : elles reprennent l'addendum. L'addendum note « S/I » pour la revue en ISO : 8.28 est lu « explicite », 5.3 et 8.32 « interprétation ». Les correspondances de `lint` et `tests` ne viennent pas de l'addendum : elles sont toutes marquées « interprétation ». Les intitulés courts sont rédigés ici.
- Le chargeur est placé au premier niveau, pas dans `web` (personne ne doit importer `web`) ni dans `progress` (`progress` importe déjà `scenarios`, ce qui créerait un cycle quand 11.2 validera ses étapes).

## Reports

- 12.5 : relire les numéros ISO (non vérifiés, norme payante), les intitulés courts et les références RTS ou IR (notamment `RTS 16(8)` et `RTS 10(2)(d)(i)`).
- 11.2 et 11.4 : remplacer les commentaires « barrière de `content/chain.yaml` » (`glossary.yaml`, `explanations.yaml`, docstrings) par `barriers.yaml` au moment où ces stories les lisent. Cette story ne touche pas à ces fichiers.
- 10.1 : `evidence_seen{barrier_id: tag-semver}` passe déjà le lint. Si 10.1 ajoute une constante `*_BARRIER` ou un `submit_evidence("…")`, le lint la vérifiera.
