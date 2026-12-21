"""Diagnostic (FR-19) : outils, langue de git, proxy ; `gitio.probe_language`."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from devsecops_dojo import diagnostic, gitio, procs, toolrun
from devsecops_dojo.config import Settings, read_proxy_environment
from devsecops_dojo.diagnostic import check_proxy, load_texts, mask_proxy
from devsecops_dojo.registry import load_registry

GIT = shutil.which("git")


@pytest.fixture(scope="module")
def texts() -> dict:
    return load_texts(Settings())


def test_masquage_du_proxy() -> None:
    assert mask_proxy("http://alice:s3cret@proxy.corp:3128/x?y=1") == "http://***@proxy.corp:3128"
    assert mask_proxy("proxy.corp:3128") == "proxy.corp:3128"
    assert "s3cret" not in mask_proxy("https://alice:s3cret@p:8080")
    assert mask_proxy("http://") == "***"


def test_lecture_des_variables_de_proxy() -> None:
    env = {"https_proxy": " http://p:1 ", "PATH": "x", "NO_PROXY": ""}
    assert read_proxy_environment(env) == {"HTTPS_PROXY": "http://p:1"}


def test_sans_proxy(texts: dict) -> None:
    check = check_proxy({}, texts)
    assert (check.status, check.blocking) == ("info", False)
    assert "Aucun proxy" in check.detail_text and check.what_to_do_text == ""


def test_proxy_complet(texts: dict) -> None:
    env = {
        "HTTP_PROXY": "http://u:pw@p.corp:3128",
        "HTTPS_PROXY": "http://u:pw@p.corp:3128",
        "NO_PROXY": "10.0.0.1, 127.0.0.1,LOCALHOST",
        "UV_SYSTEM_CERTS": "true",
    }
    check = check_proxy(env, texts)
    assert check.status == "info"
    assert "pw" not in check.detail_text and "***@p.corp:3128" in check.detail_text
    assert "NO_PROXY contient 127.0.0.1 et localhost" in check.detail_text
    assert "UV_SYSTEM_CERTS est posé (true)" in check.detail_text
    assert check.what_to_do_text == ""


def test_proxy_sans_no_proxy_ni_certificats(texts: dict) -> None:
    check = check_proxy({"HTTPS_PROXY": "http://p:1", "NO_PROXY": "localhost"}, texts)
    assert check.status == "warn" and check.blocking is False
    assert "ne contient pas 127.0.0.1" in check.detail_text
    assert "UV_SYSTEM_CERTS n'est pas posé" in check.detail_text
    assert "NO_PROXY" in check.what_to_do_text and "UV_SYSTEM_CERTS" in check.what_to_do_text


def test_langue_de_git_francaise_et_anglaise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(messages: dict[str, str]):  # noqa: ANN202
        def run(argv, *, env, cwd, timeout):  # noqa: ANN001, ANN202
            return procs.ProcResult(128, stderr=messages.get(env["LC_ALL"], ""))

        return run

    monkeypatch.setattr(gitio.procs, "run", fake({"C": "fatal: not a git repository"}))
    assert gitio.probe_language(tmp_path / "git").lang == "en"
    monkeypatch.setattr(
        gitio.procs,
        "run",
        fake({"C": "fatal: not a git repository", "fr_FR.utf8": "fatal : pas un dépôt git"}),
    )
    assert gitio.probe_language(tmp_path / "git") == gitio.GitLanguage("fr", "fr_FR.utf8")
    monkeypatch.setattr(gitio.procs, "run", lambda *a, **k: procs.ProcResult(None, error="x"))
    assert gitio.probe_language(tmp_path / "git").lang == "en"


@pytest.mark.skipif(GIT is None, reason="git absent du poste")
def test_langue_du_vrai_git() -> None:
    assert gitio.probe_language(Path(GIT)).lang in {"fr", "en"}


def test_diagnostic_sans_aucun_outil(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devsecops_dojo.toolrun.shutil.which", lambda name: None)
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setenv("UV_INSTALL_DIR", str(tmp_path / "sans-uv"))
    checks = diagnostic.run_diagnostic(Settings(data_dir=tmp_path), environ={})
    by_id = {c.check_id: c for c in checks}
    assert by_id["tool.git"].status == "missing" and by_id["tool.git"].blocking
    assert "installeur" in by_id["tool.git"].what_to_do_text
    assert by_id["tool.uv"].status == "missing"
    assert "tool.pixi" not in by_id  # outil d'installeur : hors diagnostic
    assert "git_language" not in by_id  # pas de git trouvé, pas de ligne de langue
    assert by_id["proxy"].blocking is False


def test_git_trop_ancien_garde_la_ligne_de_langue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_git = toolrun.ToolStatus(
        "git", "too_old", "2.20.0", tmp_path / "git", "host", "trop ancien"
    )
    real = toolrun.resolve
    monkeypatch.setattr(
        diagnostic.toolrun,
        "resolve",
        lambda tool_id, *a, **k: old_git if tool_id == "git" else real(tool_id, *a, **k),
    )
    monkeypatch.setattr(gitio, "probe_language", lambda git, settings=None: gitio.GitLanguage("en"))
    by_id = {
        c.check_id: c for c in diagnostic.run_diagnostic(Settings(data_dir=tmp_path), environ={})
    }
    assert by_id["tool.git"].status == "too_old" and by_id["tool.git"].blocking
    assert by_id["git_language"].status == "info" and not by_id["git_language"].blocking


@pytest.mark.skipif(GIT is None, reason="git absent du poste")
def test_diagnostic_reel_emet_chaque_resultat(tmp_path: Path) -> None:
    events: list[tuple[str, dict]] = []
    checks = diagnostic.run_diagnostic(
        Settings(data_dir=tmp_path), emit=lambda k, p: events.append((k, p)), environ={}
    )
    assert [kind for kind, _ in events] == ["diagnostic_check"] * len(checks)
    assert [p["check_id"] for _, p in events] == [c.check_id for c in checks]
    by_id = {c.check_id: c for c in checks}
    assert by_id["tool.git"].status in {"ok", "too_old"}
    assert by_id["tool.gitleaks"].status in {"ok", "missing", "too_old"}  # absent en CI
    line = by_id.get("git_language")
    # git trouvé, à jour ou trop ancien : la ligne de langue est là.
    assert line and line.status == "info" and not line.blocking
    assert line.detail_text.startswith("git parle ")
    for check in checks:
        assert check.label_text and check.status_text and check.detail_text
        if check.status != "ok" and check.group == "tool":
            assert check.what_to_do_text, check.check_id


# --- Story 7.1 : outils de la chaîne (v0.2+) -----------------------------------------------

CHAIN = (
    "gitleaks",
    "trivy",
    "ruff",
    "pytest",
    "pytest-cov",
    "coverage",
    "diff-cover",
    "bandit",
    "pip-audit",
    "pre-commit",
)


def test_groupe_outils_de_la_chaine_v02() -> None:
    plan = diagnostic.plan(Settings())
    titles = {g["title_text"]: g["check_ids"] for g in plan["groups"]}
    assert list(titles) == ["Outils requis (v0.1)", "Outils de la chaîne (v0.2+)"]
    assert titles["Outils de la chaîne (v0.2+)"] == [f"tool.{t}" for t in CHAIN]
    rows = {r["check_id"]: r for r in plan["rows"]}
    assert rows["tool.ruff"]["required_version"] == "0.17.1"
    assert rows["tool.gitleaks"]["required_version"] == "≥ 8.20.0"


def test_ecart_avec_uv_lock_environnement_abime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = toolrun.ToolStatus("ruff", "mismatch", "0.1.0", None, "environment", "abîmé")
    real = toolrun.resolve
    monkeypatch.setattr(
        diagnostic.toolrun,
        "resolve",
        lambda tool_id, *a, **k: broken if tool_id == "ruff" else real(tool_id, *a, **k),
    )
    checks = diagnostic.run_diagnostic(
        Settings(data_dir=tmp_path), environ={}, scenarios={"ruff": ["station-1-ruff"]}
    )
    ruff = next(c for c in checks if c.check_id == "tool.ruff")
    assert ruff.status_text == "Environnement abîmé" and ruff.blocking
    assert "uv sync" in ruff.what_to_do_text
    assert ruff.unavailable_scenarios == ["station-1-ruff"]


# --- Story 13.3 : Trivy, sa version et la date de ses règles embarquées ------------------


def _trivy_check(state: toolrun.State, texts: dict) -> diagnostic.DiagnosticCheck:
    tool = load_registry(settings=Settings()).get("trivy")
    if state == "ok":
        status = toolrun.ToolStatus("trivy", "ok", "0.77.0", Path("trivy"), "provisioned")
    else:
        status = toolrun.ToolStatus("trivy", state, reason="trivy n'est pas installé")
    return diagnostic._tool_check(tool, status, texts)


def test_trivy_pret_affiche_ses_regles_embarquees(texts: dict) -> None:
    check = _trivy_check("ok", texts)
    assert check.label_text == "Trivy"
    assert check.detail_text == (
        "Trivy 0.77.0 (installé par l'application). Règles embarquées : trivy-checks 2.3.1 "
        "(commit 671ed08f, 2026-11-30), Trivy 0.77.0."
    )
    assert check.required_version == "≥ 0.77.0" and check.milestone == "station-3"


def test_trivy_absent_dit_de_relancer_l_installeur(texts: dict) -> None:
    check = _trivy_check("missing", texts)
    assert (check.status, check.blocking) == ("missing", True)
    assert "Relancez l'installeur" in check.what_to_do_text
    assert "uv sync" not in check.what_to_do_text  # pas le texte des paquets Python
    assert "règles embarquées" not in check.detail_text.lower()
    old = _trivy_check("too_old", texts)
    assert "version de Trivy attendue" in old.what_to_do_text


def test_outil_sans_regles_embarquees_inchange(texts: dict) -> None:
    tool = load_registry(settings=Settings()).get("gitleaks")
    status = toolrun.ToolStatus("gitleaks", "ok", "8.30.1", Path("g"), "provisioned")
    detail = diagnostic._tool_check(tool, status, texts).detail_text
    assert detail == "gitleaks 8.30.1 (installé par l'application)."
