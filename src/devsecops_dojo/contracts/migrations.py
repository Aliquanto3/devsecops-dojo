"""Migrations numérotées des fichiers de données versionnés (AD-20).

Un seul mécanisme pour chaque propriétaire de fichier (`progress`, `engine` pour `run.json`,
`github_sim` pour `github.json`) : `MIGRATIONS[n]` fait passer un document de la version `n`
à `n + 1`. Les migrations s'appliquent au chargement, en mémoire ; le fichier n'est réécrit
qu'à la prochaine écriture de son propriétaire. Elles sont en ajout seulement : une migration
ajoute des clés (ou en dérive de nouvelles) et ne retire jamais une clé existante.

Module pur (feuille, AD-1) : aucune entrée-sortie. Le propriétaire traduit les erreurs en
`AppError` avec ses propres textes ; un fichier fautif n'est jamais modifié.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from typing import Any

Migration = Callable[[dict[str, Any]], dict[str, Any]]


class SchemaVersionError(ValueError):
    """Document sans `schema_version` entière et positive."""


class FutureSchemaVersionError(ValueError):
    """Document écrit par une version plus récente de l'application."""

    def __init__(self, version: int, current: int) -> None:
        super().__init__(f"schema_version {version} > {current}")
        self.version = version
        self.current = current


class MigrationContractError(RuntimeError):
    """Registre de migrations incomplet, ou migration qui retire une clé (erreur de code)."""


def check_registry(current: int, migrations: Mapping[int, Migration]) -> None:
    """Le registre couvre exactement les versions `1` à `current - 1`, sans trou."""
    expected = set(range(1, current))
    if set(migrations) != expected:
        raise MigrationContractError(
            f"migrations attendues {sorted(expected)}, trouvées {sorted(migrations)}"
        )


def schema_version(data: object) -> int:
    """`schema_version` d'un document lu ; `SchemaVersionError` si absente ou invalide."""
    version = data.get("schema_version") if isinstance(data, dict) else None
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise SchemaVersionError("schema_version absente ou invalide")
    return version


def migrate(data: object, current: int, migrations: Mapping[int, Migration]) -> dict[str, Any]:
    """Rend une copie de `data` mise à la version `current`, sans toucher à `data`.

    `SchemaVersionError` : version absente ou invalide ; `FutureSchemaVersionError` : version
    plus récente que `current` ; `MigrationContractError` : migration manquante ou qui retire
    une clé de premier niveau.
    """
    version = schema_version(data)
    if version > current:
        raise FutureSchemaVersionError(version, current)
    assert isinstance(data, dict)
    result: dict[str, Any] = copy.deepcopy(data)
    while version < current:
        step = migrations.get(version)
        if step is None:
            raise MigrationContractError(f"aucune migration depuis la version {version}")
        before = set(result)
        result = step(copy.deepcopy(result))
        lost = before - set(result)
        if lost:
            raise MigrationContractError(
                f"la migration {version} -> {version + 1} retire {sorted(lost)}"
            )
        version += 1
        result["schema_version"] = version
    return result
