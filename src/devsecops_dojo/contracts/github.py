"""Schéma de `github.json` : le GitHub simulé d'un espace (AD-8, AD-20, AD-21), `schema_version` 2.

Le modèle de PR est complet dès v0.1 : checks liés à `head_sha`/`base_sha`, revues et
approbations, approbations requises, règles de protection de la base, `mergeable` et raisons
de blocage. Seul `github_sim` écrit ce fichier ; `hooks` et `projections` le lisent.
Les ajouts suivent la règle d'AD-17 : en ajout seulement, avec migration numérotée. La version 2
ajoute `deliveries` (AD-21) : versions construites, environnements, approbations.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from devsecops_dojo.contracts import element_id

GITHUB_SCHEMA_VERSION = 2

SHA_PATTERN = r"^[0-9a-f]{40}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
JOB_ID_PATTERN = r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$"

CheckState = Literal["queued", "running", "success", "failure", "error"]
PrState = Literal["open", "merged", "closed"]
ReviewState = Literal["approved", "changes_requested", "commented"]
BlockKind = Literal["check", "approvals", "conflict", "head_missing"]
ReactionTrigger = Literal[
    "pr_opened", "checks_green", "review_requested", "delivery_approval_requested"
]
"""Événements qui déclenchent une réaction du collègue simulé (AD-8, AD-21) : l'ouverture
de la PR, le passage au vert de tous ses checks obligatoires, la demande de revue, et la
demande d'approbation d'une livraison (`delivery_approval_requested`, une fois par tag)."""


_NUM = r"(?:0|[1-9][0-9]*)"
_IDENT = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
_SEMVER = re.compile(
    rf"v?({_NUM})\.({_NUM})\.({_NUM})(?:-{_IDENT}(?:\.{_IDENT})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def is_semver(name: str) -> bool:
    """Nom conforme à SemVer 2.0 (MAJEUR.MINEUR.CORRECTIF, pré-release et build admis), avec le
    préfixe `v` d'usage pour un tag. `v1.2`, `1.2.0-` ou `release` ne le sont pas."""
    return _SEMVER.fullmatch(name) is not None


def semver_key(name: str) -> tuple[int, int, int, int] | None:
    """Clé de tri d'un tag SemVer (une pré-version passe avant sa version) ; `None` sinon."""
    found = _SEMVER.fullmatch(name)
    if found is None:
        return None
    major, minor, patch = (int(part) for part in found.groups())
    release = 0 if "-" in name.split("+", 1)[0] else 1
    return major, minor, patch, release


def next_patch(tag: str) -> str | None:
    """Version suivante d'un tag SemVer publié : le correctif + 1 (`v1.2.0` -> `v1.2.1`)."""
    found = _SEMVER.fullmatch(tag)
    if found is None:
        return None
    major, minor, patch = (int(part) for part in found.groups())
    prefix = "v" if tag.startswith("v") else ""
    return f"{prefix}{major}.{minor}.{patch + 1}"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(_Model):
    """Constat structuré d'un check, tiré de la sortie machine de l'outil (AD-10)."""

    rule_id: str = ""
    severity: str = ""
    message_text: str = ""
    path: str | None = None
    """Chemin posix relatif à la racine du dépôt."""
    line: int | None = Field(default=None, ge=1)


class SbomVuln(_Model):
    """Vulnérabilité d'un composant du SBOM : identifiant OSV (`PYSEC-…`, `GHSA-…`)."""

    vuln_id: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    fix_versions: list[str] = Field(default_factory=list)


class SbomComponent(_Model):
    """Composant du SBOM CycloneDX d'un check pip-audit (AD-11) : nom, version, licence si le
    document en porte une, vulnérabilités que pip-audit y a rattachées."""

    name: str = Field(min_length=1)
    version: str = ""
    licenses: list[str] = Field(default_factory=list)
    vulns: list[SbomVuln] = Field(default_factory=list)
    line: int | None = Field(default=None, ge=1)
    """Ligne du fichier d'exigences épinglé qui déclare le composant, si elle est connue."""

    def element(self) -> str:
        return element_id("sbom", f"{self.name}@{self.version}")


class Check(_Model):
    """Check d'une PR, lié à la paire `(head_sha, base_sha)` pour laquelle il a été calculé."""

    job_id: str = Field(pattern=JOB_ID_PATTERN)
    head_sha: str = Field(pattern=SHA_PATTERN)
    base_sha: str = Field(pattern=SHA_PATTERN)
    state: CheckState = "queued"
    required: bool = False
    output: str = ""
    """Sortie humaine de l'outil, verbatim (hors empreinte)."""
    findings: list[Finding] = Field(default_factory=list)
    sbom: list[SbomComponent] = Field(default_factory=list)
    """SBOM lu dans l'exécution CycloneDX du job pip-audit (hors empreinte, AD-11)."""
    duration_ms: int | None = Field(default=None, ge=0)
    """Durée du job (hors empreinte)."""
    updated_at: str | None = None
    """Horodatage ISO 8601 du dernier changement d'état (hors empreinte)."""

    def element(self, number: int) -> str:
        return element_id("check", str(number), self.job_id, self.head_sha)


class Review(_Model):
    """Revue d'une PR (le collègue simulé, AD-8), numérotée à partir de 1 dans sa PR."""

    review_id: int = Field(ge=1)
    author: str = Field(min_length=1)
    """Nom affiché de l'auteur de la revue."""
    state: ReviewState
    body_text: str = ""
    commit_sha: str = Field(pattern=SHA_PATTERN)
    """`head_sha` de la PR au moment de la revue."""
    created_at: str | None = None
    """Horodatage ISO 8601 de la revue ; `None` si le scénario l'a déclarée à l'ouverture
    (hors empreinte)."""

    def element(self, number: int) -> str:
        return element_id("review", str(number), str(self.review_id))


class BranchProtection(_Model):
    """Règles de protection d'une branche de `origin` (lues aussi par le hook `pre-receive`)."""

    branch: str = Field(min_length=1)
    required_approvals: int = Field(default=0, ge=0)
    required_checks: list[str] = Field(default_factory=list)
    """`job_id` des checks obligatoires pour merger vers cette branche."""
    block_direct_push: bool = True
    """Vrai : un push direct sur la branche est refusé (`pre-receive`, story 3.5)."""
    dismiss_stale_reviews: bool = False
    """Vrai : seules les revues du `head_sha` courant comptent (faux par défaut, comme GitHub)."""


class ReactionReview(_Model):
    """Une revue que la réaction publie, dans l'ordre où elle est déclarée."""

    state: ReviewState
    body_text: str = ""


class HeadFile(_Model):
    """Condition sur un fichier du commit de tête d'une PR : il existe et ne nomme aucun des
    identifiants interdits (mot entier). Lue par le relecteur humain d'une réaction et par
    l'étape `pr_state` (`head_files`) : le geste enseigné, pas seulement un check vert."""

    path: str = Field(min_length=1)
    """Chemin posix relatif à la racine du dépôt."""
    forbidden_names: list[str] = Field(default_factory=list)
    """Identifiants que le fichier ne doit plus contenir (`eval`, `getattr`…)."""


class Firing(_Model):
    """Une PR (et son `head_sha` au moment du déclenchement) pour laquelle la réaction a joué."""

    number: int = Field(ge=1)
    head_sha: str = Field(pattern=SHA_PATTERN)


class Reaction(_Model):
    """Réaction déclarée par le scénario : à un événement de PR, le collègue publie ses revues.

    `pr_opened` joue une fois par PR ; `checks_green` joue une fois par `head_sha` (un nouveau
    push la réarme) ; `review_requested` joue quand l'apprenant demande la revue (checks
    obligatoires verts), une fois par `head_sha`."""

    reaction_id: int = Field(ge=1)
    trigger: ReactionTrigger
    author: str = Field(min_length=1)
    """Nom affiché de l'auteur des revues."""
    head: str | None = None
    """Branche de tête des PR concernées ; `None` : toutes."""
    reviews: list[ReactionReview] = Field(min_length=1)
    when_files: list[HeadFile] = Field(default_factory=list)
    """Le relecteur lit ces fichiers au commit de tête : s'ils ne remplissent pas la condition,
    il publie `otherwise` à la place de `reviews` (ou rien, et la réaction attend)."""
    otherwise: list[ReactionReview] = Field(default_factory=list)
    fired: list[Firing] = Field(default_factory=list)


class BlockReason(_Model):
    """Raison pour laquelle une PR n'est pas mergeable, calculée par `github_sim`."""

    kind: BlockKind
    text: str
    element_id: str


class PullRequest(_Model):
    """PR du GitHub simulé, numérotée à partir de 1 par espace."""

    number: int = Field(ge=1)
    title_text: str = ""
    head: str = Field(min_length=1)
    """Branche de tête (nom court, sur `origin`)."""
    base: str = Field(min_length=1)
    """Branche de base (nom court, sur `origin`)."""
    state: PrState = "open"
    head_sha: str = Field(pattern=SHA_PATTERN)
    base_sha: str = Field(pattern=SHA_PATTERN)
    checks: list[Check] = Field(default_factory=list)
    reviews: list[Review] = Field(default_factory=list)
    approvals: int = Field(default=0, ge=0)
    """Approbations comptées au dernier calcul (`count_approvals`)."""
    required_approvals: int = Field(default=0, ge=0)
    """Approbations requises : celles de la protection de la base."""
    protection: BranchProtection | None = None
    """Règles de protection de la base au dernier calcul ; `None` : base non protégée."""
    mergeable: bool = False
    blocking_reasons: list[BlockReason] = Field(default_factory=list)
    merge_sha: str | None = Field(default=None, pattern=SHA_PATTERN)

    @property
    def element(self) -> str:
        return element_id("pr", str(self.number))

    def count_approvals(self, *, head_sha: str | None = None) -> int:
        """Auteurs distincts dont la dernière revue décisive est une approbation.

        `head_sha` donné : seules les revues faites sur ce commit comptent."""
        last: dict[str, str] = {}
        for review in sorted(self.reviews, key=lambda r: r.review_id):
            if head_sha is not None and review.commit_sha != head_sha:
                continue
            if review.state != "commented":
                last[review.author] = review.state
        return sum(1 for state in last.values() if state == "approved")


# --- Livraison (AD-21) -------------------------------------------------------------------------

BuildState = Literal["running", "success", "failure", "error"]
ProbeState = Literal["success", "failure", "error"]
DeliveryAction = Literal["requested", "approved", "changes_requested"]
EnvAction = Literal["deploy", "promote", "rollback"]
EnvName = Literal["staging", "prod"]


class Build(_Model):
    """Build d'une version taguée (`uv build --wheel --offline`), sortie gardée verbatim."""

    state: BuildState = "running"
    output: str = ""
    """Sortie de l'outil, verbatim (hors empreinte)."""
    exit_code: int | None = None


class Artifact(_Model):
    """Roue construite, copiée par `github_sim` dans `artifacts/<tag>/`."""

    path: str = Field(min_length=1)
    """Chemin posix relatif à la racine de l'espace : `artifacts/v1.2.0/<roue>`."""
    file_name: str = Field(min_length=1)
    sha256: str = Field(pattern=SHA256_PATTERN)
    """Empreinte de la roue (hors empreinte de l'espace)."""


class DeliveryReview(_Model):
    """Entrée du journal d'approbation d'une version (10.3)."""

    n: int = Field(ge=1)
    author: str = Field(min_length=1)
    action: DeliveryAction
    body: str = ""
    at: str | None = None
    """Horodatage ISO 8601 (hors empreinte)."""


class Release(_Model):
    """Une version taguée dont le build a été demandé."""

    tag: str = Field(min_length=1)
    commit_sha: str = Field(pattern=SHA_PATTERN)
    project_version: str = Field(min_length=1)
    build: Build = Field(default_factory=Build)
    artifact: Artifact | None = None
    reviews: list[DeliveryReview] = Field(default_factory=list)

    @property
    def element(self) -> str:
        return element_id("artifact", self.tag)

    def approvals(self) -> int:
        """Auteurs distincts dont la dernière décision est une approbation (une demande ne
        décide rien) : une approbation vaut pour ce tag seulement."""
        last: dict[str, str] = {}
        for review in sorted(self.reviews, key=lambda r: r.n):
            if review.action != "requested":
                last[review.author] = review.action
        return sum(1 for action in last.values() if action == "approved")

    def approval_requested(self) -> bool:
        """L'apprenant a déjà demandé l'approbation de cette version."""
        return any(r.action == "requested" for r in self.reviews)


class EnvHistoryEntry(_Model):
    """Une version servie par un environnement (la plus récente en dernier)."""

    tag: str = Field(min_length=1)
    action: EnvAction
    retired: bool = False
    at: str | None = None
    """Horodatage ISO 8601 (hors empreinte)."""


class Probe(_Model):
    """Dernière sonde d'un environnement (AD-21, 10.3)."""

    tag: str = Field(min_length=1)
    state: ProbeState
    output: str = ""
    """Sortie de la sonde, verbatim (hors empreinte)."""
    duration_ms: int | None = Field(default=None, ge=0)
    """Durée de la sonde (hors empreinte)."""


class DeliveryEnvironment(_Model):
    """Un environnement simulé : la version servie, son historique, sa dernière sonde."""

    serving: str | None = None
    history: list[EnvHistoryEntry] = Field(default_factory=list)
    probe: Probe | None = None


class Environments(_Model):
    staging: DeliveryEnvironment = Field(default_factory=DeliveryEnvironment)
    prod: DeliveryEnvironment = Field(default_factory=DeliveryEnvironment)


class Deliveries(_Model):
    """`deliveries` de `github.json` (AD-21) : versions et environnements, par `github_sim`."""

    approvals_required: int = Field(default=1, ge=0)
    releases: list[Release] = Field(default_factory=list)
    environments: Environments = Field(default_factory=Environments)

    def release(self, tag: str) -> Release | None:
        return next((r for r in self.releases if r.tag == tag), None)

    def environment(self, name: EnvName) -> DeliveryEnvironment:
        return self.environments.staging if name == "staging" else self.environments.prod


class PromotionReason(_Model):
    """Raison pour laquelle la promotion est bloquée (comme `BlockReason`, AD-8)."""

    text: str
    """Texte affiché : « Approbation de livraison : 0 sur 1. »."""
    element_id: str
    """L'élément en cause : `env:staging`, `env:prod` ou `artifact:<tag>`."""
    refusal_text: str
    """Fin de la phrase de refus : « approbation de livraison 0 sur 1. »."""


class Promotion(_Model):
    """Promotion de la version de staging vers la prod simulée, calculée par `github_sim`
    (jamais écrite : elle se déduit des versions, des approbations et des sondes)."""

    tag: str | None = None
    """Version que staging sert ; `None` : staging ne sert rien."""
    mergeable: bool = False
    reasons: list[PromotionReason] = Field(default_factory=list)
    approvals: int = Field(default=0, ge=0)
    required: int = Field(default=1, ge=0)

    @property
    def refusal(self) -> str:
        """Refus de la promotion, annoncé tel quel par l'intention."""
        causes = " ; ".join(r.refusal_text.removesuffix(".") for r in self.reasons)
        return f"Promotion refusée par le GitHub simulé : {causes}."


class Rollback(_Model):
    """Rollback de la prod simulée vers la version servie avant l'actuelle, calculé par
    `github_sim` (jamais écrit : il se déduit de l'historique, comme `Promotion`)."""

    env: EnvName = "prod"
    serving: str = ""
    """Version que la prod simulée sert ; vide : aucune."""
    target: str = ""
    """Version précédente, cible du rollback ; vide : aucune."""
    can_rollback: bool = False
    reason_text: str = ""
    """Pourquoi le rollback est refusé (vide si `can_rollback`)."""


class GithubState(_Model):
    """Contenu de `github.json`."""

    schema_version: Literal[2] = GITHUB_SCHEMA_VERSION
    next_number: int = Field(default=1, ge=1)
    """Numéro de la prochaine PR : jamais réutilisé dans l'espace."""
    protections: list[BranchProtection] = Field(default_factory=list)
    pulls: list[PullRequest] = Field(default_factory=list)
    reactions: list[Reaction] = Field(default_factory=list)
    """Réactions du collègue simulé, dans l'ordre de déclaration (ordre de jeu)."""
    deliveries: Deliveries = Field(default_factory=Deliveries)
    """Livraison (AD-21, version 2)."""

    def protection(self, branch: str) -> BranchProtection | None:
        return next((p for p in self.protections if p.branch == branch), None)

    def pull(self, number: int) -> PullRequest | None:
        return next((p for p in self.pulls if p.number == number), None)
