"""Lecture des fichiers d'état écrits par remplacement atomique (C2) : réessai sous Windows."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from devsecops_dojo import github_sim, progress, wsfs
from devsecops_dojo.engine.runfile import RunFileError, load_run
from devsecops_dojo.wsfs import Layout


class _Flaky:
    """Remplace `Path.read_bytes` : refuse `refusals` fois, puis lit pour de bon."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, refusals: int) -> None:
        self.calls = 0
        self.refusals = refusals
        real = Path.read_bytes

        def read_bytes(path: Path) -> bytes:
            self.calls += 1
            if self.calls <= self.refusals:
                raise PermissionError(13, "Accès refusé")
            return real(path)

        monkeypatch.setattr(Path, "read_bytes", read_bytes)
        monkeypatch.setattr(wsfs.time, "sleep", lambda _s: None)


def _windows(monkeypatch: pytest.MonkeyPatch, name: str = "nt") -> None:
    monkeypatch.setattr(wsfs.os, "name", name)


def test_deux_refus_puis_succes_sous_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "f.json"
    target.write_bytes(b"{}")
    _windows(monkeypatch)
    flaky = _Flaky(monkeypatch, 2)
    assert wsfs.read_bytes_retrying(target) == b"{}"
    assert flaky.calls == 3


def test_refus_persistant_sous_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "f.json"
    target.write_bytes(b"{}")
    _windows(monkeypatch)
    flaky = _Flaky(monkeypatch, 99)
    with pytest.raises(PermissionError):
        wsfs.read_bytes_retrying(target)
    assert flaky.calls == wsfs.READ_ATTEMPTS


def test_refus_immediat_hors_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "f.json"
    target.write_bytes(b"{}")
    _windows(monkeypatch, "posix")
    flaky = _Flaky(monkeypatch, 1)
    with pytest.raises(PermissionError):
        wsfs.read_bytes_retrying(target)
    assert flaky.calls == 1


def _layout(tmp_path: Path) -> Layout:
    layout = Layout.for_scenario(tmp_path, "t1", "s", "no_ai")
    layout.run_json.parent.mkdir(parents=True, exist_ok=True)
    return layout


def test_load_run_se_remet_d_un_refus_transitoire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _layout(tmp_path)
    wsfs.write_json(layout.run_json, {"schema_version": 1, "x": 1})
    _windows(monkeypatch)
    _Flaky(monkeypatch, 2)
    assert load_run(layout)["x"] == 1


def test_load_run_refus_persistant_garde_le_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _layout(tmp_path)
    wsfs.write_json(layout.run_json, {"schema_version": 1})
    _windows(monkeypatch)
    _Flaky(monkeypatch, 99)
    with pytest.raises(RunFileError) as err:
        load_run(layout)
    assert "Le fichier d'état de cet espace (run.json) est absent ou illisible." in str(err.value)


def test_progress_se_remet_d_un_refus_transitoire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "progress.json"
    target.write_text(json.dumps({"a": 1}), encoding="utf-8")
    _windows(monkeypatch)
    _Flaky(monkeypatch, 2)
    assert progress._read_json(target) == {"a": 1}


def test_github_sim_se_remet_d_un_refus_transitoire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Câblage : un retour à `path.read_bytes()` dans `_read_raw` ferait échouer ce test.
    layout = _layout(tmp_path)
    data = {"schema_version": github_sim.GITHUB_SCHEMA_VERSION, "x": 1}
    wsfs.write_json(layout.github_json, data)
    _windows(monkeypatch)
    _Flaky(monkeypatch, 2)
    assert github_sim._read_raw(layout)["x"] == 1


def test_read_bytes_de_l_espace_se_remet_d_un_refus_transitoire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Un refus transitoire ne doit pas passer pour un fichier absent (empreinte, vue Code).
    (tmp_path / "a.txt").write_bytes(b"contenu")
    _windows(monkeypatch)
    _Flaky(monkeypatch, 2)
    assert wsfs.read_bytes(tmp_path, "a.txt") == b"contenu"
    assert wsfs.read_bytes(tmp_path, "absent.txt") is None


def test_ecriture_de_progress_reessaie_le_remplacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "progress.json"
    target.write_text("{}", encoding="utf-8")
    real = wsfs.os.replace
    calls: list[int] = []

    def flaky_replace(src: object, dst: object) -> None:
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError(13, "Accès refusé")
        real(src, dst)  # type: ignore[arg-type]

    _windows(monkeypatch)
    monkeypatch.setattr(wsfs.os, "replace", flaky_replace)
    monkeypatch.setattr(wsfs.time, "sleep", lambda _s: None)
    progress.write_json_atomic(target, {"a": 1})
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 1}
    assert len(calls) == 2
