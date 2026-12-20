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

- `wsfs.read_bytes_retrying(path)` : `READ_ATTEMPTS = 6` essais (0,75 s d'attente cumulée au plus, seulement en cas d'échec), pause `REPLACE_PAUSE_S * essai`, seulement si `os.name == "nt"` ; ailleurs, l'erreur est immédiate. Le doublon `github_sim._read_bytes` est supprimé.
- Utilisée par `engine/runfile.py::load_run` (`run.json`), `github_sim._read_raw` (`github.json`), `progress._read_json` (`progress.json`, écrit depuis les fils du moteur : `facts.py`) et `wsfs.read_bytes` (empreinte, vue Code, intentions de code, hooks, manifeste d'instantané ; un refus durable rend toujours `None`).
- Écriture : `wsfs.replace_retrying` (ex-`_replace`, `REPLACE_ATTEMPTS = 3`) sert à `wsfs` et à `progress.write_json_atomic`.
- Non touché : `engine/fingerprint.py::load_references` lit `content/fingerprints.json`, fichier de contenu écrit seulement par une commande de maintenance, jamais en concurrence.
- Messages d'erreur inchangés. `wsfs` n'importe ni `engine` ni `github_sim` (AD-1) ; `progress` n'importe que `wsfs` en plus.
- Tests (`tests/test_read_retrying.py`, sous tous les OS, `os.name` forcé) : deux refus puis succès (3 lectures) ; refus persistant (`READ_ATTEMPTS` lectures puis `PermissionError`) ; refus immédiat hors Windows ; `load_run` se remet de deux refus, et garde son message au refus persistant ; `progress` idem ; `github_sim._read_raw` et `wsfs.read_bytes` se remettent de deux refus ; `write_json_atomic` réessaie un `os.replace` refusé.

## Reports

- Le correctif n'est confirmé qu'à l'usage : surveiller la CI Windows sur `test_stations_pr.py`.

## Revue

### Passe 1 (2026-12-20, SHA revu 89d86b5, CI verte)

Revue Opus, branche à jour sur `main` (2ff433f), CI de branche verte sur les trois OS (run 50613760184).

- Important · medium · second avis 1 · corrigé : `wsfs.read_bytes` (empreinte, vue Code, intentions de code, hooks) avalait une `PermissionError` transitoire en `None` (« fichier absent »). Il lit désormais par `read_bytes_retrying` ; un fichier vraiment absent, ou un refus persistant, rend toujours `None`. Test : deux refus puis lecture, et `None` pour un absent.
- Important · medium · second avis 2 · corrigé : `progress.write_json_atomic` faisait un `os.replace` nu. `wsfs._replace` devient public (`replace_retrying`) et sert aux deux écritures ; `fsync` et format JSON inchangés. Le nom fixe du temporaire (`progress.json.tmp`) est gardé : toutes les écritures passent sous le verrou de `facts.py`, et une seule application écrit le dossier de données. Test : un refus de `os.replace` puis succès.
- Nit · low · second avis 3 · rejeté : les pré-contrôles `exists()`/`is_file()` ne passent pas par un réessai. Sous Windows, `MoveFileEx` remplace l'entrée de répertoire sans qu'elle disparaisse : le nom désigne toujours l'ancien ou le nouveau fichier. `os.stat` de CPython, sur `ERROR_ACCESS_DENIED` ou `ERROR_SHARING_VIOLATION` à l'ouverture, se replie sur `FindFirstFileW`, qui lit l'entrée sans ouvrir le fichier. `exists()` ne rendrait donc `False` que sur un fichier vraiment absent. Les échecs de CI observés venaient tous de l'ouverture (`RunFileError`), jamais d'un état « pas d'espace ». Constat non établi, pas de correctif.
- Nit · low · second avis 4 · corrigé : test de câblage de `github_sim._read_raw` (deux refus puis lecture), dans `tests/test_read_retrying.py`.
- Nit · low · second avis 5 · corrigé : la lecture a son propre budget, `READ_ATTEMPTS = 6` (jusqu'à 0,75 s d'attente cumulée, pour un antivirus ou un indexeur), sans effet sur une lecture qui réussit du premier coup ; `REPLACE_ATTEMPTS` (écriture) est inchangé.
- Complexité : aucun constat (pas de structure qui grossit).

### Passe 2 (2026-12-20, SHA revu 2a1d3b9, CI verte)

Revue Opus du correctif de la passe 1 (`git diff 89d86b5..2a1d3b9`), branche à jour sur `main` (2ff433f). CI verte sur 89d86b5 ; le correctif est couvert par les tests ciblés locaux et la CI de la pile d'intégration.

- Nit · low · reviewer · rejeté : appelants de `wsfs.read_bytes` (via `read_entry`, l'empreinte d'`engine/fingerprint.py`, calculée à chaque opération ; vue Code ; `code_intents` ; hooks ; manifeste d'instantané). Un fichier de l'espace refusé durablement à la lecture coûte désormais 0,75 s par empreinte, au lieu d'un `None` immédiat. Les éditeurs Windows n'ouvrent pas les fichiers texte en refus de lecture ; le cas visé (antivirus, indexeur) est transitoire et faisait avant une fausse divergence d'empreinte. Coût seulement en cas d'échec, pas de correctif.
- Vérifié, sans constat : toutes les écritures de `progress.json` passent sous le verrou de `facts.py`, sauf `ensure_progress` au démarrage du CLI, appelé sous le verrou d'instance unique et avant le lancement du serveur (aucun autre écrivain ; la migration 12.2 ne réécrit rien sur disque). `replace_retrying` a le même corps que l'ancien `_replace`. Les tests forcent `os.name == "nt"` et neutralisent `time.sleep`. AD-1 : `progress` importait déjà `wsfs` (`test_architecture.py` vert).
- Nit · low · reviewer · corrigé : section « Livré » réalignée (`READ_ATTEMPTS` pour la lecture, `replace_retrying`, appelants ajoutés).
- Complexité : aucun constat.
