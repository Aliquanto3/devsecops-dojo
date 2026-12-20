"""Construit une version taguée déjà sur `origin`, comme « Construire la version taguée »."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import Field

from devsecops_dojo import github_sim
from devsecops_dojo.ci import delivery
from devsecops_dojo.contracts import element_id
from devsecops_dojo.scenarios.context import SetupError
from devsecops_dojo.scenarios.ops._base import OpArgs

if TYPE_CHECKING:
    from devsecops_dojo.scenarios.context import SetupContext


class Args(OpArgs):
    op: Literal["build_release"]
    tag: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
    """Tag annoté SemVer présent sur `origin` (op `tag` avec `push: true`)."""
    expect: Literal["success", "failure", "error", "any"] = "success"
    """Issue attendue du build ; une autre fait échouer le setup (`any` : aucune)."""


def apply(args: Args, ctx: SetupContext) -> str:
    """Seul appel à `ci` permis au setup avec la sonde (AD-21) : le pipeline reste interdit."""
    try:
        release, _ = delivery.build_release(ctx.git, ctx.layout, ctx.settings, args.tag)
    except github_sim.GithubSimError as error:
        raise SetupError(f"Le build de `{args.tag}` est refusé : {error.cause_text}") from None
    if args.expect != "any" and release.build.state != args.expect:
        raise SetupError(
            f"Le build de `{args.tag}` a donné « {release.build.state} » au lieu de "
            f"« {args.expect} » : {release.build.output[-300:]}"
        )
    return element_id("artifact", args.tag)
