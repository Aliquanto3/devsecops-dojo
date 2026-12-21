"""Étape validée quand l'apprenant lance un outil de la chaîne dans le terminal (AD-7, AD-4).

Le terminal dépose `ctx.data[TOOL_RUN_KEY] = <outil>` quand l'outil a tourné et affiché sa sortie
(`terminal/tools.py`) ; seule cette opération valide l'étape. Le code de sortie n'y change rien : un
gitleaks qui ne trouve rien est aussi une preuve. Une autre commande, un autre outil, ne la valident
pas. Aucune sortie n'est fabriquée : l'étape ne fait que constater qu'un vrai lancement a eu lieu.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from devsecops_dojo.contracts import RepoState
from devsecops_dojo.scenarios.steps._base import StepArgs, StepContext, Verdict

TOOL_RUN_KEY = "tool_run"
"""Clé de `ctx.data` : outil que le terminal vient de lancer."""


class Args(StepArgs):
    type: Literal["tool_run"]
    tool: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    """Outil attendu, identifiant de `terminal-allowlist.yaml` (`gitleaks`)."""


def check(state: RepoState | None, ctx: StepContext) -> Verdict:  # noqa: ARG001
    """`passed` quand l'opération courante est un lancement réel de `tool` dans le terminal."""
    if ctx.data.get(TOOL_RUN_KEY) == ctx.step.tool:
        return Verdict(status="passed")
    return Verdict(status="pending")
