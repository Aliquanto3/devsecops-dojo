"""Trivy hors ligne au terminal (Story 13.3, lot 2, AD-22, AD-4, AD-10, AD-14).

Sans binaire : argv imposé et environnement de `toolrun`, refus expliqués de la garde, parseur
du rapport JSON (fixture d'un vrai rapport de Trivy 0.77.0), texte du scénario confronté à
`tools.toml`, Trivy absent. Avec le vrai binaire (posé en CI par
`.github/scripts/provisionner_trivy.py` dans `DEVSECOPS_DOJO_EXERCISE_DATA`, ignoré sinon) :
réseau coupé prouvé par un écouteur qui compte les connexions (et son témoin), constat exact
`{DS-0002}` puis aucun, stabilité du JSON, fichiers du bac à sable sans effet, scénario joué au
terminal. Rejoué sous `unshare -n` en CI Linux.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from test_terminal_tools import Box

from devsecops_dojo import procs, toolrun
from devsecops_dojo.config import Settings
from devsecops_dojo.events import Kind
from devsecops_dojo.terminal.allowlist import get_allowlist, load_allowlist
from devsecops_dojo.terminal.parse import Refused, ToolCommand, parse_line
from devsecops_dojo.toolrun import findings as machine

ROOT = Path(__file__).resolve().parent.parent
SCENARIO = ROOT / "content" / "scenarios" / "conteneur-en-root.A.yaml"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "trivy-config-0.77.0.json"
FORCED = [
    "--skip-check-update",
    "--skip-version-check",
    "--disable-telemetry",
    "--quiet",
    "--misconfig-scanners",
    "dockerfile",
    "--exit-code",
    "1",
]
PROXIES = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy")


def _scenario() -> dict:
    return yaml.safe_load(SCENARIO.read_text("utf-8"))


def _dockerfile() -> str:
    (op,) = [o for o in _scenario()["setup"] if o.get("path") == "Dockerfile"]
    return op["content"]


def _fixed() -> str:
    """Correction des indices : `USER app` juste avant `CMD`."""
    return _dockerfile().replace("\nCMD ", "\nUSER app\nCMD ")


# ------------------------------------------------------------------ argv et environnement
def test_argv_impose_pour_trivy_config(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    cache = tmp_path / "cache" / "trivy"
    argv = toolrun.tool_args("trivy", ["config", "--severity", "HIGH", "."], settings)
    assert argv == [
        "config",
        *FORCED,
        "--cache-dir",
        str(cache),
        "--config",
        str(cache / "trivy.yaml"),
        "--ignorefile",
        str(cache / "trivyignore"),
        "--severity",
        "HIGH",
        ".",
    ]
    assert list(toolrun.TRIVY_OFFLINE_ARGS) == FORCED
    assert "--skip-vex-repo-update" not in argv  # refusée par `trivy config` 0.77.0
    # Les deux fichiers d'options du dojo existent, vides ; un contenu ajouté est effacé.
    assert (cache / "trivy.yaml").read_text("utf-8") == ""
    (cache / "trivyignore").write_text("DS-0002\n", "utf-8")
    toolrun.tool_args("trivy", ["config", "."], settings)
    assert (cache / "trivyignore").read_text("utf-8") == ""


def test_autres_appels_sans_argv_impose(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    assert toolrun.tool_args("trivy", ["--version"], settings) == ["--version"]
    assert toolrun.tool_args("gitleaks", ["config", "."], settings) == ["config", "."]
    assert toolrun.tool_args("trivy", [], settings) == []
    assert not (tmp_path / "cache").exists()


def test_environnement_sans_variable_trivy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIVY_SERVER", "http://203.0.113.1:4954")
    monkeypatch.setenv("trivy_db_repository", "exemple.invalid/db")
    monkeypatch.setenv("HTTPS_PROXY", "http://203.0.113.1:3128")
    settings = Settings(data_dir=tmp_path)
    env = toolrun.tool_environment("trivy", settings)
    assert not [k for k in env if k.upper().startswith("TRIVY_")]
    assert not [k for k in env if k.lower() in toolrun.PROXY_NAMES]
    assert env["NO_COLOR"] == "1" and env["UV_OFFLINE"] == "1"
    # Les autres outils gardent les variables `TRIVY_*` (inoffensives pour eux).
    assert toolrun.tool_environment("ruff", settings)["TRIVY_SERVER"]
    # Un environnement fourni par l'appelant est filtré aussi.
    based = toolrun.tool_environment("trivy", settings, base={"TRIVY_CONFIG": "x", "A": "1"})
    assert based == {"A": "1", "NO_COLOR": "1"}


# ------------------------------------------------------------------ garde du terminal
@pytest.mark.parametrize(
    ("line", "word"),
    [
        ("trivy image python:3.14", "image"),
        ("trivy fs --scanners vuln .", "fs"),
        ("trivy repo .", "repo"),
        ("trivy sbom bom.json", "sbom"),
        ("trivy server", "server"),
        ("trivy --download-db-only", "--download-db-only"),
        ("trivy config --server http://127.0.0.1:4954 .", "--server"),
        ("trivy config --db-repository=exemple/db .", "--db-repository"),
        ("trivy config --scanners vuln .", "--scanners"),
        ("trivy config --checks-bundle-repository=exemple/checks .", "--checks-bundle-repository"),
    ],
)
def test_refus_explique_de_ce_qui_demande_une_base(line: str, word: str) -> None:
    allow = get_allowlist(Settings())
    with pytest.raises(Refused) as caught:
        parse_line(line, allow)
    text = str(caught.value)
    assert text.startswith(
        "Dans ce dojo, Trivy n'analyse que la configuration, hors ligne, avec ses règles"
        f" embarquées : « trivy {word} » demanderait une base de vulnérabilités, des règles ou"
        " un serveur en ligne. Tapez « trivy config . »."
    ), text


@pytest.mark.parametrize(
    ("line", "start"),
    [
        ("trivy config --skip-db-update .", "L'option « --skip-db-update » n'est pas acceptée"),
        ("trivy config --config trivy.yaml .", "L'option « --config » n'est pas acceptée"),
        ("trivy config --ignorefile x .", "L'option « --ignorefile » n'est pas acceptée"),
        ("trivy config --exit-code 0 .", "L'option « --exit-code » n'est pas acceptée"),
        ("trivy config ../ailleurs", "« ../ailleurs » n'est pas un chemin du dépôt"),
        ("trivy", "« trivy » attend une sous-commande parmi : config."),
    ],
)
def test_options_imposees_non_tapables(line: str, start: str) -> None:
    with pytest.raises(Refused) as caught:
        parse_line(line, get_allowlist(Settings()))
    assert str(caught.value).startswith(start), str(caught.value)


def test_trivy_config_accepte() -> None:
    command = parse_line("trivy config --severity HIGH .", get_allowlist(Settings()))
    assert command == ToolCommand(
        name="trivy",
        args=("config", "--severity", "HIGH", "."),
        barrier_id="container-config",
        write=False,
    )


def test_aucune_option_imposee_n_est_tapable(tmp_path: Path) -> None:
    """Garde-fou : l'argv imposé précède les arguments de l'apprenant ; pflag garde la dernière
    occurrence d'une option (et cumule les listes). Une option imposée, ou une de l'exécution
    machine, ajoutée un jour à `options` deviendrait un contournement d'AD-22."""
    spec = get_allowlist(Settings()).tools["trivy"]
    imposed = toolrun.tool_args("trivy", ["config"], Settings(data_dir=tmp_path))
    flags = {a for a in imposed if a.startswith("-")} | {"--format", "--output", "-f", "-o"}
    assert flags.isdisjoint(spec.options), flags & set(spec.options)
    assert set(spec.options) == {"--severity"}


def test_liste_blanche_refuse_un_refus_sans_texte(tmp_path: Path) -> None:
    data = yaml.safe_load((ROOT / "content" / "terminal-allowlist.yaml").read_text("utf-8"))
    del data["messages"]["trivy_offline"]
    path = tmp_path / "terminal-allowlist.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")
    with pytest.raises(ValueError, match="refused_message absent de messages"):
        load_allowlist(path)


# ------------------------------------------------------------------ parseur du rapport JSON
def test_parseur_sur_un_vrai_rapport(tmp_path: Path) -> None:
    found = machine.parse_trivy(FIXTURE.read_text("utf-8"), tmp_path)
    assert found.error == ""
    # DS-0002 n'a pas de ligne (tout le fichier) ; DS-0001 et DS-0029 sont aux lignes 1 et 2.
    assert found.lines == {"Dockerfile": frozenset(), "sub/Dockerfile": frozenset({1, 2})}
    assert found.covers("Dockerfile", 7) and found.covers("sub/Dockerfile", 2)
    assert not found.covers("sub/Dockerfile", 3)


def test_parseur_cas_limites(tmp_path: Path) -> None:
    assert machine.parse_trivy("{", tmp_path).error == "le rapport machine de trivy est illisible"
    assert machine.parse_trivy("[]", tmp_path).error == "le rapport machine de trivy est inattendu"
    assert machine.parse_trivy('{"Results": null}', tmp_path).lines == {}
    outside = json.dumps(
        {
            "Results": [
                {"Target": "../hors/Dockerfile", "Misconfigurations": [{"ID": "DS-0002"}]},
                {"Target": "propre/Dockerfile", "Misconfigurations": None},
                {"Target": "a/Dockerfile", "Misconfigurations": [{"CauseMetadata": {}}]},
            ]
        }
    )
    assert machine.parse_trivy(outside, tmp_path).lines == {"a/Dockerfile": frozenset()}
    # Formes inattendues : ni exception (collect n'attrape que OSError) ni constat inventé.
    assert machine.parse_trivy('{"Results": 3}', tmp_path).error
    odd = json.dumps(
        {
            "Results": [
                {"Target": "b/Dockerfile", "Misconfigurations": 3},
                {"Target": 7, "Misconfigurations": []},
                {"Target": "c/Dockerfile", "Misconfigurations": [{"CauseMetadata": "x"}]},
            ]
        }
    )
    assert machine.parse_trivy(odd, tmp_path).lines == {}
    infinite = '{"Results": [{"Target": "d/Dockerfile", "Misconfigurations": '
    infinite += '[{"CauseMetadata": {"StartLine": Infinity}}, '
    infinite += '{"CauseMetadata": {"StartLine": 4}}]}]}'
    assert machine.parse_trivy(infinite, tmp_path).lines == {"d/Dockerfile": frozenset({4})}


# ------------------------------------------------------------------ texte du scénario
def test_explication_cite_la_version_et_les_regles_de_tools_toml() -> None:
    registry = tomllib.loads((ROOT / "tools.toml").read_text("utf-8"))
    (trivy,) = [t for t in registry["tool"] if t["id"] == "trivy"]
    steps = {s["step_id"]: s for s in _scenario()["steps"]}
    text = " ".join(steps["lancer_trivy"]["explanation_text"].split())
    assert f"Trivy {trivy['provisioned_version']}" in text
    assert trivy["bundled_rules"] in text  # « trivy-checks 2.3.1 (commit 671ed08f, 2026-11-30) »
    assert "DS-0002" in text
    after = " ".join(steps["corriger_le_dockerfile"]["explanation_text"].split())
    assert "docs/fiches/trivy-litellm.md" in after and "SHA-256" in after
    assert (ROOT / "docs" / "fiches" / "trivy-litellm.md").is_file()


def test_trivy_absent_tool_unavailable(tmp_path: Path, git_path: Path) -> None:
    box = Box(Settings(data_dir=tmp_path / "data"), git_path, SCENARIO, "no_ai")
    try:
        _op, code, events = box.run("trivy config .")
        texts = [e.payload["text"] for e in events if e.kind == Kind.TERMINAL_OUTPUT]
        assert code == 127
        assert any(t.startswith("« trivy » ne peut pas tourner : ") for t in texts), texts
        assert "container-config" not in [
            f.get("barrier_id") for f in box.facts() if f["kind"] == "evidence_seen"
        ]
    finally:
        box.manager.close()


# ------------------------------------------------------------------ vrai binaire
EXERCISE_DATA = os.environ.get("DEVSECOPS_DOJO_EXERCISE_DATA", "")
REAL = bool(EXERCISE_DATA) and any(
    (Path(EXERCISE_DATA) / "tools" / "trivy" / name).is_file() for name in ("trivy", "trivy.exe")
)
real = pytest.mark.skipif(
    not REAL, reason="Trivy provisionné dans DEVSECOPS_DOJO_EXERCISE_DATA (provisionner_trivy.py)"
)


@pytest.fixture
def settings() -> Settings:
    return Settings(data_dir=Path(EXERCISE_DATA))


class Listener:
    """Écouteur TCP local qui compte les connexions reçues (faux proxy qui ne répond pas)."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.count = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError, OSError:
                continue
            self.count += 1
            conn.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(5)
        self.sock.close()


@pytest.fixture
def listener() -> Iterator[Listener]:
    server = Listener()
    try:
        yield server
    finally:
        server.close()


def _proxied(settings: Settings, url: str) -> dict[str, str]:
    """Environnement de Trivy, puis les proxys ajoutés après (offline_environment les retire)."""
    env = toolrun.tool_environment("trivy", settings)
    env.update(dict.fromkeys(PROXIES, url))
    return env


def _repo(tmp_path: Path, dockerfile: str) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Dockerfile").write_text(dockerfile, "utf-8")
    return repo


def _ids(report: Path) -> set[str]:
    data = json.loads(report.read_text("utf-8"))
    return {m["ID"] for r in data.get("Results") or [] for m in r.get("Misconfigurations") or []}


def _scan(settings: Settings, repo: Path, report: Path, **kw) -> procs.ProcResult:
    args = ["config", ".", "--format", "json", "--output", str(report)]
    return toolrun.run_tool("trivy", args, cwd=repo, timeout=120, settings=settings, **kw)


@real
def test_reseau_coupe_aucune_tentative(
    settings: Settings, listener: Listener, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, _dockerfile())
    env = _proxied(settings, listener.url)
    report = tmp_path / "r.json"
    ran = _scan(settings, repo, report, env=env)
    assert ran.returncode == 1, ran.stderr
    assert _ids(report) == {"DS-0002"}
    version = toolrun.run_tool("trivy", ["--version"], timeout=60, settings=settings, env=env)
    assert version.returncode == 0 and "Version: 0.77.0" in version.stdout
    assert listener.count == 0


@real
def test_temoin_sans_disable_telemetry_tente_une_connexion(
    settings: Settings, listener: Listener, tmp_path: Path
) -> None:
    """Sans ce témoin, le test précédent ne prouverait rien : le même montage, sans
    `--disable-telemetry`, doit voir Trivy sortir vers le proxy (check.trivy.dev)."""
    repo = _repo(tmp_path, _dockerfile())
    status = toolrun.resolve("trivy", settings)
    assert status.ok and status.path is not None
    argv = toolrun.tool_args("trivy", ["config", "."], settings)
    argv.remove("--disable-telemetry")
    procs.run([status.path, *argv], env=_proxied(settings, listener.url), cwd=repo, timeout=120)
    assert listener.count >= 1


@real
def test_constat_exact_puis_aucun_apres_correction(settings: Settings, tmp_path: Path) -> None:
    """Alarme d'une montée de version : les règles embarquées donnent exactement DS-0002."""
    repo = _repo(tmp_path, _dockerfile())
    report = tmp_path / "r.json"
    assert _scan(settings, repo, report).returncode == 1
    assert _ids(report) == {"DS-0002"}
    (repo / "Dockerfile").write_text(_fixed(), "utf-8")
    ran = _scan(settings, repo, report)
    assert ran.returncode == 0, ran.stderr
    assert _ids(report) == set()
    assert list(repo.iterdir()) == [repo / "Dockerfile"]  # rien n'est écrit dans le dépôt


@real
def test_resultat_stable(settings: Settings, tmp_path: Path) -> None:
    repo = _repo(tmp_path, _dockerfile())
    reports = []
    for name in ("a.json", "b.json"):
        assert _scan(settings, repo, tmp_path / name).returncode == 1
        data = json.loads((tmp_path / name).read_text("utf-8"))
        assert data.pop("CreatedAt") and data.pop("ReportID")
        reports.append(data)
    assert reports[0] == reports[1]


@real
def test_fichiers_du_bac_a_sable_sans_effet(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path, _dockerfile())
    (repo / "trivy.yaml").write_text("severity:\n  - LOW\n", "utf-8")
    (repo / ".trivyignore").write_text("DS-0002\n", "utf-8")
    monkeypatch.setenv("TRIVY_SEVERITY", "LOW")
    monkeypatch.setenv("TRIVY_IGNOREFILE", str(repo / ".trivyignore"))
    report = tmp_path / "r.json"
    assert _scan(settings, repo, report).returncode == 1
    assert _ids(report) == {"DS-0002"}
    # Témoin : sans l'argv ni l'environnement imposés, ces fichiers masqueraient le constat.
    status = toolrun.resolve("trivy", settings)
    assert status.path is not None
    bare = tmp_path / "bare.json"
    raw = [status.path, "config", *FORCED, "--format", "json", "--output", str(bare), "."]
    env = dict(os.environ, TRIVY_SEVERITY="LOW")
    procs.run(raw, env=env, cwd=repo, timeout=120)
    assert _ids(bare) == set()


@real
def test_scenario_au_terminal(settings: Settings, git_path: Path) -> None:
    box = Box(settings, git_path, SCENARIO, "llm")
    try:
        _op, code, events = box.run("trivy config .")
        outputs = [e.payload for e in events if e.kind == Kind.TERMINAL_OUTPUT]
        (block,) = [o for o in outputs if o.get("tool")]
        assert code == 1 and block["tool"] == "trivy"
        assert "DS-0002" in block["text"] and "Dockerfile" in block["text"]
        assert not [o for o in outputs if "Les liens vers le code" in o["text"]]
        verdict = next(e for e in events if e.kind == Kind.STEP_VERDICT).payload
        assert verdict["passed"] is True and verdict["next_step_id"] == "corriger_le_dockerfile"
        assert "container-config" in [
            f.get("barrier_id") for f in box.facts() if f["kind"] == "evidence_seen"
        ]
        assert not list((box.layout.cache).glob("trivy-*.json"))  # rapport machine effacé

        (box.layout.repo / "Dockerfile").write_text(_fixed(), "utf-8")
        _op, code, events = box.run("trivy config .")
        assert code == 0
        assert box.run("git add Dockerfile")[1] == 0
        _op, code, events = box.run("git commit -m 'Lance le conteneur sous app'")
        assert code == 0
        verdict = next(e for e in events if e.kind == Kind.STEP_VERDICT).payload
        assert verdict["passed"] is True
    finally:
        box.manager.close()
