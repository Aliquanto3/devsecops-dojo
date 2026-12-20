"""Story 10.2 : construire la version taguée (AD-21), sur un vrai git et un vrai `uv build`.

Les builds réels ont besoin d'un interpréteur Python 3.14 géré par uv, comme celui que
l'installeur précharge dans `<data>/uv-cache/python` (AD-12). En CI, `DEVSECOPS_DOJO_EXERCISE_DATA`
le fournit (étape « Précharger le cache uv ») ; ailleurs, sans lui, ces tests sont ignorés.
Le reste (refus, migration, empreinte, hook, ops, projection) n'en dépend pas.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from devsecops_dojo import github_sim, gitio, hooks
from devsecops_dojo.ci import delivery
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts.github import (
    Build,
    Deliveries,
    GithubState,
    Release,
    is_semver,
    next_patch,
    semver_key,
)
from devsecops_dojo.engine import (
    OperationRefused,
    WorkspaceManager,
    build_operation,
    delivery_intents,
    prepare_workspace,
)
from devsecops_dojo.events import Kind
from devsecops_dojo.gitio import Git
from devsecops_dojo.projections import project
from devsecops_dojo.projections.delivery import EMPTY_TEXT, announce_delivery
from devsecops_dojo.scenarios import LoadedScenario, parse_scenario
from devsecops_dojo.scenarios.context import SetupError
from devsecops_dojo.scenarios.loader import ScenarioError
from devsecops_dojo.wsfs import Layout

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures" / "migrations"
WAIT = 120.0
WHEEL = "inventory-1.2.0-py3-none-any.whl"
WS = "no_ai.livraison.A"

PRE_10_2_DIGESTS = {
    "v0.1.0": "1d0ef48d354bfd675a7d01cfffbbc595015382c4a671736118a5f2b7a237d16a",
    "v0.2.0": "1bec4f5da90971795fd4cc1c8e3c463c773babfd526d666ac776d457d1686360",
}
"""`canonical_digest` des fixtures, calculé par l'application d'avant la 10.2 (schéma 1)."""

SCENARIO = """\
schema_version: 1
scenario_id: livraison
mode: A
title_text: Livraison
tracks: [no_ai]
setup:
  - op: exercise_stage
    stage: base
  - op: replace_in_file
    path: pyproject.toml
    old: 'version = "0.1.0"'
    new: 'version = "1.2.0"'
  - op: commit
    message: Version 1.2.0
    as: version
  - op: push
    branch: main
  - op: install_hooks
{extra}"""
TAGGED = "  - op: tag\n    name: v1.2.0\n    push: true\n    as: release\n"
MISMATCH = "  - op: tag\n    name: v1.3.0\n    push: true\n"
LOCAL = "  - op: tag\n    name: v1.3.0\n"


def _loaded(extra: str) -> LoadedScenario:
    text = SCENARIO.format(extra=extra)
    return LoadedScenario(
        parse_scenario(text, "livraison.A.yaml"), Path("livraison.A.yaml"), "0" * 64
    )


def _prepare(settings: Settings, git_path: Path, extra: str = TAGGED) -> tuple[Layout, Git]:
    prepared = prepare_workspace(_loaded(extra), "no_ai", settings=settings, git_path=git_path)
    return prepared.layout, Git.for_workspace(git_path, prepared.layout.root, settings)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


def _link_python(data_dir: Path) -> None:
    """Interpréteurs gérés de `DEVSECOPS_DOJO_EXERCISE_DATA`, liés dans `<data>/uv-cache/python`."""
    source = Path(os.environ["DEVSECOPS_DOJO_EXERCISE_DATA"]) / "uv-cache" / "python"
    link = data_dir / "uv-cache" / "python"
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(source), str(link))
    else:
        link.symlink_to(source, target_is_directory=True)


@pytest.fixture
def build_settings(tmp_path: Path) -> Settings:
    """Réglages d'un espace où `uv build` trouve son interpréteur, hors ligne."""
    if not os.environ.get("DEVSECOPS_DOJO_EXERCISE_DATA"):
        if os.environ.get("CI"):
            pytest.fail("DEVSECOPS_DOJO_EXERCISE_DATA est requis en CI pour les builds réels")
        pytest.skip("pas d'interpréteur géré préchargé (DEVSECOPS_DOJO_EXERCISE_DATA)")
    data = tmp_path / "data"
    _link_python(data)
    return Settings(data_dir=data)


def _reason(git: Git, layout: Layout, tag: str) -> str:
    with pytest.raises(github_sim.GithubSimError) as caught:
        github_sim.build_candidate(git, layout, tag)
    return f"{caught.value.cause_text} {caught.value.action_text}"


# --- SemVer et texte du hook --------------------------------------------------------------------


def test_semver_et_version_suivante() -> None:
    assert is_semver("v1.2.0") and is_semver("1.2.0-rc.1+build.5")
    assert not is_semver("v1.2") and not is_semver("release")
    assert next_patch("v1.2.0") == "v1.2.1" and next_patch("2.0.9-rc.1") == "2.0.10"
    assert next_patch("release") is None
    assert semver_key("v1.10.0") > semver_key("v1.9.3") > semver_key("v1.9.3-rc.1")
    assert semver_key("v1.2") is None


def test_texte_du_refus_d_un_tag_publie() -> None:
    assert github_sim.published_tag_refusal("v1.2.0") == (
        "Refusé par le GitHub simulé : la version `v1.2.0` est déjà publiée. "
        "Une version publiée ne se réécrit pas : publiez `v1.2.1`.\n"
    )
    assert github_sim.published_tag_refusal("prod").endswith(
        "ne se réécrit pas : publiez une nouvelle version.\n"
    )


def test_pre_receive_juge_les_tags_sur_leur_ancienne_valeur(tmp_path: Path) -> None:
    origin = tmp_path / "ws" / "origin.git"
    (origin / "objects").mkdir(parents=True)
    (origin / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    old, new, zero = "1" * 40, "2" * 40, "0" * 40

    def push(*lines: str) -> tuple[int, str]:
        err = io.StringIO()
        code = hooks.pre_receive(origin, io.StringIO("".join(f"{x}\n" for x in lines)), err)
        return code, err.getvalue()

    assert push(f"{zero} {new} refs/tags/v1.3.0") == (0, "")  # créer un tag reste libre
    moved = push(f"{old} {new} refs/tags/v1.2.0")
    deleted = push(f"{old} {zero} refs/tags/v1.2.0")
    for code, text in (moved, deleted):
        assert code == hooks.EXIT_REFUSED
        assert text == github_sim.published_tag_refusal("v1.2.0")


# --- Migration 1 -> 2 et empreinte --------------------------------------------------------------


@pytest.mark.parametrize("version", sorted(PRE_10_2_DIGESTS))
def test_github_json_publie_migre_sans_changer_l_empreinte(tmp_path: Path, version: str) -> None:
    layout = Layout(tmp_path / "ws")
    layout.root.mkdir()
    shutil.copy(FIXTURES / version / "github.json", layout.github_json)
    before = layout.github_json.read_bytes()
    assert json.loads(before)["schema_version"] == 1

    state = github_sim.load(layout)

    assert state.schema_version == 2
    assert state.deliveries == Deliveries()
    assert state.deliveries.model_dump(mode="json") == {
        "approvals_required": 1,
        "releases": [],
        "environments": {
            "staging": {"serving": None, "history": [], "probe": None},
            "prod": {"serving": None, "history": [], "probe": None},
        },
    }
    assert github_sim.canonical_digest(layout) == PRE_10_2_DIGESTS[version]
    assert layout.github_json.read_bytes() == before  # migré en mémoire seulement


def test_la_migration_ajoute_sans_retirer() -> None:
    data = {"schema_version": 1, "next_number": 3, "pulls": [], "protections": []}
    migrated = github_sim.MIGRATIONS[1](dict(data))
    assert {k: migrated[k] for k in data} == data
    assert migrated["deliveries"] == github_sim.DEFAULT_DELIVERIES
    # Deux migrations ne partagent pas la même valeur par défaut (copie profonde).
    migrated["deliveries"]["releases"].append("x")
    assert github_sim.DEFAULT_DELIVERIES["releases"] == []


def _state_with(release: Release) -> GithubState:
    return GithubState(deliveries=Deliveries(releases=[release]))


def test_l_empreinte_ignore_sortie_heure_et_sha256_de_la_roue(tmp_path: Path) -> None:
    layout = Layout(tmp_path / "ws")
    layout.root.mkdir()
    sha = "a" * 40

    def digest(state: GithubState) -> str | None:
        layout.github_json.write_text(state.model_dump_json(), encoding="utf-8")
        return github_sim.canonical_digest(layout)

    empty = digest(GithubState())
    built = Release(
        tag="v1.2.0",
        commit_sha=sha,
        project_version="1.2.0",
        build=Build(state="success", output="Successfully built", exit_code=0),
        artifact={"path": f"artifacts/v1.2.0/{WHEEL}", "file_name": WHEEL, "sha256": "1" * 64},
    )
    first = digest(_state_with(built))
    other = built.model_copy(
        update={
            "build": Build(state="success", output="autre sortie", exit_code=0),
            "artifact": built.artifact.model_copy(update={"sha256": "2" * 64}),
        }
    )
    assert first != empty
    assert digest(_state_with(other)) == first
    failed = built.model_copy(
        update={"build": Build(state="failure", exit_code=2), "artifact": None}
    )
    assert digest(_state_with(failed)) != first


# --- Refus du build (409) -----------------------------------------------------------------------


def test_build_accepte_un_tag_annote_semver_publie(settings: Settings, git_path: Path) -> None:
    layout, git = _prepare(settings, git_path)
    commit = git.internal("rev-parse", "HEAD", cwd=layout.repo).strip()
    candidate = github_sim.build_candidate(git, layout, "v1.2.0")
    assert candidate == github_sim.BuildCandidate("v1.2.0", commit, "1.2.0")
    tag = github_sim.origin_tags(git, layout)["v1.2.0"]
    assert tag.annotated and tag.object_sha != commit


def test_tag_local_ou_absent_refuse(settings: Settings, git_path: Path) -> None:
    layout, git = _prepare(settings, git_path, TAGGED + LOCAL)
    local = _reason(git, layout, "v1.3.0")
    assert local == (
        "Le tag `v1.3.0` n'est pas encore sur origin : une version se construit depuis origin, "
        "jamais depuis le poste. Poussez d'abord le tag : `git push origin v1.3.0`."
    )
    absent = _reason(git, layout, "v9.9.9")
    assert absent == (
        "Le tag `v9.9.9` n'existe pas sur origin. "
        "Poussez d'abord le tag : `git push origin v9.9.9`."
    )


def test_version_discordante_refusee_avant_le_build_sans_artefact(
    settings: Settings, git_path: Path
) -> None:
    layout, git = _prepare(settings, git_path, MISMATCH)
    expected = (
        "Construction refusée : le projet porte la version 1.2.0 (`pyproject.toml`) et le tag "
        "`v1.3.0`. Ils doivent concorder : corrigez la version, committez, puis posez un "
        "nouveau tag."
    )
    assert _reason(git, layout, "v1.3.0") == expected
    with pytest.raises(github_sim.GithubSimError):
        delivery.build_release(git, layout, settings, "v1.3.0")
    assert github_sim.load(layout).deliveries.releases == []
    assert not layout.artifacts.exists() and not (layout.ci / "build-v1.3.0").exists()


def test_tag_leger_ou_non_semver_refuse(settings: Settings, git_path: Path) -> None:
    extra = (
        "  - op: tag\n    name: v2.0.0\n    annotated: false\n    push: true\n"
        "  - op: tag\n    name: livraison\n    push: true\n"
    )
    layout, git = _prepare(settings, git_path, extra)
    assert _reason(git, layout, "v2.0.0").startswith("Le tag `v2.0.0` est un tag léger")
    assert _reason(git, layout, "livraison").startswith(
        "Le tag `livraison` ne suit pas SemVer (MAJEUR.MINEUR.CORRECTIF)"
    )


def _manager(settings: Settings, git_path: Path) -> WorkspaceManager:
    delivery_intents.register_intents()
    return WorkspaceManager(settings, git_path=git_path, watch=False)


def test_l_intention_refuse_en_409_sans_rien_ecrire(settings: Settings, git_path: Path) -> None:
    layout, _ = _prepare(settings, git_path, TAGGED + LOCAL)
    manager = _manager(settings, git_path)
    try:
        engine = manager.get(WS)
        with pytest.raises(OperationRefused) as caught:
            build_operation(engine, "delivery_build", {"tag": "v1.3.0"})
        assert caught.value.reason_text.endswith(
            "Poussez d'abord le tag : `git push origin v1.3.0`."
        )
        with pytest.raises(OperationRefused):
            build_operation(engine, "delivery_build", {"tag": "--force"})  # corps invalide (422)
    finally:
        manager.close()
    assert github_sim.load(layout).deliveries.releases == []


# --- Tag publié immuable : le vrai git refuse -------------------------------------------------


@pytest.mark.slow
def test_un_tag_publie_ne_se_deplace_ni_ne_se_supprime(settings: Settings, git_path: Path) -> None:
    layout, git = _prepare(settings, git_path)
    published = git.internal("rev-parse", "refs/tags/v1.2.0", cwd=layout.origin).strip()
    repo = layout.repo
    env = {
        f"GIT_{who}_{what}": value
        for who in ("AUTHOR", "COMMITTER")
        for what, value in (("NAME", "t"), ("EMAIL", "t@exemple.test"))
    }
    git.internal("commit", "-q", "--allow-empty", "-m", "suite", cwd=repo, extra_env=env)
    git.internal("tag", "-f", "-a", "-m", "déplacé", "v1.2.0", cwd=repo, extra_env=env)
    refusal = github_sim.published_tag_refusal("v1.2.0").strip()

    forced = git.run("push", "-f", "origin", "v1.2.0", cwd=repo)
    deleted = git.run("push", "origin", ":v1.2.0", cwd=repo)

    for result in (forced, deleted):
        assert not result.ok
        assert refusal in result.stderr
    assert git.internal("rev-parse", "refs/tags/v1.2.0", cwd=layout.origin).strip() == published
    git.internal("tag", "-a", "-m", "suivante", "v1.2.1", cwd=repo, extra_env=env)
    assert git.run("push", "origin", "v1.2.1", cwd=repo).ok  # un nouveau tag passe


@pytest.mark.slow
def test_au_terminal_la_sortie_de_git_est_suivie_du_refus(
    settings: Settings, git_path: Path
) -> None:
    from devsecops_dojo.terminal import TerminalLine, build_terminal_line

    layout, git = _prepare(settings, git_path)
    env = {
        f"GIT_{who}_{what}": value
        for who in ("AUTHOR", "COMMITTER")
        for what, value in (("NAME", "t"), ("EMAIL", "t@exemple.test"))
    }
    git.internal("commit", "-q", "--allow-empty", "-m", "suite", cwd=layout.repo, extra_env=env)
    git.internal("tag", "-f", "-a", "-m", "déplacé", "v1.2.0", cwd=layout.repo, extra_env=env)
    refusal = github_sim.published_tag_refusal("v1.2.0").strip()
    manager = _manager(settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        outputs = {}
        for line in (
            "git push -f origin v1.2.0",
            "git push origin :v1.2.0",
            "git push origin v1.2.0",
        ):
            op = build_terminal_line(engine, TerminalLine(line=line))
            assert engine.submit(op).result(WAIT).code != 0
            outputs[line] = [
                (e.payload["stream"], e.payload["text"])
                for e in events
                if e.kind == Kind.TERMINAL_OUTPUT and e.op_id == op.op_id
            ]
    finally:
        manager.close()
    for line in ("git push -f origin v1.2.0", "git push origin :v1.2.0"):
        streams = outputs[line]
        assert streams[-1] == ("app", refusal), streams  # après la sortie réelle de git
        assert any(refusal in text for stream, text in streams if stream != "app")  # remote:
    # Sans force, git refuse lui-même (« already exists ») : le GitHub simulé n'y est pour rien.
    assert ("app", refusal) not in outputs["git push origin v1.2.0"]


# --- Instantanés : `artifacts/` copié, hors empreinte (AD-6) ------------------------------------


def test_artifacts_copie_dans_les_instantanes_et_retire_a_la_restauration(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    from devsecops_dojo.engine.fingerprint import fingerprint
    from devsecops_dojo.engine.snapshots import restore_snapshot, take_snapshot

    layout, git = _prepare(settings, git_path)
    github_sim.start_build(layout, github_sim.build_candidate(git, layout, "v1.2.0"))
    wheel = tmp_path / "dist" / WHEEL
    wheel.parent.mkdir()
    wheel.write_bytes(b"roue")
    release = github_sim.record_build(layout, "v1.2.0", "success", exit_code=0, wheel=wheel)
    assert release.artifact.sha256 == hashlib.sha256(b"roue").hexdigest()
    digest = fingerprint(layout, git)
    (layout.artifacts / "v1.2.0" / WHEEL).write_bytes(b"autre")
    assert fingerprint(layout, git) == digest  # la roue est hors de l'empreinte
    built = take_snapshot(layout, git, settings, reason="essai")
    assert (built.path / "artifacts" / "v1.2.0" / WHEEL).read_bytes() == b"autre"
    restore_snapshot(layout, git, settings, 0)  # instantané du setup : aucune version construite
    assert not layout.artifacts.exists()
    assert github_sim.load(layout).deliveries.releases == []
    restore_snapshot(layout, git, settings, built.snapshot_id)
    assert (layout.artifacts / "v1.2.0" / WHEEL).read_bytes() == b"autre"


# --- Ops de setup ---------------------------------------------------------------------------------


def test_ops_tag_et_build_release_valident_leurs_arguments() -> None:
    for extra in (
        "  - op: tag\n    name: 'v1 2'\n",
        "  - op: tag\n    name: v1..2\n",
        "  - op: tag\n    name: v1.2.0\n    target: --all\n",
        "  - op: build_release\n    tag: v1.2.0\n    expect: maybe\n",
        "  - op: build_release\n",
    ):
        with pytest.raises(ScenarioError):
            parse_scenario(SCENARIO.format(extra=extra), "livraison.A.yaml")


def test_op_tag_pose_un_tag_annote_date_fixe_et_le_pousse(
    settings: Settings, git_path: Path
) -> None:
    layout, git = _prepare(settings, git_path)
    record = git.internal(
        "for-each-ref",
        "--format=%(objecttype) %(taggername) %(taggerdate:iso-strict) %(contents:subject)",
        "refs/tags/v1.2.0",
        cwd=layout.origin,
    ).strip()
    assert record.startswith("tag ") and record.endswith(" Version v1.2.0")
    assert "2026-01-05T09:" in record
    assert github_sim.origin_tags(git, layout).keys() == {"v1.2.0"}


def test_op_build_release_refuse_un_tag_non_pousse(settings: Settings, git_path: Path) -> None:
    with pytest.raises(SetupError, match="n'est pas encore sur origin"):
        _prepare(settings, git_path, LOCAL + "  - op: build_release\n    tag: v1.3.0\n")


# --- Contenu : content/delivery.yaml -------------------------------------------------------------


def test_delivery_yaml_livre_et_strict(tmp_path: Path) -> None:
    spec = delivery.load_delivery(Settings())
    assert spec.build.tool == "uv"
    assert spec.build.argv == [
        "build",
        "--wheel",
        "--offline",
        "--no-python-downloads",
        "--out-dir",
        "{out}",
    ]
    assert spec.probe.argv == ["-P", "-m", "inventory.health"]
    bad = tmp_path / "delivery.yaml"
    for text in (
        "schema_version: 1\nbuild: {argv: [build]}\nprobe: {argv: [x]}\ninconnu: 1\n",
        "schema_version: 1\nbuild: {argv: ['{repo}']}\nprobe: {argv: [x]}\n",
        "schema_version: 2\nbuild: {argv: [build]}\nprobe: {argv: [x]}\n",
    ):
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(delivery.DeliveryError, match="absente ou invalide"):
            delivery.load_delivery(Settings(), bad)
    with pytest.raises(ValidationError):
        delivery.BuildSpec(argv=[])


def test_les_gabarits_se_construisent_sans_changer_leur_lock() -> None:
    content = ROOT.parent / "content" / "exercise"
    for track in ("llm", "no_ai"):
        text = (content / track / "pyproject.toml").read_text(encoding="utf-8")
        assert '[build-system]\nrequires = ["uv_build>=0.11"]\nbuild-backend = "uv_build"' in text
        assert "[tool.uv]\npackage = false" in text
        assert (content / track / "src" / "inventory" / "health.py").is_file()


def test_la_version_de_uv_en_cours_satisfait_le_backend_des_gabarits() -> None:
    """Le backend `uv_build` intégré à uv ne sert que si la version de uv en cours satisfait
    `build-system.requires` ; sinon uv irait chercher `uv_build` sur le réseau, et le build
    hors ligne échouerait. La plage doit admettre toute version de uv de la table Stack."""
    import tomllib

    from packaging.requirements import Requirement

    from devsecops_dojo.registry import load_registry
    from devsecops_dojo.toolrun import resolve

    status = resolve("uv", Settings())
    if not status.ok:
        pytest.skip(f"uv indisponible : {status.reason}")
    minimum = load_registry(settings=Settings()).get("uv").min_version
    content = ROOT.parent / "content" / "exercise"
    for track in ("llm", "no_ai"):
        data = tomllib.loads((content / track / "pyproject.toml").read_text(encoding="utf-8"))
        [requirement] = [Requirement(r) for r in data["build-system"]["requires"]]
        assert requirement.name in {"uv_build", "uv-build"}
        assert requirement.specifier.contains(status.version, prereleases=True), (
            f"uv {status.version} hors de « {requirement} » ({track}) : le build hors ligne "
            "irait chercher uv_build sur le réseau"
        )
        assert requirement.specifier.contains(minimum), (track, minimum)


# --- Projection : l'onglet Livraison -------------------------------------------------------------


def _remote(settings: Settings, git_path: Path, layout: Layout) -> dict:
    git = Git.for_workspace(git_path, layout.root, settings)
    return project(git, layout).views.model_dump(mode="json")["remote"]


def test_onglet_livraison_lignes_de_version(settings: Settings, git_path: Path) -> None:
    layout, git = _prepare(settings, git_path, TAGGED + LOCAL)
    remote = _remote(settings, git_path, layout)
    assert remote["delivery_tab"] is True
    rows = remote["delivery"]["rows"]
    assert [(r["tag"], r["on_origin"], r["can_build"]) for r in rows] == [
        ("v1.3.0", False, False),
        ("v1.2.0", True, True),
    ]
    assert rows[0]["origin_text"] == "pas encore sur origin"
    assert rows[0]["build_disabled_text"] == "Poussez d'abord le tag : `git push origin v1.3.0`."
    assert rows[1]["element_id"] == "tag:v1.2.0" and rows[1]["artifact"] is None
    assert remote["delivery"]["empty_text"] == EMPTY_TEXT


def test_sans_tag_annote_sur_origin_pas_d_onglet(settings: Settings, git_path: Path) -> None:
    layout, _ = _prepare(settings, git_path, LOCAL)
    remote = _remote(settings, git_path, layout)
    assert remote["delivery_tab"] is False
    assert [r["tag"] for r in remote["delivery"]["rows"]] == ["v1.3.0"]


def test_annonce_de_fin_de_build() -> None:
    from devsecops_dojo.contracts.remote import BuildArtifact, DeliveryView, ReleaseRow

    def view(state: str | None) -> DeliveryView:
        artifact = None
        if state is not None:
            artifact = BuildArtifact(
                element_id="artifact:v1.2.0",
                tag="v1.2.0",
                state=state,
                state_text="x",
                file_name=WHEEL if state == "success" else "",
                commit_short="abcdef0",
                a11y_name_text="x",
            )
        row = ReleaseRow(
            element_id="tag:v1.2.0",
            tag="v1.2.0",
            commit_sha="a" * 40,
            short_sha="aaaaaaa",
            on_origin=True,
            artifact=artifact,
            a11y_name_text="x",
        )
        return DeliveryView(rows=[row])

    assert announce_delivery(view("running"), view("success")) == (
        f"v1.2.0 construite : `{WHEEL}`."
    )
    assert announce_delivery(view(None), view("failure")).startswith(
        "La construction de v1.2.0 a échoué"
    )
    assert announce_delivery(view("success"), view("success")) == ""


# --- Builds réels (hors ligne) -------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.slow
def test_build_hors_ligne_par_l_intention_puis_meme_empreinte(
    build_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, git = _prepare(build_settings, git_path)
    manager = _manager(build_settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        op = build_operation(engine, "delivery_build", {"tag": "v1.2.0"})
        assert engine.submit(op).result(WAIT).code == 0
    finally:
        manager.close()
    release = github_sim.load(layout).deliveries.release("v1.2.0")
    assert release is not None and release.build.state == "success", release
    assert release.build.exit_code == 0
    assert release.commit_sha == git.internal("rev-parse", "HEAD", cwd=layout.repo).strip()
    wheel = layout.artifacts / "v1.2.0" / WHEEL
    assert release.artifact.model_dump() == {
        "path": f"artifacts/v1.2.0/{WHEEL}",
        "file_name": WHEEL,
        "sha256": _sha256(wheel),
    }
    assert sorted(p.name for p in (layout.artifacts / "v1.2.0").iterdir()) == [WHEEL]
    assert not (layout.ci / "build-v1.2.0").exists()  # arbre jetable
    states = [e.payload["state"] for e in events if e.kind == Kind.DELIVERY_UPDATED]
    assert states == ["running", "success"]
    assert {e.payload["element_id"] for e in events if e.kind == Kind.DELIVERY_UPDATED} == {
        "artifact:v1.2.0"
    }
    texts = [e.payload.get("text", "") for e in events if e.kind == Kind.TERMINAL_OUTPUT]
    assert f"v1.2.0 construite : `{WHEEL}`." in texts
    # Projection : la carte montre ✓, la roue, le commit et l'empreinte abrégée.
    remote = _remote(build_settings, git_path, layout)
    card = remote["delivery"]["rows"][0]["artifact"]
    assert (card["state"], card["state_text"], card["file_name"]) == ("success", "Réussi", WHEEL)
    assert card["digest_text"] == f"sha256:{release.artifact.sha256[:12]}"
    assert card["commit_short"] == release.commit_sha[:7]
    assert remote["delivery"]["rows"][0]["can_build"] is False
    # Pas de reconstruction d'une version construite.
    with pytest.raises(github_sim.GithubSimError, match="déjà construite"):
        github_sim.build_candidate(git, layout, "v1.2.0")
    # Un second espace, même commit (setup à dates fixes) : même empreinte de roue.
    other_settings = Settings(data_dir=tmp_path / "autre")
    _link_python(other_settings.resolved_data_dir())
    other, other_git = _prepare(
        other_settings, git_path, TAGGED + "  - op: build_release\n    tag: v1.2.0\n"
    )
    again = github_sim.load(other).deliveries.release("v1.2.0")
    assert again.commit_sha == release.commit_sha
    assert again.artifact.sha256 == release.artifact.sha256


@pytest.mark.slow
def test_build_en_echec_garde_la_sortie_sans_artefact(
    build_settings: Settings, git_path: Path
) -> None:
    # Sans le dossier du paquet, `uv_build` échoue : la sortie réelle de l'outil est gardée.
    extra = (
        "  - op: replace_in_file\n    path: pyproject.toml\n"
        "    old: 'version = \"1.2.0\"'\n    new: 'version = \"1.2.1\"'\n"
        "  - op: replace_in_file\n    path: pyproject.toml\n"
        "    old: 'name = \"inventory\"'\n    new: 'name = \"inventaire\"'\n"
        "  - op: commit\n    message: Renomme\n"
        "  - op: push\n    branch: main\n"
        "  - op: tag\n    name: v1.2.1\n    push: true\n"
        "  - op: build_release\n    tag: v1.2.1\n    expect: failure\n"
    )
    layout, git = _prepare(build_settings, git_path, extra)
    release = github_sim.load(layout).deliveries.release("v1.2.1")
    assert release.build.state == "failure" and release.artifact is None
    assert release.build.exit_code not in (0, None)
    assert "inventaire" in release.build.output  # la sortie verbatim de uv nomme le module
    assert not (layout.artifacts / "v1.2.1").exists()
    with pytest.raises(github_sim.GithubSimError, match="a échoué"):
        github_sim.build_candidate(git, layout, "v1.2.1")
    card = _remote(build_settings, git_path, layout)["delivery"]["rows"][0]["artifact"]
    assert card["state_text"] == "Échec" and card["file_name"] == "" and card["digest_text"] == ""
    assert card["no_artifact_text"] == (
        "Aucun artefact n'a été créé. Corrigez, puis publiez une nouvelle version (`v1.2.2`) : "
        "une version publiée ne se réécrit pas."
    )


@pytest.mark.slow
def test_erreur_de_l_outil_se_relance(settings: Settings, git_path: Path) -> None:
    """Une erreur de l'outil (délai, outil absent, roue manquante) ne laisse aucun artefact et
    se relance, contrairement à un échec."""
    layout, git = _prepare(settings, git_path)
    candidate = github_sim.build_candidate(git, layout, "v1.2.0")
    github_sim.start_build(layout, candidate)
    github_sim.record_build(layout, "v1.2.0", "error", output="uv est indisponible.")
    errored = github_sim.load(layout).deliveries.release("v1.2.0")
    assert errored.build.state == "error" and errored.artifact is None
    card = _remote(settings, git_path, layout)["delivery"]["rows"][0]["artifact"]
    assert card["can_rebuild"] is True
    assert card["tool_error_text"] == "Ce n'est pas un défaut de votre code."
    assert github_sim.build_candidate(git, layout, "v1.2.0") == candidate  # relance permise
    # Un code 0 sans roue est une erreur de l'outil, pas une réussite.
    github_sim.start_build(layout, candidate)
    done = github_sim.record_build(layout, "v1.2.0", "success", output="", exit_code=0)
    assert done.build.state == "error" and done.artifact is None


# --- Version jamais bloquée en `running` (revue, passe 1) ---------------------------------------


def test_une_exception_pendant_le_build_ne_laisse_pas_la_version_en_cours(
    settings: Settings, git_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, git = _prepare(settings, git_path)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("panne imprévue")

    monkeypatch.setattr(delivery, "run_build", broken)
    with pytest.raises(RuntimeError):
        delivery.build_release(git, layout, settings, "v1.2.0")
    release = github_sim.load(layout).deliveries.release("v1.2.0")
    assert release.build.state == "error" and release.artifact is None
    assert delivery.INTERRUPTED_TEXT in release.build.output
    assert github_sim.build_candidate(git, layout, "v1.2.0").tag == "v1.2.0"  # relançable


def test_une_roue_impossible_a_copier_donne_une_erreur(
    settings: Settings, git_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, git = _prepare(settings, git_path)
    github_sim.start_build(layout, github_sim.build_candidate(git, layout, "v1.2.0"))
    wheel = tmp_path / WHEEL
    wheel.write_bytes(b"roue")

    def locked(*_args: object) -> None:
        raise PermissionError("fichier verrouillé")

    monkeypatch.setattr(github_sim.wsfs, "write_bytes", locked)
    done = github_sim.record_build(layout, "v1.2.0", "success", exit_code=0, wheel=wheel)
    assert done.build.state == "error" and done.artifact is None
    assert "PermissionError" in done.build.output


def test_un_build_interrompu_par_un_arret_redevient_relancable_a_l_ouverture(
    settings: Settings, git_path: Path
) -> None:
    layout, git = _prepare(settings, git_path)
    github_sim.start_build(layout, github_sim.build_candidate(git, layout, "v1.2.0"))
    manager = _manager(settings, git_path)  # l'application redémarre : aucun build vivant
    try:
        manager.get(WS)
    finally:
        manager.close()
    release = github_sim.load(layout).deliveries.release("v1.2.0")
    assert release.build.state == "error"
    assert release.build.output == github_sim.ABANDONED_BUILD_TEXT
    card = _remote(settings, git_path, layout)["delivery"]["rows"][0]["artifact"]
    assert card["can_rebuild"] is True


def test_un_tag_de_tag_mene_a_son_commit(settings: Settings, git_path: Path) -> None:
    layout, git = _prepare(settings, git_path)
    who = {"GIT_COMMITTER_NAME": "Apprenant", "GIT_COMMITTER_EMAIL": "apprenant@example.invalid"}
    git.internal(
        "tag", "-a", "-m", "Tag d'un tag", "v1.2.1", "v1.2.0", cwd=layout.repo, extra_env=who
    )
    commit = git.internal("rev-parse", "HEAD", cwd=layout.repo).strip()
    nested = gitio.tags(git, layout.repo)["v1.2.1"]
    assert nested.annotated and nested.commit_sha == commit
