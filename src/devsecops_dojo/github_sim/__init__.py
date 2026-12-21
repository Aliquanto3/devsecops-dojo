"""GitHub simulé d'un espace : seul écrivain de `github.json` (AD-5, AD-8, AD-20).

`github.json` n'est écrit qu'ici, par écriture atomique (`wsfs.write_json`), depuis une
opération de la file de l'espace (le setup passe lui-même par la file, AD-1). Chaque écriture
part d'une lecture, applique la modification, puis recalcule toutes les PR ouvertes contre
les refs courantes de `origin.git` (`refresh`) : quand `head_sha` ou `base_sha` d'une PR
change, ses checks repassent à `queued` dans la même écriture, et `mergeable` et les raisons
de blocage sont recalculés.

Une PR est mergeable si chaque check obligatoire est `success` pour ses `head_sha` et
`base_sha` courants, si les approbations requises sont atteintes et s'il n'y a pas de conflit
(`git merge-tree --write-tree`, sans worktree).

Livraison (AD-21) : `github_sim` décide si un tag de `origin` peut être construit
(`build_candidate`), puis écrit la version (`start_build`, `record_build`) et copie la roue
dans `artifacts/<tag>/`, qu'il est seul à écrire.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from devsecops_dojo import gitio, wsfs
from devsecops_dojo.contracts import AppError, element_id
from devsecops_dojo.contracts.github import (
    GITHUB_SCHEMA_VERSION,
    Artifact,
    BlockReason,
    BranchProtection,
    Build,
    BuildState,
    Check,
    CheckState,
    Deliveries,
    DeliveryAction,
    DeliveryEnvironment,
    DeliveryReview,
    EnvAction,
    EnvHistoryEntry,
    EnvName,
    Finding,
    Firing,
    GithubState,
    HeadFile,
    Probe,
    ProbeState,
    Promotion,
    PromotionReason,
    PullRequest,
    Reaction,
    ReactionReview,
    ReactionTrigger,
    Release,
    Review,
    ReviewState,
    Rollback,
    SbomComponent,
    is_semver,
    next_patch,
)
from devsecops_dojo.contracts.migrations import (
    FutureSchemaVersionError,
    Migration,
    SchemaVersionError,
    migrate,
)
from devsecops_dojo.gitio import Git, GitError
from devsecops_dojo.wsfs import Layout

DEFAULT_DELIVERIES: dict[str, Any] = Deliveries().model_dump(mode="json")
"""`deliveries` d'un espace sans livraison : aucune version, deux environnements vides."""


def _migrate_1_to_2(data: dict[str, Any]) -> dict[str, Any]:
    """1 → 2 (AD-21) : ajoute `deliveries` à sa valeur par défaut, sans rien retirer."""
    return {**data, "deliveries": json.loads(json.dumps(DEFAULT_DELIVERIES))}


MIGRATIONS: dict[int, Migration] = {1: _migrate_1_to_2}
"""`MIGRATIONS[n]` fait passer un `github.json` de la version `n` à `n + 1` (en ajout seulement)."""

FINGERPRINT_EXCLUDED_CHECK_FIELDS = frozenset({"output", "duration_ms", "updated_at", "sbom"})
"""Champs d'un check exclus de l'empreinte (AD-6) : sortie, durée, horodatage, SBOM."""
FINGERPRINT_EXCLUDED_REVIEW_FIELDS = frozenset({"created_at"})
"""Champs d'une revue exclus de l'empreinte : l'heure (celle d'une réaction est réelle)."""


def now_iso() -> str:
    """Heure courante en ISO 8601 à la milliseconde (UTC) ; les tests la remplacent."""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


STATE_TEXT: dict[str, str] = {
    "queued": "est en attente",
    "running": "est en cours",
    "failure": "a échoué",
    "error": "s'est terminé en erreur",
}


class GithubSimError(AppError):
    """Le GitHub simulé refuse ou ne peut pas lire son état."""


class StaleCheck(GithubSimError):
    """Résultat d'un check calculé pour des SHA qui ne sont plus ceux de la PR (AD-10)."""


@dataclass(frozen=True)
class DeclaredCheck:
    """Check déclaré à l'ouverture d'une PR (scénario de test, station) : lié aux SHA courants."""

    job_id: str
    state: CheckState = "queued"
    required: bool = False
    output: str = ""
    findings: tuple[Finding, ...] = ()


@dataclass(frozen=True)
class DeclaredReview:
    """Revue déclarée par le scénario : liée au `head_sha` courant de la PR."""

    author: str
    state: ReviewState
    body_text: str = ""


@dataclass
class RefreshResult:
    """Résultat d'un recalcul : l'état écrit et les PR touchées."""

    state: GithubState
    sha_changed: list[int] = field(default_factory=list)
    """PR dont `head_sha` ou `base_sha` a changé (checks remis à `queued` : un run est à
    demander au pipeline simulé)."""
    updated: list[int] = field(default_factory=list)
    """PR dont le contenu a changé (`pr_updated` à émettre)."""


# --- Lecture, migrations, écriture -------------------------------------------------------


def _read_raw(layout: Layout) -> dict[str, Any] | None:
    path = layout.github_json
    if not path.is_file():
        return None
    try:
        data = json.loads(wsfs.read_bytes_retrying(path).decode("utf-8"))
    except OSError, UnicodeDecodeError, json.JSONDecodeError:
        raise GithubSimError(
            "L'état du GitHub simulé de cet espace (github.json) est illisible.",
            "Recommencez le scénario pour reconstruire l'espace.",
        ) from None
    try:
        return migrate(data, GITHUB_SCHEMA_VERSION, MIGRATIONS)
    except SchemaVersionError:
        raise GithubSimError(
            "L'état du GitHub simulé de cet espace (github.json) n'a pas de version valide.",
            "Recommencez le scénario pour reconstruire l'espace.",
        ) from None
    except FutureSchemaVersionError:
        raise GithubSimError(
            "L'état du GitHub simulé de cet espace vient d'une version plus récente de "
            "DevSecOps Dojo ; son fichier (github.json) n'a pas été modifié.",
            "Mettez DevSecOps Dojo à jour pour rouvrir cet espace.",
        ) from None


def load(layout: Layout) -> GithubState:
    """État du GitHub simulé (fichier absent : état vide), mis à la version courante en mémoire."""
    data = _read_raw(layout)
    if data is None:
        return GithubState()
    try:
        return GithubState.model_validate(data)
    except ValidationError:
        raise GithubSimError(
            "L'état du GitHub simulé de cet espace (github.json) est invalide.",
            "Recommencez le scénario pour reconstruire l'espace.",
        ) from None


def _save(layout: Layout, state: GithubState) -> None:
    wsfs.write_json(layout.github_json, state.model_dump(mode="json"))


def init(layout: Layout) -> GithubState:
    """Crée un `github.json` vide (`schema_version`, aucune PR) s'il n'existe pas."""
    if layout.github_json.is_file():
        return load(layout)
    state = GithubState()
    _save(layout, state)
    return state


FINGERPRINT_SCHEMA_VERSION = 1
"""`schema_version` lue par l'empreinte, quelle que soit la version du fichier : un espace
migré (AD-20, AD-21) garde l'empreinte qu'il avait avant la mise à jour."""


def _canonical_deliveries(deliveries: dict[str, Any]) -> dict[str, Any]:
    """`deliveries` sans sorties de build et de sonde, durées, heures ni sha256 de roue."""
    for release in deliveries["releases"]:
        release["build"].pop("output", None)
        if release["artifact"] is not None:
            release["artifact"].pop("sha256", None)
        for review in release["reviews"]:
            review.pop("at", None)
    for environment in deliveries["environments"].values():
        for entry in environment["history"]:
            entry.pop("at", None)
        if environment["probe"] is not None:
            environment["probe"].pop("output", None)
            environment["probe"].pop("duration_ms", None)
    return deliveries


def canonical_digest(layout: Layout) -> str | None:
    """sha256 de la sérialisation canonique de `github.json` pour l'empreinte (AD-6) :
    JSON trié, sans `checks[].output`, durées ni horodatages. Fichier absent : `None`.

    `schema_version` est ignorée et un `deliveries` égal à sa valeur par défaut est omis
    (AD-21) : un `github.json` migré de la version 1 garde son empreinte."""
    if _read_raw(layout) is None:
        return None
    data = load(layout).model_dump(mode="json")
    data["schema_version"] = FINGERPRINT_SCHEMA_VERSION
    deliveries = data.pop("deliveries")
    if deliveries != DEFAULT_DELIVERIES:
        data["deliveries"] = _canonical_deliveries(deliveries)
    for pull in data["pulls"]:
        for check in pull["checks"]:
            for name in FINGERPRINT_EXCLUDED_CHECK_FIELDS:
                check.pop(name, None)
        for review in pull["reviews"]:
            for name in FINGERPRINT_EXCLUDED_REVIEW_FIELDS:
                review.pop(name, None)
    if not data["reactions"]:
        del data["reactions"]  # sans réaction, l'empreinte reste celle d'avant la 3.4
    for reaction in data.get("reactions", []):
        for name in ("when_files", "otherwise"):  # vides : l'empreinte d'avant la 8.5
            if not reaction[name]:
                del reaction[name]
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- Lectures de origin.git ----------------------------------------------------------------


def origin_branches(git: Git, layout: Layout) -> dict[str, str]:
    """Branches de `origin.git` : nom court -> SHA."""
    prefix = "refs/heads/"
    return {
        name.removeprefix(prefix): target
        for name, target in gitio.refs(git, layout.origin)
        if name.startswith(prefix)
    }


def has_conflict(git: Git, layout: Layout, base_sha: str, head_sha: str) -> bool:
    """Vrai si merger `head_sha` dans `base_sha` donne un conflit (`merge-tree --write-tree`,
    sans worktree ni écriture de ref). Des historiques sans ancêtre commun comptent comme
    un conflit."""
    args = ("merge-tree", "--write-tree", "--no-messages", base_sha, head_sha)
    result = git.run(*args, cwd=layout.origin)
    if result.returncode == 0:
        return False
    if result.returncode == 1 or "unrelated histories" in result.stderr:
        return True
    raise GitError(args, result)


# --- Calcul de mergeable --------------------------------------------------------------------


ConflictProbe = Callable[[str, str], bool | None]
"""`(base_sha, head_sha) -> conflit ?` ; `None` : fusion impossible à calculer."""


def head_files_ok(git: Git, layout: Layout, sha: str, files: Iterable[HeadFile]) -> bool:
    """Vrai si chaque fichier existe au commit `sha` de `origin.git` et ne nomme aucun de ses
    identifiants interdits (mot entier, commentaires compris). Fichier absent ou illisible :
    faux. Critère textuel, donc contournable par un code assez tordu : il rend visible le geste
    enseigné, la relecture humaine reste la dernière barrière."""
    for item in files:
        shown = git.run("show", f"{sha}:{item.path}", cwd=layout.origin)
        if shown.returncode != 0:
            return False
        for name in item.forbidden_names:
            if re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", shown.stdout):
                return False
    return True


FilesProbe = Callable[[str, list[HeadFile]], bool]
"""`(head_sha, fichiers) -> condition remplie ?` : lecture de `origin.git` par `_commit`."""


def _requeue(check: Check, head_sha: str, base_sha: str) -> Check:
    return check.model_copy(
        update={
            "head_sha": head_sha,
            "base_sha": base_sha,
            "state": "queued",
            "output": "",
            "findings": [],
            "duration_ms": None,
            "updated_at": None,
        }
    )


def _check_reason(pr: PullRequest, check: Check) -> BlockReason | None:
    if check.state == "success" and (check.head_sha, check.base_sha) == (
        pr.head_sha,
        pr.base_sha,
    ):
        return None
    if check.state == "success":
        text = (
            f"Le check obligatoire « {check.job_id} » a réussi sur un ancien commit : "
            "il doit repasser sur le commit courant de la PR."
        )
    else:
        text = f"Le check obligatoire « {check.job_id} » {STATE_TEXT[check.state]}."
    return BlockReason(kind="check", text=text, element_id=check.element(pr.number))


def evaluate(
    pr: PullRequest,
    protection: BranchProtection | None,
    branches: dict[str, str],
    conflict: ConflictProbe,
) -> tuple[PullRequest, bool]:
    """Recalcule une PR ouverte contre les branches de `origin`.

    Rend la PR mise à jour et un drapeau vrai si `head_sha` ou `base_sha` a changé (ses
    checks sont alors remis à `queued`)."""
    if pr.state != "open":
        return pr, False
    required_checks = list(protection.required_checks) if protection else []
    checks = [
        c.model_copy(update={"required": c.required or c.job_id in required_checks})
        for c in pr.checks
    ]
    head_sha = branches.get(pr.head)
    base_sha = branches.get(pr.base)
    update: dict[str, Any] = {
        "protection": protection,
        "required_approvals": protection.required_approvals if protection else 0,
    }
    if head_sha is None or base_sha is None:
        missing = pr.head if head_sha is None else pr.base
        reason = BlockReason(
            kind="head_missing",
            text=(
                f"La branche « {missing} » n'existe pas sur origin : le GitHub simulé ne peut "
                "pas calculer cette PR."
            ),
            element_id=element_id("ref", f"refs/remotes/origin/{missing}"),
        )
        update |= {"checks": checks, "mergeable": False, "blocking_reasons": [reason]}
        return pr.model_copy(update=update), False
    sha_changed = (head_sha, base_sha) != (pr.head_sha, pr.base_sha)
    if sha_changed:
        checks = [_requeue(c, head_sha, base_sha) for c in checks]
    known = {c.job_id for c in checks}
    checks += [
        Check(job_id=job, head_sha=head_sha, base_sha=base_sha, required=True)
        for job in required_checks
        if job not in known
    ]
    current = pr.model_copy(update=update | {"head_sha": head_sha, "base_sha": base_sha})
    reasons = [r for c in checks if c.required and (r := _check_reason(current, c))]
    stale_dismissed = protection is not None and protection.dismiss_stale_reviews
    approvals = current.count_approvals(head_sha=head_sha if stale_dismissed else None)
    if approvals < current.required_approvals:
        reasons.append(
            BlockReason(
                kind="approvals",
                text=(
                    f"Approbations : {approvals} sur {current.required_approvals} requise(s) "
                    f"par la protection de « {pr.base} »."
                ),
                element_id=current.element,
            )
        )
    conflicting = conflict(base_sha, head_sha)
    if conflicting is None:
        reasons.append(
            BlockReason(
                kind="conflict",
                text=(
                    f"Le GitHub simulé n'a pas pu calculer la fusion de « {pr.head} » dans "
                    f"« {pr.base} » : la PR reste bloquée."
                ),
                element_id=current.element,
            )
        )
    elif conflicting:
        reasons.append(
            BlockReason(
                kind="conflict",
                text=(
                    f"La branche « {pr.head} » est en conflit avec « {pr.base} » : "
                    "résolvez le conflit, puis poussez à nouveau."
                ),
                element_id=current.element,
            )
        )
    current = current.model_copy(
        update={
            "checks": checks,
            "approvals": approvals,
            "mergeable": not reasons,
            "blocking_reasons": reasons,
        }
    )
    return current, sha_changed


def _recompute(git: Git, layout: Layout, state: GithubState) -> RefreshResult:
    branches = origin_branches(git, layout)
    cache: dict[tuple[str, str], bool | None] = {}

    def conflict(base_sha: str, head_sha: str) -> bool | None:
        key = (base_sha, head_sha)
        if key not in cache:
            try:
                cache[key] = has_conflict(git, layout, base_sha, head_sha)
            except GitError:
                cache[key] = None
        return cache[key]

    result = RefreshResult(state)
    pulls = []
    for pr in state.pulls:
        new, sha_changed = evaluate(pr, state.protection(pr.base), branches, conflict)
        if sha_changed:
            result.sha_changed.append(pr.number)
        if new != pr:
            result.updated.append(pr.number)
        pulls.append(new)
    result.state = state.model_copy(update={"pulls": pulls})
    return result


# --- Réactions du collègue simulé ---------------------------------------------------------------


def checks_green(pr: PullRequest) -> bool:
    """Vrai si la PR a au moins un check obligatoire et que tous sont `success` (SHA courants :
    un changement de SHA les a remis à `queued`)."""
    required = [c for c in pr.checks if c.required]
    return bool(required) and all(c.state == "success" for c in required)


def pending_request(state: GithubState, pr: PullRequest) -> bool:
    """Vrai si une réaction `review_requested` attend la demande de revue de cette PR ouverte
    (pas encore jouée pour son `head_sha`)."""
    return pr.state == "open" and any(
        r.trigger == "review_requested"
        and r.head in (None, pr.head)
        and not any(f.number == pr.number and f.head_sha == pr.head_sha for f in r.fired)
        for r in state.reactions
    )


PR_TRIGGERS = frozenset({"pr_opened", "checks_green", "review_requested"})
"""Déclencheurs joués par `_react` (événements de PR) ; les autres ont leur propre chemin."""


def _react(
    state: GithubState,
    opened: int | None,
    requested: int | None = None,
    files_ok: FilesProbe | None = None,
) -> tuple[GithubState, list[int]]:
    """Joue les réactions dues : revues ajoutées dans l'ordre, une seule fois par déclencheur.

    `opened` : numéro de la PR qui vient d'être ouverte (déclencheur `pr_opened`) ; `requested` :
    numéro de la PR dont l'apprenant demande la revue (`review_requested`). Une réaction à
    `when_files` publie `otherwise` si `files_ok` refuse le commit de tête (sans `otherwise`,
    elle attend le prochain commit) ; sans `files_ok`, la condition est refusée. Rend l'état
    et les numéros de PR modifiées ; ne recalcule pas les approbations (l'appelant le fait)."""
    pulls = {p.number: p for p in state.pulls}
    reactions = []
    touched: set[int] = set()
    for reaction in state.reactions:
        fired = list(reaction.fired)
        if reaction.trigger not in PR_TRIGGERS:
            reactions.append(reaction)  # `delivery_approval_requested` : `request_approval`
            continue
        for number, pr in pulls.items():
            if pr.state != "open" or reaction.head not in (None, pr.head):
                continue
            on_open = reaction.trigger == "pr_opened"
            if reaction.trigger == "review_requested":
                due = number == requested and checks_green(pr)
            else:
                due = number == opened if on_open else checks_green(pr)
            if not due:
                continue
            if any(f.number == number and (on_open or f.head_sha == pr.head_sha) for f in fired):
                continue
            published = reaction.reviews
            if reaction.when_files and not (
                files_ok is not None and files_ok(pr.head_sha, reaction.when_files)
            ):
                published = reaction.otherwise
                if not published:
                    continue
            first = max((r.review_id for r in pr.reviews), default=0) + 1
            added = [
                Review(
                    review_id=first + offset,
                    author=reaction.author,
                    state=r.state,
                    body_text=r.body_text,
                    commit_sha=pr.head_sha,
                    created_at=now_iso(),
                )
                for offset, r in enumerate(published)
            ]
            pulls[number] = pr.model_copy(update={"reviews": [*pr.reviews, *added]})
            fired.append(Firing(number=number, head_sha=pr.head_sha))
            touched.add(number)
        reactions.append(reaction.model_copy(update={"fired": fired}))
    new = state.model_copy(
        update={"reactions": reactions, "pulls": [pulls[p.number] for p in state.pulls]}
    )
    return new, sorted(touched)


def _commit(
    git: Git,
    layout: Layout,
    state: GithubState,
    *,
    force: bool = False,
    opened: int | None = None,
    requested: int | None = None,
) -> RefreshResult:
    """Recalcule, joue les réactions dues (ouverture, checks verts, revue demandée), puis écrit,
    en une seule écriture atomique."""
    result = _recompute(git, layout, state)
    reacted, touched = _react(
        result.state,
        opened,
        requested,
        lambda sha, files: head_files_ok(git, layout, sha, files),
    )
    if touched:
        again = _recompute(git, layout, reacted)
        updated = sorted(set(result.updated) | set(touched) | set(again.updated))
        result = RefreshResult(again.state, result.sha_changed, updated)
        force = True
    if force or result.updated or not layout.github_json.is_file():
        _save(layout, result.state)
    return result


def refresh(git: Git, layout: Layout) -> RefreshResult:
    """Après un changement des refs de `origin` : recalcule toutes les PR ouvertes.

    N'écrit que si une PR a changé ; idempotent. Sans `github.json` (espace préparé avant le
    GitHub simulé), il n'y a aucune PR : rien n'est écrit."""
    if _read_raw(layout) is None:
        return RefreshResult(GithubState())
    return _commit(git, layout, load(layout))


# --- Modifications ----------------------------------------------------------------------------


def set_protection(git: Git, layout: Layout, protection: BranchProtection) -> RefreshResult:
    """Pose (ou remplace) la protection d'une branche, puis recalcule les PR."""
    state = load(layout)
    others = [p for p in state.protections if p.branch != protection.branch]
    protections = sorted([*others, protection], key=lambda p: p.branch)
    return _commit(git, layout, state.model_copy(update={"protections": protections}), force=True)


def request_review(git: Git, layout: Layout, number: int) -> RefreshResult:
    """« Demander une revue » : la réaction `review_requested` de la PR joue si ses checks
    obligatoires sont verts. Refus (`GithubSimError`) sinon : la relecture attend la CI."""
    state = load(layout)
    pr = state.pull(number)
    if pr is None or pr.state != "open":
        raise GithubSimError(
            f"La PR n°{number} n'est pas ouverte.", "Ouvrez une PR depuis une branche poussée."
        )
    if not pending_request(state, pr):
        raise GithubSimError(
            f"Aucune revue n'est à demander pour la PR n°{number}.",
            "Le collègue a déjà relu cette version, ou personne n'attend votre demande.",
        )
    if not checks_green(pr):
        raise GithubSimError(
            f"Les checks obligatoires de la PR n°{number} ne sont pas tous verts.",
            "Le collègue relit une PR dont la CI passe : attendez les checks, puis redemandez.",
        )
    return _commit(git, layout, state, requested=number)


def direct_push_blocked(layout: Layout, branch: str) -> bool:
    """Vrai si `branch` est protégée avec `block_direct_push` (lu par le hook `pre-receive`).

    Un `github.json` absent, illisible ou invalide ne bloque rien : le hook ne doit pas
    empêcher l'apprenant de travailler sur un état qu'il ne sait pas lire."""
    try:
        state = load(layout)
    except GithubSimError:
        return False
    return any(p.branch == branch and p.block_direct_push for p in state.protections)


def add_reaction(
    layout: Layout,
    trigger: ReactionTrigger,
    author: str,
    reviews: Iterable[ReactionReview],
    *,
    head: str | None = None,
    when_files: Iterable[HeadFile] = (),
    otherwise: Iterable[ReactionReview] = (),
) -> Reaction:
    """Déclare une réaction du collègue simulé (numérotée dans l'ordre de déclaration).

    Elle joue aux événements de PR qui suivent : `pr_opened` à l'ouverture d'une PR (dont la
    tête est `head`, ou toute PR), `checks_green` quand les checks obligatoires passent tous à
    `success` (voir `_react`). Rien n'est joué à la déclaration."""
    state = load(layout)
    reaction = Reaction(
        reaction_id=len(state.reactions) + 1,
        trigger=trigger,
        author=author,
        head=head,
        reviews=list(reviews),
        when_files=list(when_files),
        otherwise=list(otherwise),
    )
    _save(layout, state.model_copy(update={"reactions": [*state.reactions, reaction]}))
    return reaction


def set_check_state(
    git: Git,
    layout: Layout,
    number: int,
    job_id: str,
    state: CheckState,
    *,
    output: str = "",
    findings: Iterable[Finding] = (),
    sbom: Iterable[SbomComponent] = (),
    duration_ms: int | None = None,
    expected: tuple[str, str] | None = None,
) -> PullRequest:
    """Fixe l'état d'un check d'une PR ouverte (le pipeline simulé depuis la file, ou un test).

    `expected` : `(head_sha, base_sha)` du run qui écrit ; si le check a été recalculé pour
    d'autres SHA entre-temps, le résultat tardif est refusé (`StaleCheck`, AD-10).
    Recalcule les PR et joue les réactions `checks_green` dues, dans la même écriture."""
    current = load(layout)
    pr = current.pull(number)
    check = None if pr is None else next((c for c in pr.checks if c.job_id == job_id), None)
    if pr is None or pr.state != "open" or check is None:
        raise GithubSimError(
            f"La PR n°{number} n'a pas de check « {job_id} » à mettre à jour.",
            "Choisissez une PR ouverte et un check qu'elle déclare.",
        )
    if expected is not None and expected != (check.head_sha, check.base_sha):
        raise StaleCheck(
            f"Le résultat du check « {job_id} » concerne un ancien commit de la PR n°{number}.",
            "Il est ignoré : le check repasse sur le commit courant.",
        )
    updated = check.model_copy(
        update={
            "state": state,
            "output": output,
            "findings": list(findings),
            "sbom": list(sbom),
            "duration_ms": duration_ms,
            "updated_at": now_iso(),
        }
    )
    checks = [updated if c.job_id == job_id else c for c in pr.checks]
    pulls = [
        p.model_copy(update={"checks": checks}) if p.number == number else p for p in current.pulls
    ]
    written = _commit(git, layout, current.model_copy(update={"pulls": pulls}), force=True)
    result = written.state.pull(number)
    assert result is not None
    return result


def ensure_checks(
    git: Git, layout: Layout, number: int, jobs: Iterable[tuple[str, bool]]
) -> PullRequest | None:
    """Ajoute à une PR ouverte les checks `(job_id, obligatoire)` qu'elle n'a pas encore, à
    `queued` pour ses SHA courants (pipeline simulé, AD-10). N'écrit que si un check manquait ;
    rend la PR, ou None si elle n'est pas ouverte."""
    current = load(layout)
    pr = current.pull(number)
    if pr is None or pr.state != "open":
        return None
    known = {c.job_id for c in pr.checks}
    added = [
        Check(job_id=job, head_sha=pr.head_sha, base_sha=pr.base_sha, required=required)
        for job, required in jobs
        if job not in known
    ]
    if not added:
        return pr
    pulls = [
        p.model_copy(update={"checks": [*p.checks, *added]}) if p.number == number else p
        for p in current.pulls
    ]
    return _commit(git, layout, current.model_copy(update={"pulls": pulls}), force=True).state.pull(
        number
    )


def open_pr(
    git: Git,
    layout: Layout,
    head: str,
    base: str = "main",
    *,
    title_text: str = "",
    checks: Iterable[DeclaredCheck] = (),
    reviews: Iterable[DeclaredReview] = (),
) -> PullRequest:
    """Ouvre une PR de `head` vers `base`, toutes deux sur `origin` ; rend la PR écrite."""
    branches = origin_branches(git, layout)
    for branch in (head, base):
        if branch not in branches:
            raise GithubSimError(
                f"La branche « {branch} » n'existe pas sur origin : le GitHub simulé ne peut "
                "pas ouvrir la PR.",
                "Poussez d'abord la branche vers origin, puis ouvrez la PR.",
            )
    if head == base:
        raise GithubSimError(
            f"La PR irait de « {head} » vers elle-même.",
            "Choisissez une branche de tête différente de la base.",
        )
    checks = list(checks)
    job_ids = [c.job_id for c in checks]
    if len(set(job_ids)) != len(job_ids):
        raise GithubSimError(
            "La PR déclare deux fois le même check.",
            "Déclarez chaque job_id une seule fois.",
        )
    state = load(layout)
    if any(p.state == "open" and (p.head, p.base) == (head, base) for p in state.pulls):
        raise GithubSimError(
            f"Une PR de « {head} » vers « {base} » est déjà ouverte.",
            "Ouvrez cette PR existante plutôt qu'une nouvelle.",
        )
    head_sha, base_sha = branches[head], branches[base]
    number = state.next_number
    declared_checks = [
        Check(
            job_id=c.job_id,
            head_sha=head_sha,
            base_sha=base_sha,
            state=c.state,
            required=c.required,
            output=c.output,
            findings=list(c.findings),
        )
        for c in checks
    ]
    declared_reviews = [
        Review(
            review_id=index,
            author=r.author,
            state=r.state,
            body_text=r.body_text,
            commit_sha=head_sha,
        )
        for index, r in enumerate(reviews, start=1)
    ]
    pr = PullRequest(
        number=number,
        title_text=title_text,
        head=head,
        base=base,
        head_sha=head_sha,
        base_sha=base_sha,
        checks=declared_checks,
        reviews=declared_reviews,
    )
    new_state = state.model_copy(update={"next_number": number + 1, "pulls": [*state.pulls, pr]})
    written = _commit(git, layout, new_state, force=True, opened=number).state.pull(number)
    assert written is not None
    return written


# --- Livraison (AD-21) ------------------------------------------------------------------------


TAG_PREFIX = "refs/tags/"
PYPROJECT = "pyproject.toml"


def push_first_text(tag: str) -> str:
    return f"Poussez d'abord le tag : `git push origin {tag}`."


def published_tag_refusal(tag: str) -> str:
    """Refus du hook `pre-receive` : un tag déjà sur `origin` ne se déplace ni ne se supprime."""
    following = next_patch(tag)
    advice = f"publiez `{following}`" if following else "publiez une nouvelle version"
    return (
        f"Refusé par le GitHub simulé : la version `{tag}` est déjà publiée. "
        f"Une version publiée ne se réécrit pas : {advice}.\n"
    )


def origin_tags(git: Git, layout: Layout) -> dict[str, gitio.TagRef]:
    """Tags de `origin.git` par nom court (aucun si `origin` n'existe pas)."""
    if not layout.origin.is_dir():
        return {}
    return gitio.tags(git, layout.origin)


def project_version(git: Git, layout: Layout, sha: str) -> str | None:
    """`project.version` du `pyproject.toml` du commit `sha` de `origin.git`, ou `None`."""
    shown = git.run("show", f"{sha}:{PYPROJECT}", cwd=layout.origin)
    if not shown.ok:
        return None
    try:
        project = tomllib.loads(shown.stdout).get("project")
    except tomllib.TOMLDecodeError:
        return None
    version = project.get("version") if isinstance(project, dict) else None
    return version if isinstance(version, str) and version else None


@dataclass(frozen=True)
class BuildCandidate:
    """Version taguée de `origin` dont le build est accepté."""

    tag: str
    commit_sha: str
    project_version: str


def _built_refusal(release: Release) -> GithubSimError:
    tag = release.tag
    following = next_patch(tag) or "une nouvelle version"
    if release.build.state == "running":
        return GithubSimError(
            f"La version `{tag}` est déjà en cours de construction.", "Attendez la fin du build."
        )
    if release.build.state == "failure":
        return GithubSimError(
            f"La construction de `{tag}` a échoué : une version publiée ne se réécrit pas.",
            f"Corrigez, puis publiez une nouvelle version (`{following}`).",
        )
    return GithubSimError(
        f"La version `{tag}` est déjà construite : le build est reproductible et l'artefact "
        "reste celui de la version.",
        f"Pour livrer un autre code, publiez une nouvelle version (`{following}`).",
    )


def build_candidate(git: Git, layout: Layout, tag: str) -> BuildCandidate:
    """Vérifie qu'un build de `tag` est acceptable, sans rien écrire (AD-21).

    Refus (`GithubSimError`) : tag absent de `origin` (seulement local, ou inexistant), non
    SemVer ou léger ; version déjà construite, en cours ou en échec (seule une erreur de l'outil
    se relance) ; `project.version` du commit du tag différente du tag sans `v`."""
    ref = origin_tags(git, layout).get(tag)
    if ref is None:
        local = (layout.repo / ".git").exists() and tag in gitio.tags(git, layout.repo)
        cause = (
            f"Le tag `{tag}` n'est pas encore sur origin : une version se construit depuis "
            "origin, jamais depuis le poste."
            if local
            else f"Le tag `{tag}` n'existe pas sur origin."
        )
        raise GithubSimError(cause, push_first_text(tag))
    if not is_semver(tag):
        raise GithubSimError(
            f"Le tag `{tag}` ne suit pas SemVer (MAJEUR.MINEUR.CORRECTIF) : aucune version ne "
            "s'en construit.",
            "Posez un tag annoté SemVer, par exemple `v1.2.0`, puis poussez-le.",
        )
    if not ref.annotated:
        raise GithubSimError(
            f"Le tag `{tag}` est un tag léger : seule une version annotée se construit.",
            "Posez un tag annoté (`git tag -a`), puis poussez-le.",
        )
    release = load(layout).deliveries.release(tag)
    if release is not None and release.build.state != "error":
        raise _built_refusal(release)
    version = project_version(git, layout, ref.commit_sha)
    if version is None:
        raise GithubSimError(
            f"Construction refusée : le commit du tag `{tag}` n'a pas de version de projet "
            f"lisible (`{PYPROJECT}`).",
            "Corrigez la version, committez, puis posez un nouveau tag.",
        )
    if version != tag.removeprefix("v"):
        raise GithubSimError(
            f"Construction refusée : le projet porte la version {version} (`{PYPROJECT}`) et le "
            f"tag `{tag}`.",
            "Ils doivent concorder : corrigez la version, committez, puis posez un nouveau tag.",
        )
    return BuildCandidate(tag, ref.commit_sha, version)


def _write_release(layout: Layout, state: GithubState, release: Release) -> Release:
    deliveries = state.deliveries
    others = [r for r in deliveries.releases if r.tag != release.tag]
    updated = deliveries.model_copy(update={"releases": [*others, release]})
    _save(layout, state.model_copy(update={"deliveries": updated}))
    return release


def start_build(layout: Layout, candidate: BuildCandidate) -> Release:
    """Écrit la version en `running` (une version en erreur de l'outil repart à zéro)."""
    state = load(layout)
    current = state.deliveries.release(candidate.tag)
    if current is not None and current.build.state != "error":
        raise _built_refusal(current)
    release = Release(
        tag=candidate.tag,
        commit_sha=candidate.commit_sha,
        project_version=candidate.project_version,
        build=Build(state="running"),
        reviews=list(current.reviews) if current is not None else [],
    )
    return _write_release(layout, state, release)


def artifact_dir(layout: Layout, tag: str) -> Path:
    """`artifacts/<tag>/` de l'espace."""
    return layout.artifacts / tag


def record_build(
    layout: Layout,
    tag: str,
    state: BuildState,
    *,
    output: str = "",
    exit_code: int | None = None,
    wheel: Path | None = None,
) -> Release:
    """Écrit le résultat du build de `tag` (AD-21).

    Réussite : la roue `wheel` est copiée dans `artifacts/<tag>/` avec son sha256. Échec ou
    erreur : sortie gardée, `artifact` nul (une roue manquante après un code 0 est une erreur
    de l'outil)."""
    current = load(layout)
    release = current.deliveries.release(tag)
    if release is None:
        raise GithubSimError(
            f"La version `{tag}` n'a pas de build en cours.", "Relancez la construction."
        )
    artifact = None
    if state == "success":
        try:
            data = wheel.read_bytes() if wheel is not None else None
        except OSError:
            data = None
        if data is None or wheel is None:
            state = "error"
            output += (
                "\nAucune roue n'a été produite par le build. Ce n'est pas un défaut de votre code."
            )
        else:
            target_dir = artifact_dir(layout, tag)
            try:
                wsfs.remove_tree(target_dir)
                wsfs.write_bytes(target_dir / wheel.name, data)
            except OSError as exc:
                # Fichier verrouillé (Windows), disque plein : jamais de version restée `running`.
                state = "error"
                output += (
                    f"\nLa roue n'a pas pu être copiée dans `artifacts/` ({type(exc).__name__})."
                    " Ce n'est pas un défaut de votre code."
                )
            else:
                artifact = Artifact(
                    path=f"artifacts/{tag}/{wheel.name}",
                    file_name=wheel.name,
                    sha256=hashlib.sha256(data).hexdigest(),
                )
    if artifact is None:
        try:
            wsfs.remove_tree(artifact_dir(layout, tag))
        except OSError:
            pass  # `artifact` nul fait foi ; un reste est remplacé au prochain build réussi
    done = release.model_copy(
        update={
            "build": Build(state=state, output=output, exit_code=exit_code),
            "artifact": artifact,
        }
    )
    return _write_release(layout, current, done)


ABANDONED_BUILD_TEXT = "Construction interrompue : DevSecOps Dojo s'est arrêté pendant le build."


def abandon_builds(layout: Layout, output: str = ABANDONED_BUILD_TEXT) -> list[str]:
    """Passe en `error` (relançable) toute version restée `running` sans build vivant : arrêt
    brutal de l'application, ou exception imprévue pendant le build. Rend les tags touchés.

    À n'appeler qu'hors d'un build : à l'ouverture de l'espace, ou par le build lui-même."""
    if _read_raw(layout) is None:
        return []
    state = load(layout)
    stale = [r.tag for r in state.deliveries.releases if r.build.state == "running"]
    if not stale:
        return []
    releases = [
        r.model_copy(update={"build": Build(state="error", output=output), "artifact": None})
        if r.build.state == "running"
        else r
        for r in state.deliveries.releases
    ]
    updated = state.deliveries.model_copy(update={"releases": releases})
    _save(layout, state.model_copy(update={"deliveries": updated}))
    return stale


# --- Déploiement, promotion, approbation (AD-21, 10.3) ---------------------------------------


def _built(state: GithubState, tag: str) -> Release:
    """La version `tag` construite avec succès, ou `GithubSimError`."""
    release = state.deliveries.release(tag)
    if release is None or release.build.state != "success" or release.artifact is None:
        raise GithubSimError(
            f"La version `{tag}` n'a pas d'artefact construit.",
            "Construisez d'abord la version taguée dans l'onglet Livraison.",
        )
    return release


PROBE_WORDS: dict[str, str] = {
    "success": "répond",
    "failure": "en échec",
    "error": "erreur de l'outil",
}
"""Verdict d'une sonde, en mots (annonces et terminal)."""


def served_text(env: EnvName, tag: str, state: ProbeState) -> str:
    """Annonce d'un déploiement ou d'une promotion une fois la sonde faite (EXPERIENCE.md)."""
    who = "Staging sert" if env == "staging" else "La prod simulée sert"
    return f"{who} {tag}. Sonde : {PROBE_WORDS[state]}."


def deploy_candidate(layout: Layout, tag: str) -> Release:
    """Vérifie qu'un déploiement de `tag` en staging est acceptable, sans rien écrire.

    Refus (`GithubSimError`) : version sans artefact construit ; version déjà servie par staging
    avec une sonde qui a répondu (`success`) ou échoué (`failure`) : rien ne changerait."""
    state = load(layout)
    release = _built(state, tag)
    staging = state.deliveries.environments.staging
    probe = staging.probe
    if staging.serving == tag and probe is not None and probe.tag == tag:
        if probe.state in ("success", "failure"):
            raise GithubSimError(
                f"Staging sert déjà `{tag}` : sa sonde a donné son verdict.",
                "Une version défaillante ne se corrige pas par un nouveau déploiement : "
                "publiez une nouvelle version.",
            )
    return release


def _serve(
    layout: Layout, state: GithubState, env: EnvName, tag: str, action: EnvAction
) -> DeliveryEnvironment:
    current = state.deliveries.environment(env)
    entry = EnvHistoryEntry(tag=tag, action=action, at=now_iso())
    served = current.model_copy(
        update={"serving": tag, "history": [*current.history, entry], "probe": None}
    )
    environments = state.deliveries.environments.model_copy(update={env: served})
    deliveries = state.deliveries.model_copy(update={"environments": environments})
    _save(layout, state.model_copy(update={"deliveries": deliveries}))
    return served


def deploy(layout: Layout, tag: str) -> DeliveryEnvironment:
    """Staging sert `tag` (entrée `deploy` de l'historique) ; sa sonde est à refaire."""
    deploy_candidate(layout, tag)
    return _serve(layout, load(layout), "staging", tag, "deploy")


def _reason(text: str, element: str) -> PromotionReason:
    """Raison dont la phrase de refus reprend le texte, sans majuscule initiale."""
    return PromotionReason(text=text, element_id=element, refusal_text=text[0].lower() + text[1:])


def promotion(state: GithubState) -> Promotion:
    """Calcule la promotion de la version de staging vers la prod simulée (comme `mergeable`).

    Raisons dans l'ordre, une par condition manquante : staging ne sert rien ; approbations
    insuffisantes (`artifact:<tag>`) ; sonde de staging sans réponse ou en échec
    (`env:staging`) ; la prod sert déjà la version (`env:prod`)."""
    deliveries = state.deliveries
    required = deliveries.approvals_required
    tag = deliveries.environments.staging.serving
    if tag is None:
        return Promotion(
            required=required,
            reasons=[
                PromotionReason(
                    text="Staging ne sert aucune version : déployez d'abord un artefact.",
                    element_id=element_id("env", "staging"),
                    refusal_text="staging ne sert aucune version.",
                )
            ],
        )
    release = deliveries.release(tag)
    approvals = release.approvals() if release is not None else 0
    reasons: list[PromotionReason] = []
    if approvals < required:
        reasons.append(
            PromotionReason(
                text=f"Approbation de livraison : {approvals} sur {required}.",
                element_id=element_id("artifact", tag),
                refusal_text=f"approbation de livraison {approvals} sur {required}.",
            )
        )
    probe = deliveries.environments.staging.probe
    if probe is None or probe.tag != tag:
        text = f"La sonde de staging n'a pas encore répondu pour {tag}."
        reasons.append(_reason(text, element_id("env", "staging")))
    elif probe.state != "success":
        text = (
            f"La sonde de staging est en échec pour {tag}."
            if probe.state == "failure"
            else f"La sonde de staging n'a pas pu s'exécuter pour {tag}."
        )
        reasons.append(_reason(text, element_id("env", "staging")))
    if deliveries.environments.prod.serving == tag:
        text = f"La prod simulée sert déjà {tag}."
        reasons.append(_reason(text, element_id("env", "prod")))
    return Promotion(
        tag=tag, mergeable=not reasons, reasons=reasons, approvals=approvals, required=required
    )


def promote_candidate(layout: Layout, tag: str) -> Promotion:
    """Vérifie qu'une promotion de `tag` est acceptable, sans rien écrire.

    Refus (`GithubSimError`, texte du GitHub simulé) : `tag` n'est pas celui que staging sert,
    ou une condition manque (`promotion`)."""
    gate = promotion(load(layout))
    if gate.tag is not None and gate.tag != tag:
        raise GithubSimError(
            f"Promotion refusée par le GitHub simulé : staging sert {gate.tag}, pas {tag}.",
            "On ne promeut que la version que staging sert.",
        )
    if not gate.mergeable:
        raise GithubSimError(gate.refusal, "Levez ces blocages, puis réessayez.")
    return gate


def promote(layout: Layout, tag: str) -> DeliveryEnvironment:
    """La prod simulée sert `tag`, celui de staging (entrée `promote`) ; sa sonde est à faire."""
    promote_candidate(layout, tag)
    return _serve(layout, load(layout), "prod", tag, "promote")


NO_PREVIOUS_TEXT = "Aucune version précédente en prod simulée."
AFTER_ROLLBACK_TEXT = (
    "La prod simulée vient de revenir à {tag}. "
    "Pour livrer de nouveau, promouvez une version corrigée depuis staging."
)
STAGING_ROLLBACK_TEXT = "Le rollback ne vise que la prod simulée."


def rollback_plan(state: GithubState) -> Rollback:
    """Calcule le rollback de la prod simulée (comme `promotion`) : la cible est la version
    servie avant l'actuelle, d'après `history`. Refusé si l'entrée actuelle vient déjà d'un
    rollback (un seul retour), ou s'il n'y a pas de version précédente."""
    prod = state.deliveries.environments.prod
    serving = prod.serving or ""
    history = prod.history
    if len(history) < 2 or not serving:
        return Rollback(serving=serving, reason_text=NO_PREVIOUS_TEXT)
    target = history[-2].tag
    if history[-1].action == "rollback":
        return Rollback(serving=serving, reason_text=AFTER_ROLLBACK_TEXT.format(tag=serving))
    return Rollback(serving=serving, target=target, can_rollback=True)


def rollback_candidate(layout: Layout, env: str) -> Rollback:
    """Vérifie qu'un rollback est acceptable, sans rien écrire.

    Refus (`GithubSimError`) : environnement autre que `prod` ; entrée actuelle déjà issue d'un
    rollback ; pas de version précédente (la raison est `cause_text`)."""
    if env != "prod":
        raise GithubSimError(STAGING_ROLLBACK_TEXT, "Seule la prod simulée a un rollback.")
    plan = rollback_plan(load(layout))
    if not plan.can_rollback:
        raise GithubSimError(plan.reason_text, "Le rollback n'est pas possible.")
    return plan


def rollback_text(tag: str) -> str:
    """Annonce d'un rollback réussi (EXPERIENCE.md > Livraison, point 5)."""
    return f"La prod simulée sert de nouveau {tag}."


def rollback(layout: Layout, env: str = "prod") -> DeliveryEnvironment:
    """La prod simulée sert la version précédente (entrée `rollback`) ; la version quittée est
    `retired`. Sa sonde est à faire (`ci.delivery.serve_release`)."""
    plan = rollback_candidate(layout, env)
    state = load(layout)
    current = state.deliveries.environments.prod
    left = current.history[-1].model_copy(update={"retired": True})
    entry = EnvHistoryEntry(tag=plan.target, action="rollback", at=now_iso())
    served = current.model_copy(
        update={
            "serving": plan.target,
            "history": [*current.history[:-1], left, entry],
            "probe": None,
        }
    )
    environments = state.deliveries.environments.model_copy(update={"prod": served})
    deliveries = state.deliveries.model_copy(update={"environments": environments})
    _save(layout, state.model_copy(update={"deliveries": deliveries}))
    return served


def record_probe(
    layout: Layout,
    env: EnvName,
    tag: str,
    state: ProbeState,
    *,
    output: str = "",
    duration_ms: int | None = None,
) -> Probe:
    """Écrit la sonde de l'environnement `env` pour `tag`, sortie verbatim et durée.

    Refus (`GithubSimError`) : `env` ne sert plus `tag` (une autre version l'a remplacé)."""
    current = load(layout)
    environment = current.deliveries.environment(env)
    if environment.serving != tag:
        raise GithubSimError(
            f"L'environnement {env} ne sert plus `{tag}` : sa sonde n'est pas enregistrée.",
            "Relancez le déploiement.",
        )
    probe = Probe(tag=tag, state=state, output=output, duration_ms=duration_ms)
    environments = current.deliveries.environments.model_copy(
        update={env: environment.model_copy(update={"probe": probe})}
    )
    deliveries = current.deliveries.model_copy(update={"environments": environments})
    _save(layout, current.model_copy(update={"deliveries": deliveries}))
    return probe


def _replace_release(state: GithubState, release: Release) -> GithubState:
    releases = [release if r.tag == release.tag else r for r in state.deliveries.releases]
    return state.model_copy(
        update={"deliveries": state.deliveries.model_copy(update={"releases": releases})}
    )


def _journal(
    release: Release, author: str, action: DeliveryAction, body: str = ""
) -> tuple[Release, DeliveryReview]:
    entry = DeliveryReview(
        n=max((r.n for r in release.reviews), default=0) + 1,
        author=author,
        action=action,
        body=body,
        at=now_iso(),
    )
    return release.model_copy(update={"reviews": [*release.reviews, entry]}), entry


def approval_request_candidate(layout: Layout, tag: str) -> Release:
    """Vérifie que l'approbation de `tag` peut être demandée, sans rien écrire.

    Refus (`GithubSimError`) : version sans artefact construit ; demande déjà faite (une par
    version) ; version déjà approuvée."""
    release = _built(load(layout), tag)
    if release.approval_requested():
        raise GithubSimError(
            f"L'approbation de `{tag}` a déjà été demandée.",
            "Le responsable de livraison a répondu : lisez le journal de la livraison.",
        )
    required = load(layout).deliveries.approvals_required
    if release.approvals() >= required:
        raise GithubSimError(
            f"La version `{tag}` est déjà approuvée.", "Promouvez-la vers la prod simulée."
        )
    return release


def request_approval(layout: Layout, tag: str, author: str) -> list[DeliveryReview]:
    """« Demander l'approbation » : écrit l'entrée `requested` de `author` (l'apprenant), puis
    joue, une fois pour ce tag, les réactions `delivery_approval_requested` du scénario dans
    l'ordre de déclaration. Rend les entrées écrites (la demande d'abord)."""
    approval_request_candidate(layout, tag)
    state = load(layout)
    release = _built(state, tag)
    release, asked = _journal(release, author, "requested")
    written = [asked]
    reactions = []
    for reaction in state.reactions:
        fired = list(reaction.fired)
        if reaction.trigger == "delivery_approval_requested" and not any(
            f.head_sha == release.commit_sha for f in fired
        ):
            for published in reaction.reviews:
                if published.state == "commented":
                    continue  # le journal ne connaît que approuvé et modifications demandées
                release, entry = _journal(
                    release, reaction.author, published.state, published.body_text
                )
                written.append(entry)
            fired.append(Firing(number=asked.n, head_sha=release.commit_sha))
        reactions.append(reaction.model_copy(update={"fired": fired}))
    state = _replace_release(state, release).model_copy(update={"reactions": reactions})
    _save(layout, state)
    return written


def approve(layout: Layout, tag: str, author: str, body: str = "") -> DeliveryReview:
    """Écrit une approbation de `author` dans le journal de `tag` (op `approve_delivery`)."""
    state = load(layout)
    release = _built(state, tag)
    release, entry = _journal(release, author, "approved", body)
    _save(layout, _replace_release(state, release))
    return entry


def approval_came_from_setup(release: Release) -> bool:
    """Vrai si une approbation est au journal sans demande de l'apprenant : l'op de setup
    `approve_delivery` l'a déclarée d'avance (la preuve `delivery-approval` attend alors la
    première promotion)."""
    return release.approvals() > 0 and not release.approval_requested()


# --- Merge ----------------------------------------------------------------------------------


MERGE_IDENTITY = {
    "GIT_AUTHOR_NAME": "GitHub simulé",
    "GIT_AUTHOR_EMAIL": "github-sim@devsecops_dojo.invalid",
    "GIT_COMMITTER_NAME": "GitHub simulé",
    "GIT_COMMITTER_EMAIL": "github-sim@devsecops_dojo.invalid",
}
"""Identité fixe des merges écrits par le GitHub simulé (AD-8)."""


class MergeRaced(GithubSimError):
    """`base` a bougé sur `origin` entre le calcul et l'écriture : rien n'a été écrit."""


def merge_message(pr: PullRequest) -> str:
    return f"Merge pull request #{pr.number} from {pr.head}"


def _update_ref(git: Git, layout: Layout, ref: str, new: str, old: str) -> gitio.procs.ProcResult:
    """`update-ref` avec l'ancienne valeur attendue ; échoue si la ref a changé entre-temps."""
    return git.run("update-ref", ref, new, old, cwd=layout.origin)


def _already_merged(git: Git, layout: Layout, pr: PullRequest) -> str | None:
    """SHA du merge de `pr` si la pointe de `base` l'est déjà (écriture de github.json perdue
    après `update-ref`) ; `None` sinon."""
    args = ("log", "-1", "--format=%P%n%s", pr.base_sha)
    out = git.run(*args, cwd=layout.origin)
    if not out.ok:
        return None
    parents, _, subject = out.stdout.strip().partition("\n")
    parents_list = parents.split()
    if len(parents_list) == 2 and parents_list[1] == pr.head_sha and subject == merge_message(pr):
        return pr.base_sha
    return None


def _is_ancestor(git: Git, layout: Layout, ancestor: str, descendant: str) -> bool:
    args = ("merge-base", "--is-ancestor", ancestor, descendant)
    return git.run(*args, cwd=layout.origin).returncode == 0


def is_contained(git: Git, layout: Layout, sha: str, in_sha: str) -> bool:
    """Vrai si `sha` est déjà accessible depuis `in_sha` dans `origin.git` (rien à merger)."""
    return _is_ancestor(git, layout, sha, in_sha)


def _record_merged(
    git: Git, layout: Layout, state: GithubState, pr: PullRequest, merge_sha: str
) -> PullRequest:
    """Écrit la PR `merged` et recalcule les autres, sans relire github.json."""
    merged = pr.model_copy(
        update={
            "state": "merged",
            "merge_sha": merge_sha,
            "mergeable": False,
            "blocking_reasons": [],
        }
    )
    pulls = [merged if p.number == pr.number else p for p in state.pulls]
    try:
        written = _commit(git, layout, state.model_copy(update={"pulls": pulls}), force=True)
    except OSError:
        raise GithubSimError(
            f"Le merge de la PR n°{pr.number} est écrit dans origin, mais l'état des PR "
            "(github.json) n'a pas pu être enregistré.",
            "Relancez le merge de cette PR : il sera constaté sans nouveau commit.",
        ) from None
    result = written.state.pull(pr.number)
    assert result is not None
    return result


def merge_pr(git: Git, layout: Layout, number: int) -> PullRequest:
    """Merge la PR `number` dans `origin.git`, sans worktree ni `receive-pack` (AD-8).

    `merge-tree --write-tree` calcule l'arbre, `commit-tree` écrit le commit de merge (message
    et identité fixes), `update-ref` avance la base en vérifiant sa valeur d'avant. Refusé si la
    PR n'est pas mergeable après recalcul, ou si `head` est déjà contenue dans `base` (sauf
    merge déjà écrit par le GitHub simulé : il est alors seulement constaté) ; si la base a
    bougé, `MergeRaced` après un recalcul.
    """
    state = load(layout)
    pr = state.pull(number)
    if pr is None:
        raise GithubSimError(
            f"La PR n°{number} n'existe pas.", "Ouvrez d'abord une PR depuis une branche poussée."
        )
    if pr.state != "open":
        raise GithubSimError(
            f"La PR n°{number} n'est plus ouverte.", "Seule une PR ouverte peut être mergée."
        )
    state = _commit(git, layout, state).state
    pr = state.pull(number)
    assert pr is not None
    if not any(r.kind == "head_missing" for r in pr.blocking_reasons):
        done = _already_merged(git, layout, pr)
        if done is not None:
            return _record_merged(git, layout, state, pr, done)
        if _is_ancestor(git, layout, pr.head_sha, pr.base_sha):
            raise GithubSimError(
                f"La branche « {pr.head} » est déjà contenue dans « {pr.base} » : "
                "il n'y a rien à merger.",
                "Poussez de nouveaux commits sur la branche, puis réessayez.",
            )
    if not pr.mergeable:
        reasons = " ".join(r.text for r in pr.blocking_reasons)
        raise GithubSimError(
            f"La PR n°{number} ne peut pas être mergée : {reasons}",
            "Levez ces blocages, puis réessayez.",
        )
    tree_args = ("merge-tree", "--write-tree", pr.base_sha, pr.head_sha)
    tree = git.run(*tree_args, cwd=layout.origin)
    if not tree.ok:
        raise GitError(tree_args, tree)
    commit_args = (
        "commit-tree",
        tree.stdout.splitlines()[0].strip(),
        "-p",
        pr.base_sha,
        "-p",
        pr.head_sha,
        "-m",
        merge_message(pr),
    )
    commit = git.run(*commit_args, cwd=layout.origin, extra_env=MERGE_IDENTITY)
    if not commit.ok:
        raise GitError(commit_args, commit)
    merge_sha = commit.stdout.strip()
    ref = f"refs/heads/{pr.base}"
    moved = _update_ref(git, layout, ref, merge_sha, pr.base_sha)
    if not moved.ok:
        if origin_branches(git, layout).get(pr.base) == pr.base_sha:
            # La ref n'a pas bougé : l'échec vient de git, pas d'une course.
            raise GitError(("update-ref", ref, merge_sha, pr.base_sha), moved)
        _commit(git, layout, state)
        raise MergeRaced(
            f"La branche « {pr.base} » a bougé sur origin pendant le merge de la PR n°{number} : "
            "rien n'a été écrit.",
            "La PR a été recalculée ; relisez ses blocages, puis réessayez.",
        )
    return _record_merged(git, layout, state, pr, merge_sha)


__all__ = [
    "BuildCandidate",
    "abandon_builds",
    "build_candidate",
    "origin_tags",
    "project_version",
    "published_tag_refusal",
    "push_first_text",
    "record_build",
    "start_build",
    "DeclaredCheck",
    "add_reaction",
    "now_iso",
    "set_check_state",
    "DeclaredReview",
    "GithubSimError",
    "MergeRaced",
    "RefreshResult",
    "merge_message",
    "merge_pr",
    "canonical_digest",
    "direct_push_blocked",
    "evaluate",
    "has_conflict",
    "head_files_ok",
    "init",
    "is_contained",
    "load",
    "open_pr",
    "origin_branches",
    "refresh",
    "set_protection",
]
