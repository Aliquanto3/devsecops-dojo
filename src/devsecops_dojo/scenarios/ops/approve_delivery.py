"""Déclare l'approbation d'une version, déjà au journal de la livraison à l'ouverture."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import Field

from devsecops_dojo import github_sim
from devsecops_dojo.contracts import element_id
from devsecops_dojo.scenarios.context import PERSONAS, SetupError
from devsecops_dojo.scenarios.ops._base import OpArgs

if TYPE_CHECKING:
    from devsecops_dojo.scenarios.context import SetupContext


class Args(OpArgs):
    op: Literal["approve_delivery"]
    tag: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
    """Tag d'une version construite (op `build_release`) : l'approbation vaut pour ce tag."""
    author: Literal["colleague", "reviewer", "release_manager", "agent"] = "release_manager"
    """Qui approuve. Jamais l'apprenant : il n'approuve pas sa propre livraison."""
    body: str = ""
    """Commentaire de l'approbation."""


def apply(args: Args, ctx: SetupContext) -> str:
    """Écrit l'approbation dans le journal ; la preuve `delivery-approval` attend la première
    promotion réussie de la version (AD-14)."""
    try:
        entry = github_sim.approve(ctx.layout, args.tag, PERSONAS[args.author].name, args.body)
    except github_sim.GithubSimError as error:
        raise SetupError(
            f"L'approbation de `{args.tag}` est refusée : {error.cause_text}"
        ) from None
    return element_id("approval", args.tag, str(entry.n))
