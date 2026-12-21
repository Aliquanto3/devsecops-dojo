"""Mise à jour sans perte (Story 12.2, AD-20) : migrations numérotées et fichiers des versions
publiées.

Les fixtures de `tests/fixtures/migrations/<version>/` ont été produites en jouant les versions
taguées (méthode dans la fiche 12.2) ; ajouter une version = ajouter son dossier.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from devsecops_dojo import github_sim, progress
from devsecops_dojo.contracts import AppError
from devsecops_dojo.contracts.github import GITHUB_SCHEMA_VERSION
from devsecops_dojo.contracts.migrations import (
    FutureSchemaVersionError,
    MigrationContractError,
    SchemaVersionError,
    check_registry,
    migrate,
    schema_version,
)
from devsecops_dojo.engine import runfile
from devsecops_dojo.engine.runfile import RUN_SCHEMA_VERSION, RunFileError, load_run
from devsecops_dojo.progress import (
    FutureSchemaError,
    UnreadableDataError,
    ensure_progress,
    load_progress,
)
from devsecops_dojo.progress.facts import ProgressStore
from devsecops_dojo.wsfs import Layout

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "migrations"
FILES = ("progress.json", "github.json", "run.json", "install.json")
VERSIONS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


def _doc(version: int, **extra: Any) -> dict[str, Any]:
    return {"schema_version": version, **extra}


# ------------------------------------------------------------------ le mécanisme commun
def test_migrate_enchaine_les_migrations_dans_l_ordre_sans_toucher_l_original() -> None:
    calls: list[int] = []

    def to_2(data: dict[str, Any]) -> dict[str, Any]:
        calls.append(data["schema_version"])
        return {**data, "b": data["a"] * 2}

    def to_3(data: dict[str, Any]) -> dict[str, Any]:
        calls.append(data["schema_version"])
        return {**data, "c": data["b"] + 1}

    original = _doc(1, a=5, nested={"x": [1]})
    got = migrate(original, 3, {1: to_2, 2: to_3})

    assert got == {"schema_version": 3, "a": 5, "b": 10, "c": 11, "nested": {"x": [1]}}
    assert calls == [1, 2]
    assert original == _doc(1, a=5, nested={"x": [1]})
    got["nested"]["x"].append(2)
    assert original["nested"] == {"x": [1]}  # copie profonde


def test_migrate_a_la_version_courante_rend_une_copie_egale() -> None:
    original = _doc(2, a=1)
    got = migrate(original, 2, {1: lambda d: d})
    assert got == original and got is not original


def test_une_migration_ne_modifie_pas_le_document_qu_on_lui_donne_a_l_appelant() -> None:
    original = _doc(1, a=1)

    def mutating(data: dict[str, Any]) -> dict[str, Any]:
        data["a"] = 99
        return data

    assert migrate(original, 2, {1: mutating})["a"] == 99
    assert original["a"] == 1


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"schema_version": None},
        {"schema_version": "1"},
        {"schema_version": 0},
        {"schema_version": -1},
        {"schema_version": True},
        {"schema_version": 1.0},
        ["schema_version", 1],
        "texte",
    ],
)
def test_version_absente_ou_invalide(data: object) -> None:
    with pytest.raises(SchemaVersionError):
        migrate(data, 1, {})
    with pytest.raises(SchemaVersionError):
        schema_version(data)


def test_version_future_signalee_avec_les_deux_versions() -> None:
    with pytest.raises(FutureSchemaVersionError) as info:
        migrate(_doc(3), 2, {1: lambda d: d})
    assert (info.value.version, info.value.current) == (3, 2)


def test_migration_manquante() -> None:
    with pytest.raises(MigrationContractError, match="depuis la version 2"):
        migrate(_doc(1), 3, {1: lambda d: d})


def test_une_migration_qui_retire_une_cle_est_refusee() -> None:
    def drop(data: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in data.items() if k != "facts"}

    with pytest.raises(MigrationContractError, match=r"retire \['facts'\]"):
        migrate(_doc(1, facts=[]), 2, {1: drop})


@pytest.mark.parametrize(
    ("current", "registry", "ok"),
    [
        (1, {}, True),
        (3, {1: None, 2: None}, True),
        (3, {1: None}, False),
        (2, {1: None, 2: None}, False),
        (1, {1: None}, False),
        (3, {2: None, 3: None}, False),
    ],
)
def test_check_registry(current: int, registry: dict, ok: bool) -> None:
    if ok:
        check_registry(current, registry)
    else:
        with pytest.raises(MigrationContractError):
            check_registry(current, registry)


@pytest.mark.parametrize(
    ("current", "registry"),
    [
        (progress.SCHEMA_VERSION, progress.MIGRATIONS),
        (RUN_SCHEMA_VERSION, runfile.MIGRATIONS),
        (GITHUB_SCHEMA_VERSION, github_sim.MIGRATIONS),
    ],
    ids=["progress", "run", "github"],
)
def test_chaque_proprietaire_a_un_registre_complet(current: int, registry: dict) -> None:
    check_registry(current, registry)


# ------------------------------------------------------------- les fixtures de chaque version
def test_les_fixtures_couvrent_les_versions_publiees() -> None:
    assert {"v0.1.0", "v0.2.0"} <= set(VERSIONS)
    for version in VERSIONS:
        assert sorted(p.name for p in (FIXTURES / version).iterdir()) == sorted(FILES)


def _place(tmp_path: Path, version: str) -> tuple[Path, Layout]:
    """Dossier de données comme l'aurait laissé `version` : fichiers copiés à leur place."""
    data_dir = tmp_path / "data"
    layout = Layout(root=data_dir / "workspaces" / "llm" / "reprise.A")
    layout.root.mkdir(parents=True)
    source = FIXTURES / version
    shutil.copy(source / "progress.json", data_dir / "progress.json")
    shutil.copy(source / "install.json", data_dir / "install.json")
    shutil.copy(source / "run.json", layout.run_json)
    shutil.copy(source / "github.json", layout.github_json)
    return data_dir, layout


def _snapshot(*paths: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in paths}


@pytest.mark.parametrize("version", VERSIONS)
def test_run_json_d_une_version_publiee(tmp_path: Path, version: str) -> None:
    _, layout = _place(tmp_path, version)
    before = _snapshot(layout.run_json)
    raw = json.loads(before[layout.run_json])

    run = load_run(layout)

    assert run["schema_version"] == RUN_SCHEMA_VERSION
    assert {k: v for k, v in run.items() if k != "schema_version"} == {
        k: v for k, v in raw.items() if k != "schema_version"
    }
    assert (run["scenario_id"], run["step_ids"], run["validated"]) == (
        "reprise",
        ["annuler", "ensuite"],
        ["annuler", "ensuite"],
    )
    assert run["quiz_first"] == {"annuler": {"choice_id": "branche", "correct": False}}
    assert _snapshot(layout.run_json) == before  # migré en mémoire seulement


@pytest.mark.parametrize("version", VERSIONS)
def test_github_json_d_une_version_publiee(tmp_path: Path, version: str) -> None:
    _, layout = _place(tmp_path, version)
    before = _snapshot(layout.github_json)

    state = github_sim.load(layout)

    assert state.schema_version == GITHUB_SCHEMA_VERSION
    [pull] = state.pulls
    assert (pull.number, pull.base, pull.head, pull.approvals, pull.mergeable) == (
        1,
        "main",
        "feature",
        1,
        True,
    )
    assert [c.job_id for c in pull.checks] == ["tests", "lint"]
    assert all(c.sbom == [] for c in pull.checks)  # absent en v0.1.0 : valeur par défaut
    assert [r.state for r in pull.reviews] == ["approved", "approved"]
    assert state.protections[0].required_checks == ["tests", "lint"]
    assert state.deliveries.releases == []  # migration 1 -> 2 (10.2, AD-21)
    assert github_sim.canonical_digest(layout) is not None
    assert _snapshot(layout.github_json) == before


@pytest.mark.parametrize("version", VERSIONS)
def test_progress_json_d_une_version_publiee(tmp_path: Path, version: str) -> None:
    data_dir, _ = _place(tmp_path, version)
    path = data_dir / "progress.json"
    before = _snapshot(path)
    raw = json.loads(before[path])

    data = ensure_progress(data_dir, datetime.now().astimezone())

    assert data == raw  # même version : aucun changement
    assert data["schema_version"] == progress.SCHEMA_VERSION
    assert _snapshot(path) == before
    score = ProgressStore(data_dir).progress("llm", "reprise", "A")
    assert (score.state, score.quiz_total, score.quiz_correct, score.first_try_score) == (
        "done",
        1,
        0,
        0,
    )
    assert [f["kind"] for f in ProgressStore(data_dir).facts()] == [
        "quiz_first_attempt",
        "step_validated",
        "step_validated",
        "scenario_completed",
    ]


@pytest.mark.parametrize("version", VERSIONS)
def test_install_json_d_une_version_publiee(tmp_path: Path, version: str) -> None:
    data_dir, _ = _place(tmp_path, version)
    raw = json.loads((data_dir / "install.json").read_text("utf-8"))
    assert raw["schema_version"] == 1
    assert progress._installed_at(data_dir) == raw["installed_at"]


# ------------------------------------------------- jamais de perte silencieuse (AD-20)
def _future(path: Path) -> bytes:
    data = json.loads(path.read_text("utf-8"))
    path.write_text(json.dumps({**data, "schema_version": 99}), "utf-8")
    return path.read_bytes()


def _without_version(path: Path) -> bytes:
    data = json.loads(path.read_text("utf-8"))
    del data["schema_version"]
    path.write_text(json.dumps(data), "utf-8")
    return path.read_bytes()


@pytest.mark.parametrize("version", VERSIONS)
def test_fichiers_d_une_version_future_refuses_et_conserves(tmp_path: Path, version: str) -> None:
    data_dir, layout = _place(tmp_path, version)
    progress_path = data_dir / "progress.json"
    kept = {
        progress_path: _future(progress_path),
        layout.run_json: _future(layout.run_json),
        layout.github_json: _future(layout.github_json),
    }

    with pytest.raises(FutureSchemaError) as p_err:
        ensure_progress(data_dir, datetime.now().astimezone())
    with pytest.raises(FutureSchemaError):
        ProgressStore(data_dir).facts()
    with pytest.raises(RunFileError) as r_err:
        load_run(layout)
    with pytest.raises(github_sim.GithubSimError) as g_err:
        github_sim.load(layout)

    assert p_err.value.cause_text == (
        "Le fichier progress.json a été écrit par une version plus récente de DevSecOps Dojo ; "
        "il n'a pas été modifié."
    )
    assert r_err.value.cause_text == (
        "Cet espace a été créé par une version plus récente de DevSecOps Dojo ; "
        "son fichier d'état (run.json) n'a pas été modifié."
    )
    assert g_err.value.cause_text == (
        "L'état du GitHub simulé de cet espace vient d'une version plus récente de "
        "DevSecOps Dojo ; son fichier (github.json) n'a pas été modifié."
    )
    for error in (p_err.value, r_err.value, g_err.value):
        assert isinstance(error, AppError)
        assert "Mettez DevSecOps Dojo à jour" in error.action_text
    assert _snapshot(*kept) == kept


@pytest.mark.parametrize("version", VERSIONS)
def test_fichiers_sans_version_refuses_et_conserves(tmp_path: Path, version: str) -> None:
    data_dir, layout = _place(tmp_path, version)
    progress_path = data_dir / "progress.json"
    kept = {
        progress_path: _without_version(progress_path),
        layout.run_json: _without_version(layout.run_json),
        layout.github_json: _without_version(layout.github_json),
    }

    with pytest.raises(UnreadableDataError, match="n'indique pas sa version"):
        load_progress(progress_path)
    with pytest.raises(RunFileError, match="pas de version valide"):
        load_run(layout)
    with pytest.raises(github_sim.GithubSimError, match="pas de version valide"):
        github_sim.load(layout)
    assert _snapshot(*kept) == kept


def test_une_migration_enregistree_s_applique_au_chargement(tmp_path: Path, monkeypatch) -> None:
    """Simulation d'une version 2 de `progress.json` : la migration 1 → 2 s'applique à la
    lecture, sans réécrire le fichier ; la prochaine écriture le passe en version 2."""
    data_dir, _ = _place(tmp_path, VERSIONS[0])
    path = data_dir / "progress.json"
    before = path.read_bytes()
    monkeypatch.setattr(progress, "SCHEMA_VERSION", 2)
    monkeypatch.setitem(progress.MIGRATIONS, 1, lambda d: {**d, "badges": []})

    data = load_progress(path)

    assert (data["schema_version"], data["badges"]) == (2, [])
    assert len(data["facts"]) == 4
    assert path.read_bytes() == before
    ProgressStore(data_dir).set_last_opened("llm", "reprise", "A")
    written = json.loads(path.read_text("utf-8"))
    assert (written["schema_version"], written["badges"], len(written["facts"])) == (2, [], 4)


@pytest.mark.parametrize("version", VERSIONS)
def test_une_migration_de_run_json_s_applique_au_chargement(
    tmp_path: Path, monkeypatch, version: str
) -> None:
    """Registre de test (version de production inchangée) : le `run.json` d'une version
    publiée passe par la migration 1 → 2 à la lecture, et seulement en mémoire."""
    _, layout = _place(tmp_path, version)
    before = layout.run_json.read_bytes()
    monkeypatch.setattr(runfile, "RUN_SCHEMA_VERSION", 2)
    monkeypatch.setattr(runfile, "MIGRATIONS", {1: lambda d: {**d, "hint_count": 0}})

    run = load_run(layout)

    assert (run["schema_version"], run["hint_count"], run["scenario_id"]) == (2, 0, "reprise")
    assert layout.run_json.read_bytes() == before
    runfile.save_run(layout, run)
    written = json.loads(layout.run_json.read_text("utf-8"))
    assert (written["schema_version"], written["hint_count"]) == (2, 0)


@pytest.mark.parametrize("version", VERSIONS)
def test_une_migration_de_github_json_s_applique_au_chargement(
    tmp_path: Path, monkeypatch, version: str
) -> None:
    """Registre de test : le `github.json` d'une version publiée passe par la migration 1 → 2
    dans le chemin de lecture unique de `github_sim` (`_read_raw`, sous `load` et
    `canonical_digest`), sans réécrire le fichier. La migration réelle (10.2) est éprouvée par
    `test_delivery_build.py` ; ce test s'arrête avant la validation du modèle."""
    _, layout = _place(tmp_path, version)
    before = layout.github_json.read_bytes()
    if json.loads(before)["schema_version"] >= 2:
        # Écrit après la migration 1 -> 2 (v0.3.0) : déjà à jour, la lecture le rend tel quel.
        data = github_sim._read_raw(layout)
        assert data is not None
        assert (data["schema_version"], len(data["pulls"])) == (2, 1)
        assert data["deliveries"] == json.loads(before)["deliveries"]
        return
    monkeypatch.setattr(github_sim, "GITHUB_SCHEMA_VERSION", 2)
    monkeypatch.setattr(github_sim, "MIGRATIONS", {1: lambda d: {**d, "deliveries": []}})

    data = github_sim._read_raw(layout)

    assert data is not None
    assert (data["schema_version"], data["deliveries"], len(data["pulls"])) == (2, [], 1)
    assert layout.github_json.read_bytes() == before


def test_progress_d_une_version_publiee_migre_via_les_lectures_de_faits(
    tmp_path: Path, monkeypatch
) -> None:
    """Les lectures de faits (catalogue, rapport) passent aussi par la migration."""
    data_dir, _ = _place(tmp_path, VERSIONS[-1])
    monkeypatch.setattr(progress, "SCHEMA_VERSION", 2)
    seen: list[int] = []

    def to_2(data: dict[str, Any]) -> dict[str, Any]:
        seen.append(data["schema_version"])
        return {**data, "badges": []}

    monkeypatch.setattr(progress, "MIGRATIONS", {1: to_2})
    store = ProgressStore(data_dir)

    assert len(store.facts()) == 4
    assert store.progress("llm", "reprise", "A").quiz_total == 1
    assert seen and set(seen) == {1}
