"""Intention `delivery_build{tag}` : « Construire la version taguée » (AD-17, AD-21).

Un refus connu d'avance (tag absent de `origin`, non SemVer ou léger, version déjà construite,
`project.version` discordante) part en 409 dès la réception, sans rien écrire. Sinon le build
est une opération de la file (état `command`) : `ci.delivery.build_release` revérifie, passe la
version en `running`, construit hors ligne, puis `github_sim` écrit le résultat. Chaque
changement de la version émet `delivery_updated`.

Story 10.3 : `delivery_deploy{tag}` (staging sert la version, puis la sonde),
`delivery_promote{tag}` (la prod simulée sert la version de staging, si `github_sim` l'autorise,
puis la sonde) et `delivery_request_approval{tag}` (« Demander l'approbation » : la réaction du
scénario répond).
Aucune intention n'approuve : l'approbation vient du scénario (AD-21). Le refus d'une promotion
est annoncé tel que le GitHub simulé le dit, sans rien changer.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from devsecops_dojo import github_sim
from devsecops_dojo.ci import delivery
from devsecops_dojo.contracts import element_id
from devsecops_dojo.contracts.github import EnvName, Release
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
from devsecops_dojo.gitio import LEARNER_NAME, Git, GitError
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


# --- Déployer, promouvoir, demander l'approbation (10.3) ---------------------------------------

DEPLOY_INTENT = "delivery_deploy"
PROMOTE_INTENT = "delivery_promote"
REQUEST_INTENT = "delivery_request_approval"
APPROVAL_BARRIER = "delivery-approval"
"""Barrière de `content/barriers.yaml` que prouve l'approbation entrée au journal (AD-14)."""

DEPLOYING_TEXT = "Déploiement de la version {tag} en staging en cours."
PROMOTING_TEXT = "Promotion de la version {tag} vers la prod simulée en cours."
REQUESTED_TEXT = "Approbation de {tag} demandée."


class DeliveryTag(BaseModel):
    tag: str = Field(min_length=1, max_length=100, pattern=TAG)


def announce_env(ctx: OpContext, tag: str, env: EnvName, state: str) -> None:
    """Émet `delivery_updated` pour un environnement (`element_id` `env:<nom>`)."""
    ctx.emit(
        Kind.DELIVERY_UPDATED,
        {"tag": tag, "element_id": element_id("env", env), "state": state},
    )


def _refusal(error: GithubSimError) -> str:
    return f"{error.cause_text} {error.action_text}"


def build_delivery_serve(engine: WorkspaceEngine, body: DeliveryTag, action: str) -> Operation:
    """Corps commun de `delivery_deploy` et `delivery_promote` : refus 409 connu d'avance, puis
    l'écriture de `github_sim` et la sonde de `ci`, en opération de la file."""
    layout = engine.layout
    deploy = action == "deploy"
    try:
        if deploy:
            github_sim.deploy_candidate(layout, body.tag)
        else:
            github_sim.promote_candidate(layout, body.tag)
    except GithubSimError as error:
        # Le refus d'une promotion est dit tel quel : « Promotion refusée par le GitHub simulé… ».
        raise OperationRefused(error.cause_text if not deploy else _refusal(error)) from None

    def run(ctx: OpContext) -> int:
        def started(handle) -> None:  # noqa: ANN001
            ctx.on_interrupt(handle.terminate)

        try:
            env, result = delivery.serve_release(
                ctx.layout,
                ctx.settings,
                body.tag,
                "deploy" if deploy else "promote",
                on_start=started,
                on_served=lambda served: announce_env(ctx, body.tag, served, "serving"),
            )
        except GithubSimError as error:
            ctx.output(error.cause_text if not deploy else _refusal(error), "refused")
            return EXIT_REFUSED
        announce_env(ctx, body.tag, env, result.state)
        ctx.output(github_sim.served_text(env, body.tag, result.state), "app")
        if env == "prod":
            _submit_approval_evidence(ctx, body.tag)
        return 0 if result.state == "success" else 1

    text = (DEPLOYING_TEXT if deploy else PROMOTING_TEXT).format(tag=body.tag)
    return Operation(DEPLOY_INTENT if deploy else PROMOTE_INTENT, run, reason_text=text)


def _submit_approval_evidence(ctx: OpContext, tag: str) -> None:
    """Preuve `delivery-approval` d'une approbation déclarée par le setup : à la première
    promotion réussie de la version (celle qu'obtient « Demander l'approbation » est soumise
    quand elle entre au journal)."""
    release = github_sim.load(ctx.layout).deliveries.release(tag)
    if release is not None and github_sim.approval_came_from_setup(release):
        ctx.submit_evidence(APPROVAL_BARRIER)


def build_delivery_deploy(engine: WorkspaceEngine, body: DeliveryTag) -> Operation:
    return build_delivery_serve(engine, body, "deploy")


def build_delivery_promote(engine: WorkspaceEngine, body: DeliveryTag) -> Operation:
    return build_delivery_serve(engine, body, "promote")


def build_delivery_request_approval(engine: WorkspaceEngine, body: DeliveryTag) -> Operation:
    """« Demander l'approbation » : écrit l'entrée `requested` au journal de la version, puis
    la réaction `delivery_approval_requested` du scénario répond (une fois par version)."""
    try:
        github_sim.approval_request_candidate(engine.layout, body.tag)
    except GithubSimError as error:
        raise OperationRefused(_refusal(error)) from None

    def run(ctx: OpContext) -> int:
        try:
            written = github_sim.request_approval(ctx.layout, body.tag, LEARNER_NAME)
        except GithubSimError as error:
            ctx.output(_refusal(error), "refused")
            return EXIT_REFUSED
        ctx.emit(
            Kind.DELIVERY_UPDATED,
            {"tag": body.tag, "element_id": element_id("artifact", body.tag), "state": "review"},
        )
        ctx.output(REQUESTED_TEXT.format(tag=body.tag), "app")
        for entry in written[1:]:
            what = "approuvée" if entry.action == "approved" else "modifications demandées"
            ctx.output(f"{entry.author} : {body.tag} {what}.", "app")
        if any(e.action == "approved" for e in written):
            ctx.submit_evidence(APPROVAL_BARRIER)
        return 0

    return Operation(REQUEST_INTENT, run)


# --- Rollback (10.4) ---------------------------------------------------------------------------

ROLLBACK_INTENT = "delivery_rollback"
ROLLBACK_BARRIER = "rollback"
"""Barrière de `content/barriers.yaml` que prouve un rollback réussi (AD-14)."""
ROLLING_BACK_TEXT = "Rollback de la prod simulée en cours."


class DeliveryRollback(BaseModel):
    env: Literal["staging", "prod"]
    """Seule la prod simulée a un rollback : `staging` est refusé en 409, avec sa raison."""


def build_delivery_rollback(engine: WorkspaceEngine, body: DeliveryRollback) -> Operation:
    """« Rollback vers vX » : refus 409 connu d'avance (`reason_text` du GitHub simulé), puis,
    en opération de la file, la prod sert la version précédente, la sonde réelle tourne, et la
    preuve `rollback` est soumise (une seule fois : un seul rollback est possible)."""
    try:
        github_sim.rollback_candidate(engine.layout, body.env)
    except GithubSimError as error:
        raise OperationRefused(error.cause_text) from None

    def run(ctx: OpContext) -> int:
        def started(handle) -> None:  # noqa: ANN001
            ctx.on_interrupt(handle.terminate)

        try:
            tag, result = delivery.rollback_release(
                ctx.layout,
                ctx.settings,
                on_start=started,
                on_served=lambda env, served: announce_env(ctx, served, env, "serving"),
            )
        except GithubSimError as error:
            ctx.output(error.cause_text, "refused")
            return EXIT_REFUSED
        announce_env(ctx, tag, "prod", result.state)
        text = (
            github_sim.rollback_text(tag)
            if result.state == "success"
            else github_sim.served_text("prod", tag, result.state)
        )
        ctx.output(text, "app")
        if result.state == "success":
            ctx.submit_evidence(ROLLBACK_BARRIER)
        return 0 if result.state == "success" else 1

    return Operation(ROLLBACK_INTENT, run, reason_text=ROLLING_BACK_TEXT)


def register_intents() -> None:
    """Enregistre les intentions de la livraison (idempotent). Aucune n'approuve."""
    for name, model, build in (
        (INTENT, DeliveryBuild, build_delivery_build),
        (DEPLOY_INTENT, DeliveryTag, build_delivery_deploy),
        (PROMOTE_INTENT, DeliveryTag, build_delivery_promote),
        (REQUEST_INTENT, DeliveryTag, build_delivery_request_approval),
        (ROLLBACK_INTENT, DeliveryRollback, build_delivery_rollback),
    ):
        if name not in INTENTS:
            register_intent(Intent(name, model, build))


__all__ = [
    "DeliveryBuild",
    "DeliveryRollback",
    "DeliveryTag",
    "build_delivery_build",
    "build_delivery_deploy",
    "build_delivery_promote",
    "build_delivery_request_approval",
    "build_delivery_rollback",
    "register_intents",
]
