"""`progress.json` : suivi de l'apprenant, écrit par ce module seul (AD-14).

Le fichier de base porte `schema_version`, l'horodatage d'installation (lu dans `install.json`
s'il existe) et celui du premier lancement. Les faits du premier passage (`facts`, ajout
seulement) et les états dérivés sont dans `progress.facts`.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from devsecops_dojo import wsfs
from devsecops_dojo.contracts import AppError
from devsecops_dojo.contracts.migrations import (
    FutureSchemaVersionError,
    Migration,
    SchemaVersionError,
    migrate,
)

SCHEMA_VERSION = 1
FILENAME = "progress.json"

MIGRATIONS: dict[int, Migration] = {}
"""`MIGRATIONS[n]` fait passer un `progress.json` de la version `n` à `n + 1` (en ajout
seulement, AD-20)."""


class FutureSchemaError(AppError):
    """Fichier de données écrit par une version plus récente de l'application."""


class UnreadableDataError(AppError):
    """Fichier de données illisible ou invalide."""


def write_json_atomic(path: Path, data: dict) -> None:
    """Écriture atomique (temporaire puis renommage), UTF-8, LF, JSON trié."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    wsfs.replace_retrying(tmp, path)


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(wsfs.read_bytes_retrying(path).decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise UnreadableDataError(
            f"Le fichier {path.name} est illisible.",
            f"Vérifiez-le dans le dossier {path.parent}, ou renommez-le pour repartir de zéro.",
        ) from exc
    if not isinstance(data, dict):
        raise UnreadableDataError(
            f"Le fichier {path.name} n'a pas le format attendu.",
            f"Vérifiez-le dans le dossier {path.parent}, ou renommez-le pour repartir de zéro.",
        )
    return data


def _installed_at(data_dir: Path) -> str | None:
    """Horodatage d'installation écrit par l'installeur ; `None` s'il est absent."""
    install = data_dir / "install.json"
    if not install.exists():
        return None
    value = _read_json(install).get("installed_at")
    return value if isinstance(value, str) else None


def load_progress(path: Path) -> dict:
    """Lit `progress.json` et le met à la version courante, en mémoire seulement.

    Le fichier n'est jamais modifié ici : version absente (`UnreadableDataError`) ou future
    (`FutureSchemaError`) laissent le fichier tel quel.
    """
    data = _read_json(path)
    try:
        return migrate(data, SCHEMA_VERSION, MIGRATIONS)
    except SchemaVersionError:
        raise UnreadableDataError(
            f"Le fichier {path.name} n'indique pas sa version.",
            f"Vérifiez-le dans le dossier {path.parent}, ou renommez-le pour repartir de zéro.",
        ) from None
    except FutureSchemaVersionError:
        raise FutureSchemaError(
            f"Le fichier {path.name} a été écrit par une version plus récente de "
            "DevSecOps Dojo ; il n'a pas été modifié.",
            "Mettez DevSecOps Dojo à jour, puis relancez-le.",
        ) from None


def ensure_progress(data_dir: Path, now: datetime) -> dict:
    """Crée `progress.json` au premier lancement ; sinon le charge (migré en mémoire) sans le
    modifier.

    Un fichier d'une version future n'est jamais modifié : `FutureSchemaError`.
    """
    path = data_dir / FILENAME
    if path.exists():
        return load_progress(path)
    data = {
        "schema_version": SCHEMA_VERSION,
        "installed_at": _installed_at(data_dir),
        "first_launch_at": now.isoformat(timespec="seconds"),
    }
    write_json_atomic(path, data)
    return data
