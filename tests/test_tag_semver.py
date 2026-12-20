"""Story 10.1 : tag annoté SemVer posé au terminal, poussé sur `origin`, preuve `evidence_seen`
(AD-4, AD-2, AD-3, AD-14). Sur un vrai git et un vrai bac à sable."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_terminal_tools import Box, no_sync  # noqa: F401 - no_sync : fixture

from devsecops_dojo import gitio
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts import element_id
from devsecops_dojo.events import Kind
from devsecops_dojo.projections import build_views
from devsecops_dojo.projections.state import read_repo_state

FREE = Path(__file__).resolve().parent.parent / "content" / "scenarios" / "bac-a-sable-libre.A.yaml"
BARRIER = "tag-semver"


@pytest.fixture
def box(tmp_path: Path, git_path: Path, no_sync: None) -> Box:  # noqa: F811
    space = Box(Settings(data_dir=tmp_path / "data"), git_path, FREE, "no_ai")
    try:
        yield space
    finally:
        space.manager.close()


def _texts(events, stream: str) -> str:
    return "".join(
        e.payload["text"]
        for e in events
        if e.kind == Kind.TERMINAL_OUTPUT and e.payload["stream"] == stream
    )


def _proofs(box: Box) -> list[str]:
    return [f["barrier_id"] for f in box.facts() if f["kind"] == "evidence_seen"]


def _git(box: Box, git_path: Path, *args: str, origin: bool = False) -> str:
    tool = gitio.Git.for_workspace(git_path, box.layout.root, box.settings)
    cwd = box.layout.origin if origin else box.layout.repo
    return tool.internal(*args, cwd=cwd).strip()


@pytest.mark.parametrize("name", ["v1.2", "1.2.0-", "release"])
def test_nom_hors_semver_refuse_sans_creer_de_tag(box: Box, git_path: Path, name: str) -> None:
    _op, code, events = box.run(f'git tag -a {name} -m "version"')
    assert code == 2
    assert _texts(events, "refused") == (
        f"Refusé : `{name}` ne suit pas SemVer (MAJEUR.MINEUR.CORRECTIF)."
    )
    assert _git(box, git_path, "tag", "--list") == ""
    assert _proofs(box) == []


def test_tag_annote_dans_le_graphe_puis_sur_origin_avec_la_preuve(box: Box, git_path: Path) -> None:
    _op, code, events = box.run('git tag -a v1.2.0 -m "Première version"')
    assert code == 0 and _texts(events, "refused") == ""
    # Annoté (objet tag), sans signature : `tag.gpgsign=false` (AD-3).
    assert _git(box, git_path, "cat-file", "-t", "v1.2.0") == "tag"
    assert _git(box, git_path, "tag", "--list", "-n1", "v1.2.0").endswith("Première version")
    # Le dépôt d'origine ne connaît pas encore le tag.
    assert _git(box, git_path, "tag", "--list", origin=True) == ""
    views = build_views(_state(box, git_path))
    labels = [label for node in views.graph.nodes for label in node.refs if label.kind == "tag"]
    assert [(lb.name_text, lb.element_id) for lb in labels] == [
        ("v1.2.0", element_id("tag", "v1.2.0"))
    ]
    assert _proofs(box) == []  # posé en local : pas encore de preuve

    _op, code, _events = box.run("git push origin v1.2.0")
    assert code == 0
    assert _git(box, git_path, "cat-file", "-t", "v1.2.0", origin=True) == "tag"
    assert _proofs(box) == [BARRIER]


def _state(box: Box, git_path: Path):
    tool = gitio.Git.for_workspace(git_path, box.layout.root, box.settings)
    return read_repo_state(tool, box.layout.repo)


def test_push_d_une_branche_ou_d_un_tag_non_pousse_ne_prouve_rien(box: Box, git_path: Path) -> None:
    assert box.run('git tag -a v2.0.0 -m "v2"')[1] == 0
    assert box.run("git push origin main")[1] == 0
    assert _proofs(box) == []


def test_push_tags_prouve_et_la_preuve_n_est_soumise_qu_une_fois(box: Box, git_path: Path) -> None:
    assert box.run('git tag -a v2.0.0-rc.1 -m "candidate"')[1] == 0
    assert box.run("git push origin --tags")[1] == 0
    assert box.run("git push origin v2.0.0-rc.1")[1] == 0
    assert _proofs(box) == [BARRIER]


def test_tag_leger_refuse_avec_explication(box: Box, git_path: Path) -> None:
    _op, code, events = box.run("git tag v1.2.0")
    assert code == 2
    assert _texts(events, "refused") == (
        "Refusé : `v1.2.0` serait un tag léger. Une version se marque par un tag annoté : "
        'ajoutez `-a` et `-m "…"`.'
    )
    assert _git(box, git_path, "tag", "--list") == ""


def test_tag_annote_sans_message_garde_l_explication_de_git(box: Box, git_path: Path) -> None:
    _op, code, events = box.run("git tag -a v1.2.0")
    assert code not in (0, None)
    assert _texts(events, "app") == 'git attend un message de commit. Ajoutez `-m "…"`.'


def test_tags_sans_tag_annote_semver_sur_origin_ne_prouve_rien(box: Box, git_path: Path) -> None:
    # Sur origin : un tag léger SemVer et un tag annoté hors SemVer, posés hors terminal.
    _git(box, git_path, "tag", "v3.0.0", origin=True)
    _git(
        box,
        git_path,
        "-c",
        "user.name=Ops",
        "-c",
        "user.email=ops@example.invalid",
        "tag",
        "-a",
        "release",
        "-m",
        "ancien",
        origin=True,
    )
    assert box.run("git push origin --tags")[1] == 0
    assert _proofs(box) == []


def test_tag_homonyme_d_une_branche_d_origin_prouve(box: Box, git_path: Path) -> None:
    # `%(refname:short)` rendrait `tags/v1.2.0` : le nom doit rester `v1.2.0`.
    _git(box, git_path, "branch", "v1.2.0", origin=True)
    assert box.run('git tag -a v1.2.0 -m "version"')[1] == 0
    assert box.run("git push origin v1.2.0")[1] == 0
    assert _proofs(box) == [BARRIER]
