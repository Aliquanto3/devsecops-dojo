# Pistes issues de la veille

Dépôts et articles dont s'inspirer, relevés par la veille sur les agents de code. Ce sont des idées à cadrer, pas des décisions : rien n'a été testé ici. Analyse d'origine : dépôt `veille-agents-code`, `synthese/complement-2026-11-14.md`.

## Vague du 2026-11-14

| Source | Idée à reprendre | Réserve |
|---|---|---|
| [semgrep/semgrep](https://github.com/semgrep/semgrep) (LGPL-2.1) | Un atelier d'analyse statique par motifs, en complément de bandit déjà présent : écrire une règle qui attrape une variante d'un défaut. | Le moteur est libre, une partie des règles et le service en ligne ne le sont pas : s'en tenir aux règles communautaires. |
| [aquasecurity/trivy](https://github.com/aquasecurity/trivy) (Apache-2.0) | Scan des dépendances, des conteneurs et de l'infrastructure en code, à côté de pip-audit. | Voir la ligne suivante avant d'ajouter son action à une CI. |
| Compromission de `trivy-action`, 2026-03-19 ([Aqua](https://www.aquasec.com/blog/trivy-supply-chain-attack/), [Snyk](https://snyk.io/articles/trivy-github-actions-supply-chain-compromise/), [Wiz](https://www.wiz.io/blog/trivy-compromised-teampcp-supply-chain-attack)) | Cas d'école pour la leçon sur la chaîne d'approvisionnement : des identifiants volés ont servi à réécrire presque toutes les étiquettes de l'action vers un code voleur de secrets. Exercice : remplacer `@v1` par un SHA de commit dans un workflow, et expliquer pourquoi un scanner de sécurité est lui aussi une dépendance. | Les sources divergent sur le nombre exact d'étiquettes touchées (75 sur 76 ou 76 sur 77). |
| [AGGIB/Stroq](https://github.com/AGGIB/Stroq) (Apache-2.0) | Le constat, pas l'outil : les transcriptions locales d'un agent de code (`~/.claude/projects/*.jsonl`) sont en clair et gardent tout secret que l'agent a lu. Exercice : passer gitleaks, déjà utilisé ici, sur ce dossier, puis poser une règle `deny` sur la lecture de `.env`. | Les hooks de Stroq n'ont pas été lus ; ses chiffres sont ceux de l'auteur. |

Écartés pour ce projet : trufflehog (AGPL-3.0, fait double emploi avec gitleaks), nuclei (vise des services exposés), clamav (antivirus, hors sujet).

## Vague du 2026-12-05

Fiche pédagogique associée : [Le scanner était la porte d'entrée : Trivy, LiteLLM et l'épinglage](fiches/trivy-litellm.md).

Passées en stories le 2026-12-21 : Epic 13 de `_bmad-output/planning-artifacts/epics.md` (13.1 épinglage des gabarits ; 13.2 cadrage de Trivy ; 13.3 intégration). La CI du dépôt était déjà épinglée par SHA (v4.4.0 et v6.8.0) : seuls les gabarits d'exercice restent à faire.

| Source | Idée à reprendre | Réserve |
|---|---|---|
| Dépôt veille-agents-code, capsule c01-risques-si-immediats | **Story : épingler par SHA les actions de la CI du dépôt et des deux exercices.** Concerne `.github/workflows/ci.yml` (`actions/checkout@v4`, `astral-sh/setup-uv@v6`), `content/exercise/{llm,no_ai}/.github/workflows/ci.yml`, et, dans les `.gitlab-ci.yml` des exercices, l'image `python:3.14` (digest) et `pip install uv` (version). Les exercices épinglés servent de corrigé à l'exercice de la fiche. Dependabot ou Renovate pourraient tenir les SHA à jour. | Les tests qui comparent les gabarits d'exercice ou les explications de pipeline devront peut-être être réalignés : à vérifier au cadrage. |
| Trivy (v0.76.2 ou plus récente) | **Story : intégrer Trivy, épinglé par SHA et somme de contrôle, avec une base en miroir figée**, sur le modèle de l'extrait OSV de pip-audit (AD-11), car le dojo est hors ligne (AD-13). | Poids de la base, mise à jour du miroir, schéma de base lié à la version. L'alternative Syft + Grype est à comparer au cadrage. |
