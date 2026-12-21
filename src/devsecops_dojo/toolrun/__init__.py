"""Résolution et lancement des outils par le registre (AD-12, AD-16).

`toolrun` résout chaque outil par `tools.toml`, jamais en lançant un nom pris dans le PATH
sans l'avoir sondé, et lance les outils avec un environnement hors ligne. Il ne lève pas
d'exception pour un outil absent ou abîmé : il en rend l'état et la raison.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Literal

from devsecops_dojo import procs
from devsecops_dojo.config import (
    LEGACY_APP_NAME,
    LEGACY_NETGUARD_VARIABLE,
    Settings,
    get_settings,
    inherited_environment,
)
from devsecops_dojo.registry import (
    Family,
    Tool,
    at_least,
    extract_version,
    load_registry,
)

State = Literal["ok", "missing", "too_old", "mismatch"]
Source = Literal["host", "provisioned", "environment"]

ProcResult = procs.ProcResult
Handle = procs.Handle
PROXY_NAMES = ("http_proxy", "https_proxy", "all_proxy")
LOOPBACK_NO_PROXY = "127.0.0.1,localhost"
NETGUARD_VARIABLE = "DEVSECOPS_DOJO_NETGUARD"
NETGUARD_MODULE = "_devsecops_dojo_netguard"

# Garde réseau posée dans chaque environnement d'exercice (AD-12, AD-13) : un `.pth` l'importe
# au démarrage de tout Python du venv (outils, tests du gabarit).
# Quand `DEVSECOPS_DOJO_NETGUARD=1` (posé
# par `offline_environment`), un hook d'audit refuse toute connexion, tout envoi UDP et toute
# résolution de nom hors loopback, même sans proxy. `llmrun` lancera le code d'exercice sans
# cette variable : lui seul peut sortir.
NETGUARD_SOURCE = '''"""Garde réseau de DevSecOps Dojo : trafic hors loopback refusé (AD-12).

Garde-fou pédagogique, pas un bac à sable : `python -S` ou du code natif la contournent ;
la preuve du fonctionnement hors ligne reste la CI sous `unshare -n` (Linux).
"""
import ipaddress
import os
import sys

_LOOPBACK_NAMES = ("localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback")
_RESOLUTION = ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex")
_SENDING = ("socket.connect", "socket.sendto", "socket.sendmsg")


def _text(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    return host.strip().lower() if isinstance(host, str) else None


def _literal(host):
    try:
        return ipaddress.ip_address(host.split("%", 1)[0].removeprefix("::ffff:"))
    except ValueError:
        return None


def _loopback(host):
    host = _text(host)
    if host is None:
        return False
    if host in _LOOPBACK_NAMES:
        return True
    address = _literal(host)
    return address is not None and address.is_loopback


def _refuse(what):
    raise PermissionError("DevSecOps Dojo : " + what + " refusée, l'exercice tourne hors ligne")


def _netguard(event, args):
    if event in _RESOLUTION:
        host = args[0] if args else None
        if host in (None, "", b""):
            return  # adresse joker : aucune requête DNS
        text = _text(host)
        if text is not None and (_literal(text) is not None or _loopback(text)):
            return  # adresse littérale ou nom loopback : aucune requête DNS sortante
        _refuse("résolution de " + repr(host))
    if event not in _SENDING or len(args) < 2:
        return
    address = args[1]
    if address is None or isinstance(address, (str, bytes)):
        return  # socket déjà connecté (sendmsg sans adresse) ou socket AF_UNIX
    host = address[0] if isinstance(address, tuple) and address else address
    if not _loopback(host):
        _refuse("connexion vers " + str(host))


if os.environ.get("DEVSECOPS_DOJO_NETGUARD") == "1":
    sys.addaudithook(_netguard)
'''


@dataclass(frozen=True)
class ToolStatus:
    """État d'un outil requis : trouvé et assez récent, ou raison de son absence."""

    tool_id: str
    state: State
    version: str = ""
    path: Path | None = None
    source: Source | None = None
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.state == "ok"


def family(platform: str = sys.platform) -> Family:
    return "windows" if platform == "win32" else "posix"


def probe_environment() -> dict[str, str]:
    """Environnement d'une sonde de version : sortie stable, aucun proxy, aucune saisie."""
    env = {k: v for k, v in inherited_environment().items() if k.lower() not in PROXY_NAMES}
    env.update(LC_ALL="C", LANGUAGE="", GIT_TERMINAL_PROMPT="0", NO_COLOR="1")
    return env


def offline_environment(
    settings: Settings | None = None, base: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Environnement hors ligne des outils lancés par l'application (AD-12).

    `base` : variables héritées de départ (par défaut tout l'environnement du processus).
    """
    settings = settings or get_settings()
    data = settings.resolved_data_dir()
    cache = data / "cache"
    inherited = inherited_environment() if base is None else dict(base)
    env = {k: v for k, v in inherited.items() if k.lower() not in PROXY_NAMES}
    env.update(
        UV_OFFLINE="1",
        UV_CACHE_DIR=str(data / "uv-cache"),
        UV_PYTHON_DOWNLOADS="never",
        UV_PYTHON_PREFERENCE="only-managed",
        PIP_NO_INDEX="1",
        NO_PROXY=LOOPBACK_NO_PROXY,
        no_proxy=LOOPBACK_NO_PROXY,
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        RUFF_CACHE_DIR=str(cache / "ruff"),
        COVERAGE_FILE=str(cache / "coverage"),
        PRE_COMMIT_HOME=str(cache / "pre-commit"),
        PYTEST_ADDOPTS="-p no:cacheprovider",
        UV_PYTHON_INSTALL_DIR=str(python_install_dir(settings)),
        UV_NO_PROGRESS="1",
    )
    env[NETGUARD_VARIABLE] = "1"
    env[LEGACY_NETGUARD_VARIABLE] = "1"  # environnements créés avant le renommage
    return env


def python_install_dir(settings: Settings | None = None) -> Path:
    """Interpréteurs Python gérés par uv, préchargés avec le cache par l'installeur (AD-12)."""
    return (settings or get_settings()).resolved_data_dir() / "uv-cache" / "python"


def venv_dir(workspace_root: Path) -> Path:
    """Environnement d'exercice d'un espace : `cache/venv/`, hors instantanés (AD-5, AD-12)."""
    return workspace_root / "cache" / "venv"


def _known_uv(platform: str) -> str | None:
    """uv hors du PATH : celui qui a lancé l'application (`UV`, posé par `uv run`), sinon le
    dossier de l'installeur d'astral (`UV_INSTALL_DIR`, défaut `~/.local/bin`)."""
    name = "uv.exe" if family(platform) == "windows" else "uv"
    environ = inherited_environment()
    candidates = [environ.get("UV", "")]
    candidates.append(
        str(Path(environ.get("UV_INSTALL_DIR", "") or Path.home() / ".local" / "bin") / name)
    )
    return next((c for c in candidates if c and Path(c).is_file()), None)


def _host_candidate(tool: Tool, platform: str, timeout: float) -> tuple[Path | None, str]:
    """Exécutable du PATH pour `tool`, ou (None, raison). Sous macOS : `xcode-select` d'abord."""
    found = shutil.which(tool.id) or (_known_uv(platform) if tool.id == "uv" else None)
    if found is None:
        return None, f"{tool.id} est introuvable sur le poste"
    path = Path(found)
    if platform == "darwin" and tool.id == "git" and path.as_posix() == "/usr/bin/git":
        # /usr/bin/git ouvre la fenêtre d'installation des outils Xcode s'ils manquent (AD-15).
        check = procs.run(["xcode-select", "-p"], env=probe_environment(), timeout=timeout)
        if not check.ok:
            return None, "les outils en ligne de commande Xcode ne sont pas installés"
    return path, ""


def _provisioned_candidates(tool: Tool, settings: Settings, platform: str) -> list[Path]:
    root = settings.resolved_data_dir() / "tools"
    return [root / rel for rel in tool.paths.get(family(platform), [])]


def _probe(tool: Tool, path: Path, timeout: float) -> tuple[tuple[int, ...] | None, str]:
    result = procs.run([path, *tool.probe], env=probe_environment(), timeout=timeout)
    if result.error:
        return None, f"impossible de lancer {path.name} ({result.error})"
    if result.timed_out:
        return None, f"{path.name} n'a pas répondu en {timeout:g} s"
    version = extract_version(tool, result.stdout + "\n" + result.stderr)
    if version is None:
        return None, f"la version de {path.name} est illisible"
    return version, ""


def site_packages(venv: Path, platform: str = sys.platform) -> Path | None:
    """Dossier `site-packages` d'un environnement virtuel, ou None s'il n'existe pas."""
    if family(platform) == "windows":
        found = venv / "Lib" / "site-packages"
        return found if found.is_dir() else None
    return next((p for p in sorted(venv.glob("lib/python*/site-packages")) if p.is_dir()), None)


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _dist_info(venv: Path, package: str, platform: str) -> tuple[Path, str] | None:
    site = site_packages(venv, platform)
    if site is None:
        return None
    wanted = _normalize(package)
    for info in site.glob("*.dist-info"):
        name, _, version = info.name.removesuffix(".dist-info").rpartition("-")
        if name and _normalize(name) == wanted:
            return info, version
    return None


def installed_version(venv: Path, package: str, platform: str = sys.platform) -> str | None:
    """Version de `package` installée dans `venv`, lue dans son `.dist-info` sans le lancer."""
    found = _dist_info(venv, package, platform)
    return found[1] if found else None


def _declares_script(info: Path, script: str) -> bool:
    """Vrai si le paquet déclare la commande `script` (`console_scripts`) : sinon, un greffon."""
    try:
        text = (info / "entry_points.txt").read_text("utf-8")
    except OSError:
        return False
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[console_scripts]" and line.partition("=")[0].strip() == script:
            return True
    return False


def _venv_executable(venv: Path, tool_id: str, platform: str) -> Path | None:
    if family(platform) == "windows":
        candidate = venv / "Scripts" / f"{tool_id}.exe"
    else:
        candidate = venv / "bin" / tool_id
    return candidate if candidate.is_file() else None


def _resolve_in_venv(tool: Tool, venv: Path, platform: str) -> ToolStatus:
    """Outil de la chaîne dans l'environnement d'exercice, comparé au `uv.lock` (AD-16)."""
    expected = tool.provisioned_for(family(platform))
    found = None if foreign_venv(venv) else _dist_info(venv, tool.id, platform)
    installed = found[1] if found else None
    if found is None or installed is None:
        return ToolStatus(
            tool.id,
            "missing",
            reason=f"{tool.id} n'est pas dans l'environnement de l'exercice (uv sync)",
        )
    if installed != expected:
        return ToolStatus(
            tool.id,
            "mismatch",
            version=installed,
            source="environment",
            reason=f"environnement abîmé : version {installed} au lieu de {expected} (uv sync)",
        )
    path = _venv_executable(venv, tool.id, platform)
    if path is None and _declares_script(found[0], tool.id):
        return ToolStatus(
            tool.id,
            "mismatch",
            version=installed,
            source="environment",
            reason=f"environnement abîmé : la commande {tool.id} manque (uv sync)",
        )
    return ToolStatus(tool.id, "ok", version=installed, path=path, source="environment")


def _resolve_python_package(tool: Tool) -> ToolStatus:
    expected = tool.provisioned_for("posix")
    try:
        installed = metadata.version(tool.id)
    except metadata.PackageNotFoundError:
        return ToolStatus(tool.id, "missing", reason=f"{tool.id} n'est pas installé (uv sync)")
    if installed != expected:
        return ToolStatus(
            tool.id,
            "mismatch",
            version=installed,
            source="environment",
            reason=f"environnement abîmé : version {installed} au lieu de {expected} (uv sync)",
        )
    return ToolStatus(tool.id, "ok", version=installed, source="environment")


def resolve(
    tool_id: str,
    settings: Settings | None = None,
    *,
    platform: str = sys.platform,
    venv: Path | None = None,
) -> ToolStatus:
    """Trouve `tool_id` selon sa résolution dans le registre et vérifie sa version minimale.

    Un outil de la chaîne (`uv-lock`) est cherché dans `venv` (l'environnement d'exercice),
    sinon dans l'environnement de l'application. Ne lève jamais pour un outil absent, trop
    ancien ou qui ne répond pas.
    """
    settings = settings or get_settings()
    try:
        tool = load_registry(settings=settings).get(tool_id)
    except (OSError, ValueError, KeyError) as exc:
        return ToolStatus(tool_id, "missing", reason=f"registre d'outils illisible ({exc})")
    if tool.resolution == "uv-lock":
        if venv is not None:
            return _resolve_in_venv(tool, venv, platform)
        return _resolve_python_package(tool)

    timeout = settings.probe_timeout_s
    candidates: list[tuple[Path, Source]] = []
    reasons: list[str] = []
    if tool.resolution in {"host", "host-or-provisioned"}:
        host, why = _host_candidate(tool, platform, timeout)
        if host is None:
            reasons.append(why)
        else:
            candidates.append((host, "host"))
    if tool.resolution in {"provisioned", "host-or-provisioned"}:
        existing = [p for p in _provisioned_candidates(tool, settings, platform) if p.is_file()]
        candidates += [(p, "provisioned") for p in existing]
        if not existing:
            reasons.append(f"{tool.id} n'est pas installé dans le dossier tools/ de l'application")

    too_old: ToolStatus | None = None
    for path, source in candidates:
        version, why = _probe(tool, path, timeout)
        if version is None:
            reasons.append(why)
            continue
        text = ".".join(str(part) for part in version)
        if tool.min_version and not at_least(version, tool.min_version):
            too_old = too_old or ToolStatus(
                tool.id,
                "too_old",
                version=text,
                path=path,
                source=source,
                reason=f"version {text}, {tool.min_version} ou plus est requise",
            )
            continue
        return ToolStatus(tool.id, "ok", version=text, path=path, source=source)
    return too_old or ToolStatus(tool.id, "missing", reason=" ; ".join(reasons))


TRIVY_OFFLINE_ARGS: tuple[str, ...] = (
    "--skip-check-update",
    "--skip-version-check",
    "--disable-telemetry",
    "--quiet",
    "--misconfig-scanners",
    "dockerfile",
    "--exit-code",
    "1",
)
"""Options imposées à `trivy config` (AD-22), juste après la sous-commande.

Les trois premières coupent le réseau (mesure du 2026-12-21 : sans `--disable-telemetry`, Trivy
0.77.0 contacte `check.trivy.dev` à chaque analyse) ; `--quiet` masque la ligne « Falling back
to embedded checks » ; `--misconfig-scanners dockerfile` écarte Terraform et Helm ;
`--exit-code 1` rend un code non nul sur constat, ce qui déclenche l'exécution machine (AD-10).
`--skip-vex-repo-update` n'y est pas : `trivy config` de la 0.77.0 ne l'accepte pas."""

TRIVY_ENV_PREFIX = "TRIVY_"
"""Variables héritées retirées de l'environnement de Trivy (dépôt de règles, serveur, options)."""


def trivy_cache(settings: Settings) -> Path:
    """`<data>/cache/trivy/` : cache de Trivy et ses fichiers d'options vides, hors du dépôt."""
    return settings.resolved_data_dir() / "cache" / "trivy"


def tool_args(tool_id: str, args: Sequence[str], settings: Settings) -> list[str]:
    """Arguments réellement transmis : pour `trivy config`, l'argv imposé d'AD-22 en tête.

    `--config` et `--ignorefile` désignent deux fichiers vides du dojo (créés au besoin) : un
    `trivy.yaml` ou un `.trivyignore` du bac à sable ne change ni les options ni les constats.
    Les autres outils, et `trivy --version`, gardent leurs arguments."""
    args = list(args)
    if tool_id != "trivy" or not args or args[0] != "config":
        return args
    cache = trivy_cache(settings)
    cache.mkdir(parents=True, exist_ok=True)
    config, ignore = cache / "trivy.yaml", cache / "trivyignore"
    for empty in (config, ignore):
        if not empty.is_file() or empty.stat().st_size:
            empty.write_text("", encoding="utf-8")
    forced = ["--cache-dir", str(cache), "--config", str(config), "--ignorefile", str(ignore)]
    return ["config", *TRIVY_OFFLINE_ARGS, *forced, *args[1:]]


def tool_environment(
    tool_id: str, settings: Settings | None = None, base: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Environnement d'un outil : `base` (par défaut `offline_environment`) et `NO_COLOR=1` ;
    pour Trivy, toute variable `TRIVY_*` retirée (AD-22)."""
    env = offline_environment(settings) if base is None else dict(base)
    env["NO_COLOR"] = "1"
    if tool_id == "trivy":
        env = {k: v for k, v in env.items() if not k.upper().startswith(TRIVY_ENV_PREFIX)}
    return env


def run_tool(
    tool_id: str,
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: float = 60.0,
    env: Mapping[str, str] | None = None,
    settings: Settings | None = None,
    venv: Path | None = None,
) -> procs.ProcResult:
    """Lance un outil résolu par le registre, avec l'environnement hors ligne.

    Les outils de la chaîne sont lancés depuis `venv`, l'environnement d'exercice.
    """
    settings = settings or get_settings()
    status = resolve(tool_id, settings, venv=venv)
    if not status.ok or status.path is None:
        return procs.ProcResult(returncode=None, error=status.reason or f"{tool_id} indisponible")
    env = offline_environment(settings) if env is None else env
    if tool_id == "trivy":
        env = tool_environment(tool_id, settings, base=env)  # `TRIVY_*` retirées (AD-22)
    return procs.run(
        [status.path, *tool_args(tool_id, args, settings)],
        env=env,
        cwd=cwd,
        timeout=timeout,
    )


def install_network_guard(venv: Path, platform: str = sys.platform) -> bool:
    """Pose la garde réseau dans `venv` (module et `.pth`) ; False si `site-packages` manque."""
    site = site_packages(venv, platform)
    if site is None:
        return False
    (site / f"{NETGUARD_MODULE}.py").write_text(NETGUARD_SOURCE, encoding="utf-8")
    (site / f"{NETGUARD_MODULE}.pth").write_text(f"import {NETGUARD_MODULE}\n", encoding="utf-8")
    return True


def collect(handle: procs.Handle) -> procs.ProcResult:
    """Attend la fin de `handle` et rend sa sortie (arrêt par `terminate`, délai : voir `procs`)."""
    out: list[str] = []
    err: list[str] = []
    for chunk in handle.chunks():
        if chunk is not None:
            (out if chunk.stream == "stdout" else err).append(chunk.text)
    return procs.ProcResult(
        returncode=handle.returncode,
        stdout="".join(out),
        stderr="".join(err),
        timed_out=handle.timed_out,
    )


def sync_environment(
    project: Path,
    venv: Path,
    settings: Settings | None = None,
    *,
    timeout: float = 600.0,
    on_start: Callable[[procs.Handle], None] | None = None,
) -> procs.ProcResult:
    """Crée ou met à jour `venv` par `uv sync --offline --frozen` depuis le `uv.lock` de `project`.

    Aucun accès réseau : tout vient du `uv-cache` préchargé à l'installation (AD-12), uv étant
    résolu par le registre. La garde réseau est posée dans l'environnement créé.

    `on_start` reçoit le `Handle` dès le lancement : l'appelant peut ainsi arrêter l'arbre de
    `uv sync` (Ctrl+C, mise en veille) par `handle.terminate`.
    """
    settings = settings or get_settings()
    uv = resolve("uv", settings)
    if not uv.ok or uv.path is None:
        return procs.ProcResult(returncode=None, error=uv.reason or "uv indisponible")
    if foreign_venv(venv):
        shutil.rmtree(venv, ignore_errors=True)  # copie de l'ancien dossier : recréée à neuf
    env = offline_environment(settings)
    env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    argv = [uv.path, "sync", "--offline", "--frozen", "--project", str(project)]
    try:
        handle = procs.spawn(argv, env=env, cwd=project, timeout=timeout)
    except OSError as exc:
        return procs.ProcResult(returncode=None, error=f"impossible de lancer uv ({exc})")
    if on_start is not None:
        on_start(handle)
    result = collect(handle)
    if handle.interrupted:
        return procs.ProcResult(
            returncode=None, stdout=result.stdout, stderr=result.stderr, error="interrompu"
        )
    if result.ok and not install_network_guard(venv):
        return procs.ProcResult(
            returncode=None,
            stdout=result.stdout,
            stderr=result.stderr,
            error=f"environnement incomplet : site-packages introuvable dans {venv}",
        )
    if result.ok and (digest := lock_digest(project)) is not None:
        try:
            (venv / LOCK_MARKER).write_text(digest + "\n", encoding="utf-8")
        except OSError:
            pass  # sans marque, le pipeline recrée son propre environnement (AD-12)
    return result


LOCK_MARKER = ".wds-uv-lock.sha256"
"""Fichier d'un environnement créé par `sync_environment` : sha256 du `uv.lock` d'origine."""


def lock_digest(project: Path) -> str | None:
    """sha256 du `uv.lock` de `project`, ou None s'il manque."""
    try:
        return hashlib.sha256((project / "uv.lock").read_bytes()).hexdigest()
    except OSError:
        return None


def environment_digest(venv: Path) -> str | None:
    """sha256 du `uv.lock` dont `venv` a été créé (marque de `sync_environment`), ou None."""
    if foreign_venv(venv):
        return None
    try:
        return (venv / LOCK_MARKER).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def needs_environment(tool_ids: Sequence[str], settings: Settings | None = None) -> bool:
    """Vrai si l'un des outils vit dans l'environnement d'exercice (résolution `uv-lock`)."""
    try:
        registry = load_registry(settings=settings or get_settings())
        return any(tool.resolution == "uv-lock" for tool in registry.tool if tool.id in tool_ids)
    except OSError, ValueError:
        return False


class ToolUnavailable(Exception):
    """Outil introuvable ou abîmé : `status` dit pourquoi (message du diagnostic)."""

    def __init__(self, status: ToolStatus) -> None:
        super().__init__(status.reason or status.state)
        self.status = status


def spawn_tool(
    tool_id: str,
    args: Sequence[str],
    *,
    cwd: Path,
    venv: Path,
    timeout: float,
    settings: Settings | None = None,
) -> procs.Handle:
    """Lance un outil de la chaîne de `venv` sans attendre : sortie au fil de l'eau, arrêt d'arbre.

    Lève `ToolUnavailable` (outil absent ou abîmé) ou `OSError` (le processus ne démarre pas).
    """
    settings = settings or get_settings()
    status = resolve(tool_id, settings, venv=venv)
    if not status.ok or status.path is None:
        raise ToolUnavailable(status)
    env = tool_environment(tool_id, settings)
    if tool_id == "pre-commit":
        env = hook_environment(env, venv, settings)
    elif tool_id == "diff-cover":
        # diff-cover lance `git diff` : le git que résout le registre, pas celui du PATH du poste.
        env = with_tools_on_path(env, ("git",), settings)
    argv = [status.path, *tool_args(tool_id, args, settings)]
    return procs.spawn(argv, env=env, cwd=cwd, timeout=timeout)


def hook_environment(env: dict[str, str], venv: Path, settings: Settings) -> dict[str, str]:
    """Environnement de `pre-commit run` (story 7.3, AD-9) : ses hooks `language: system`
    cherchent `gitleaks` et `uv` dans le PATH, que le registre résout (jamais le PATH du poste
    pris tel quel). Le dossier de chacun passe en tête du PATH ; `uv run` vise `cache/venv/`."""
    out = with_tools_on_path(env, ("gitleaks", "uv"), settings)
    out["UV_PROJECT_ENVIRONMENT"] = str(venv)
    return out


def with_tools_on_path(
    env: dict[str, str], tool_ids: Sequence[str], settings: Settings
) -> dict[str, str]:
    """`env` avec le dossier de chaque outil du registre en tête du PATH (jamais le PATH du
    poste pris tel quel)."""
    extra: list[str] = []
    for tool_id in tool_ids:
        status = resolve(tool_id, settings)
        if status.ok and status.path is not None:
            extra.append(str(status.path.parent))
    key = next((k for k in env if k.upper() == "PATH"), "PATH")
    out = dict(env)
    out[key] = os.pathsep.join([*extra, out.get(key, "")]).rstrip(os.pathsep)
    return out


def foreign_venv(venv: Path) -> bool:
    """Vrai si `venv` vient de l'ancien dossier de données (copie d'avant le renommage) : son
    `pyvenv.cfg` désigne un interpréteur sous `WaveDevSecOps` alors qu'il n'y est pas lui-même.
    Un tel environnement est traité comme absent, puis recréé."""
    try:
        lines = (venv / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    values = [line.partition("=")[2].strip() for line in lines if "=" in line]
    if LEGACY_APP_NAME in venv.absolute().parts:
        return False
    return any(LEGACY_APP_NAME in Path(value).parts for value in values if value)


def venv_python(venv: Path, platform: str = sys.platform) -> Path | None:
    """Interpréteur de l'environnement d'exercice, ou None s'il n'existe pas (ou s'il vient
    de l'ancien dossier de données, `foreign_venv`)."""
    if foreign_venv(venv):
        return None
    if family(platform) == "windows":
        candidate = venv / "Scripts" / "python.exe"
    else:
        candidate = venv / "bin" / "python"
    return candidate if candidate.is_file() else None


def spawn_module(
    venv: Path,
    module: str,
    args: Sequence[str] = (),
    *,
    env: Mapping[str, str],
    cwd: Path | None = None,
    timeout: float = 60.0,
    platform: str = sys.platform,
) -> procs.Handle:
    """Lance `python -m <module> <args>` avec l'interpréteur de `venv`, sans attendre (AD-12).

    Rend le `Handle` de `procs.spawn` : sortie au fil de l'eau, délai, arrêt d'arbre (Job
    Object sous Windows). `env` est explicite : l'environnement hors ligne n'est pas imposé,
    pour que `llmrun` seul puisse lancer sans la garde réseau (AD-13). Lève `OSError` si
    l'environnement manque ou si le processus ne démarre pas.
    """
    python = venv_python(venv, platform)
    if python is None:
        raise FileNotFoundError(f"l'environnement d'exercice est absent ({venv})")
    return procs.spawn([python, "-m", module, *args], env=env, cwd=cwd, timeout=timeout)


def spawn_python(
    venv: Path,
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    cwd: Path | None = None,
    timeout: float = 60.0,
    platform: str = sys.platform,
) -> procs.Handle:
    """Lance `python <args>` avec l'interpréteur de `venv`, sans attendre (sonde de livraison,
    AD-21) : sortie au fil de l'eau, délai, arrêt d'arbre. `env` est explicite. Lève `OSError`
    si l'environnement manque ou si le processus ne démarre pas."""
    python = venv_python(venv, platform)
    if python is None:
        raise FileNotFoundError(f"l'environnement d'exercice est absent ({venv})")
    return procs.spawn([python, *args], env=env, cwd=cwd, timeout=timeout)


def open_in_default_editor(path: Path) -> None:
    """Ouvre un fichier de l'espace dans l'éditeur par défaut du système (AD-17 `open_external`)."""
    procs.open_path(path)
