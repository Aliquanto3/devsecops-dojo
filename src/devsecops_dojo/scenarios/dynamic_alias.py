"""Alias dynamiques des preuves nées pendant le scénario (story 11.3, AD-2, AD-7).

Les SHA des checks et les `op_id` des sorties ne sont pas connus de l'auteur : un `@alias` qui
contient `:` n'est pas défini par une op de setup, il se résout à la correction, contre l'état réel
de l'espace (`engine/designation.py`). Trois formes, et seulement elles :

- `@check:<job_id>` : le check de ce job sur la tête de la PR ouverte (`check:<n>:<job>:<sha>`) ;
- `@check-output:<job_id>` : le bloc de sortie de ce même check (`output:check-<n>-<job>-<sha>`) ;
- `@output:<outil>` : la dernière sortie de cet outil lancé au terminal (`output:<op_id>`).

Le lint de contenu refuse toute autre forme (`unknown_form_text`). Un alias sans `:` reste celui
d'une op de setup (`as:`), dont le motif exclut `:` : les deux familles ne se confondent pas.
"""

from __future__ import annotations

import re

KINDS: tuple[str, ...] = ("check", "check-output", "output")
"""Préfixes connus, dans l'ordre où les cite le message du lint."""
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
"""Nom d'un job du pipeline (`pip_audit`) ou d'un outil (`gitleaks`)."""


def is_dynamic(alias: str) -> bool:
    """Vrai si `alias` (sans `@`) a la forme d'un alias dynamique : il contient `:`."""
    return ":" in alias


def split(alias: str) -> tuple[str, str] | None:
    """`(préfixe, nom)` d'un alias dynamique valide ; `None` si la forme est inconnue."""
    kind, _, name = alias.partition(":")
    if kind in KINDS and NAME_PATTERN.match(name):
        return kind, name
    return None


def unknown_form_text(alias: str) -> str:
    """Message du lint pour une forme inconnue (`alias` sans `@`)."""
    forms = ", ".join(f"@{kind}:<nom>" for kind in KINDS)
    return f"forme d'alias inconnue : « @{alias} » (formes dynamiques admises : {forms})"
