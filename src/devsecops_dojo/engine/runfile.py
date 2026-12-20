"""`run.json` d'un espace : un seul écrivain (le moteur), versionné (AD-5, AD-20).

Au chargement, les migrations numérotées s'appliquent en ajout seulement ; un fichier d'une
version future n'est pas modifié et donne une erreur claire.
"""

from __future__ import annotations

import json
from typing import Any

from devsecops_dojo import wsfs
from devsecops_dojo.contracts import AppError
from devsecops_dojo.contracts.migrations import (
    FutureSchemaVersionError,
    Migration,
    SchemaVersionError,
    migrate,
)
from devsecops_dojo.wsfs import Layout

RUN_SCHEMA_VERSION = 1

MIGRATIONS: dict[int, Migration] = {}
"""`MIGRATIONS[n]` fait passer un `run.json` de la version `n` à `n + 1`."""


class RunFileError(AppError):
    """`run.json` absent, illisible ou d'une version future."""


def load_run(layout: Layout) -> dict[str, Any]:
    """Lit `run.json` et le met à la version courante (en mémoire)."""
    path = layout.run_json
    try:
        data = json.loads(wsfs.read_bytes_retrying(path).decode("utf-8"))
    except OSError, UnicodeDecodeError, json.JSONDecodeError:
        raise RunFileError(
            "Le fichier d'état de cet espace (run.json) est absent ou illisible.",
            "Recommencez le scénario pour reconstruire l'espace.",
        ) from None
    try:
        return migrate(data, RUN_SCHEMA_VERSION, MIGRATIONS)
    except SchemaVersionError:
        raise RunFileError(
            "Le fichier d'état de cet espace (run.json) n'a pas de version valide.",
            "Recommencez le scénario pour reconstruire l'espace.",
        ) from None
    except FutureSchemaVersionError:
        raise RunFileError(
            "Cet espace a été créé par une version plus récente de DevSecOps Dojo ; "
            "son fichier d'état (run.json) n'a pas été modifié.",
            "Mettez DevSecOps Dojo à jour pour le rouvrir.",
        ) from None


def save_run(layout: Layout, data: dict[str, Any]) -> None:
    """Écrit `run.json` (atomique, JSON trié, LF) à la version courante."""
    wsfs.write_json(layout.run_json, {**data, "schema_version": RUN_SCHEMA_VERSION})
