"""Étape validée par l'état de la livraison : build, version servie, sonde, approbation.

Comme `pr_state`, elle lit le GitHub simulé de l'espace (`ctx.layout`), relu après chaque
opération. Elle ne vérifie que les champs fournis ; une livraison qui n'a pas encore l'état
attendu donne `pending` (rien à dire), jamais d'échec (AD-7, AD-21).
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import Field, model_validator

from devsecops_dojo import github_sim
from devsecops_dojo.contracts import RepoState
from devsecops_dojo.contracts.github import BuildState, Deliveries, ProbeState
from devsecops_dojo.scenarios.steps._base import StepArgs, StepContext, Verdict

log = logging.getLogger("devsecops_dojo")


class Args(StepArgs):
    type: Literal["delivery_state"]
    tag: str | None = Field(default=None, min_length=1)
    """Version visée par `built`, `approved` et `serving` (et, sans `serving`, par `probe`)."""
    built: BuildState | None = None
    """État du build de la version `tag` (`success` : la roue est construite)."""
    env: Literal["staging", "prod"] | None = None
    """Environnement dont on regarde la version servie et la sonde."""
    serving: str | None = Field(default=None, min_length=1)
    """Version que `env` sert."""
    probe: ProbeState | None = None
    """État de la dernière sonde de `env`, pour la version qu'il sert."""
    approved: bool | None = None
    """Version `tag` approuvée (au moins `approvals_required` approbations) ou non."""

    @model_validator(mode="after")
    def _coherent(self) -> Args:
        if not any(v is not None for v in (self.built, self.serving, self.probe, self.approved)):
            raise ValueError(
                "l'étape delivery_state attend au moins un des champs : "
                "built, serving, probe, approved"
            )
        if (self.built is not None or self.approved is not None) and self.tag is None:
            raise ValueError("`built` et `approved` demandent le `tag` de la version")
        if (self.serving is not None or self.probe is not None) and self.env is None:
            raise ValueError("`serving` et `probe` demandent l'environnement `env`")
        return self


def _matches(step: Args, deliveries: Deliveries) -> bool:
    release = deliveries.release(step.tag) if step.tag is not None else None
    if step.built is not None and (release is None or release.build.state != step.built):
        return False
    if step.approved is not None:
        done = release is not None and release.approvals() >= deliveries.approvals_required
        if done is not step.approved:
            return False
    if step.env is not None:
        environment = deliveries.environment(step.env)
        if step.serving is not None and environment.serving != step.serving:
            return False
        if step.probe is not None:
            probe = environment.probe
            served = step.serving or environment.serving
            if probe is None or probe.tag != served or probe.state != step.probe:
                return False
    return True


def check(state: RepoState | None, ctx: StepContext) -> Verdict:  # noqa: ARG001
    """`passed` si la livraison a, pour chaque champ fourni, l'état attendu."""
    if ctx.layout is None:
        return Verdict(status="pending")
    step: Args = ctx.step
    try:
        deliveries = github_sim.load(ctx.layout).deliveries
    except Exception:  # noqa: BLE001 - un état illisible ne bloque rien
        log.exception("État de la livraison illisible pour l'étape %s", step.step_id)
        return Verdict(status="pending")
    return Verdict(status="passed" if _matches(step, deliveries) else "pending")
