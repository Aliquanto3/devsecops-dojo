# Cadrage 13.2 — Trivy hors ligne : quelle base, quel usage, quel poids

Date : 2026-12-21. Note de cadrage, sans code. Elle prépare la décision d'Anaël sur la Story 13.3.

**Sources des chiffres.**
- **[T]** : mesure sur la tour Windows 11 (Ryzen 5 7600), le 2026-12-21.
- **[CI]** : mesure en GitHub Actions sur `ubuntu-latest` (x64), `ubuntu-24.04-arm` et `macos-latest` (ARM64), le 2026-12-21. Runs 50760711987 et 50761345164, sur la branche jetable `spike/trivy-mesure`, supprimée depuis.
- **[D]** : documentation ou dépôt amont, avec sa version.

Les bases ont été figées le 2026-12-21 : base Trivy de schéma 2 (`UpdatedAt` 07:15 UTC) et base Grype v6.1.11 (construite à 06:26 UTC).

**Cible de chaque scan.** Le gabarit `content/exercise/no_ai`, pris tel quel, puis dans l'état du scénario « dépendance vulnérable » de la station 3. Dans cet état, `requirements.txt` contient `jinja2==3.1.2` et un `Dockerfile` a été ajouté (`FROM python:3.14`, sans `USER`).

## Réseau coupé : preuves et piège

**Méthode, sur chaque exécution.**
- Un faux proxy qui journalise toute tentative de connexion : `HTTPS_PROXY`, `HTTP_PROXY` et `ALL_PROXY` pointent vers `127.0.0.1:<port>`.
- Un `--cache-dir` dédié.
- Sous Linux, en plus : `strace -e connect`, pour compter les appels système de connexion, puis une seconde exécution sous `unshare -n`, sans aucune interface réseau.

**Résultats.**
- **Témoin.** Sans options hors ligne, Trivy tente 3 connexions à `mirror.gcr.io` et échoue (code 1) [T][CI].
- **Piège.** Avec `--offline-scan --skip-db-update --skip-java-db-update --skip-check-update --skip-version-check`, Trivy 0.77.0 contacte quand même `check.trivy.dev` à chaque scan, sur les trois OS [T][CI]. Ce domaine sert à la fois à la vérification de version et à la télémétrie [D trivy.dev, page « air-gap »]. Il faut ajouter `--disable-telemetry`. On ajoute aussi `--skip-vex-repo-update`, par prudence.
- **Avec l'ensemble complet des options**, sur les trois OS : 0 tentative pour Trivy (A et B), Syft et Grype (C). Sous Linux, 0 `connect()` hors socket Unix, et succès sous `unshare -n`.
- **Syft et Grype** demandent des variables d'environnement : `GRYPE_DB_AUTO_UPDATE=false`, `GRYPE_DB_VALIDATE_AGE=false`, `GRYPE_CHECK_FOR_APP_UPDATE=false` et `SYFT_CHECK_FOR_APP_UPDATE=false`.
- **Répétabilité.** Trois exécutions donnent des constats identiques. Le JSON de Trivy ne change que par `CreatedAt` et `ReportID`, ceux de Syft par `serialNumber` et `timestamp`. Le test de 13.3 devra retirer ces champs avant de comparer.

## Mesures par option

| | **A. Trivy, dépendances, base figée** | **B. Trivy, configuration seule** | **C. Syft + Grype** | **D. Hors de l'application** |
|---|---|---|---|---|
| Archive de l'outil (Windows x64) | 54,3 Mo [T] | idem A | 32,0 + 30,6 Mo [T] | 0 dans le dojo |
| Binaire installé | 181 Mo (Windows), 169 Mo (macOS ARM), 164 à 177 Mo (Linux) [T][CI] | idem A | 94 + 90 Mo (Windows), 85 à 96 Mo chacun ailleurs [T][CI] | — |
| Base téléchargée | 156,8 Mo (`db.tar.gz`, manifeste GHCR `trivy-db:2` du 2026-12-21) [D] | **aucune** : règles embarquées dans le binaire (27 tests pour un Dockerfile) (trivy-checks, commit `671ed08f`, paquet 2.3.1 du 2026-11-30) [D go.mod v0.77.0] | 244,8 Mo (`.tar.zst`) [D en-tête HTTP] | — |
| Base installée | **2,02 Go** (`trivy.db`) [T][CI] | 0 octet : rien n'est écrit dans `--cache-dir` [T] | **4,33 Go** [T][CI] | — |
| Téléchargement de la base (maintenance) | 14 s [T], de 5 à 11 s [CI] | — | 2 min 21 s [T], de 52 à 84 s [CI] | de 5 à 11 s par run de CI du dépôt [CI] |
| Durée d'un scan du gabarit | de 0,18 à 0,26 s [T], de 0,07 à 0,09 s sous Linux [CI], MACOS_A sous macOS [CI] | de 0,65 à 0,82 s [T], de 0,45 à 0,67 s sous Linux [CI], MACOS_B sous macOS [CI] | Syft de 1,0 à 1,3 s et Grype de 3,5 à 3,9 s [T] ; de 0,6 à 0,9 s et de 1,1 à 1,8 s sous Linux [CI] ; MACOS_C sous macOS [CI] | — |
| Couplage entre l'outil et la base | Schéma 2 : Trivy refuse une base de schéma supérieur. Aucun engagement de stabilité du schéma n'a été trouvé dans la documentation [D trivy-db `SchemaVersion = 2`, `pkg/db` de Trivy 0.77.0] | Les règles changent avec le binaire : nouvelle version de Trivy, nouvelles règles | Schéma 6 (« Supported DB Schema: 6 », grype 0.124.0) ; base v6.1.11 [T] | — |
| Travail du script de maintenance | Relever la version et les sommes. Vérifier la signature Sigstore. Télécharger la base, la reconditionner, calculer sa somme, la publier en fichier de release du dojo (157 Mo par version). Écrire l'attribution | Relever la version et les sommes. Vérifier la signature. Noter la version des règles | Comme A, pour deux binaires et une base de 245 Mo | Épingler un binaire dans la CI du dépôt, comme `provisionner_gitleaks.py` |
| Données redistribuées | La base Trivy agrège 17 sources (vuln-list). Aucun fichier d'attribution n'est publié : le `NOTICE` de trivy-db ne couvre que le code [D, 2026-12-21]. Sur jinja2, chaque constat vient de GHSA (CC-BY 4.0), mais porte aussi les sévérités ou CVSS de NVD, Red Hat, Ubuntu, Alma, Amazon, Azure Linux, Oracle, Photon et Rocky [T] | Aucune donnée. Règles sous licence MIT (trivy-checks) [D] | 28 fournisseurs (`grype db providers`), dont des flux d'éditeurs (Chainguard, Docker Hardened Images, RapidFort, Echo, MinimOS…), EPSS (FIRST) et KEV (CISA). Aucune attribution consolidée [T][D] | Aucune |
| Ce que l'option apprend de plus que pip-audit | Peu de chose. Sur jinja2 3.1.2, elle trouve les mêmes 5 failles, de même source (GHSA), nommées en CVE, avec la version corrigée. Gabarit seul : 0 faille. Avec `--include-dev-deps` : 32 failles dans les outils de la chaîne (certifi, filelock, virtualenv) [T][CI] | **Une barrière nouvelle**, l'analyse de l'infrastructure en code : DS-0002 (HIGH, conteneur lancé en root) et DS-0026 (LOW, pas de `HEALTHCHECK`). DS-0001 (étiquette `latest`) ne sort qu'avec `FROM python:latest`, pas avec `python:3.14` [T][CI]. Le gabarit actuel ne contient aucun fichier d'infrastructure en code : 0 constat [T] | Le SBOM, que pip-audit produit déjà en CycloneDX (AD-11). En plus, le tri par risque (EPSS, KEV) : 37 constats, dont 5 sur jinja2 et 32 dans les outils de la chaîne [T][CI] | Rien dans l'application. La leçon reste dans la fiche |

**Restent à mesurer.**
- Une variante A′ : une base réduite aux paquets Python. Il faudrait le constructeur Go de trivy-db et les clones de vuln-list, soit plusieurs Go : ce travail dépasse le cadrage.
- La vitesse du téléchargement de 157 Mo par l'installeur derrière un proxy d'entreprise.
- Les licences source par source, au-delà de GHSA (CC-BY 4.0, déjà citée dans `content/osv/ATTRIBUTION.md`) et de NVD (domaine public, mention demandée [D nvd.nist.gov/developers/terms-of-use]). Les licences de Red Hat, Ubuntu, Debian, Alma, Rocky, Amazon, Oracle, Photon et Bitnami n'ont pas été vérifiées.

## Version retenue et vérification

**Trivy v0.77.0**, publiée le 2026-12-01, soit après la compromission du 2026-03-19 (v0.69.4). La v0.76.2 date du 2026-11-05.

| Archive | Taille | SHA-256 |
|---|---|---|
| `trivy_0.77.0_windows-64bit.zip` | 54 285 569 | `a9edb7f1fa8cc1617368dc9012a949448f37e0649f3995028bf15d0915115ceb` |
| `trivy_0.77.0_macOS-64bit.tar.gz` | 54 173 535 | `80418b41b3371b2013a28d438f6051e0d430ba6619a71efb4bcb423b367fdfd7` |
| `trivy_0.77.0_macOS-ARM64.tar.gz` | 50 112 717 | `83a0ed9b360e31c07b9bdfed3dadea01136f83fbe3b7f6f57112b2aa033783c5` |
| `trivy_0.77.0_Linux-64bit.tar.gz` | 53 080 331 | `c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6` |
| `trivy_0.77.0_Linux-ARM64.tar.gz` | 47 708 446 | `fd74c0251b136a68532f1cdbe38c3a52c2da1b4f11b0b81f643babfbc36ca595` |

**Vérification de Trivy.** Chaque archive a sa signature Sigstore sans clé (`<archive>.sigstore.json`), et `checksums.txt` aussi. Vérifié avec sigstore-python 4.6.0 sur les cinq archives [T][CI] :

```
sigstore verify identity --bundle <archive>.sigstore.json --cert-oidc-issuer https://token.actions.githubusercontent.com \
  --cert-identity https://github.com/aquasecurity/trivy/.github/workflows/reusable-release.yaml@refs/tags/v0.77.0 <archive>
```

`cosign verify-blob --bundle` avec la même identité convient aussi (non exécuté). Les sommes du tableau ont été relevées dans le `checksums.txt` signé, puis recalculées sur la tour et en CI. En 13.3, elles iront dans `tools.toml`, sans relecture du `checksums.txt` à l'installation.

**Grype v0.124.0** (publiée le 2026-12-17) et **Syft v1.58.0** (publiée le 2026-12-16) : seul `checksums.txt` est signé. L'identité du certificat est `…/anchore/<outil>/.github/workflows/release.yaml@refs/heads/main` : une branche, pas une étiquette, donc une garantie plus faible.

| | Windows x64 | macOS x64 | macOS ARM64 | Linux x64 | Linux ARM64 |
|---|---|---|---|---|---|
| Grype | `e9d69962…bcb` | `99d9e657…22e` | `0b7a3ebc…2e8` | `eac3d7bf…8fe` | `aa47fcf1…145` |
| Syft | `ded1dc54…d5f` | `2c9a9b71…cc4` | `24818be3…53` | `8bf6b1b9…8b2` | `3d9c44f7…1e2` |

Les sommes complètes sont dans les `checksums.txt` signés des releases.

## Recommandation (à trancher par Anaël)

**Option B, outil du terminal dans un nouveau scénario de la station 3.** C'est la seule option qui apprend quelque chose que le dojo n'apprend pas encore : une barrière d'infrastructure en code. Elle n'ajoute aucune base, aucune donnée à attribuer ni aucun téléchargement de maintenance, et elle passe en moins d'une seconde. Ses deux leçons de chaîne d'approvisionnement sont intactes : un binaire épinglé par somme et vérifié par Sigstore, et des règles « figées avec Trivy 0.77.0 ». Le piège de `check.trivy.dev` en fait même un bon exemple.

Pourquoi pas les autres :
- **A** apporterait 2 Go par poste et la redistribution de 17 sources de données, pour retrouver les 5 failles que pip-audit trouve déjà.
- **C** pèse deux fois plus encore (4,3 Go).
- **D** se replie sans risque, mais n'apprend rien dans l'application.

**Pourquoi le terminal plutôt qu'un job du pipeline.** Un job toucherait `pipeline.yaml`, les six écritures de CI des deux gabarits, la carte de la chaîne, les barrières et les empreintes. Il demanderait aussi un `Dockerfile` dans chaque gabarit. Un scénario, lui, ajoute son `Dockerfile` par ses ops de setup. On pourra passer à un job plus tard, sans rien refaire.

**Contraintes à tenir en 13.3 si B est retenue.**
- Options fixes : `trivy config --skip-check-update --skip-version-check --disable-telemetry --cache-dir <cache hors bac à sable>`.
- `--quiet` masque la ligne `ERROR … Falling back to embedded checks`, inquiétante dans une sortie verbatim. Sinon, l'explication doit la commenter.
- Le `Dockerfile` du scénario doit déclencher le constat voulu : `USER` absent (DS-0002), ou `FROM python:latest` (DS-0001).

## Arbitrage pour Anaël

1. **Quelle option pour Trivy ?** Aujourd'hui, le dojo audite les dépendances avec pip-audit et une base OSV figée de 1 Mo. Trivy peut s'y ajouter de quatre façons :
   - **A** : scanner les dépendances avec sa base figée. Coût : 157 Mo par mise à jour, publiés en release ; 2 Go installés par poste ; attribution de 17 sources à vérifier. Gain pédagogique : le même résultat que pip-audit.
   - **B** : analyser la configuration seule (par exemple un Dockerfile), avec les règles embarquées dans le binaire. Coût : 54 Mo d'archive à installer. Gain : une barrière nouvelle (conteneur en root, étiquette `latest`), sans aucune donnée à redistribuer.
   - **C** : utiliser Syft et Grype. Coût : 245 Mo par mise à jour, 4,3 Go par poste, deux outils à épingler. Gain : le tri par risque (EPSS, KEV).
   - **D** : ne rien ajouter à l'application, garder la fiche, et mettre au plus Trivy dans la CI du dépôt. Coût nul pour l'apprenant.

   *Recommandation : B.*

2. **Où le placer ?**
   - (a) Outil du terminal, dans un nouveau scénario de la station 3 (`Dockerfile` ajouté par le setup) : léger, sans toucher au pipeline.
   - (b) Nouveau job du pipeline simulé : visible à chaque run, mais il touche `pipeline.yaml`, les six écritures de CI, les barrières, les empreintes, et un `Dockerfile` dans chaque gabarit.

   *Recommandation : (a).*

3. **Quelle version ?** Trivy **0.77.0** (2026-12-01, signée, sommes ci-dessus), plutôt que 0.76.2. *Recommandation : 0.77.0, ok ?*

Réponse attendue, par exemple : « 1 B ; 2 a ; 3 ok ».

## Ajouts au spine après la décision (pour B en terminal)

- **Nouvel AD-22, « Trivy hors ligne : règles embarquées, aucune base ».** Il porte :
  - l'argv fixe ci-dessus et l'interdiction de `trivy fs --scanners vuln`, `image` et de toute base ;
  - `--disable-telemetry`, rendu obligatoire par la mesure du 2026-12-21 ;
  - une explication qui cite « règles embarquées, Trivy 0.77.0, trivy-checks `671ed08f` » ;
  - la mise à jour par `scripts/update_trivy.py`, jamais à l'exécution.

  AD-11 reste dédié à pip-audit. Il faut aussi étendre la liste des outils de station d'AD-4 et la liste des binaires provisionnés d'AD-12 et d'AD-15 (gitleaks, trivy).
- **Table Stack** : une ligne `Trivy | 0.77.0`. Table des versions minimales d'AD-16 : `trivy | = 0.77.0 | règles embarquées liées à la version`.
- **`tools.toml`**, nouvelle entrée `trivy` :
  - `resolution = "provisioned"`, `milestone = "station-3"`, `provisioned_version = "0.77.0"`, `probe = ["--version"]` ;
  - `network = true`, et `network_switch` reprenant les options de coupure (`--skip-check-update --skip-version-check --disable-telemetry`) ;
  - chemins `trivy/trivy(.exe)` ;
  - les cinq sommes ci-dessus, par système et architecture.
- **`NOTICE`** : Trivy (Apache-2.0) et trivy-checks (MIT), si le binaire est redistribué. Il n'est que téléchargé par l'installeur : à confirmer en 13.3.

## À reprendre (pause du 2026-12-21, redémarrage du poste)

Brouillon : tout ce qui précède est mesuré ou sourcé, sauf les points suivants.

1. **Durées des scans sous macOS** (`MACOS_A`, `MACOS_B`, `MACOS_C` dans le tableau). Le premier run (50760711987) a réussi, mais son script n'a pas affiché les durées sous macOS (calcul par `awk`). Le second run (50761345164), avec la correction (calcul en Python), était encore en file pour son job macOS au moment de la pause. Pour reprendre :
   - récupérer les lignes `MESURE` du job « Mesures macos-latest » avec `gh run view 50761345164 --log | grep "Mesures macos-latest" | grep MESURE` ;
   - remplacer les trois marqueurs ;
   - puis supprimer la branche jetable : `git push origin --delete spike/trivy-mesure` et `git branch -D spike/trivy-mesure`.

   Tous les autres résultats sous macOS sont acquis par le premier run : 0 tentative de connexion, constats identiques, base de 1,97 Go en 10,9 s, Grype en 76 s.
2. **Relecture finale** de la note : tenue en une page, et chiffres recoupés avec les journaux des runs.
3. **Hors du périmètre du cadrage, à faire en 13.3** : les licences source par source de la base Trivy, si l'option A ou C est retenue ; la variante A′ (base réduite aux paquets Python), non mesurée.

Fichiers de mesure locaux, hors du dépôt, perdus si le dossier temporaire est vidé :
- `C:\Users\Utilisateur\AppData\Local\Temp\claude\s\538392562836\scratchpad\trivy-cadrage\` contient `trivy\`, `grype\` et `syft\` (archives vérifiées, binaires, bases de 2 Go et 4,3 Go), `scripts\` (proxy espion, `mesure.sh`, workflow) et les sorties `out-*.txt`, `spy-*.log`, `a_*.json`, `b_*.json`, `c_*.json`.
- Les copies des scripts sont aussi sur la branche `spike/trivy-mesure`, sous `spike-trivy/`.
