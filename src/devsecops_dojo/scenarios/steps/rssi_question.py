"""Question du RSSI : une réponse choisie et sa preuve désignée dans les vues, en un seul essai.

L'étape a deux cases (FR-34, UX-DR27) : « Réponse » (`choices`, des propositions dont une seule
est juste) et « Preuve » (`proof`, une désignation avec son ensemble de bonnes réponses et son
élément principal). Elle porte la barrière dont elle parle (`barrier_id` de
`content/barriers.yaml`, vérifié par le lint de contenu). Le serveur corrige les deux cases à la
réception de `answer_submit{slots, choice_id, step_id}` (`engine/designation.py`) : la question
n'est réussie que si la réponse est juste ET la preuve dans l'ensemble déclaré. L'étape se ferme
à cette première réponse, juste ou fausse (AD-7, AD-14, AD-17).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from devsecops_dojo.contracts import RepoState, parse_element_id
from devsecops_dojo.scenarios.steps._base import SNAKE_PATTERN, StepArgs, StepContext, Verdict
from devsecops_dojo.scenarios.steps.designate import ANSWER_INTENT, ANSWER_KEY, Slot, _ref_is_valid

KEBAB_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
PROOF_KINDS = ("output", "outline", "check", "review", "sbom", "tag", "commit")
"""Types désignables d'une preuve (UX « Preuve RSSI ») : sortie d'outil (bloc ou ligne), check,
entrée du journal de revue, ligne du SBOM, tag, et commit (par SHA) si la preuve en est un."""
PROOF_SLOT_ID = "proof"
PROOF_LABEL = "Preuve"
ANSWER_LABEL = "Réponse"


class AnswerChoice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    choice_id: str = Field(pattern=SNAKE_PATTERN)
    answer_text: str = Field(min_length=1, max_length=500)
    """Proposition affichée (« Le hook pre-commit gitleaks, puis le check gitleaks de la PR »)."""
    correct: bool = False


class Proof(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    answers: list[str] = Field(min_length=1)
    """Bonnes preuves : `@alias` du setup ou `element_id` littéraux (`tag:v1.0.0`, `review:1:1`)."""
    primary: str
    """Preuve principale, dans `answers` : celle qui porte « ✓ Attendu » à la correction."""

    @model_validator(mode="after")
    def _coherent(self) -> Proof:
        bad = [a for a in self.answers if not _ref_is_valid(a)]
        if bad:
            raise ValueError(f"preuve(s) invalide(s) : {', '.join(bad)} (@alias ou element_id)")
        if len(set(self.answers)) != len(self.answers):
            raise ValueError("preuve en double dans `answers`")
        if self.primary not in self.answers:
            raise ValueError("`primary` doit figurer dans `answers`")
        return self


class Args(StepArgs):
    type: Literal["rssi_question"]
    barrier_id: str = Field(pattern=KEBAB_PATTERN)
    """Barrière dont parle la question : un identifiant de `content/barriers.yaml`."""
    question_text: str = Field(min_length=1)
    choices: list[AnswerChoice] = Field(min_length=2)
    accept: list[str] = Field(min_length=1)
    """Types d'`element_id` désignables comme preuve, parmi `PROOF_KINDS`."""
    proof: Proof

    @model_validator(mode="after")
    def _coherent(self) -> Args:
        ids = [c.choice_id for c in self.choices]
        if len(set(ids)) != len(ids):
            raise ValueError("choice_id en double dans les propositions")
        if sum(c.correct for c in self.choices) != 1:
            raise ValueError("une question du RSSI a exactement une bonne réponse")
        refused = [k for k in self.accept if k not in PROOF_KINDS]
        if refused:
            raise ValueError(
                f"type(s) non désignable(s) comme preuve : {', '.join(refused)} "
                f"(acceptés : {', '.join(PROOF_KINDS)})"
            )
        if len(set(self.accept)) != len(self.accept):
            raise ValueError("type en double dans `accept`")
        for value in self.proof.answers:
            if not value.startswith("@") and parse_element_id(value)[0] not in self.accept:
                raise ValueError(f"« {value} » n'est pas d'un type accepté")
        return self

    @property
    def slots(self) -> tuple[Slot, ...]:
        """La case « Preuve », au format des cases de désignation (correction partagée)."""
        return (
            Slot(
                slot_id=PROOF_SLOT_ID,
                label_text=PROOF_LABEL,
                answers=list(self.proof.answers),
                primary=self.proof.primary,
            ),
        )


def panel(step: Args) -> dict[str, Any]:
    """Les deux cases au panneau : propositions et types acceptés ; jamais la bonne réponse,
    ni l'ensemble des preuves, ni la barrière visée (AD-2)."""
    return {
        "designate": {
            "question_text": step.question_text,
            "accept": list(step.accept),
            "slots": [{"slot_id": PROOF_SLOT_ID, "label_text": PROOF_LABEL}],
        },
        "rssi": {
            "answer_label_text": ANSWER_LABEL,
            "choices": [
                {"choice_id": c.choice_id, "answer_text": c.answer_text} for c in step.choices
            ],
        },
    }


def check(state: RepoState | None, ctx: StepContext) -> Verdict:
    """Close par la première réponse corrigée (opération `answer_submit`), juste ou fausse."""
    if ctx.intent == ANSWER_INTENT and ctx.data.get(ANSWER_KEY) == ctx.step.step_id:
        return Verdict(status="passed")
    return Verdict(status="pending")
