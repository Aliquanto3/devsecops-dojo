"""Déclare la réaction du collègue simulé à une PR (ouverture, checks au vert) ou à une demande
d'approbation de livraison."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from devsecops_dojo import github_sim
from devsecops_dojo.contracts import element_id
from devsecops_dojo.contracts.github import HeadFile, ReactionReview, ReactionTrigger
from devsecops_dojo.scenarios.context import PERSONAS
from devsecops_dojo.scenarios.ops._base import OpArgs, check_branch
from devsecops_dojo.scenarios.ops._origin import origin_branch

if TYPE_CHECKING:
    from devsecops_dojo.scenarios.context import SetupContext


class Args(OpArgs):
    op: Literal["colleague_reaction"]
    trigger: ReactionTrigger
    """`pr_opened` : à l'ouverture de la PR ; `checks_green` : quand tous ses checks obligatoires
    sont `success`, sans action de l'apprenant ; `delivery_approval_requested` : quand l'apprenant
    clique « Demander l'approbation » (une fois par version) ; les revues y sont `approved` ou
    `changes_requested`, avec leur commentaire, et l'auteur par défaut est le responsable de
    livraison."""
    reviews: list[ReactionReview] = Field(min_length=1)
    """Revues publiées dans cet ordre (« commentaire, puis approbation »)."""
    author: Literal["colleague", "agent", "reviewer", "release_manager"] | None = None
    """`reviewer` : un second relecteur humain, distinct du collègue (deux approbations) ;
    `release_manager` : le responsable de livraison. Par défaut `colleague`, ou
    `release_manager` pour `delivery_approval_requested`."""
    head: str | None = None
    """Ne réagit qu'aux PR de cette branche de tête : nom ou `@alias` ; sinon à toute PR."""

    when_files: list[HeadFile] = Field(default_factory=list)
    """Le relecteur lit ces fichiers au commit de tête : condition non remplie, il publie
    `otherwise` (par exemple une demande de changements) au lieu de `reviews`."""
    otherwise: list[ReactionReview] = Field(default_factory=list)

    reference_fields: ClassVar[tuple[str, ...]] = ("head",)

    @model_validator(mode="after")
    def _delivery(self) -> Args:
        if self.trigger != "delivery_approval_requested":
            return self
        if self.head is not None or self.when_files or self.otherwise:
            raise ValueError(
                "une réaction à une demande d'approbation n'a ni `head`, ni `when_files`, "
                "ni `otherwise`"
            )
        if any(review.state == "commented" for review in self.reviews):
            raise ValueError("une approbation de livraison est `approved` ou `changes_requested`")
        return self

    @field_validator("head")
    @classmethod
    def _head(cls, value: str | None) -> str | None:
        return None if value is None else check_branch(value)


def apply(args: Args, ctx: SetupContext) -> str:
    head = None if args.head is None else origin_branch(ctx, args.head)
    delivery = args.trigger == "delivery_approval_requested"
    author = args.author or ("release_manager" if delivery else "colleague")
    github_sim.add_reaction(
        ctx.layout,
        args.trigger,
        PERSONAS[author].name,
        args.reviews,
        head=head,
        when_files=args.when_files,
        otherwise=args.otherwise,
    )
    return element_id("ref", f"refs/remotes/origin/{head or 'main'}")
