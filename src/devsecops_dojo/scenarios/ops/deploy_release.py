"""Déploie une version construite en staging, ou la promeut vers la prod simulée, avec sa sonde."""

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

ENVIRONMENT_OF = {"deploy": "staging", "promote": "prod"}


class Args(OpArgs):
    op: Literal["deploy_release"]
    tag: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
    """Tag d'une version construite (op `build_release`)."""
    env: Literal["staging", "prod"]
    """Environnement visé : `staging` pour `deploy`, `prod` pour `promote`."""
    action: Literal["deploy", "promote"] = "deploy"
    expect: Literal["success", "failure", "error", "any"] = "any"
    """Verdict attendu de la sonde ; un autre fait échouer le setup (`any` : aucun)."""


def apply(args: Args, ctx: SetupContext) -> str:
    """Seul autre appel à `ci` permis au setup avec `build_release` (AD-21) : la sonde."""
    if ENVIRONMENT_OF[args.action] != args.env:
        raise SetupError(
            f"L'action « {args.action} » vise l'environnement « {ENVIRONMENT_OF[args.action]} », "
            f"pas « {args.env} »."
        )
    try:
        env, result = delivery.serve_release(ctx.layout, ctx.settings, args.tag, args.action)
    except github_sim.GithubSimError as error:
        raise SetupError(
            f"Le déploiement de `{args.tag}` ({args.action}) est refusé : {error.cause_text}"
        ) from None
    if args.expect != "any" and result.state != args.expect:
        raise SetupError(
            f"La sonde de `{args.tag}` ({env}) a donné « {result.state} » au lieu de "
            f"« {args.expect} » : {result.output[-300:]}"
        )
    return element_id("env", env)
