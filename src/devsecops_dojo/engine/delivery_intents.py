"""Intention `delivery_build{tag}` : « Construire la version taguée » (AD-17, AD-21).

Un refus connu d'avance (tag absent de `origin`, non SemVer ou léger, version déjà construite,
`project.version` discordante) part en 409 dès la réception, sans rien écrire. Sinon le build
est une opération de la file (état `command`) : `ci.delivery.build_release` revérifie, passe la
version en `running`, construit hors ligne, puis `github_sim` écrit le résultat. Chaque
changement de la version émet `delivery_updated`.
"""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, Field

from devsecops_dojo import github_sim
from devsecops_dojo.ci import delivery
from devsecops_dojo.contracts.github import Release
from devsecops_dojo.engine.intents import INTENTS, Intent, register_intent
from devsecops_dojo.engine.operations import (
    OpContext,
    Operation,
    OperationRefused,
    WorkspaceEngine,
)
from devsecops_dojo.engine.workspace import resolve_git
from devsecops_dojo.events import Kind
from devsecops_dojo.github_sim import GithubSimError
from devsecops_dojo.gitio import Git, GitError
from devsecops_dojo.wsfs import Layout

log = logging.getLogger(__name__)

INTENT = "delivery_build"
EXIT_REFUSED = 2
TAG = r"^[A-Za-z0-9][A-Za-z0-9._+-]*$"

BUILT_TEXT = "{tag} construite : `{file_name}`."
FAILED_TEXT = "La construction de {tag} a échoué : aucun artefact n'a été créé."
ERROR_TEXT = "La construction de {tag} s'est arrêtée sur une erreur de l'outil."
RUNNING_TEXT = "Construction de la version {tag} en cours."


class DeliveryBuild(BaseModel):
    tag: str = Field(min_length=1, max_length=100, pattern=TAG)


def _git(git_path: Path | None, layout: Layout, settings) -> Git:  # noqa: ANN001
    return Git.for_workspace(git_path or resolve_git(settings), layout.root, settings)


def announce_release(ctx: OpContext, release: Release) -> None:
    """Émet `delivery_updated` pour une version."""
    ctx.emit(
        Kind.DELIVERY_UPDATED,
        {"tag": release.tag, "element_id": release.element, "state": release.build.state},
    )


def result_text(release: Release) -> str:
    """Ligne de fin du build, dans le terminal de l'espace."""
    if release.build.state == "success" and release.artifact is not None:
        return BUILT_TEXT.format(tag=release.tag, file_name=release.artifact.file_name)
    if release.build.state == "failure":
        return FAILED_TEXT.format(tag=release.tag)
    return ERROR_TEXT.format(tag=release.tag)


def build_delivery_build(engine: WorkspaceEngine, body: DeliveryBuild) -> Operation:
    layout = engine.layout
    try:
        github_sim.build_candidate(_git(engine.git_path, layout, engine.settings), layout, body.tag)
    except GithubSimError as error:
        raise OperationRefused(f"{error.cause_text} {error.action_text}") from None
    except GitError:
        # Lecture impossible hors file : le corps de l'opération revérifie dans la file.
        log.warning("Pré-vérification du build illisible pour %s", engine.workspace_id)

    def run(ctx: OpContext) -> int:
        git = _git(ctx.git_path, ctx.layout, ctx.settings)

        def started(handle) -> None:  # noqa: ANN001
            ctx.on_interrupt(handle.terminate)

        try:
            release, _ = delivery.build_release(
                git,
                ctx.layout,
                ctx.settings,
                body.tag,
                on_start=started,
                on_running=lambda running: announce_release(ctx, running),
            )
        except GithubSimError as error:
            ctx.output(f"{error.cause_text} {error.action_text}", "refused")
            return EXIT_REFUSED
        announce_release(ctx, release)
        ctx.output(result_text(release), "app")
        return 0 if release.build.state == "success" else 1

    return Operation(INTENT, run, reason_text=RUNNING_TEXT.format(tag=body.tag))


def register_intents() -> None:
    """Enregistre `delivery_build` (idempotent)."""
    if INTENT not in INTENTS:
        register_intent(Intent(INTENT, DeliveryBuild, build_delivery_build))


__all__ = ["DeliveryBuild", "build_delivery_build", "register_intents"]
