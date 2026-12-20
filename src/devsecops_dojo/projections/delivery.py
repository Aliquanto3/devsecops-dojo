"""Onglet « Livraison » de la vue Distant + PR (AD-21, EXPERIENCE.md > Livraison, points 1 et 2).

Une ligne par tag annoté SemVer, de `origin` ou seulement local, du plus récent au plus ancien
(ordre SemVer), avec le `build-artifact` de sa version s'il existe. Le serveur décide de tout :
l'existence de l'onglet (`delivery_tab`), la disponibilité de « Construire la version taguée »
et sa raison, les textes d'état. Le front dessine.
"""

from __future__ import annotations

from devsecops_dojo import github_sim, gitio
from devsecops_dojo.contracts import element_id
from devsecops_dojo.contracts.github import GithubState, Release, is_semver, next_patch, semver_key
from devsecops_dojo.contracts.remote import BuildArtifact, DeliveryView, ReleaseRow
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


def _artifact(release: Release) -> BuildArtifact:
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
        a11y_name_text=", ".join(words),
        links=[element_id("tag", release.tag), element_id("commit", release.commit_sha)],
    )


def _row(
    name: str, ref: TagRef, on_origin: bool, release: Release | None, building: bool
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
        artifact=_artifact(release) if release is not None else None,
        a11y_name_text=text,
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
        rows.append(_row(name, ref, on_origin, release, building))
    rows.sort(key=lambda r: (semver_key(r.tag), r.tag), reverse=True)
    return tab, DeliveryView(rows=rows, empty_text=EMPTY_TEXT)


def announce_delivery(before: DeliveryView, after: DeliveryView) -> str:
    """Annonce d'une version dont le build vient de finir (région `role="status"`)."""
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
    return " ".join(parts)


__all__ = ["EMPTY_TEXT", "announce_delivery", "build_delivery"]
