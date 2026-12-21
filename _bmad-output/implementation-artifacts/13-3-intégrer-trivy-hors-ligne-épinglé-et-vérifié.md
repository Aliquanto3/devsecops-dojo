---
story: "13.3"
key: 13-3-intégrer-trivy-hors-ligne-épinglé-et-vérifié
title: Intégrer Trivy hors ligne, épinglé et vérifié
status: ready-for-dev
branch: story/13-3-trivy
ad: [AD-4, AD-12, AD-13, AD-15, AD-16, AD-18, nouvel AD-22]
---

# Story 13.3 ★ : Intégrer Trivy hors ligne, épinglé et vérifié

Source : `epics.md` « Story 13.3 » (l. 2899, avec le paragraphe « Option retenue » du 2026-12-21 : il prévaut sur les mentions de base) ; note de cadrage `_bmad-output/planning-artifacts/cadrage/trivy-hors-ligne.md` (preuves réseau l. 14-26, sommes et vérification l. 48-70, contraintes de B l. 88-92, ajouts au spine l. 114-130) ; décision d'Anaël dans `decisions-a-confirmer.md`. Story à risque (chaîne d'approvisionnement, licences) : cette fiche est relue par `agent-cost-kit:reviewer` avant le code. dev-story sur **Opus**. À lancer après la fusion de V4 (11.3 ajoute gitleaks à l'allowlist du terminal) et de 10.5 (`content/chain.yaml`, catalogue) : jamais en parallèle d'une story qui touche ces fichiers.

## Décision (2026-12-21)

Option **B** : `trivy config` sur un `Dockerfile`, règles embarquées dans le binaire, **aucune base de vulnérabilités** ; place **(a)** : outil du terminal dans un nouveau scénario de la station 3 ; **Trivy 0.77.0**.

## Périmètre (et rien d'autre)

1. **Spine** : nouvel **AD-22 « Trivy hors ligne : règles embarquées, aucune base »** (argv fixe, interdits, `--disable-telemetry` obligatoire avec la mesure du 2026-12-21, explication citant « règles embarquées, Trivy 0.77.0, trivy-checks `<commit>` », mise à jour par `scripts/update_trivy.py` seulement) ; AD-4 (outils de station), AD-12 et AD-15 (binaires provisionnés : gitleaks, trivy) étendus ; table Stack `Trivy | 0.77.0` ; AD-16 `trivy | = 0.77.0`. AD-11 inchangé (pip-audit).
2. **`tools.toml`** : entrée `trivy` (`resolution = "provisioned"`, `milestone` station 3, `provisioned_version = "0.77.0"`, `probe = ["--version"]`, `version_regex`, `network = true`, `network_switch` = les options de coupure, chemins `trivy/trivy(.exe)`) et **les cinq sommes SHA-256** de la note (windows-64bit, macOS-64bit, macOS-ARM64, Linux-64bit, Linux-ARM64) dans des champs nouveaux, documentés en tête du fichier.
3. **Installeurs** `install.ps1` et `install.sh` : provisionnement de Trivy dans `<data>/tools/trivy/` sur le modèle de gitleaks, mais **somme lue dans `tools.toml`**, jamais dans le `checksums.txt` de la release ; somme fausse = arrêt de l'installation de l'outil, archive supprimée, message en français ; mode simulation et tests existants des installeurs étendus. La vérification Sigstore reste un geste de maintenance (`scripts/update_trivy.py`), pas de l'installeur.
4. **`toolrun` et terminal** : Trivy résolu par le registre ; environnement hermétique (AD-12 : variables de proxy retirées, `HOME`/caches hors du bac à sable, `--cache-dir` sous `<data>/cache/`) ; allowlist du terminal : `trivy config` avec les options fixes imposées ou ajoutées par le dojo (à décider par le dev, consigné), chemin confiné à l'espace ; `trivy fs --scanners vuln`, `trivy image`, `--download-db-only`, `--server` et tout argument de base refusés avec explication. `--quiet` ou explication de la ligne `Falling back to embedded checks` (note l. 90).
5. **Scénario de la station 3** `content/scenarios/<id>.A.yaml` (`station: 3`, `tracks: [llm, no_ai]`) : le setup ajoute un `Dockerfile` réaliste qui déclenche un constat stable (`USER` absent, DS-0002, et/ou `FROM python:latest`, DS-0001) ; l'apprenant lance Trivy au terminal, lit le constat, corrige, relance ; l'explication cite « règles embarquées, figées avec Trivy 0.77.0 (trivy-checks `<commit>`) », rappelle que le scanner est lui-même une dépendance épinglée par somme, et renvoie à `docs/fiches/trivy-litellm.md`. Barrière : nouvelle `barrier_id` (par exemple `container-config`) dans `content/barriers.yaml` (risque, preuve, correspondances) et référencée par la station 3 de `content/chain.yaml` ; glossaire si un terme nouveau apparaît. Empreintes régénérées.
6. **Diagnostic** : Trivy, sa version et « règles embarquées (Trivy 0.77.0) » (`content/diagnostic.yaml`, texte de réparation comme gitleaks).
7. **`scripts/update_trivy.py`** (maintenance, réseau permis) : relève la nouvelle version, télécharge les cinq archives, vérifie chaque signature Sigstore avec l'identité `…/reusable-release.yaml@refs/tags/v<version>`, calcule les sommes, écrit `tools.toml` et la table Stack ; ne télécharge aucune base ; rien ne se met à jour à l'exécution. Testé sans réseau par des archives factices.
8. **`NOTICE`** : Trivy (Apache-2.0) et trivy-checks (MIT) si le binaire est redistribué, sinon mention de l'outil téléchargé par l'installeur ; aucune donnée de vulnérabilité.

## Critères (en plus de ceux d'epics.md)

- Réseau coupé prouvé par un test : proxy injoignable imposé (`HTTPS_PROXY=http://127.0.0.1:9`), succès exigé et aucun message d'échec réseau ; sous Linux en CI, aussi sous `unshare -n` (étape existante de `.github/workflows/ci.yml`).
- Résultat stable : deux exécutions donnent les mêmes constats, après retrait de `CreatedAt` et `ReportID` du JSON.
- Test de cohérence `tools.toml` / table Stack / installeurs vert, étendu à Trivy et à ses sommes.

## Contrats à ne pas casser

AD-1 (seul `procs` crée des processus, via `toolrun`), AD-13 (aucun import réseau dans `src/`), `Settings` seul lecteur de l'environnement, textes en français. Tests garde-fous : `tests/test_stack_versions.py`, tests des installeurs (`tests/test_install_*.py`), `tests/test_terminal_*.py`, `tests/test_fingerprints.py`, lint de contenu et `tests/test_barriers*.py`, `tests/test_accessibilite.py`, `tests/test_template_pinning.py`. Chercher (grep) dans `tests/` et `scripts/` `gitleaks` (modèle de provisionnement), `tools.toml`, `Stack`, les `barrier_id` et le nom du scénario.

## Livré

## Décisions

## Reports

## Revue de la fiche (avant le code)

## Revue
