"""Pose un tag sur un commit (annoté par défaut, date fixe) et le pousse vers `origin` au besoin."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar, Literal

from pydantic import Field, field_validator

from devsecops_dojo.contracts import element_id
from devsecops_dojo.scenarios.ops._base import OpArgs, check_revision
from devsecops_dojo.wsfs import to_lf

if TYPE_CHECKING:
    from devsecops_dojo.scenarios.context import SetupContext

_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


class Args(OpArgs):
    op: Literal["tag"]
    name: str = Field(min_length=1, max_length=100)
    """Nom du tag (`v1.2.0`) ; SemVer n'est pas imposé : un scénario peut montrer un refus."""
    target: str = "HEAD"
    """Commit visé : révision ou `@alias` d'un commit ou d'une ref."""
    message: str = ""
    """Message du tag annoté ; vide : « Version <nom> »."""
    annotated: bool = True
    author: Literal["learner", "colleague", "agent"] = "learner"
    push: bool = False
    """Vrai : le tag est poussé vers `origin` (création seulement : un tag publié ne bouge plus)."""

    reference_fields: ClassVar[tuple[str, ...]] = ("target",)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not _TAG.match(value) or ".." in value or value.endswith((".", ".lock")):
            raise ValueError(f"nom de tag invalide : « {value} »")
        return value

    @field_validator("target")
    @classmethod
    def _target(cls, value: str) -> str:
        return check_revision(value)


def apply(args: Args, ctx: SetupContext) -> str:
    repo = ctx.layout.repo
    target = ctx.revision(args.target)
    argv = ["tag"]
    if args.annotated:
        argv += ["-a", "-m", to_lf(args.message or f"Version {args.name}")]
    argv += [args.name, target]
    ctx.git.internal(*argv, cwd=repo, extra_env=ctx.identity_env(args.author, ctx.next_date()))
    if args.push:
        ref = f"refs/tags/{args.name}"
        ctx.git.internal("push", "-q", "--no-verify", "origin", f"{ref}:{ref}", cwd=repo)
    return element_id("tag", args.name)
