---
story: "C2"
key: c2-lecture-fichiers-etat-windows
title: Lecture des fichiers d'état robuste au remplacement atomique sous Windows
status: review
branch: fix/c2-lecture-windows
ad: [AD-1, AD-3]
---

# Correctif C2 : lecture des fichiers d'état sous Windows

Symptôme (CI Windows, instable) : `test_check_en_echec_bloque_le_merge_puis_se_corrige[llm|no_ai]` échoue par `RunFileError` (« run.json absent ou illisible »).

## Cause

`run.json` est écrit par `wsfs.write_json` (`mkstemp` puis `os.replace`) : le contenu lu est toujours complet. Pendant le `os.replace` d'un fil (pipeline simulé, file d'opérations), un autre fil qui ouvre `run.json` reçoit un instant une `PermissionError` sous Windows. `load_run` la prenait pour un fichier illisible, alors que `github_sim` avait déjà un réessai pour `github.json`. La cause est déduite du code et du symptôme (échec instable, Windows seul) ; non reproduite à volonté localement.

## Livré

- `wsfs.read_bytes_retrying(path)` : `REPLACE_ATTEMPTS` essais, pause `REPLACE_PAUSE_S * essai`, seulement si `os.name == "nt"` ; ailleurs, l'erreur est immédiate. Le doublon `github_sim._read_bytes` est supprimé.
- Utilisée par `engine/runfile.py::load_run` (`run.json`), `github_sim._read_raw` (`github.json`) et `progress._read_json` (`progress.json`, écrit par `os.replace` depuis les fils du moteur : `facts.py`).
- Non touché : `engine/fingerprint.py::load_references` lit `content/fingerprints.json`, fichier de contenu écrit seulement par une commande de maintenance, jamais en concurrence.
- Messages d'erreur inchangés. `wsfs` n'importe ni `engine` ni `github_sim` (AD-1) ; `progress` n'importe que `wsfs` en plus.
- Tests (`tests/test_read_retrying.py`, sous tous les OS, `os.name` forcé) : deux refus puis succès (3 lectures) ; refus persistant (`REPLACE_ATTEMPTS` lectures puis `PermissionError`) ; refus immédiat hors Windows ; `load_run` se remet de deux refus, et garde son message au refus persistant ; `progress` idem. Le test de `github_sim` devenu redondant est retiré.

## Reports

- Le correctif n'est confirmé qu'à l'usage : surveiller la CI Windows sur `test_stations_pr.py`.
