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
  - `read_barriers(settings=None) -> BarrierCatalogue` et `parse_barriers(text) -> BarrierCatalogue`, qui lèvent l'erreur (`OSError`, `UnicodeDecodeError`, `yaml.YAMLError`, `ValidationError`) au lieu de la journaliser (ajoutés en revue) ;
  - `BarrierCatalogue.ids()`, `.get(id) -> Barrier | None` et `.sheet()` (les neuf barrières de la fiche, dans l'ordre du fichier) ;
  - les types `Barrier`, `Correspondence`, `Framework`, `Mention` et la constante `FRAMEWORKS`.
- Schéma : modèles stricts (`extra="forbid"`). Il vérifie les points suivants :
  - id en kebab-case et sans doublon ;
  - textes non vides et quatre référentiels présents ;
  - contrôle ISO cité par son numéro seul (`^[5-8]\.\d{1,2}$`), avec un intitulé court d'au plus 60 caractères (jamais le texte de la norme) ;
  - clé YAML en double refusée (PyYAML garderait la dernière sans rien dire) ;
  - au moins une correspondance pour une barrière de la fiche ;
  - `frameworks` dans l'ordre des colonnes.
- Lint croisé (AD-7, `tests/test_barriers.py`) : tout `barrier_id` cité doit exister dans `barriers.yaml`. Le lint lit :
  - dans `content/`, toutes les clés `barrier_id` ou `barrier` (scénarios, vocabulaire, explications, `pipeline.yaml`, outils de l'allowlist), plus les `id` des barrières de `chain.yaml` et `hook_barriers` ;
  - dans `content/`, toute valeur de la forme `barrier:<id>` (désignation, AD-2), quelle que soit sa clé ;
  - dans `src/`, l'argument littéral ou la constante de module passé à `submit_evidence(...)`, en position ou nommé `barrier_id=`, et toute constante `*_BARRIER` (`REVIEW_BARRIER` et `PROTECTION_BARRIER`).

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

## Revue

### Passe 1 (2026-12-20, SHA revu 6087cb5, CI verte)

Revue Opus, branche rebasée sur `main` (0fe52a7) ; CI verte sur les trois OS (run 50605772462, sur c0e0166, même arbre avant rebase : `main` n'a avancé que sur `run-autonome.md`).

- Important · medium · second avis 1 · corrigé : une clé en double (seconde `cra:`) effaçait la première sans erreur. Le chargeur des scénarios (`scenarios/loader.py`) le détecte, mais `barriers` ne peut pas importer `scenarios` (AD-1, module bas niveau) : `_UniqueKeyLoader` local (`SafeLoader` qui lève `ConstructorError` « clé « … » en double ») ; test `test_cle_en_double_refusee` (`parse_barriers`, `read_barriers`, `load_barriers` journalise).
- Nit · low · second avis 9 · corrigé : le lint chargeait en mode silencieux, donc un fichier invalide donnait « barrière inconnue » pour chaque id. API ajoutée, sans changer l'existant : `read_barriers(settings)` et `parse_barriers(text)` lèvent l'erreur ; `load_barriers` les appelle et garde son contrat (`None` journalisé). Le lint utilise `read_barriers`.
- Nit · low · second avis 3 · corrigé : AD-2 est cité par la story ; le lint lit maintenant toute valeur `barrier:<id>` de `content/` (11.2 désignera des preuves). L'exclusion `exercise/` reste : ce sont les projets d'exercice copiés dans les espaces, sans aucune citation de barrière.
- Nit · low · second avis 4 · corrigé : `submit_evidence(barrier_id="…")` nommé est lu. Une variable non constante reste hors d'atteinte d'une analyse statique (`job.barrier` vient de `pipeline.yaml`, déjà lu).
- Nit · low · second avis 5 · corrigé : vouvoiement contrôlé par expression régulière à bornes de mot (`tu`, `toi`, `te`, `ton`, `ta`, `tes`), « tu, » ne passe plus.
- Nit · low · second avis 6 · corrigé : `match` précisé à `barriers\.0\.id`.
- Nit · low · second avis 2 · rejeté : exiger NIS2 et DORA non vides dans le schéma figerait une règle que rien n'impose (l'addendum laisse CRA vide pour une barrière ; NIS2 ou DORA pourraient l'être après la relecture 12.5) ; le test de contenu tient la règle sur le fichier livré.
- Nit · low · second avis 7 · rejeté : le test du rappel 12.5 garde seulement la trace de la relecture à faire ; deux sous-chaînes suffisent.
- Nit · low · second avis 8 · rejeté : les libellés de `chain.yaml` disent ce que la barrière garantit (« Pas de secret dans le commit », « Couverture du diff », « Protection de main »), `name_text` nomme le contrôle ; l'écart vaut pour toutes les barrières, pas seulement `protection`, et « Protection de branche » est déjà le terme du glossaire et de la fiche. Changer le libellé toucherait le mur des barrières et `test_blockers.py` sans gain.
- Complexité : 0 constat (onze barrières, `get` linéaire sur onze entrées ; lint parcouru une fois par test).

### Passe 2 (2026-12-20, SHA revu eb48dd9, CI absente sur ce SHA, verte sur c0e0166)

Relecture du correctif seul (`git diff 6087cb5..eb48dd9`), branche à jour sur `main` (0fe52a7). Vérifié par exécution : doublon refusé à la racine, dans un mapping imbriqué, dans un élément de liste et sous `mappings` ; `cra` et `'cra'` comptent comme la même clé ; `_UniqueKeyLoader` hérite de `SafeLoader` et refuse `!!python/object/apply` ; ancres, alias et clés de fusion `<<` fonctionnent (un nœud ancré n'est construit qu'une fois, la surcharge par `<<` reste permise car ce n'est pas un doublon littéral) ; `load_barriers` rend toujours `None` et journalise.

- Nit · low · reviewer · rejeté : la comparaison porte sur le texte brut de la clé, donc `1` et `"1"` seraient vus comme un doublon ; toutes les clés du schéma sont des chaînes, sans effet réel.
- Complexité : 0 constat (un ensemble par mapping, O(n)).
