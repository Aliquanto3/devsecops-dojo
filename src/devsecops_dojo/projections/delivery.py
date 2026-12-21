"""Onglet « Livraison » de la vue Distant + PR (AD-21, EXPERIENCE.md > Livraison, points 1 à 4).

Une ligne par tag annoté SemVer, de `origin` ou seulement local, du plus récent au plus ancien
(ordre SemVer), avec le `build-artifact` de sa version s'il existe, puis les deux `env-card`,
`promotion-gate` et le `review-log` de la livraison. Le serveur décide de tout : l'existence de
l'onglet (`delivery_tab`), la disponibilité de « Construire la version taguée », de « Déployer en
staging », de la promotion et de « Demander l'approbation », leurs raisons, les textes d'état. Le
front dessine.
"""

from __future__ import annotations

from datetime import datetime

from devsecops_dojo import github_sim, gitio
from devsecops_dojo.contracts import element_id
from devsecops_dojo.contracts.github import (
    DeliveryEnvironment,
    EnvName,
    GithubState,
    Release,
    is_semver,
    next_patch,
    semver_key,
)
from devsecops_dojo.contracts.remote import (
    BuildArtifact,
    DeliveryEntry,
    DeliveryReviewLog,
    DeliveryView,
    EnvCard,
    EnvHistoryRow,
    EnvProbe,
    EnvRollback,
    GateReason,
    PromotionGate,
    ReleaseRow,
)
from devsecops_dojo.gitio import Git, TagRef
from devsecops_dojo.wsfs import Layout

SHORT = 7
DIGEST_SHORT = 12
EMPTY_TEXT = (
    "Aucune version. Posez un tag annoté SemVer, puis poussez-le : "
    '`git tag -a v1.2.0 -m "…"`, puis `git push origin v1.2.0`.'
)
NOT_ON_ORIGIN_TEXT = "pas encore sur origin"
BUILD_STATE_TEXT = {
    "running": "En cours",
    "success": "Réussi",
    "failure": "Échec",
    "error": "Erreur de l'outil",
}
TOOL_ERROR_TEXT = "Ce n'est pas un défaut de votre code."


def _no_artifact_text(tag: str) -> str:
    following = next_patch(tag) or "une nouvelle version"
    return (
        "Aucun artefact n'a été créé. Corrigez, puis publiez une nouvelle version "
        f"(`{following}`) : une version publiée ne se réécrit pas."
    )


def _can_deploy(release: Release, state: GithubState) -> bool:
    """« Déployer en staging » : build réussi, et staging n'a pas encore de verdict de sonde
    pour cette version (`github_sim.deploy_candidate` refuse sinon)."""
    if release.build.state != "success" or release.artifact is None:
        return False
    staging = state.deliveries.environments.staging
    probe = staging.probe
    done = staging.serving == release.tag and probe is not None and probe.tag == release.tag
    return not (done and probe is not None and probe.state in ("success", "failure"))


def _artifact(release: Release, github: GithubState) -> BuildArtifact:
    state = release.build.state
    artifact = release.artifact
    short = release.commit_sha[:SHORT]
    words = [f"Version {release.tag}", BUILD_STATE_TEXT[state].lower(), f"commit {short}"]
    if artifact is not None:
        words.insert(1, artifact.file_name)
    return BuildArtifact(
        element_id=release.element,
        tag=release.tag,
        state=state,
        state_text=BUILD_STATE_TEXT[state],
        file_name=artifact.file_name if artifact else "",
        commit_short=short,
        digest_text=f"sha256:{artifact.sha256[:DIGEST_SHORT]}" if artifact else "",
        sha256=artifact.sha256 if artifact else "",
        output_text=release.build.output,
        no_artifact_text=_no_artifact_text(release.tag) if state == "failure" else "",
        tool_error_text=TOOL_ERROR_TEXT if state == "error" else "",
        can_rebuild=state == "error",
        can_deploy=_can_deploy(release, github),
        a11y_name_text=", ".join(words),
        links=[element_id("tag", release.tag), element_id("commit", release.commit_sha)],
    )


def _row(
    name: str,
    ref: TagRef,
    on_origin: bool,
    release: Release | None,
    building: bool,
    state: GithubState,
) -> ReleaseRow:
    short = ref.commit_sha[:SHORT]
    disabled = ""
    if not on_origin:
        disabled = github_sim.push_first_text(name)
    elif building:
        disabled = "Une construction est déjà en cours."
    can_build = on_origin and release is None and not building
    text = f"Version {name}, commit {short}"
    if not on_origin:
        text += f", {NOT_ON_ORIGIN_TEXT}"
    return ReleaseRow(
        element_id=element_id("tag", name),
        tag=name,
        commit_sha=ref.commit_sha,
        short_sha=short,
        on_origin=on_origin,
        origin_text="" if on_origin else NOT_ON_ORIGIN_TEXT,
        can_build=can_build,
        build_disabled_text="" if can_build or release is not None else disabled,
        artifact=_artifact(release, state) if release is not None else None,
        a11y_name_text=text,
    )


# --- Environnements, promotion, approbation (10.3) -------------------------------------------

ENV_TITLE: dict[str, str] = {"staging": "Staging", "prod": "Prod simulée"}
NO_SERVING_TEXT = "Aucune version servie"
PROBE_STATE_TEXT = {"success": "Répond", "failure": "En échec", "error": "Erreur de l'outil"}
ENTRY_ACTION_TEXT = {
    "requested": "a demandé l'approbation",
    "approved": "a approuvé",
    "changes_requested": "a demandé des modifications",
}


def _duration_text(duration_ms: int | None) -> str:
    if duration_ms is None:
        return ""
    if duration_ms < 60_000:
        return f"{duration_ms / 1000:.1f} s".replace(".", ",")
    minutes, seconds = divmod(duration_ms // 1000, 60)
    return f"{minutes} min {seconds:02d} s"


def _time_text(moment: str | None) -> str:
    if not moment:
        return ""
    try:
        return datetime.fromisoformat(moment).strftime("%H:%M") + " UTC"
    except ValueError:
        return ""


HISTORY_ACTION_TEXT = {"deploy": "déployée", "promote": "promue", "rollback": "rollback"}
RETIRED_TEXT = "retirée"


def _history(environment: DeliveryEnvironment) -> list[EnvHistoryRow]:
    """Historique d'un environnement, la version servie la plus récente d'abord."""
    rows = []
    for entry in reversed(environment.history):
        action = HISTORY_ACTION_TEXT[entry.action]
        name = f"{entry.tag}, {action}" + (f", {RETIRED_TEXT}" if entry.retired else "")
        rows.append(
            EnvHistoryRow(
                tag=entry.tag,
                action=entry.action,
                action_text=action,
                time_text=_time_text(entry.at),
                retired=entry.retired,
                retired_text=RETIRED_TEXT if entry.retired else "",
                a11y_name_text=name,
            )
        )
    return rows


def _rollback(state: GithubState) -> EnvRollback:
    plan = github_sim.rollback_plan(state)
    label = f"Rollback vers {plan.target}" if plan.target else "Rollback"
    confirm = ""
    if plan.can_rollback:
        confirm = (
            f"Revenir à {plan.target} en prod simulée ? {plan.serving} sera retirée de la prod ; "
            "son artefact reste construit."
        )
    return EnvRollback(
        target=plan.target,
        label_text=label,
        can_rollback=plan.can_rollback,
        disabled_text=plan.reason_text,
        confirm_text=confirm,
    )


def _env_card(env: EnvName, state: GithubState) -> EnvCard:
    environment: DeliveryEnvironment = state.deliveries.environment(env)
    title = ENV_TITLE[env]
    serving = environment.serving or ""
    probe = environment.probe
    shown = None
    if probe is not None and probe.tag == serving:
        words = PROBE_STATE_TEXT[probe.state]
        shown = EnvProbe(
            state=probe.state,
            state_text=words,
            duration_text=_duration_text(probe.duration_ms),
            output_text=probe.output,
            a11y_name_text=f"Sonde de {title} : {words.lower()}",
        )
    name = f"{title}, sert {serving}" if serving else f"{title}, {NO_SERVING_TEXT.lower()}"
    if shown is not None:
        name += f", sonde : {shown.state_text.lower()}"
    return EnvCard(
        element_id=element_id("env", env),
        env=env,
        title_text=title,
        serving=serving,
        serving_text=serving or NO_SERVING_TEXT,
        probe=shown,
        history=_history(environment),
        rollback=_rollback(state) if env == "prod" and serving else None,
        a11y_name_text=name,
    )


def _gate(state: GithubState) -> PromotionGate:
    gate = github_sim.promotion(state)
    label = (
        f"Promouvoir {gate.tag} vers la prod simulée"
        if gate.tag
        else "Promouvoir vers la prod simulée"
    )
    return PromotionGate(
        tag=gate.tag or "",
        label_text=label,
        mergeable=gate.mergeable,
        reasons=[GateReason(text=r.text, element_id=r.element_id) for r in gate.reasons],
        disabled_text=" ".join(r.text for r in gate.reasons),
        refusal_text="" if gate.mergeable else gate.refusal,
        open_text="✓ Approuvée · sonde de staging : répond" if gate.mergeable else "",
        approvals=gate.approvals,
        required=gate.required,
    )


def _review_log(state: GithubState) -> DeliveryReviewLog:
    deliveries = state.deliveries
    required = deliveries.approvals_required
    tag = deliveries.environments.staging.serving
    release = deliveries.release(tag) if tag else None
    if tag is None or release is None:
        return DeliveryReviewLog(required=required, required_text=_required_text(required))
    entries = [
        DeliveryEntry(
            element_id=element_id("approval", tag, str(review.n)),
            author=review.author,
            state=review.action,
            action_text=ENTRY_ACTION_TEXT[review.action],
            body_text=review.body,
            time_text=_time_text(review.at),
            a11y_name_text=(
                f"Journal de {tag} : {review.author} {ENTRY_ACTION_TEXT[review.action]}"
                + (f", « {review.body} »" if review.body else "")
            ),
            links=[release.element],
        )
        for review in sorted(release.reviews, key=lambda r: r.n)
    ]
    approvals = release.approvals()
    can_request = (
        release.build.state == "success"
        and not release.approval_requested()
        and approvals < required
    )
    return DeliveryReviewLog(
        tag=tag,
        entries=entries,
        approvals=approvals,
        required=required,
        counter_text=f"Approbations : {approvals} sur {required}",
        required_text=_required_text(required),
        can_request=can_request,
    )


def _required_text(required: int) -> str:
    if required == 0:
        return "Aucune approbation requise"
    return (
        f"{required} approbation requise" if required == 1 else f"{required} approbations requises"
    )


def build_delivery(git: Git, layout: Layout, state: GithubState) -> tuple[bool, DeliveryView]:
    """`(delivery_tab, onglet)` : l'onglet existe si `origin` porte un tag annoté. `GitError`."""
    remote = github_sim.origin_tags(git, layout)
    local = gitio.tags(git, layout.repo) if (layout.repo / ".git").exists() else {}
    tab = any(ref.annotated for ref in remote.values())
    building = any(r.build.state == "running" for r in state.deliveries.releases)
    rows: list[ReleaseRow] = []
    for name in {*remote, *local}:
        on_origin = name in remote
        ref = remote[name] if on_origin else local[name]
        if not ref.annotated or not is_semver(name):
            continue
        release = state.deliveries.release(name) if on_origin else None
        rows.append(_row(name, ref, on_origin, release, building, state))
    rows.sort(key=lambda r: (semver_key(r.tag), r.tag), reverse=True)
    return tab, DeliveryView(
        rows=rows,
        empty_text=EMPTY_TEXT,
        staging=_env_card("staging", state),
        prod=_env_card("prod", state),
        promotion_gate=_gate(state),
        review_log=_review_log(state),
    )


def announce_delivery(before: DeliveryView, after: DeliveryView) -> str:
    """Annonce d'une version dont le build vient de finir, d'un déploiement ou d'une promotion
    dont la sonde vient de répondre (région `role="status"`)."""
    old = {r.tag: r.artifact.state for r in before.rows if r.artifact is not None}
    parts: list[str] = []
    for row in after.rows:
        artifact = row.artifact
        if artifact is None or old.get(row.tag) == artifact.state:
            continue
        if artifact.state == "success":
            parts.append(f"{row.tag} construite : `{artifact.file_name}`.")
        elif artifact.state == "failure":
            parts.append(f"La construction de {row.tag} a échoué : aucun artefact n'a été créé.")
        elif artifact.state == "error":
            parts.append(f"La construction de {row.tag} s'est arrêtée sur une erreur de l'outil.")
    for env in ("staging", "prod"):
        card, was = getattr(after, env), getattr(before, env)
        if card is None or card.probe is None or not card.serving:
            continue
        known = (was.serving, was.probe.state) if was and was.probe else None
        if known != (card.serving, card.probe.state):
            back = card.history and card.history[0].action == "rollback"
            if env == "prod" and back and card.probe.state == "success":
                parts.append(github_sim.rollback_text(card.serving))
            else:
                parts.append(github_sim.served_text(env, card.serving, card.probe.state))
    return " ".join(parts)


__all__ = ["EMPTY_TEXT", "announce_delivery", "build_delivery"]
