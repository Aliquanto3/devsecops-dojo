"""Installeur Windows (Story 1.6) : `install.ps1` exécuté par Windows PowerShell 5.1.

Aucun accès réseau ni installation réelle : le mode simulation (`DEVSECOPS_DOJO_INSTALL_SIMULATE=1`)
journalise les actions dans `<data>/install.simulation.log` et fabrique de faux artefacts.
Le téléchargement réel, PortableGit, le proxy et l'absence de droits administrateur ne se
vérifient que sur un poste Windows réel.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from devsecops_dojo.config import Settings
from devsecops_dojo.registry import load_registry

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.ps1"
POWERSHELL = shutil.which("powershell") if sys.platform == "win32" else None

pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell absent")


def _env(data: Path, **extra: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("DEVSECOPS_DOJO_", "WDS_", "HTTPS_PROXY"))
    }
    env.update(DEVSECOPS_DOJO_DATA_DIR=str(data), DEVSECOPS_DOJO_INSTALL_SIMULATE="1", **extra)
    return env


# Sortie redirigée : PowerShell encode selon la page de code de la console, qui varie d'un poste
# à l'autre (850 en local, 65001 ou 437 sur les runners). On la force en UTF-8 sans BOM.
_UTF8_OUT = "try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { }; "


def _run(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    assert args[0] == "-Command" and len(args) == 2
    return subprocess.run(  # noqa: S603 - PowerShell du poste, script du dépôt
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _UTF8_OUT + args[1]],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
        check=False,
        stdin=subprocess.DEVNULL,
    )


def _install(data: Path, **extra: str) -> subprocess.CompletedProcess[str]:
    # Lancé comme fichier ($PSCommandPath posé) : le code de sortie du script est rendu.
    command = f"$global:LASTEXITCODE = 0; & '{SCRIPT}'; exit $LASTEXITCODE"
    return _run(["-Command", command], _env(data, **extra))


def _lib(expression: str, data: Path) -> str:
    """Évalue une expression PowerShell après chargement des fonctions de l'installeur."""
    out = _run(
        ["-Command", f". '{SCRIPT}'; {expression}"], _env(data, DEVSECOPS_DOJO_INSTALL_LIBONLY="1")
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def _log(data: Path) -> list[str]:
    return (data / "install.simulation.log").read_text("utf-8-sig").splitlines()


def test_script_utf8_avec_bom() -> None:
    # Windows PowerShell 5.1 lit en ANSI un fichier UTF-8 sans BOM : les accents seraient cassés.
    assert SCRIPT.read_bytes().startswith(b"\xef\xbb\xbf")


def test_migration_de_l_ancien_dossier_de_donnees(tmp_path: Path) -> None:
    old = tmp_path / "WaveDevSecOps"
    (old / "app").mkdir(parents=True)
    (old / "progress.json").write_text("{}", encoding="utf-8")
    (old / "app.lock").write_text("verrou", encoding="utf-8")
    for venv in ("workspaces/w/cache/venv", "workspaces/w/ci/venv-0123456789ab"):
        (old / venv).mkdir(parents=True)
        (old / venv / "pyvenv.cfg").write_text("home = C:/x\n", encoding="utf-8")
    (old / "workspaces" / "w" / "run.json").write_text("{}", encoding="utf-8")
    new = tmp_path / "DevSecOpsDojo"
    env = {
        k: v for k, v in os.environ.items() if not k.upper().startswith(("DEVSECOPS_DOJO_", "WDS_"))
    }
    out = _run(
        ["-Command", f". '{SCRIPT}'; Copy-LegacyDataDir '{new}'; Copy-LegacyDataDir '{new}'"],
        {**env, "DEVSECOPS_DOJO_INSTALL_LIBONLY": "1"},
    )
    assert out.returncode == 0, out.stderr
    assert (new / "progress.json").read_text(encoding="utf-8") == "{}"
    assert not (new / "app").exists() and not (new / "app.lock").exists()
    assert (new / "workspaces" / "w" / "run.json").is_file()
    assert not (new / "workspaces" / "w" / "cache" / "venv").exists()
    assert not (new / "workspaces" / "w" / "ci" / "venv-0123456789ab").exists()
    assert (old / "app.lock").exists() and (old / "app").is_dir()
    assert not list(tmp_path.glob("*.migration-*"))


@pytest.mark.slow
def test_versions_git(tmp_path: Path) -> None:
    cases = {
        ("2.43.0.windows.1", "2.38"): "True",
        ("2.38", "2.38"): "True",
        ("2.38.0", "2.38"): "True",
        ("2.37.9", "2.38"): "False",
        ("2.9.0", "2.38"): "False",
        ("2.100.0", "2.38"): "True",
        ("abc", "2.38"): "False",
    }
    for (version, minimum), expected in cases.items():
        assert _lib(f"Test-VersionAtLeast '{version}' '{minimum}'", tmp_path) == expected


def test_registre_lu_comme_python(tmp_path: Path) -> None:
    tools = {t.id: t for t in load_registry(ROOT / "tools.toml").tool}
    out = _lib(
        f"$r = Read-ToolsRegistry '{ROOT / 'tools.toml'}'; "
        "$r['git']['min_version']; Get-ProvisionedVersion $r['git']; "
        "Get-ProvisionedVersion $r['uv']; $r['uv']['min_version']; $r.Count",
        tmp_path,
    ).splitlines()
    assert out[0] == tools["git"].min_version
    assert out[1] == tools["git"].provisioned_version["windows"]
    assert out[2] == tools["uv"].provisioned_version
    assert out[3] == tools["uv"].min_version
    assert int(out[4]) == len(tools)


def test_url_portablegit(tmp_path: Path) -> None:
    url = _lib("Get-PortableGitUrl '2.56.0.windows.2'", tmp_path)
    assert "/download/v2.56.0.windows.2/PortableGit-2.56.0.2-" in url
    assert "/PortableGit-2.56.0-" in _lib("Get-PortableGitUrl '2.56.0.windows.1'", tmp_path)


def test_dossier_de_donnees_comme_l_application() -> None:
    env = {
        k: v for k, v in os.environ.items() if not k.upper().startswith(("DEVSECOPS_DOJO_", "WDS_"))
    }
    out = _run(
        ["-Command", f". '{SCRIPT}'; Get-DataDir"], {**env, "DEVSECOPS_DOJO_INSTALL_LIBONLY": "1"}
    )
    assert Path(out.stdout.strip()) == Settings().resolved_data_dir()


def test_installation_simulee_avec_git_du_poste(tmp_path: Path) -> None:
    out = _install(
        tmp_path,
        DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0",
        DEVSECOPS_DOJO_INSTALL_SIMULATE_UV="0.13.1",
    )
    assert out.returncode == 0, out.stdout + out.stderr
    log = "\n".join(_log(tmp_path))
    assert "portablegit" not in log and "uv-install" not in log
    assert "clone -c core.autocrlf=false" in log and "uv sync --frozen" in log
    record = json.loads((tmp_path / "install.json").read_text("utf-8"))
    assert record["schema_version"] == 1
    assert record["installed_at"] and record["duration_s"] >= 0
    assert record["versions"]["git"] == "2.43.0" and record["versions"]["git_source"] == "host"
    assert record["versions"]["uv"] == "0.13.1"
    assert not (tmp_path / "install.json").read_bytes().startswith(b"\xef\xbb\xbf")


@pytest.mark.parametrize("host_git", ["none", "2.30.0"])
def test_git_provisionne_si_absent_ou_trop_ancien(tmp_path: Path, host_git: str) -> None:
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT=host_git)
    assert out.returncode == 0, out.stdout + out.stderr
    log = "\n".join(_log(tmp_path))
    assert "PortableGit-2.56.0.2" in log
    assert f"portablegit -y -gm2 -InstallPath={tmp_path / 'tools' / 'git'}" in log
    assert "uv-install 0.13.1" in log
    record = json.loads((tmp_path / "install.json").read_text("utf-8"))
    assert record["versions"]["git_source"] == "provisioned"
    assert record["versions"]["git"] == "2.56.0.windows.2"


def test_mise_a_jour_conserve_progress(tmp_path: Path) -> None:
    env = {"DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT": "2.43.0"}
    assert _install(tmp_path, **env).returncode == 0
    first = json.loads((tmp_path / "install.json").read_text("utf-8"))
    progress = tmp_path / "progress.json"
    content = '{"schema_version": 1, "events": ["gardé"]}'
    progress.write_text(content, "utf-8")
    assert _install(tmp_path, **env).returncode == 0
    assert progress.read_text("utf-8") == content
    second = json.loads((tmp_path / "install.json").read_text("utf-8"))
    assert second["installed_at"] == first["installed_at"]
    assert second["run_count"] == 2 and second["updated_at"] >= first["updated_at"]
    assert "update-clone" in "\n".join(_log(tmp_path))


RELEASES = ROOT / "tests" / "fixtures" / "migrations"


@pytest.mark.parametrize("version", sorted(p.name for p in RELEASES.iterdir() if p.is_dir()))
def test_mise_a_jour_depuis_une_version_publiee(tmp_path: Path, version: str) -> None:
    """Story 12.2 : l'installeur, propriétaire d'`install.json`, reprend celui d'une version
    publiée (date d'installation, nombre de passages) et ne touche pas à `progress.json`."""
    old = json.loads((RELEASES / version / "install.json").read_text("utf-8"))
    shutil.copy(RELEASES / version / "install.json", tmp_path / "install.json")
    shutil.copy(RELEASES / version / "progress.json", tmp_path / "progress.json")
    progress = (tmp_path / "progress.json").read_bytes()

    assert _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0").returncode == 0

    record = json.loads((tmp_path / "install.json").read_text("utf-8"))
    assert record["schema_version"] == 1
    assert record["installed_at"] == old["installed_at"]
    assert record["run_count"] == old["run_count"] + 1
    assert (tmp_path / "progress.json").read_bytes() == progress


def test_echec_telechargement_message_francais_et_reprise(tmp_path: Path) -> None:
    out = _install(
        tmp_path,
        DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="none",
        DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL="download",
    )
    assert out.returncode == 1
    text = out.stdout
    assert "Cause :" in text and "HTTPS_PROXY" in text and "UV_SYSTEM_CERTS" in text
    assert "clone" in text and "zip" in text and "Relancez" in text
    assert not (tmp_path / "install.json").exists()
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="none")
    assert out.returncode == 0, out.stdout
    assert (tmp_path / "install.json").exists()


def test_reprise_apres_echec_partiel_du_sync(tmp_path: Path) -> None:
    env = {"DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT": "2.43.0"}
    assert _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL="sync", **env).returncode == 1
    assert not (tmp_path / "install.json").exists()
    assert (tmp_path / "app" / ".git").exists()
    assert _install(tmp_path, **env).returncode == 0
    log = _log(tmp_path)
    assert sum(line.startswith("clone ") for line in log) == 1
    assert "update-clone" in "\n".join(log)


def test_voie_zip(tmp_path: Path) -> None:
    out = _install(
        tmp_path, DEVSECOPS_DOJO_INSTALL_METHOD="zip", DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="none"
    )
    assert out.returncode == 0, out.stdout + out.stderr
    log = "\n".join(_log(tmp_path))
    assert "portablegit" not in log and "zip-extract" in log and "archive/main.zip" in log
    record = json.loads((tmp_path / "install.json").read_text("utf-8"))
    assert record["method"] == "zip" and record["versions"]["app"] == "zip:main"
    assert (tmp_path / "app" / "pyproject.toml").exists()
    assert "les exercices en ont besoin" in out.stdout


def test_methode_inconnue_refusee(tmp_path: Path) -> None:
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_METHOD="ftp")
    assert out.returncode == 1 and "clone et zip" in out.stdout


def test_install_json_futur_non_modifie(tmp_path: Path) -> None:
    future = '{"schema_version": 99}'
    (tmp_path / "install.json").write_text(future, "utf-8")
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0")
    assert out.returncode == 1 and "plus récente" in out.stdout
    assert (tmp_path / "install.json").read_text("utf-8") == future


def test_proxy_pose_uv_system_certs(tmp_path: Path) -> None:
    out = _install(
        tmp_path,
        DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0",
        HTTPS_PROXY="http://proxy.invalid:8080",
    )
    assert out.returncode == 0, out.stdout
    assert "Proxy détecté" in out.stdout and "UV_SYSTEM_CERTS=true" in out.stdout


def _readme_command() -> str:
    readme = (ROOT / "README.md").read_text("utf-8")
    lines = [line for line in readme.splitlines() if "DownloadData(" in line]
    assert len(lines) == 1
    return lines[0].strip()


def _paste(data: Path, after: str = "", **extra: str) -> subprocess.CompletedProcess[str]:
    """Exécute la commande du README telle quelle (voie `iex`), le script lu en `file://`."""
    raw = "https://raw.githubusercontent.com/Aliquanto3/devsecops-dojo/main/install.ps1"
    command = _readme_command().replace(raw, SCRIPT.as_uri())
    env = _env(data, DEVSECOPS_DOJO_INSTALL_SIMULATE_TOOLS_TOML=str(ROOT / "tools.toml"), **extra)
    return _run(["-Command", f"$ErrorActionPreference = 'Continue'; {command}; {after}"], env)


def test_commande_du_readme_identique_a_l_entete() -> None:
    assert _readme_command() in SCRIPT.read_text("utf-8-sig").splitlines()[3]
    assert "$env:HTTPS_PROXY" in _readme_command()


def test_voie_iex_installe_en_simulation(tmp_path: Path) -> None:
    out = _paste(
        tmp_path, "'EAP=' + $ErrorActionPreference", DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0"
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Installation terminée" in out.stdout
    assert "raw.githubusercontent.com/Aliquanto3/devsecops-dojo/main/tools.toml" in "\n".join(
        _log(tmp_path)
    )
    assert json.loads((tmp_path / "install.json").read_text("utf-8"))["versions"]["git"] == "2.43.0"
    assert "EAP=Continue" in out.stdout  # la console garde sa préférence d'erreur


def test_voie_iex_echec_ne_ferme_pas_la_console(tmp_path: Path) -> None:
    out = _paste(
        tmp_path,
        "'APRES=' + $LASTEXITCODE",
        DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="none",
        DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL="download",
    )
    assert "Cause :" in out.stdout and "Relancez" in out.stdout
    assert "APRES=1" in out.stdout
    assert not (tmp_path / "install.json").exists()


def test_installeur_uv_lu_par_iex_avec_proxy(tmp_path: Path) -> None:
    # L'installeur d'astral est simulé par un script local à bloc param, comme le vrai.
    marker = tmp_path / "marker.txt"
    fake = tmp_path / "uv install.ps1"
    fake.write_text(
        "param([switch]$NoModifyPath)\n"
        "$a = [Net.WebRequest]::DefaultWebProxy.Address.ToString()\n"
        f"[IO.File]::WriteAllText('{marker}', $a)\n",
        "utf-8",
    )
    proxy = "http://proxy.invalid:8080"
    out = _lib(
        f"$c = Get-UvInstallerCommand '{fake}' '{proxy}'; "
        "$e = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($c)); "
        "Invoke-Native 'powershell.exe' @('-NoProfile', '-EncodedCommand', $e) $null; "
        "if ($c -match '-File') { 'FILE' }",
        tmp_path,
    )
    assert out.splitlines()[-1] == "0"
    assert marker.read_text("utf-8").startswith(proxy)


def test_dossier_app_etranger_non_supprime(tmp_path: Path) -> None:
    foreign = tmp_path / "app" / "mes-notes.txt"
    foreign.parent.mkdir()
    foreign.write_text("à garder", "utf-8")
    for method in ("clone", "zip"):
        out = _install(
            tmp_path,
            DEVSECOPS_DOJO_INSTALL_METHOD=method,
            DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0",
        )
        assert out.returncode == 1 and "ne contient pas l'application" in out.stdout
        assert foreign.read_text("utf-8") == "à garder"


# --- Story 7.1 : gitleaks vérifié et cache uv préchargé (AD-12, AD-15) ---------------------


@pytest.mark.slow
def test_gitleaks_et_cache_uv_provisionnes(tmp_path: Path) -> None:
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0")
    assert out.returncode == 0, out.stdout + out.stderr
    log = _log(tmp_path)
    base = "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/"
    preload = log.index(f"uv-cache-preload {tmp_path / 'uv-cache'}")
    assert any(line.startswith("uv sync --frozen") for line in log[:preload])
    assert f"download {base}gitleaks_8.30.1_windows_x64.zip" in log[preload:]
    assert f"download {base}gitleaks_8.30.1_checksums.txt" in log
    assert "gitleaks-extract gitleaks_8.30.1_windows_x64.zip" in log
    assert (tmp_path / "tools" / "gitleaks" / "gitleaks.exe").exists()
    assert not list((tmp_path / "cache" / "downloads").glob("gitleaks_*"))
    record = json.loads((tmp_path / "install.json").read_text("utf-8"))
    assert record["versions"]["gitleaks"] == "8.30.1"
    # Relancé : gitleaks déjà là, pas de second téléchargement.
    assert _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0").returncode == 0
    assert sum(line.startswith("gitleaks-extract") for line in _log(tmp_path)) == 1


def test_somme_fausse_arrete_gitleaks(tmp_path: Path) -> None:
    out = _install(
        tmp_path,
        DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0",
        DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL="checksum",
    )
    assert out.returncode == 1
    assert "ne correspond pas" in out.stdout and "gitleaks" in out.stdout
    assert "étape « gitleaks »" in out.stdout
    assert not (tmp_path / "install.json").exists()
    assert not (tmp_path / "tools" / "gitleaks").exists()
    assert not list((tmp_path / "cache" / "downloads").glob("gitleaks_*"))
    assert _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0").returncode == 0


def test_echec_du_prechargement_message_francais(tmp_path: Path) -> None:
    out = _install(
        tmp_path,
        DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0",
        DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL="preload",
    )
    assert out.returncode == 1
    assert "préchargement du cache uv" in out.stdout and "HTTPS_PROXY" in out.stdout
    assert not (tmp_path / "install.json").exists()


def test_sha256_sans_get_filehash(tmp_path: Path) -> None:
    sample = tmp_path / "a.bin"
    sample.write_bytes(b"devsecops_dojo")
    expected = hashlib.sha256(b"devsecops_dojo").hexdigest()
    assert _lib(f"Get-Sha256 '{sample}'", tmp_path) == expected


def test_somme_lue_dans_le_fichier_de_la_release(tmp_path: Path) -> None:
    sums = tmp_path / "checksums.txt"
    sums.write_text("ABC123  a.zip\ndef456 *b.zip\n", "utf-8")
    assert _lib(f"Get-ExpectedChecksum '{sums}' 'a.zip'", tmp_path) == "abc123"
    assert _lib(f"Get-ExpectedChecksum '{sums}' 'b.zip'", tmp_path) == "def456"
    assert _lib(f"[string](Get-ExpectedChecksum '{sums}' 'c.zip')", tmp_path) == ""


# --- Story 13.3 (lot 1) : Trivy épinglé par la somme de tools.toml (AD-15, AD-16) ----------

TRIVY = load_registry(ROOT / "tools.toml").get("trivy")
TRIVY_ARCHIVE = "trivy_0.77.0_windows-64bit.zip"
TRIVY_URL = f"https://github.com/aquasecurity/trivy/releases/download/v0.77.0/{TRIVY_ARCHIVE}"


def test_sommes_de_trivy_lues_comme_python(tmp_path: Path) -> None:
    # D2 : sous-table `[tool.sha256]` et clés à chiffres (`linux_arm64`) lues par le lecteur.
    keys = sorted(TRIVY.sha256)
    assert len(keys) == 5
    reads = "; ".join(f"$t['sha256_{key}']" for key in keys)
    out = _lib(
        f"$t = (Read-ToolsRegistry '{ROOT / 'tools.toml'}')['trivy']; {reads}; "
        "$t['bundled_rules']; $t['version_regex']; Get-ProvisionedVersion $t",
        tmp_path,
    ).splitlines()
    assert out[: len(keys)] == [TRIVY.sha256[key] for key in keys]
    assert out[len(keys) :] == [TRIVY.bundled_rules, TRIVY.version_regex, "0.77.0"]


def test_comparaison_de_somme_sur_un_vrai_fichier(tmp_path: Path) -> None:
    sample = tmp_path / "archive.zip"
    sample.write_bytes(b"trivy")
    good = hashlib.sha256(b"trivy").hexdigest()
    cases = {good: "True", good.upper(): "True", "0" * 64: "False", "": "False", "abc": "False"}
    for expected, result in cases.items():
        assert _lib(f"Test-Sha256 '{sample}' '{expected}'", tmp_path) == result, expected
    # Windows ARM64 : l'archive x64, comme gitleaks (Trivy ne publie pas d'archive ARM64).
    assert _lib("Get-TrivyArchiveName '0.77.0'", tmp_path) == TRIVY_ARCHIVE


@pytest.mark.slow
def test_trivy_verifie_par_la_somme_de_tools_toml_et_relance(tmp_path: Path) -> None:
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0")
    assert out.returncode == 0, out.stdout + out.stderr
    log = _log(tmp_path)
    assert f"download {TRIVY_URL}" in log
    verify = log.index(f"trivy-verify {TRIVY_ARCHIVE} {TRIVY.sha256['windows_x64']}")
    assert log.index(f"trivy-extract {TRIVY_ARCHIVE}") > verify
    assert not any("trivy" in line and "checksums" in line for line in log)
    assert (tmp_path / "tools" / "trivy" / "trivy.exe").exists()
    assert (tmp_path / "tools" / "trivy" / "LICENSE").exists()
    assert not list((tmp_path / "cache" / "downloads").glob("trivy_*"))
    assert json.loads((tmp_path / "install.json").read_text("utf-8"))["versions"]["trivy"] == (
        "0.77.0"
    )
    assert "Avertissement" not in out.stdout
    # Relancé : Trivy déjà à la bonne version, aucun second téléchargement.
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT="2.43.0")
    assert out.returncode == 0 and "Trivy 0.77.0 déjà présent." in out.stdout
    log = _log(tmp_path)
    assert sum(line == f"download {TRIVY_URL}" for line in log) == 1
    assert sum(line.startswith("trivy-extract") for line in log) == 1


@pytest.mark.parametrize(
    ("failure", "cause"),
    [
        (
            "trivy-checksum",
            f"la somme SHA-256 de « {TRIVY_ARCHIVE} » ne correspond pas à celle de tools.toml",
        ),
        ("trivy-download", f"Le téléchargement de {TRIVY_ARCHIVE} a échoué"),
    ],
)
def test_echec_de_trivy_installation_terminee_sans_lui(
    tmp_path: Path, failure: str, cause: str
) -> None:
    # Décision du 2026-12-21 : un échec de Trivy n'arrête pas l'installation (gitleaks, si).
    env = {"DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT": "2.43.0"}
    out = _install(tmp_path, DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL=failure, **env)
    assert out.returncode == 0, out.stdout + out.stderr
    warning = f"Avertissement : Trivy n'est pas installé : {cause}"
    # Affiché à l'étape, puis rappelé après « Installation terminée ».
    assert out.stdout.count(warning) == 2
    assert out.stdout.index("Installation terminée") < out.stdout.rindex(warning)
    assert "resteront indisponibles" in out.stdout and "Relancez la même commande" in out.stdout
    assert not (tmp_path / "tools" / "trivy").exists()
    assert not (tmp_path / "tools" / "trivy.new").exists()
    assert not list((tmp_path / "cache" / "downloads").glob("trivy_*"))
    versions = json.loads((tmp_path / "install.json").read_text("utf-8"))["versions"]
    assert "trivy" not in versions and versions["gitleaks"] == "8.30.1"
    # Relance sans échec : Trivy est installé.
    assert _install(tmp_path, **env).returncode == 0
    assert (tmp_path / "tools" / "trivy" / "trivy.exe").exists()
    versions = json.loads((tmp_path / "install.json").read_text("utf-8"))["versions"]
    assert versions["trivy"] == "0.77.0"


def test_trivy_sans_somme_dans_tools_toml_n_est_pas_telecharge(tmp_path: Path) -> None:
    registry = tmp_path / "tools.toml"
    text = (ROOT / "tools.toml").read_text("utf-8")
    line = f'windows_x64 = "{TRIVY.sha256["windows_x64"]}"\n'
    registry.write_text(text.replace(line, ""), "utf-8")
    data = tmp_path / "d"
    out = _lib(
        f"$script:Simulate = $true; $t = (Read-ToolsRegistry '{registry}')['trivy']; "
        f"$v = Install-Trivy '{data}' $t; \"[$v]\"",
        tmp_path,
    )
    assert out.endswith("[]") and "ne donne pas de somme SHA-256 valide" in out
    assert not (data / "tools" / "trivy").exists()


def _trivy_zip(tmp_path: Path) -> Path:
    archive = tmp_path / "trivy.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("trivy.exe", b"binaire de test")
        zf.writestr("LICENSE", b"Apache-2.0")
        zf.writestr("README.md", b"ignore")
        zf.writestr("../evil.exe", b"hors du dossier")
    return archive


def _trivy_real(tmp_path: Path, archive: Path, digest: str | None) -> tuple[str, Path]:
    """`Install-Trivy` hors simulation sur une vraie archive zip : seul le transfert est remplacé
    (copie locale au lieu de GitHub) ; somme, extraction et ménage sont ceux de l'installeur."""
    data = tmp_path / "d"
    override = "" if digest is None else f"$t['sha256_windows_x64'] = '{digest}'; "
    out = _lib(
        "$script:Simulate = $false; "
        "function Save-File([string]$Url, [string]$Destination) { "
        "New-Item -ItemType Directory -Force (Split-Path -Parent $Destination) | Out-Null; "
        f"Copy-Item -LiteralPath '{archive}' -Destination $Destination }}; "
        f"$t = (Read-ToolsRegistry '{ROOT / 'tools.toml'}')['trivy']; {override}"
        f"$v = Install-Trivy '{data}' $t; \"[$v]\"",
        tmp_path,
    )
    assert not (tmp_path / "evil.exe").exists() and not (data / "tools" / "evil.exe").exists()
    assert not list((data / "cache" / "downloads").glob("trivy_*"))
    assert not (data / "tools" / "trivy.new").exists()
    return out, data


def test_trivy_vraie_archive_a_somme_fausse_rien_installe(tmp_path: Path) -> None:
    # Somme de tools.toml (celle de la vraie release) contre une autre archive : refusée,
    # sans simulation de la vérification.
    out, data = _trivy_real(tmp_path, _trivy_zip(tmp_path), None)
    assert out.endswith("[]"), out
    assert f"la somme SHA-256 de « {TRIVY_ARCHIVE} » ne correspond pas" in out
    assert not (data / "tools" / "trivy").exists()


def test_trivy_vraie_archive_a_bonne_somme_extraite(tmp_path: Path) -> None:
    archive = _trivy_zip(tmp_path)
    out, data = _trivy_real(tmp_path, archive, hashlib.sha256(archive.read_bytes()).hexdigest())
    assert out.endswith("[0.77.0]"), out
    target = data / "tools" / "trivy"
    assert (target / "trivy.exe").read_bytes() == b"binaire de test"
    assert (target / "LICENSE").read_bytes() == b"Apache-2.0"
    assert sorted(p.name for p in target.iterdir()) == ["LICENSE", "trivy.exe"]
