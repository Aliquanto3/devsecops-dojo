# Le scanner était la porte d'entrée : Trivy, LiteLLM et l'épinglage

Durée : environ 10 min. Date de la vérification des sources : 2026-12-05.

## Accroche (1 min)

Un scanner de sécurité tourne dans votre CI. Il y tourne avec les secrets de la CI : jetons de publication, clés d'API, accès au dépôt. C'est donc une dépendance comme une autre, et souvent l'une des plus privilégiées. Deux attaques de 2026 montrent ce que cela change.

## Deux attaques, deux maillons (3 min)

### Mars 2026 : le maillon de la CI consommatrice

```mermaid
flowchart LR
    A[Identifiants volés<br/>campagne TeamPCP] --> B[Trivy v0.69.4 piégé<br/>76 des 77 étiquettes de trivy-action réécrites]
    B --> C[CI de LiteLLM<br/>exécute l'action empoisonnée]
    C --> D[Jeton de publication PyPI volé]
    D --> E[litellm 1.82.7 et 1.82.8<br/>publiées sur PyPI]
```

- Le 2026-03-19, un attaquant (campagne TeamPCP) utilise des identifiants volés.
- Il publie un binaire Trivy v0.69.4 piégé.
- Il réécrit 76 des 77 étiquettes de version de `aquasecurity/trivy-action` vers un code voleur de secrets. `setup-trivy` est aussi touché.
- C'est la CVE-2026-33634 (avis GHSA-69fq-xp46-6x23), inscrite au catalogue KEV de la CISA le 2026-03-26.
- La CI de LiteLLM exécute l'action empoisonnée, qui récolte le jeton de publication PyPI.
- Les attaquants publient `litellm` 1.82.7 et 1.82.8 directement sur PyPI. La charge est placée dans un fichier `.pth`, que Python exécute à chaque démarrage de l'interpréteur.

### Octobre 2026 : le maillon du pipeline de publication

- Le 2026-10-21, `litellm` 1.107.0 est publiée piégée. Il s'agit d'un voleur d'identifiants appelé PRIVCOLLECT.
- Cette fois, Trivy n'y est pour rien. Un attaquant muni d'identifiants de développeur volés a branché le workflow de publication privé de LiteLLM sur un dépôt sosie, `Berri-AI/litellm`.
- Les images Docker sont touchées, y compris les étiquettes flottantes `latest`, `main-latest` et `main-stable`.
- La version a été retirée de PyPI le jour même.
- Les sources sont des analyses secondaires dont les horaires diffèrent un peu : cette fiche n'en donne pas.

### À retenir

L'épinglage par SHA bloque le premier vecteur. Contre le second, épingler par digest ne protège que si la version épinglée est saine, donc antérieure à l'attaque ; vérifiez aussi la provenance. Côté éditeur, le vrai remède est de protéger le pipeline de publication et ses identifiants. Une étiquette flottante comme `latest` élargit l'exposition.

## Contre-mesures (4 min)

### Épingler tout ce qui s'exécute

- Les actions, par SHA de commit complet, avec la version en commentaire : `uses: actions/checkout@<sha40> # v4.x.y`, où `<sha40>` est le SHA de 40 caractères.
- Les images, par `@sha256:`.
- Les paquets Python, en `==` avec hachages. Le `uv.lock` du dojo les contient.
- Les binaires, en version exacte avec vérification de la somme de contrôle. Le script `.github/scripts/provisionner_gitleaks.py` du dojo le fait déjà. Sa limite : les sommes viennent de la même release que le binaire.

### Mettre en miroir la base de vulnérabilités

Trivy télécharge sa base à chaque exécution, ce qui fait une dépendance de plus. La documentation de Trivy décrit deux options :

- `--db-repository` pointe vers un registre OCI interne qui héberge la base (plusieurs valeurs sont possibles) ;
- `--skip-db-update` évite le téléchargement.

Le schéma de la base doit correspondre à la version de Trivy. Le dojo applique déjà ce principe à pip-audit : `content/osv/` est un extrait OSV figé, servi en local (décision d'architecture AD-11).

### Choisir et cloisonner sa passerelle LLM

Une passerelle comme LiteLLM détient toutes les clés d'API des fournisseurs. LiteLLM a eu quatre CVE inscrites en 2026 au catalogue KEV de la CISA :

- CVE-2026-42208 : injection SQL avant authentification ;
- CVE-2026-42271 : injection de commandes ;
- CVE-2026-59822 : contournement d'authentification MCP ;
- CVE-2026-40217 : exécution de code par `/guardrails/test_custom_code`.

Critères de choix : gouvernance, licence, taille de l'arbre de dépendances, secrets détenus, cloisonnement réseau. agentgateway sert d'exemple : proxy Rust créé par Solo.io, accueilli à la Linux Foundation puis hébergé par l'Agentic AI Foundation, sous Apache-2.0. Les sources n'en font pas une recommandation établie. Les guides de migration citent aussi Bifrost ou GoModel, et rappellent qu'un binaire compilé reste exposé au même type de risque.

### Si vous avez été touché

Considérez le pipeline comme compromis et renouvelez tous les secrets (recommandation du CSOC du NHS England). Réinstaller une version saine ne suffit pas. Cette fiche ne donne aucun numéro de version « sûre » : les sources se contredisent. Reportez-vous aux avis officiels.

## Exercice éclair (2 min)

Voici des lignes de départ non épinglées, telles qu'un pipeline les écrit souvent :

```yaml
# GitHub Actions
- uses: actions/checkout@v4
- uses: astral-sh/setup-uv@v6
```

```yaml
# GitLab CI
image: python:3.14
before_script:
  - pip install uv
```

Réécrivez-les : chaque action par le SHA de commit correspondant, avec la version en commentaire ; l'image par son digest ; uv en version exacte.

Pour obtenir le SHA, utilisez par exemple `git ls-remote https://github.com/actions/checkout 'refs/tags/v4*'` (guillemets simples obligatoires sous PowerShell, doubles sous cmd). Pour une étiquette annotée, la sortie contient aussi une ligne terminée par `^{}` : c'est son SHA qu'il faut retenir, celui du commit. Pour le digest de l'image, `docker buildx imagetools inspect python:3.14` affiche celui de l'index multi-architecture.

Puis répondez à la question : « qui peut encore changer ce qui s'exécute dans ce pipeline ? »

<details>
<summary>Éléments de réponse</summary>

- Corrigé : les gabarits d'exercice du dojo sont épinglés (`content/exercise/no_ai/.github/workflows/ci.yml` pour les actions et la version d'uv, `content/exercise/no_ai/.gitlab-ci.yml` pour l'image `python:3.14@sha256:…` et `pip install uv==<version>`). Comparez votre réécriture à ces fichiers.
- Le contenu d'un SHA ne change pas, mais l'action peut télécharger d'autres choses au moment de l'exécution.
- Il reste le runner lui-même.

</details>

## Même réflexe pour d'autres outils populaires

- Paperclip (orchestrateur d'agents, plus de 120 000 étoiles) : CVE-2026-41679, exécution de code à distance sans authentification, notée CVSS 10,0, avec un module Metasploit public. Elle est corrigée en 2026.416.0. La popularité ne prouve rien.
- Firecrawl : CVE-2026-116066, contournement de la protection SSRF par rebinding DNS dans le service Playwright, corrigé en 2.11.586 ; et CVE-2026-32857, contournement SSRF par redirection.

Le réflexe : auditer, épingler ou écarter.

## Limite de la fiche

Les sources sur octobre sont des analyses d'éditeurs de sécurité. Le nombre d'étiquettes réécrites (76 sur 77) est celui de la NVD ; d'autres sources donnent 75 sur 76.

## Sources

- [NVD, CVE-2026-33634](https://nvd.nist.gov/vuln/detail/CVE-2026-33634)
- [Avis GHSA-69fq-xp46-6x23 (Trivy)](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)
- [CSA, campagne TeamPCP](https://labs.cloudsecurityalliance.org/research/csa-research-note-teampcp-supply-chain-campaign-cicd-2026040/)
- [Kaspersky, attaque Trivy, LiteLLM, Checkmarx](https://www.kaspersky.com/blog/critical-supply-chain-attack-trivy-litellm-checkmarx/55510/)
- [NHS England, alerte cc-4758](https://digital.nhs.uk/cyber-alerts/2026/cc-4758)
- [Help Net Security, LiteLLM compromise (octobre)](https://www.helpnetsecurity.com/2026/10/22/litellm-compromised-supply-chain-attack-pypi-docker/)
- [Socket, LiteLLM compromise](https://socket.dev/blog/litellm-compromise)
- [Help Net Security, CVE-2026-42271](https://helpnetsecurity.com/2026/06/09/litellm-vulnerability-under-active-attack-cisa-warns-cve-2026-42271)
- [CSA, chaîne d'attaque de la passerelle LiteLLM](https://labs.cloudsecurityalliance.org/research/csa-research-note-litellm-ai-gateway-attack-chain-20260617-c/)
- [NVD, CVE-2026-40217](https://nvd.nist.gov/vuln/detail/CVE-2026-40217)
- [Security Affairs, ajout au KEV](https://securityaffairs.com/191964/security/u-s-cisa-adds-a-flaw-in-berriai-litellm-to-its-known-exploited-vulnerabilities-catalog.html)
- [Trivy, configuration de la base](https://trivy.dev/docs/latest/configuration/db/)
- [Trivy, mode air-gap (documentation v0.55)](https://trivy.dev/docs/v0.55/advanced/air-gap/)
- [agentgateway (Linux Foundation)](https://github.com/agentgateway/agentgateway)
- [WSO2, alternatives à LiteLLM](https://wso2.com/library/blogs/litellm-alternatives/)
- [NVD, CVE-2026-41679](https://nvd.nist.gov/vuln/detail/cve-2026-41679)
- [OpenCVE, CVE-2026-116066](https://app.opencve.io/cve/CVE-2026-116066)
